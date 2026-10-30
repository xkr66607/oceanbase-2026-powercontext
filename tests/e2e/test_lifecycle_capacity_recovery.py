"""Capacity rejection must not poison durable lifecycle recovery."""

import sqlite3

import pytest

from powercontext.builtin.artifacts.memory import MemoryCapacityExceededError, MemoryEntryInput
from powercontext.builtin.runtime import RememberMemoryRequest, RetireMemoryEntryRequest, open_builtin_runtime
from tests.builtin.runtime.test_source_lifecycle import _config, _event, _register, _scope, _Spec


@pytest.mark.asyncio
@pytest.mark.parametrize("compact,active,manifest", [(True, 1, 2), (True, 1, 1), (False, 1, 2)])
async def test_capacity_rejection_survives_repeated_restart(tmp_path, compact, active, manifest):
    config = _config(tmp_path)
    config = config.model_copy(
        update={
            "runtime": config.runtime.model_copy(
                update={
                    "memory_max_active_entries": active,
                    "memory_max_manifest_entries": manifest,
                    "memory_compaction_enabled": True,
                    "memory_compaction_min_tombstone_revisions": 0,
                }
            )
        }
    )
    async with open_builtin_runtime(config) as runtime:
        scope = await _scope(runtime, "capacity-recovery")
        graph = await _register(runtime, scope, (_Spec("s", "source"), _Spec("a", "memory", ("s",))))
        memory = runtime.memory.for_scope(scope)
        await runtime.lifecycle.for_scope(scope).apply(_event("s", 1, False))
        assert (await memory.list(include_inactive=True)).entries[0].state == "inactive"
        if compact:
            result = await memory.compact()
            assert result.entry_ids == (graph.references["a"].entry_id,)
            assert (await memory.capacity()).manifest_entry_count == 0
        added = await memory.remember(RememberMemoryRequest(entries=(MemoryEntryInput(kind="fact", text="C"),)))
        assert added.entry is not None
        before = (await memory.list()).memory_ref
        with pytest.raises(MemoryCapacityExceededError):
            await runtime.lifecycle.for_scope(scope).apply(_event("s", 2, True))
        assert (await memory.list()).memory_ref == before
        # Inspect persisted rows, rather than mocking a capacity exception.
        with sqlite3.connect(tmp_path / "lifecycle.db") as db:
            assert db.execute("SELECT COUNT(*) FROM pc_source_lifecycle_intents").fetchone()[0] == 0
            assert db.execute(
                "SELECT available,last_sequence FROM pc_source_lifecycle_nodes WHERE node_id=?", ("s",)
            ).fetchone() == (
                0,
                1,
            )
    for _ in range(2):
        async with open_builtin_runtime(config) as runtime:
            memory = runtime.memory.for_scope(scope)
            assert (await memory.list()).memory_ref == before
            with pytest.raises(MemoryCapacityExceededError):
                await runtime.lifecycle.for_scope(scope).apply(_event("s", 2, True))
    async with open_builtin_runtime(config) as runtime:
        memory = runtime.memory.for_scope(scope)
        await memory.retire(RetireMemoryEntryRequest(citation=added.entry.citation))
        if compact:
            await memory.compact()
        lifecycle = runtime.lifecycle.for_scope(scope)
        assert "a" in await lifecycle.apply(_event("s", 2, True))
        after = (await memory.list()).memory_ref
        await lifecycle.apply(_event("s", 2, True))
        assert (await memory.list()).memory_ref == after
        assert (await memory.list()).entries[0].citation.entry_version_id == graph.references["a"].entry_version_id


@pytest.mark.asyncio
@pytest.mark.parametrize("parents", ["ab", b"ab", ["a", "b"], ("a", "b")])
async def test_registration_validates_original_parent_sequence(tmp_path, parents):
    from powercontext.builtin.runtime.source_lifecycle import SourceLifecycleError

    async with open_builtin_runtime(_config(tmp_path)) as runtime:
        scope = await _scope(runtime, "parents")
        await _register(runtime, scope, (_Spec("a", "source"), _Spec("b", "source")))
        created = await runtime.memory.for_scope(scope).remember(
            RememberMemoryRequest(entries=(MemoryEntryInput(kind="fact", text="dependent"),))
        )
        assert created.entry is not None
        operation = runtime.lifecycle.for_scope(scope).register_memory("child", created.entry.citation, parents, "all")
        if isinstance(parents, (str, bytes)):
            with pytest.raises(SourceLifecycleError, match="parent"):
                await operation
        else:
            await operation


@pytest.mark.asyncio
async def test_node_identity_length_at_event_and_registration(tmp_path):
    from pydantic import ValidationError

    from powercontext.builtin.runtime.source_lifecycle import SourceLifecycleError

    assert _event("s" * 128, 1, False).node_id == "s" * 128
    with pytest.raises(ValidationError, match="128"):
        _event("s" * 129, 1, False)
    async with open_builtin_runtime(_config(tmp_path)) as runtime:
        scope = await _scope(runtime, "identity")
        graph = await _register(runtime, scope, (_Spec("s" * 128, "source"),))
        with pytest.raises(SourceLifecycleError, match="128"):
            await runtime.lifecycle.for_scope(scope).register_source("s" * 129, graph.references["s" * 128], 3)
