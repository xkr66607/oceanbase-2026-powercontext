# Copyright (c) 2026 OceanBase.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Native single-statement hybrid candidate retrieval over a real embedded seekdb.

Install ``powercontext[seekdb]`` to run this test.
"""

from __future__ import annotations

import asyncio
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event, text

from powercontext.builtin.artifacts.memory import EmbeddingProfile, MemoryEntryInput
from powercontext.builtin.inference import EmbeddingResult
from powercontext.builtin.persistence.seekdb import SeekDBConfig
from powercontext.builtin.runtime import BuiltinConfig, open_builtin_contexts
from powercontext.builtin.tags import MemoryEntryTagTarget, TagFilter

pytest.importorskip("pylibseekdb")

pytestmark = pytest.mark.skipif(os.name != "posix", reason="the embedded seekdb binding requires POSIX file locks")

PROFILE = EmbeddingProfile(
    profile_id="seekdb-memory-hybrid-test-v1",
    model="deterministic",
    dimension=3,
    distance="l2",
    normalization="unit",
)


class _Embedding:
    profile = PROFILE

    async def embed(self, texts: tuple[str, ...], /) -> EmbeddingResult:
        return EmbeddingResult(
            vectors=tuple(
                (1.0, 0.0, 0.0)
                if "alpha" in text.casefold()
                else (0.0, 0.0, 1.0)
                if "gamma" in text.casefold()
                else (0.0, 1.0, 0.0)
                for text in texts
            )
        )


def _hybrid_candidates(statements: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """The candidate statements that read both native indexes in one statement."""

    return [
        (statement, parameters)
        for statement, parameters in statements
        if "pc_memory_entry_heads" in statement
        and "pc_memory_vector_entries" in statement
        and "AGAINST" in statement.upper()
        and "l2_distance" in statement.lower()
    ]


@contextmanager
def _captured_statements() -> Iterator[list[tuple[str, Any]]]:
    """Collect the statements one search call issues."""

    statements: list[tuple[str, Any]] = []

    def record(_connection, _cursor, statement, parameters, _context, _executemany) -> None:
        statements.append((statement, parameters))

    event.listen(Engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", record)


def test_hybrid_candidate_query_uses_both_native_indexes() -> None:
    async def scenario() -> None:
        database_path = Path(tempfile.mkdtemp(prefix="seekdb-memory-hybrid-")) / "db"
        async with open_builtin_contexts(
            BuiltinConfig(database=SeekDBConfig(path=database_path)), embedding_model=_Embedding()
        ) as contexts:
            memory = (await contexts.get("project")).artifacts.memory
            head = await memory.remember(
                memory=None,
                entries=(
                    MemoryEntryInput(kind="fact", text="Alpha semantic record."),
                    MemoryEntryInput(kind="fact", text="Beta lexical record."),
                ),
                mode="append",
            )
            assert head is not None
            other = (await contexts.get("other-scope")).artifacts.memory
            other_head = await other.remember(
                memory=None,
                entries=(MemoryEntryInput(kind="fact", text="Alpha decoy in another scope."),),
                mode="append",
            )
            assert other_head is not None

            statements: list[tuple[str, Any]] = []

            with _captured_statements() as captured:
                hybrid = await memory.search("alpha", memories=(head,), mode="hybrid", limit=10)
            statements = captured
            candidates = _hybrid_candidates(statements)
            assert len(candidates) == 1
            statement, parameters = candidates[0]

            with _captured_statements() as captured:
                lexical = await memory.search("beta", memories=(head,), mode="fts")
                semantic = await memory.search("beta", memories=(head,), mode="vector")
            assert _hybrid_candidates(captured) == []

            with _captured_statements() as captured:
                isolated = await other.search("alpha", memories=(other_head,), mode="hybrid", limit=10)
            assert len(_hybrid_candidates(captured)) == 1

            assert [hit.text for hit in hybrid.hits] == ["Alpha semantic record."]
            assert hybrid.hits[0].matched_by == ("fts", "vector")
            assert hybrid.hits[0].memory_ref == head.as_ref()
            assert lexical.hits[0].text == "Beta lexical record."
            assert semantic.hits[0].text == "Beta lexical record."
            assert [hit.text for hit in isolated.hits] == ["Alpha decoy in another scope."]

            async with contexts.database.transaction() as connection:
                plan = "\n".join(
                    str(row[0]) for row in (await connection.exec_driver_sql(f"EXPLAIN {statement}", parameters)).all()
                )
            assert "TEXT RETRIEVAL SCAN" in plan
            assert "VECTOR INDEX" in plan

    asyncio.run(scenario())


def test_hybrid_candidate_query_filters_and_references_the_current_version() -> None:
    async def scenario() -> None:
        database_path = Path(tempfile.mkdtemp(prefix="seekdb-memory-hybrid-state-")) / "db"
        async with open_builtin_contexts(
            BuiltinConfig(database=SeekDBConfig(path=database_path)), embedding_model=_Embedding()
        ) as contexts:
            memory = (await contexts.get("project")).artifacts.memory
            head = await memory.remember(
                memory=None,
                entries=(
                    MemoryEntryInput(kind="fact", text="Alpha semantic record."),
                    MemoryEntryInput(kind="fact", text="Beta lexical record."),
                ),
                mode="append",
            )
            assert head is not None
            alpha = next(entry for entry in await memory.entries(head) if entry.text == "Alpha semantic record.")
            beta = next(entry for entry in await memory.entries(head) if entry.text == "Beta lexical record.")

            target = MemoryEntryTagTarget(artifact_id=head.artifact_id, entry_id=beta.entry_id)
            empty = await contexts.records.get_tags("project", target)
            await contexts.records.replace_tags("project", target, ("selected",), expected_etag=empty.etag)
            tagged = await memory.search(
                "beta",
                memories=(head,),
                mode="hybrid",
                limit=10,
                tag_filter=TagFilter(tags=("selected",)),
            )
            assert [hit.entry_id for hit in tagged.hits] == [beta.entry_id]
            assert tagged.hits[0].text == "Beta lexical record."

            # An incremental projection keeps the old head revision on untouched entries.
            # They stay active, so the hybrid query must still return them under the
            # current head the caller validated.
            appended = await memory.remember(
                memory=head,
                entries=(MemoryEntryInput(kind="fact", text="Gamma appended record."),),
                mode="append",
            )
            assert appended is not None
            async with contexts.database.transaction() as connection:
                rows = (
                    await connection.execute(
                        text(
                            "SELECT entry_id, head_revision FROM pc_memory_entry_heads "
                            "WHERE scope_id = :scope_id AND memory_artifact_id = :artifact_id"
                        ),
                        {"scope_id": "project", "artifact_id": head.artifact_id},
                    )
                ).all()
            projection = {str(row[0]): int(row[1]) for row in rows}
            assert projection[beta.entry_id] == head.revision
            assert projection[beta.entry_id] < appended.revision
            incremental = await memory.search("beta", memories=(appended,), mode="hybrid", limit=10)
            assert [hit.entry_id for hit in incremental.hits] == [beta.entry_id]
            assert incremental.hits[0].memory_ref == appended.as_ref()

            current_alpha = next(entry for entry in await memory.entries(appended) if entry.entry_id == alpha.entry_id)
            revised = await memory.remember(
                memory=appended,
                entries=(MemoryEntryInput(kind="fact", text="Alpha revised record.", entry=current_alpha),),
                mode="append",
            )
            assert revised is not None
            updated = await memory.search("alpha", memories=(revised,), mode="hybrid", limit=10)
            assert [hit.entry_id for hit in updated.hits] == [alpha.entry_id]
            assert updated.hits[0].entry_version_id != alpha.entry_version_id
            assert updated.hits[0].text == "Alpha revised record."
            assert updated.hits[0].memory_ref == revised.as_ref()

            current = next(entry for entry in await memory.entries(revised) if entry.entry_id == alpha.entry_id)
            inactive = await memory.forget(revised, entries=(current,))
            assert all(
                hit.entry_id != alpha.entry_id
                for hit in (await memory.search("alpha", memories=(inactive,), mode="hybrid", limit=10)).hits
            )
            restored = await memory.reactivate(inactive, entries=(current,))
            recovered = await memory.search("alpha", memories=(restored,), mode="hybrid", limit=10)
            assert recovered.hits[0].entry_version_id == current.entry_version_id
            assert recovered.hits[0].memory_ref == restored.as_ref()

            with _captured_statements() as captured:
                await memory.search("beta", memories=(restored,), mode="hybrid", limit=10)
            assert len(_hybrid_candidates(captured)) == 1

    asyncio.run(scenario())
