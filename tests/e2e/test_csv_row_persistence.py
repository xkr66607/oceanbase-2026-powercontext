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

"""Captured CSV rows survive Runtime persistence and stay retrievable by citation."""

from __future__ import annotations

import asyncio
import json

from powercontext.builtin.artifacts.memory import MemoryEntryInput
from powercontext.builtin.artifacts.memory.models import MemoryCitation
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.runtime import (
    BuiltinConfig,
    GetMemoryEntryRequest,
    SearchMemoryRequest,
    SubmitSourceObservation,
    open_builtin_contexts,
    open_builtin_runtime,
)
from powercontext.builtin.scope import ScopeDraft
from powercontext.sources import (
    SourceDefinitionRegistry,
    SourceObservation,
    TextEvidence,
    manifest_for_definition,
    project_source_for_transport,
)
from powercontext.sources.csv_rows import (
    CSV_ROW_SOURCE_DEFINITION,
    CSVDocumentInput,
    csv_row_source_id,
    parse_csv_document,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY

DOCUMENT_ID = "workshops:equipment"
PRIMARY_KEY = "code"
CSV_CONTENT = (
    b"code,name,note\n"
    b'mill-01,Milling machine,"line A, heavy duty"\n'
    b'lathe-02,Lathe,"first line\r\nsecond line"\n'
    b"press-03,Press,\n"
)


class _CSVRowPipeline:
    """Turn every captured row into one memory entry backed by its own Source."""

    async def extract(self, request, /) -> tuple[MemoryEntryInput, ...]:
        return tuple(
            MemoryEntryInput(
                kind="csv-row",
                text=source.projection(TEXT_EVIDENCE_PROJECTION_KEY)["content"],
                sources=(source,),
            )
            for source in request.sources
        )


def test_captured_csv_rows_persist_across_restart_and_are_retrievable_by_citation(tmp_path) -> None:
    rows = parse_csv_document(CSVDocumentInput(document_id=DOCUMENT_ID, primary_key=PRIMARY_KEY, content=CSV_CONTENT))
    assert len(rows) == 3
    registry = SourceDefinitionRegistry((CSV_ROW_SOURCE_DEFINITION,))
    observations = [project_source_for_transport(registry, asyncio.run(registry.resolve(row))) for row in rows]
    config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'csv-rows.db'}"))

    async def submit() -> str:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Equipment", summary="CSV rows", idempotency_key="csv-rows-equipment")
            )
            await runtime.ingestion.register(manifest_for_definition(CSV_ROW_SOURCE_DEFINITION))
            for observation in observations:
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            return scope.scope_id

    scope_id = asyncio.run(submit())

    async def verify_after_restart() -> None:
        async with open_builtin_contexts(config) as contexts:
            entries = await (await contexts.get(scope_id)).sources.journal.entries()
        assert len(entries) == len(rows)
        persisted = {entry.source_ref.source_id: entry.source for entry in entries}
        for row in rows:
            source_id = csv_row_source_id(row.document_id, row.primary_key_value)
            stored = persisted[source_id]
            assert isinstance(stored, SourceObservation)
            evidence = TextEvidence.model_validate(stored.projection(TEXT_EVIDENCE_PROJECTION_KEY))
            expected_row = dict(zip(row.columns, row.values, strict=True))
            assert evidence.source_type == "csv-row"
            assert evidence.source_id == source_id
            assert evidence.content == json.dumps(expected_row, ensure_ascii=False, separators=(",", ":"))
            assert evidence.metadata == {
                "document_id": row.document_id,
                "primary_key": row.primary_key,
                "primary_key_value": row.primary_key_value,
                "columns": list(row.columns),
                "row": expected_row,
            }

        async with open_builtin_runtime(config, candidate_pipeline=_CSVRowPipeline()) as runtime:
            memory = runtime.memory.for_scope(scope_id)
            processed = 0
            for _ in range(len(rows) + 1):
                result = await memory.flush()
                if not result.processed:
                    break
                processed += result.source_count
            assert processed == len(rows)

            search = await memory.search(SearchMemoryRequest(query="lathe-02", mode="fts", limit=10))
            target_id = csv_row_source_id(DOCUMENT_ID, "lathe-02")
            cited = False
            for hit in search.hits:
                citation = MemoryCitation(
                    memory_ref=hit.memory_ref,
                    entry_id=hit.entry_id,
                    entry_version_id=hit.entry_version_id,
                )
                entry = await memory.get(GetMemoryEntryRequest(citation=citation))
                if any(source.source_id == target_id for source in entry.entry.sources):
                    expected_row = dict(zip(rows[1].columns, rows[1].values, strict=True))
                    assert entry.entry.text == json.dumps(expected_row, ensure_ascii=False, separators=(",", ":"))
                    cited = True
                    break
            assert cited, "the captured row was not retrievable through its exact citation"

    asyncio.run(verify_after_restart())
