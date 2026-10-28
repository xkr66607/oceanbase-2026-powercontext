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

"""Captured Pi branches survive Runtime persistence, checkpoints and restarts."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from powercontext.builtin.artifacts.memory import MemoryEntryInput
from powercontext.builtin.artifacts.memory.models import MemoryCitation
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.runtime import (
    BuiltinConfig,
    CommitConnectorCheckpoint,
    GetMemoryEntryRequest,
    SearchMemoryRequest,
    SubmitSourceObservation,
    open_builtin_contexts,
    open_builtin_runtime,
)
from powercontext.builtin.scope import ScopeDraft
from powercontext.sources import (
    ConnectorBinding,
    SourceDefinitionRegistry,
    SourceObservation,
    TextEvidence,
    manifest_for_definition,
    project_source_for_transport,
)
from powercontext.sources.connectors import ConnectorLifecycle
from powercontext.sources.pi_session import (
    PI_EVENT_SOURCE_DEFINITION,
    PiSessionConnector,
    pi_event_source_id,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY

SESSION_ID = "session-1"


class _RuntimeSink:
    """Persist every submitted event as a real captured Source."""

    def __init__(self, runtime, registry) -> None:
        self._runtime = runtime
        self._registry = registry

    async def submit(self, binding, item_id, definition_name, value):
        del item_id
        source = await self._registry.resolve(value)
        receipt = await self._runtime.ingestion.submit(
            SubmitSourceObservation(
                scope_id=binding.scope_id,
                observation=project_source_for_transport(self._registry, source),
            )
        )
        return receipt.source_ref


class _RuntimeCheckpoints:
    """Store the Connector checkpoint in the Runtime database."""

    def __init__(self, runtime) -> None:
        self._runtime = runtime

    async def load(self, binding):
        return (await self._runtime.ingestion.checkpoint(binding)).checkpoint

    async def save(self, binding, checkpoint, *, expected):
        await self._runtime.ingestion.commit(
            CommitConnectorCheckpoint(binding=binding, checkpoint=checkpoint, expected=expected)
        )


class _PiPipeline:
    """Turn every captured event into one memory entry backed by its own Source."""

    async def extract(self, request, /) -> tuple[MemoryEntryInput, ...]:
        return tuple(
            MemoryEntryInput(
                kind="pi-event",
                text=source.projection(TEXT_EVIDENCE_PROJECTION_KEY)["content"],
                sources=(source,),
            )
            for source in request.sources
        )


def _write(path: Path, records: list[dict[str, Any]]) -> None:
    header = {"type": "session", "version": 3, "id": SESSION_ID}
    path.write_text(
        "\n".join(json.dumps(row) for row in [header, *records]) + "\n",
        encoding="utf-8",
    )


def _message(event_id: str, parent_id: str | None, text: str) -> dict[str, Any]:
    return {
        "type": "message",
        "id": event_id,
        "parentId": parent_id,
        "message": {"role": "user" if event_id == "root" else "assistant", "content": text},
    }


def _records() -> list[dict[str, Any]]:
    return [
        _message("root", None, "Shared request"),
        _message("left", "root", "Left evidence"),
        {"type": "model_change", "id": "control", "parentId": "root"},
        _message("right", "control", "Right evidence"),
    ]


def _binding() -> ConnectorBinding:
    return ConnectorBinding(scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1")


def _config(tmp_path: Path) -> BuiltinConfig:
    return BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'pi.db'}"))


async def _run(tmp_path: Path, path: Path, leaf_id: str | None, binding: ConnectorBinding):
    registry = SourceDefinitionRegistry((PI_EVENT_SOURCE_DEFINITION,))
    config = _config(tmp_path)
    async with open_builtin_runtime(config) as runtime:
        assert runtime.scopes is not None
        scope = await runtime.scopes.create(
            ScopeDraft(title="Pi", summary="Pi session", idempotency_key=binding.scope_id)
        )
        binding = binding.model_copy(update={"scope_id": scope.scope_id})
        await runtime.ingestion.register(manifest_for_definition(PI_EVENT_SOURCE_DEFINITION))
        result = await ConnectorLifecycle(
            sink=_RuntimeSink(runtime, registry),
            checkpoints=_RuntimeCheckpoints(runtime),
        ).run(PiSessionConnector(path, leaf_id), binding)
    async with open_builtin_contexts(config) as contexts:
        entries = await (await contexts.get(scope.scope_id)).sources.journal.entries()
    return result, entries, scope.scope_id, config


async def _journal(config: BuiltinConfig, scope_id: str):
    async with open_builtin_contexts(config) as contexts:
        return await (await contexts.get(scope_id)).sources.journal.entries()


async def _checkpoint(config: BuiltinConfig, scope_id: str, binding: ConnectorBinding):
    local = binding.model_copy(update={"scope_id": scope_id})
    async with open_builtin_runtime(config) as runtime:
        return (await runtime.ingestion.checkpoint(local)).checkpoint


def test_a_branch_imports_only_its_own_new_events(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    _write(path, _records())
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )

    first, entries, _, _ = asyncio.run(_run(tmp_path, path, "left", binding))
    assert [outcome.item_id for outcome in first.items] == [
        pi_event_source_id(SESSION_ID, "root"),
        pi_event_source_id(SESSION_ID, "left"),
    ]
    assert len(entries) == 2

    second, entries, _, _ = asyncio.run(_run(tmp_path, path, "right", binding))
    assert [outcome.item_id for outcome in second.items] == [pi_event_source_id(SESSION_ID, "right")]
    assert second.previous_checkpoint == first.committed_checkpoint
    assert len(entries) == 3


def test_a_repeated_capture_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    _write(path, _records())
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )

    first, entries, _, _ = asyncio.run(_run(tmp_path, path, "right", binding))
    replay, replayed, _, _ = asyncio.run(_run(tmp_path, path, "right", binding))
    assert replay.items == ()
    assert replay.committed_checkpoint == first.committed_checkpoint
    assert len(replayed) == len(entries)


def test_a_failed_checkpoint_does_not_advance_the_progress(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    _write(path, _records())
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )
    registry = SourceDefinitionRegistry((PI_EVENT_SOURCE_DEFINITION,))
    config = _config(tmp_path)

    async def scenario(scope_id: str) -> None:
        async with open_builtin_runtime(config) as runtime:
            local = binding.model_copy(update={"scope_id": scope_id})

            class _FailingCheckpoints(_RuntimeCheckpoints):
                async def save(self, binding, checkpoint, *, expected):
                    raise OSError("checkpoint storage is unavailable")  # noqa: TRY003

            await ConnectorLifecycle(
                sink=_RuntimeSink(runtime, registry),
                checkpoints=_FailingCheckpoints(runtime),
            ).run(PiSessionConnector(path, "left"), local)

    async def prepare() -> str:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Pi", summary="Pi session", idempotency_key=binding.scope_id)
            )
            await runtime.ingestion.register(manifest_for_definition(PI_EVENT_SOURCE_DEFINITION))
            return scope.scope_id

    scope_id = asyncio.run(prepare())
    with pytest.raises(OSError):
        asyncio.run(scenario(scope_id))

    assert asyncio.run(_checkpoint(config, scope_id, binding)) is None
    assert len(asyncio.run(_journal(config, scope_id))) == 2

    repaired, entries, _, _ = asyncio.run(_run(tmp_path, path, "left", binding))
    assert repaired.committed_checkpoint is not None
    assert len(entries) == 2


def test_a_rewritten_history_is_refused_and_keeps_the_evidence(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )

    first, entries, scope_id, config = asyncio.run(_run(tmp_path, path, "left", binding))
    records[0]["message"]["content"] = "Changed request"
    _write(path, records)

    with pytest.raises(ValueError):
        asyncio.run(_run(tmp_path, path, "left", binding))

    kept = asyncio.run(_journal(config, scope_id))
    assert len(kept) == len(entries)
    stored = {entry.source_ref.source_id: entry.source for entry in kept}
    evidence = TextEvidence.model_validate(
        stored[pi_event_source_id(SESSION_ID, "root")].projection(TEXT_EVIDENCE_PROJECTION_KEY)
    )
    assert evidence.content == "user: Shared request"
    assert asyncio.run(_checkpoint(config, scope_id, binding)) == first.committed_checkpoint


def test_switching_branches_keeps_the_other_branch_history(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = _binding()

    first, entries, scope_id, config = asyncio.run(_run(tmp_path, path, "left", binding))
    assert len(entries) == 2

    # The abandoned branch stays in the archive, so nothing counts as deleted.
    assert any(record["id"] == "left" for record in records)
    second, entries, _, _ = asyncio.run(_run(tmp_path, path, "right", binding))
    assert len(second.items) == 1
    assert second.previous_checkpoint == first.committed_checkpoint
    assert len(entries) == 3

    stored = {entry.source_ref.source_id: entry.source for entry in entries}
    evidence = TextEvidence.model_validate(
        stored[pi_event_source_id(SESSION_ID, "left")].projection(TEXT_EVIDENCE_PROJECTION_KEY)
    )
    assert evidence.content == "assistant: Left evidence"
    assert asyncio.run(_checkpoint(config, scope_id, binding)) == second.committed_checkpoint


def test_a_deleted_imported_event_is_refused_and_keeps_the_evidence(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = _binding()

    first, entries, scope_id, config = asyncio.run(_run(tmp_path, path, "left", binding))
    assert len(entries) == 2

    _write(path, [record for record in records if record["id"] != "left"])

    with pytest.raises(ValueError):
        asyncio.run(_run(tmp_path, path, "right", binding))

    kept = asyncio.run(_journal(config, scope_id))
    assert len(kept) == len(entries)
    stored = {entry.source_ref.source_id: entry.source for entry in kept}
    evidence = TextEvidence.model_validate(
        stored[pi_event_source_id(SESSION_ID, "left")].projection(TEXT_EVIDENCE_PROJECTION_KEY)
    )
    assert evidence.content == "assistant: Left evidence"
    assert asyncio.run(_checkpoint(config, scope_id, binding)) == first.committed_checkpoint


def test_a_truncated_archive_is_refused_and_keeps_the_progress(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = _binding()

    first, entries, scope_id, config = asyncio.run(_run(tmp_path, path, "right", binding))
    assert len(entries) == 2

    _write(path, [records[0]])

    with pytest.raises(ValueError):
        asyncio.run(_run(tmp_path, path, "root", binding))

    assert len(asyncio.run(_journal(config, scope_id))) == len(entries)
    assert asyncio.run(_checkpoint(config, scope_id, binding)) == first.committed_checkpoint


def test_a_restored_event_lets_the_capture_continue(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = _binding()

    first, _, scope_id, config = asyncio.run(_run(tmp_path, path, "left", binding))
    _write(path, [record for record in records if record["id"] != "left"])
    with pytest.raises(ValueError):
        asyncio.run(_run(tmp_path, path, "right", binding))
    assert asyncio.run(_checkpoint(config, scope_id, binding)) == first.committed_checkpoint

    _write(path, records)
    resumed, entries, _, _ = asyncio.run(_run(tmp_path, path, "right", binding))
    assert [outcome.item_id for outcome in resumed.items] == [pi_event_source_id(SESSION_ID, "right")]
    assert len(entries) == 3


def test_a_deleted_event_is_still_refused_after_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = _binding()

    first, _, scope_id, config = asyncio.run(_run(tmp_path, path, "left", binding))
    _write(path, [record for record in records if record["id"] != "left"])

    # A fresh process reads the committed checkpoint and still refuses the archive.
    with pytest.raises(ValueError):
        asyncio.run(_run(tmp_path, path, "right", binding))
    assert asyncio.run(_checkpoint(config, scope_id, binding)) == first.committed_checkpoint


def test_a_corrupted_archive_keeps_the_committed_progress(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )

    first, _, _, _ = asyncio.run(_run(tmp_path, path, "left", binding))
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{bad json}\n")

    with pytest.raises(ValueError):
        asyncio.run(_run(tmp_path, path, "left", binding))

    _write(path, records)
    repaired, entries, _, _ = asyncio.run(_run(tmp_path, path, "left", binding))
    assert repaired.previous_checkpoint == first.committed_checkpoint
    assert repaired.items == ()
    assert len(entries) == 2


def test_another_session_keeps_its_own_import_progress(tmp_path: Path) -> None:
    first_path = tmp_path / "first.jsonl"
    second_path = tmp_path / "second.jsonl"
    _write(first_path, _records())
    header = {"type": "session", "version": 3, "id": "session-2"}
    second_path.write_text(
        "\n".join(json.dumps(row) for row in [header, _message("root", None, "Other request")]) + "\n",
        encoding="utf-8",
    )
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )

    first, first_entries, _, _ = asyncio.run(_run(tmp_path, first_path, "left", binding))
    assert len(first_entries) == 2

    second, entries, _, _ = asyncio.run(_run(tmp_path, second_path, None, binding))
    assert len(second.items) == 1
    assert second.previous_checkpoint == first.committed_checkpoint
    assert len(entries) == 3


def test_captured_events_survive_a_restart_and_stay_citable(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    records = _records()
    _write(path, records)
    binding = ConnectorBinding(
        scope_id="pi", binding_id="pi", connector_name="pi-session-history", connector_version="1"
    )

    _, _, scope_id, config = asyncio.run(_run(tmp_path, path, "right", binding))

    async def verify_after_restart() -> None:
        async with open_builtin_contexts(config) as contexts:
            entries = await (await contexts.get(scope_id)).sources.journal.entries()
        assert len(entries) == 2
        stored = {entry.source_ref.source_id: entry.source for entry in entries}
        target = pi_event_source_id(SESSION_ID, "right")
        assert target in stored
        observation = stored[target]
        assert isinstance(observation, SourceObservation)
        evidence = TextEvidence.model_validate(observation.projection(TEXT_EVIDENCE_PROJECTION_KEY))
        assert evidence.source_type == "pi-event"
        assert evidence.content == "assistant: Right evidence"
        assert evidence.metadata["event_id"] == "right"
        assert evidence.metadata["parent_id"] == "control"

        async with open_builtin_runtime(config, candidate_pipeline=_PiPipeline()) as runtime:
            memory = runtime.memory.for_scope(scope_id)
            for _ in range(len(entries) + 1):
                if not (await memory.flush()).processed:
                    break
            search = await memory.search(SearchMemoryRequest(query="Right evidence", mode="fts", limit=10))
            cited = False
            for hit in search.hits:
                citation = MemoryCitation(
                    memory_ref=hit.memory_ref,
                    entry_id=hit.entry_id,
                    entry_version_id=hit.entry_version_id,
                )
                entry = await memory.get(GetMemoryEntryRequest(citation=citation))
                if any(source.source_id == target for source in entry.entry.sources):
                    assert entry.entry.text == "assistant: Right evidence"
                    cited = True
                    break
            assert cited, "the captured event was not retrievable through its exact citation"

    asyncio.run(verify_after_restart())
