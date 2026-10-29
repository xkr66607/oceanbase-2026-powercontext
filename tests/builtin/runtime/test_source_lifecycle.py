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

"""Source lifecycle behaviour over the native Runtime.

The fixtures below describe their evidence graph explicitly, so the assertions
hold for any legal dependency graph instead of one fixed node set.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, cast

import pytest
from pydantic import ValidationError

from powercontext.artifacts import ArtifactRef
from powercontext.builtin.artifacts.memory import MemoryEntryInput
from powercontext.builtin.artifacts.memory.service import MemoryService
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.records import ArtifactWrite
from powercontext.builtin.runtime import (
    BuiltinConfig,
    CaptureSource,
    ContextAssembly,
    ContextAssemblySection,
    GetMemoryEntryRequest,
    GetTopicMemoryRequest,
    PrepareContextRequest,
    RememberMemoryRequest,
    SearchMemoryRequest,
    SearchTopicMemoryRequest,
    open_builtin_runtime,
)
from powercontext.builtin.runtime.source_lifecycle import SourceLifecycleError, SourceLifecycleEvent
from powercontext.builtin.scope import ScopeDraft


@dataclass(frozen=True, slots=True)
class _Spec:
    """One node of an evidence graph, in registration order."""

    node_id: str
    kind: str
    parents: tuple[str, ...] = ()
    policy: str = "all"


@dataclass
class _Graph:
    """The registered graph and the original reference of every node."""

    references: dict[str, Any] = field(default_factory=dict)


def _config(tmp_path, name: str = "lifecycle.db") -> BuiltinConfig:
    return BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / name}"))


async def _scope(runtime, key: str) -> str:
    scope = await runtime.scopes.create(ScopeDraft(title="Lifecycle", summary="Evidence graph", idempotency_key=key))
    return scope.scope_id


async def _register(runtime, scope_id: str, specs: tuple[_Spec, ...]) -> _Graph:
    """Register one graph and keep every node's original reference."""

    lifecycle = runtime.lifecycle.for_scope(scope_id)
    graph = _Graph()
    for spec in specs:
        if spec.kind == "source":
            receipt = await runtime.sources.for_scope(scope_id).capture(
                CaptureSource(source_id=spec.node_id, content=f"Origin {spec.node_id}", metadata={})
            )
            await lifecycle.register_source(spec.node_id, receipt.source_ref, revision=3)
            graph.references[spec.node_id] = receipt.source_ref
        elif spec.kind == "memory":
            created = await runtime.memory.for_scope(scope_id).remember(
                RememberMemoryRequest(entries=(MemoryEntryInput(kind="fact", text=f"{spec.node_id} evidence"),))
            )
            await lifecycle.register_memory(
                spec.node_id,
                created.entry.citation,
                parents=spec.parents,
                policy=spec.policy,
            )
            graph.references[spec.node_id] = created.entry.citation
        else:
            artifact = await runtime.records.for_scope(scope_id).create_artifact(
                "topic-memory",
                ArtifactWrite(
                    content={
                        "title": spec.node_id,
                        "summary": f"{spec.node_id} summary",
                        "detail": f"{spec.node_id} detail",
                    }
                ),
            )
            reference = ArtifactRef(
                family="topic-memory",
                artifact_id=artifact.artifact_id,
                revision=artifact.revision,
            )
            await lifecycle.register_topic(
                spec.node_id,
                reference,
                parents=spec.parents,
                policy=spec.policy,
            )
            graph.references[spec.node_id] = reference
    return graph


def _event(
    node_id: str, sequence: int, available: bool, *, revision: int = 3, reason: str = "controlled"
) -> SourceLifecycleEvent:
    return SourceLifecycleEvent(
        node_id=node_id,
        revision=revision,
        sequence=sequence,
        available=available,
        reason=reason,
    )


def _mixed_graph() -> tuple[_Spec, ...]:
    """A graph that mixes both dependency policies over three levels."""

    return (
        _Spec("root-a", "source"),
        _Spec("root-b", "source"),
        _Spec("root-c", "source"),
        _Spec("needs-all", "memory", ("root-a", "root-b"), "all"),
        _Spec("needs-any", "memory", ("root-a", "root-b"), "any"),
        _Spec("child-of-all", "memory", ("needs-all",), "all"),
        _Spec("child-of-any", "memory", ("needs-any",), "all"),
        _Spec("topic-of-all", "topic", ("needs-all",), "all"),
        _Spec("topic-of-any", "topic", ("needs-any",), "all"),
    )


def test_event_rejects_invalid_fields_and_unknown_fields():
    valid: dict[str, Any] = {
        "node_id": "root",
        "revision": 1,
        "sequence": 1,
        "available": True,
        "reason": "why",
    }
    assert SourceLifecycleEvent(**valid).available is True
    rejected: tuple[dict[str, Any], ...] = (
        {**valid, "extra": True},
        {**valid, "revision": 0},
        {**valid, "revision": -1},
        {**valid, "revision": True},
        {**valid, "sequence": 0},
        {**valid, "sequence": True},
        {**valid, "available": 1},
        {**valid, "available": "true"},
        {**valid, "available": None},
        {**valid, "reason": ""},
        {**valid, "reason": "   "},
        {**valid, "node_id": ""},
        {**valid, "node_id": "   "},
        {**valid, "node_id": 7},
        {**valid, "revision": 1.5},
    )
    for payload in rejected:
        with pytest.raises(ValidationError):
            SourceLifecycleEvent(**payload)


def test_registration_is_idempotent_and_rejects_conflicting_bindings(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "registration")
            lifecycle = runtime.lifecycle.for_scope(scope)
            graph = await _register(runtime, scope, (_Spec("root", "source"),))
            reference = graph.references["root"]

            await lifecycle.register_source("root", reference, revision=3)

            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_source("root", reference, revision=4)
            other = await runtime.sources.for_scope(scope).capture(
                CaptureSource(source_id="other", content="Other", metadata={})
            )
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_source("root", other.source_ref, revision=3)
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_source("root", reference, revision=0)
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_source("", reference, revision=3)

    asyncio.run(scenario())


def test_registration_rejects_invalid_dependencies(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "dependencies")
            lifecycle = runtime.lifecycle.for_scope(scope)
            graph = await _register(
                runtime,
                scope,
                (_Spec("root", "source"), _Spec("child", "memory", ("root",), "all")),
            )
            citation = graph.references["child"]

            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_memory("orphan", citation, parents=("missing",), policy="all")
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_memory("empty", citation, parents=(), policy="all")
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_memory("repeated", citation, parents=("root", "root"), policy="all")
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_memory("self", citation, parents=("self",), policy="all")
            with pytest.raises(SourceLifecycleError):
                await lifecycle.register_memory("child", citation, parents=("root",), policy="any")

    asyncio.run(scenario())


def test_registration_immediately_inherits_the_current_parent_state(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "inheritance")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, (_Spec("root", "source"),))
            await lifecycle.apply(_event("root", 1, False))

            created = await runtime.memory.for_scope(scope).remember(
                RememberMemoryRequest(entries=(MemoryEntryInput(kind="fact", text="late evidence"),))
            )
            assert created.entry is not None
            await lifecycle.register_memory("late", created.entry.citation, parents=("root",), policy="all")

            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("late", purpose="generation")
            assert await lifecycle.resolve("late", purpose="audit") == created.entry.citation
            states = {
                record.entry.text.split()[0]: record.state
                for record in (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
            }
            assert states["late"] == "inactive"

    asyncio.run(scenario())


def test_event_identity_revision_and_sequence_are_enforced(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "events")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, (_Spec("root", "source"),))

            await lifecycle.apply(_event("root", 4, False))
            with pytest.raises(SourceLifecycleError):
                await lifecycle.apply(_event("root", 3, True))
            with pytest.raises(SourceLifecycleError):
                await lifecycle.apply(_event("root", 4, True))
            with pytest.raises(SourceLifecycleError):
                await lifecycle.apply(_event("root", 4, False, reason="different"))
            with pytest.raises(SourceLifecycleError):
                await lifecycle.apply(_event("root", 5, True, revision=2))
            with pytest.raises(SourceLifecycleError):
                await lifecycle.apply(_event("missing", 1, True))

    asyncio.run(scenario())


def test_replayed_event_is_idempotent_and_adds_no_memory_revision(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "replay")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, _mixed_graph())

            first = await lifecycle.apply(_event("root-a", 1, False))
            assert "needs-all" not in first
            assert "needs-any" in first
            before = (await runtime.memory.for_scope(scope).list()).memory_ref
            revision = before.revision if before is not None else None

            second = await lifecycle.apply(_event("root-a", 1, False))
            assert second == first
            after = (await runtime.memory.for_scope(scope).list()).memory_ref
            assert after is not None
            assert after.revision == revision

    asyncio.run(scenario())


def test_mixed_policies_propagate_through_every_descendant(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "policies")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, _mixed_graph())

            active = await lifecycle.apply(_event("root-a", 1, False))
            assert "needs-all" not in active
            assert "needs-any" in active
            assert "child-of-any" in active
            assert "child-of-all" not in active
            assert "topic-of-any" in active
            assert "topic-of-all" not in active

            active = await lifecycle.apply(_event("root-b", 1, False))
            assert "needs-any" not in active
            assert "child-of-any" not in active
            assert "topic-of-any" not in active

            active = await lifecycle.apply(_event("root-a", 2, True))
            assert "needs-all" not in active
            assert "needs-any" in active
            assert "child-of-any" in active

            active = await lifecycle.apply(_event("root-b", 2, True))
            assert "needs-all" in active
            assert "child-of-all" in active
            assert "topic-of-all" in active
            assert sorted(active) == active

    asyncio.run(scenario())


def test_withdrawal_restoration_and_second_withdrawal_round_trip(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "round-trip")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, _mixed_graph())

            await lifecycle.apply(_event("root-a", 1, False))
            await lifecycle.apply(_event("root-b", 1, False))
            await lifecycle.apply(_event("root-a", 2, True))
            await lifecycle.apply(_event("root-a", 3, False))

            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("needs-any", purpose="generation")
            assert await lifecycle.resolve("needs-any", purpose="audit") is not None
            active = await lifecycle.apply(_event("root-a", 4, True))
            assert "needs-any" in active
            assert await lifecycle.resolve("needs-any", purpose="generation") is not None

    asyncio.run(scenario())


def test_generation_and_audit_purposes_differ(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "purposes")
            lifecycle = runtime.lifecycle.for_scope(scope)
            graph = await _register(runtime, scope, _mixed_graph())

            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("unknown-node", purpose="generation")
            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("root-a", purpose=cast(Any, "summary"))
            assert await lifecycle.resolve("root-a", purpose="generation") == graph.references["root-a"]

            await lifecycle.apply(_event("root-a", 1, False))
            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("needs-all", purpose="generation")
            assert await lifecycle.resolve("needs-all", purpose="audit") == graph.references["needs-all"]

    asyncio.run(scenario())


def test_native_memory_and_topic_follow_the_propagated_state(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "native")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, _mixed_graph())

            await lifecycle.apply(_event("root-a", 1, False))
            await lifecycle.apply(_event("root-b", 1, False))

            memory = runtime.memory.for_scope(scope)
            states = {
                record.entry.text.split()[0]: record.state
                for record in (await memory.list(include_inactive=True)).entries
            }
            assert states["needs-all"] == "inactive"
            assert states["needs-any"] == "inactive"
            assert states["child-of-all"] == "inactive"
            assert states["child-of-any"] == "inactive"

            page = await memory.search(SearchMemoryRequest(query="needs-all", mode="fts", limit=10))
            assert not any(hit.text == "needs-all evidence" for hit in page.hits)

            topic_page = await runtime.topic_memory.for_scope(scope).search(
                SearchTopicMemoryRequest(query="topic-of-all", limit=20)
            )
            assert not topic_page.hits

            prepared = await runtime.context.for_scope(scope).prepare(
                PrepareContextRequest(
                    query="needs-all",
                    max_bytes=4096,
                    assembly=ContextAssembly(
                        sections=(
                            ContextAssemblySection(family="memory", limit=6),
                            ContextAssemblySection(family="topic-memory", limit=2),
                        )
                    ),
                )
            )
            assert "needs-all evidence" not in (prepared.content or "")

            await lifecycle.apply(_event("root-a", 2, True))
            await lifecycle.apply(_event("root-b", 2, True))
            restored = await memory.search(SearchMemoryRequest(query="needs-all", mode="fts", limit=10))
            assert any(hit.text == "needs-all evidence" for hit in restored.hits)
            restored_topics = await runtime.topic_memory.for_scope(scope).search(
                SearchTopicMemoryRequest(query="topic-of-all", limit=20)
            )
            assert restored_topics.hits

    asyncio.run(scenario())


def test_withdrawn_body_stays_exactly_readable(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "history")
            lifecycle = runtime.lifecycle.for_scope(scope)
            graph = await _register(runtime, scope, _mixed_graph())

            await lifecycle.apply(_event("root-a", 1, False))
            await lifecycle.apply(_event("root-b", 1, False))

            record = await runtime.memory.for_scope(scope).get(
                GetMemoryEntryRequest(citation=graph.references["needs-all"])
            )
            assert record.entry.text == "needs-all evidence"
            assert record.entry.entry_version_id == graph.references["needs-all"].entry_version_id

            states = {
                item.entry.text.split()[0]: item.state
                for item in (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
            }
            assert states["needs-all"] == "inactive"

            topic = graph.references["topic-of-all"]
            stored = await runtime.records.for_scope(scope).get_artifact_revision(
                topic.family, topic.artifact_id, topic.revision
            )
            assert stored.content["title"] == "topic-of-all"

            published = await runtime.topic_memory.for_scope(scope).get(GetTopicMemoryRequest(artifact=topic))
            assert published.topic.content.title == "topic-of-all"

    asyncio.run(scenario())


def test_state_survives_a_restart(tmp_path):
    async def scenario():
        config = _config(tmp_path)
        async with open_builtin_runtime(config) as runtime:
            scope = await _scope(runtime, "restart")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, _mixed_graph())
            await lifecycle.apply(_event("root-a", 1, False))
            await lifecycle.apply(_event("root-b", 1, False))

        async with open_builtin_runtime(config) as runtime:
            lifecycle = runtime.lifecycle.for_scope(scope)
            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("needs-all", purpose="generation")
            assert await lifecycle.resolve("needs-all", purpose="audit") is not None
            page = await runtime.topic_memory.for_scope(scope).search(
                SearchTopicMemoryRequest(query="topic-of-all", limit=20)
            )
            assert not page.hits
            states = {
                record.entry.text.split()[0]: record.state
                for record in (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
            }
            assert states["needs-all"] == "inactive"

    asyncio.run(scenario())


def test_interrupted_native_write_is_completed_by_replaying_the_same_event(tmp_path, monkeypatch):
    async def scenario():
        original = MemoryService.forget
        attempts: list[int] = []

        async def failing(self, memory, *, entries, reason=None):
            attempts.append(1)
            if len(attempts) == 1:
                raise RuntimeError("simulated native Memory write failure")  # noqa: TRY003
            return await original(self, memory, entries=entries, reason=reason)

        monkeypatch.setattr(MemoryService, "forget", failing)

        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "retry")
            lifecycle = runtime.lifecycle.for_scope(scope)
            await _register(runtime, scope, _mixed_graph())

            with pytest.raises(RuntimeError):
                await lifecycle.apply(_event("root-a", 1, False))
            assert attempts == [1]

            # A lifecycle read completes the durable intent before returning state.
            with pytest.raises(SourceLifecycleError, match="support"):
                await lifecycle.resolve("root-a", purpose="generation")

            active = await lifecycle.apply(_event("root-a", 1, False))
            assert attempts == [1, 1]
            assert "needs-all" not in active
            states = {
                record.entry.text.split()[0]: record.state
                for record in (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
            }
            assert states["needs-all"] == "inactive"

            before = (await runtime.memory.for_scope(scope).list()).memory_ref
            assert before is not None
            await lifecycle.apply(_event("root-a", 1, False))
            after = (await runtime.memory.for_scope(scope).list()).memory_ref
            assert after is not None
            assert after.revision == before.revision

    asyncio.run(scenario())


def test_scopes_do_not_influence_each_other(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            first = await _scope(runtime, "isolation-one")
            second = await _scope(runtime, "isolation-two")
            await _register(runtime, first, _mixed_graph())
            await _register(runtime, second, _mixed_graph())

            await runtime.lifecycle.for_scope(first).apply(_event("root-a", 1, False))

            with pytest.raises(SourceLifecycleError):
                await runtime.lifecycle.for_scope(first).resolve("needs-all", purpose="generation")
            assert await runtime.lifecycle.for_scope(second).resolve("needs-all", purpose="generation")

            states = {
                record.entry.text.split()[0]: record.state
                for record in (await runtime.memory.for_scope(second).list(include_inactive=True)).entries
            }
            assert states["needs-all"] == "active"

    asyncio.run(scenario())


@pytest.mark.parametrize("restore", [False, True])
def test_native_commit_then_lifecycle_save_failure_recovers_on_restart(tmp_path, monkeypatch, restore):
    from powercontext.builtin.runtime.relational import RelationalSourceLifecycleStore

    async def scenario():
        config = _config(tmp_path)
        original = RelationalSourceLifecycleStore.save
        async with open_builtin_runtime(config) as runtime:
            scope = await _scope(runtime, "persist-failure")
            graph = await _register(runtime, scope, _mixed_graph())
            lifecycle = runtime.lifecycle.for_scope(scope)
            if restore:
                await lifecycle.apply(_event("root-a", 1, False))
            event = _event("root-a", 2 if restore else 1, restore)

            async def fail(self, scope_id, nodes):
                raise RuntimeError("lifecycle persistence unavailable")  # noqa: TRY003

            monkeypatch.setattr(RelationalSourceLifecycleStore, "save", fail)
            with pytest.raises(RuntimeError, match="persistence unavailable"):
                await lifecycle.apply(event)
            # Prove native commit succeeded before the lifecycle save failed.
            records = (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
            record = next(r for r in records if r.entry.text == "needs-all evidence")
            assert record.state == ("active" if restore else "inactive")
            committed = (await runtime.memory.for_scope(scope).list()).memory_ref
            monkeypatch.setattr(RelationalSourceLifecycleStore, "save", original)

        async with open_builtin_runtime(config) as runtime:
            # Read native APIs first: recovery cannot depend on a lifecycle call.
            memory = runtime.memory.for_scope(scope)
            hits = (await memory.search(SearchMemoryRequest(query="needs-all", mode="fts", limit=10))).hits
            assert any(hit.text == "needs-all evidence" for hit in hits) == restore
            assert (await memory.list()).memory_ref == committed
            lifecycle = runtime.lifecycle.for_scope(scope)
            active = await lifecycle.apply(event)
            assert ("needs-all" in active) == restore
            assert (await memory.list()).memory_ref == committed
            exact = await memory.get(GetMemoryEntryRequest(citation=graph.references["needs-all"]))
            assert exact.entry.entry_version_id == graph.references["needs-all"].entry_version_id

    asyncio.run(scenario())


@pytest.mark.parametrize("family", ["memory", "experience", "skill"])
def test_register_topic_rejects_wrong_family(tmp_path, family):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "family")
            graph = await _register(runtime, scope, (_Spec("root", "source"), _Spec("memo", "memory", ("root",))))
            ref = graph.references["memo"].memory_ref.model_copy(update={"family": family})
            with pytest.raises(SourceLifecycleError) as caught:
                await runtime.lifecycle.for_scope(scope).register_topic("wrong", ref, parents=("root",), policy="all")
            assert caught.value.code == "topic-family"

    asyncio.run(scenario())


def test_topic_missing_revision_rejected(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "missing-topic")
            await _register(runtime, scope, (_Spec("root", "source"),))
            with pytest.raises(SourceLifecycleError) as caught:
                await runtime.lifecycle.for_scope(scope).register_topic(
                    "missing",
                    ArtifactRef(family="topic-memory", artifact_id="missing", revision=1),
                    parents=("root",),
                    policy="all",
                )
            assert caught.value.code == "topic-unreadable"

    asyncio.run(scenario())


async def _topic_visible(runtime, scope, ref):
    page = await runtime.topic_memory.for_scope(scope).search(SearchTopicMemoryRequest(query="topic-of-all", limit=20))
    prepared = await runtime.context.for_scope(scope).prepare(
        PrepareContextRequest(
            query="topic-of-all",
            max_bytes=4096,
            assembly=ContextAssembly(sections=(ContextAssemblySection(family="topic-memory", limit=5),)),
        )
    )
    visible = any(hit.artifact_ref == ref for hit in page.hits)
    assert ("topic-of-all" in (prepared.content or "")) == visible
    exact = await runtime.topic_memory.for_scope(scope).get(GetTopicMemoryRequest(artifact=ref))
    assert exact.topic.content.title == "topic-of-all"
    return visible


def test_topic_bindings_use_any_support_for_same_revision(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "multi-binding")
            graph = await _register(runtime, scope, _mixed_graph())
            ref = graph.references["topic-of-all"]
            lifecycle = runtime.lifecycle.for_scope(scope)
            await lifecycle.register_topic("alternate", ref, parents=("root-c",), policy="all")
            await lifecycle.apply(_event("root-a", 1, False))
            assert await _topic_visible(runtime, scope, ref)
            with pytest.raises(SourceLifecycleError):
                await lifecycle.resolve("topic-of-all", purpose="generation")
            assert await lifecycle.resolve("alternate", purpose="generation") == ref
            await lifecycle.apply(_event("root-c", 1, False))
            assert not await _topic_visible(runtime, scope, ref)
            await lifecycle.apply(_event("root-a", 2, True))
            assert await _topic_visible(runtime, scope, ref)

    asyncio.run(scenario())


def test_old_topic_revision_withdrawal_does_not_hide_new_revision(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "revisions")
            graph = await _register(runtime, scope, _mixed_graph())
            old = graph.references["topic-of-all"]
            records = runtime.records.for_scope(scope)
            head = await records.get_artifact(old.family, old.artifact_id)
            newer = await records.replace_artifact(
                old.family, old.artifact_id, f'"revision:{head.revision}"', ArtifactWrite(content=head.content)
            )
            ref = ArtifactRef(family=old.family, artifact_id=old.artifact_id, revision=newer.revision)
            lifecycle = runtime.lifecycle.for_scope(scope)
            await lifecycle.register_topic("new-topic", ref, parents=("root-c",), policy="all")
            await lifecycle.apply(_event("root-a", 1, False))
            assert await _topic_visible(runtime, scope, ref)
            assert await lifecycle.resolve("new-topic", purpose="generation") == ref
            assert await lifecycle.resolve("topic-of-all", purpose="audit") == old
            exact = await runtime.topic_memory.for_scope(scope).get(GetTopicMemoryRequest(artifact=old))
            assert exact.topic.as_ref() == old

    asyncio.run(scenario())


def test_different_sources_withdraw_concurrently_without_lost_updates(tmp_path, monkeypatch):
    from powercontext.builtin.runtime.relational import RelationalSourceLifecycleStore

    async def scenario():
        async with open_builtin_runtime(_config(tmp_path)) as runtime:
            scope = await _scope(runtime, "concurrent")
            await _register(runtime, scope, _mixed_graph())
            original = RelationalSourceLifecycleStore.load
            entered, release = asyncio.Event(), asyncio.Event()
            first = True

            async def pause(self, scope_id):
                nonlocal first
                rows = await original(self, scope_id)
                if first:
                    first = False
                    entered.set()
                    await release.wait()
                return rows

            monkeypatch.setattr(RelationalSourceLifecycleStore, "load", pause)
            a = asyncio.create_task(runtime.lifecycle.for_scope(scope).apply(_event("root-a", 1, False)))
            await entered.wait()
            b = asyncio.create_task(runtime.lifecycle.for_scope(scope).apply(_event("root-b", 1, False)))
            await asyncio.sleep(0)
            release.set()
            await asyncio.gather(a, b)
            for node in ("root-a", "root-b", "needs-all", "needs-any"):
                with pytest.raises(SourceLifecycleError):
                    await runtime.lifecycle.for_scope(scope).resolve(node, purpose="generation")
            records = (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
            assert all(r.state == "inactive" for r in records)

    asyncio.run(scenario())


def test_withdraw_compact_restart_restore_preserves_exact_body(tmp_path):
    async def scenario():
        config = _config(tmp_path)
        config = config.model_copy(
            update={
                "runtime": config.runtime.model_copy(
                    update={
                        "memory_compaction_enabled": True,
                        "memory_compaction_min_tombstone_revisions": 0,
                    }
                )
            }
        )
        async with open_builtin_runtime(config) as runtime:
            scope = await _scope(runtime, "compaction")
            graph = await _register(runtime, scope, _mixed_graph())
            lifecycle = runtime.lifecycle.for_scope(scope)
            await lifecycle.apply(_event("root-a", 1, False))
            result = await runtime.memory.for_scope(scope).compact()
            assert graph.references["needs-all"].entry_id in result.entry_ids

        async with open_builtin_runtime(config) as runtime:
            active = await runtime.lifecycle.for_scope(scope).apply(_event("root-a", 2, True))
            assert "needs-all" in active
            memory = runtime.memory.for_scope(scope)
            hits = (await memory.search(SearchMemoryRequest(query="needs-all", mode="fts", limit=10))).hits
            assert any(hit.text == "needs-all evidence" for hit in hits)
            citation = graph.references["needs-all"]
            record = await memory.get(GetMemoryEntryRequest(citation=citation))
            assert record.entry.entry_version_id == citation.entry_version_id
            current = next(r for r in (await memory.list()).entries if r.entry.entry_id == citation.entry_id)
            assert current.entry.entry_version_id == citation.entry_version_id
            before = (await memory.list()).memory_ref
            await runtime.lifecycle.for_scope(scope).apply(_event("root-a", 2, True))
            assert (await memory.list()).memory_ref == before

    asyncio.run(scenario())


def test_intent_write_failure_does_not_commit_native_state(tmp_path, monkeypatch):
    from powercontext.builtin.runtime.relational import RelationalSourceLifecycleStore

    async def scenario():
        config = _config(tmp_path)
        async with open_builtin_runtime(config) as runtime:
            scope = await _scope(runtime, "intent-failure")
            await _register(runtime, scope, _mixed_graph())
            before = (await runtime.memory.for_scope(scope).list()).memory_ref

            async def fail(self, scope_id, nodes):
                raise RuntimeError("intent unavailable")  # noqa: TRY003

            with monkeypatch.context() as patch:
                patch.setattr(RelationalSourceLifecycleStore, "prepare", fail)
                with pytest.raises(RuntimeError, match="intent unavailable"):
                    await runtime.lifecycle.for_scope(scope).apply(_event("root-a", 1, False))
            assert (await runtime.memory.for_scope(scope).list()).memory_ref == before
        async with open_builtin_runtime(config) as runtime:
            assert await runtime.lifecycle.for_scope(scope).resolve("needs-all", purpose="generation")
            assert (await runtime.memory.for_scope(scope).list()).memory_ref == before

    asyncio.run(scenario())


def test_recovery_failure_keeps_intent_for_next_startup(tmp_path, monkeypatch):
    from powercontext.builtin.runtime.relational import RelationalSourceLifecycleStore

    async def scenario():
        config = _config(tmp_path)
        async with open_builtin_runtime(config) as runtime:
            scope = await _scope(runtime, "recovery-failure")
            await _register(runtime, scope, _mixed_graph())

            async def fail(self, scope_id, nodes):
                raise RuntimeError("save unavailable")  # noqa: TRY003

            with monkeypatch.context() as patch:
                patch.setattr(RelationalSourceLifecycleStore, "save", fail)
                with pytest.raises(RuntimeError, match="save unavailable"):
                    await runtime.lifecycle.for_scope(scope).apply(_event("root-a", 1, False))
                committed = (await runtime.memory.for_scope(scope).list()).memory_ref

        # Failed recovery must fail opening the Runtime, retaining the intent.
        with monkeypatch.context() as patch:
            patch.setattr(RelationalSourceLifecycleStore, "save", fail)
            with pytest.raises(RuntimeError, match="save unavailable"):
                async with open_builtin_runtime(config):
                    pytest.fail("Runtime exposed incomplete recovery")
        async with open_builtin_runtime(config) as runtime:
            assert (await runtime.memory.for_scope(scope).list()).memory_ref == committed
            with pytest.raises(SourceLifecycleError):
                await runtime.lifecycle.for_scope(scope).resolve("needs-all", purpose="generation")
            await runtime.lifecycle.for_scope(scope).apply(_event("root-a", 1, False))
            assert (await runtime.memory.for_scope(scope).list()).memory_ref == committed

    asyncio.run(scenario())
