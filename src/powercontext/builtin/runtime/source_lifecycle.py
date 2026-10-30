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

"""Source lifecycle: withdraw, restore, and propagate evidence eligibility.

A Scope owns one dependency graph over registered Sources, Memory entries, and
Topic Memory artifacts. Each node names the parents it depends on and one
policy, so withdrawing one Source decides which Memory entries and Topic
Memory artifacts may still be used for generation. Withdrawal only changes
usage eligibility: the stored body of every node stays readable, and native
Memory revisions keep their exact history.

The lifecycle never deletes content. It deactivates the native Memory entry of
an unsupported node and keeps its Topic Memory artifact out of search and
Context while its published revision remains exactly readable.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

from powercontext.artifacts import ArtifactRef
from powercontext.artifacts.models import MemoryCitation
from powercontext.builtin.persistence.source_lifecycle import SourceLifecycleNode
from powercontext.builtin.runtime.models import GetMemoryEntryRequest
from powercontext.builtin.runtime.source_lifecycle_graph import (
    SOURCE_LIFECYCLE_POLICY_ALL,
    LifecycleBinding,
    SourceLifecycleGraphError,
    compute_availability,
    validate_parents,
    validate_policy,
    would_create_cycle,
)
from powercontext.builtin.sources import validate_scope_id
from powercontext.sources import Source, SourceRef

if TYPE_CHECKING:
    from powercontext.builtin.runtime.application import BuiltinRuntime

MAX_LIFECYCLE_REASON_LENGTH = 512
MAX_LIFECYCLE_NODE_ID_LENGTH = 128
_SOURCE_LIFECYCLE_REASON = "source lifecycle"
_LIFECYCLE_PURPOSES = ("generation", "audit")


class _SourceReader(Protocol):
    """Read one stored Source by its exact reference."""

    async def get_ref(self, ref: SourceRef, /) -> Source: ...


class SourceLifecycleError(ValueError):
    """Report one rejected Source lifecycle operation."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        self.code = code
        self.detail = detail
        messages = {
            "node-id": "node_id must be a non-empty string of at most 128 characters",
            "source-ref": "source_ref must be a SourceRef",
            "revision": "revision must be a positive integer",
            "citation": "citation must be a MemoryCitation",
            "artifact-ref": "artifact_ref must be an ArtifactRef",
            "source-unreadable": "the registered Source does not exist or is not readable",
            "memory-unreadable": "the registered Memory entry does not exist or is not readable",
            "topic-family": "artifact_ref must belong to the topic-memory family",
            "topic-unreadable": "the registered Topic Memory revision does not exist or is not readable",
            "conflicting-registration": "the node is already registered with a different binding",
            "policy": "policy must be 'all' or 'any'",
            "no-parents": "a derived node requires at least one parent",
            "invalid-parent": "every parent must be a non-empty node identity",
            "repeated-parent": "a parent must not be repeated",
            "self-dependency": "a node cannot depend on itself",
            "unknown-parent": "every parent must be registered first",
            "cycle": "the node would close a dependency cycle",
            "unknown-source": "the event names a node that is not a registered Source",
            "revision-mismatch": "the event revision does not match the registered lifecycle version",
            "stale-sequence": "the event sequence must not move backwards",
            "conflicting-event": "the event sequence was already used by a different event",
            "event": "event must be a SourceLifecycleEvent",
            "unknown-node": "the node is not registered",
            "unknown-purpose": "purpose must be 'generation' or 'audit'",
            "unavailable-node": "the node does not currently hold support",
        }
        message = messages.get(code, f"invalid Source lifecycle operation: {code}")
        super().__init__(message if detail is None else f"{message}: {detail}")


class SourceLifecycleEvent(BaseModel):
    """One validated lifecycle event for a registered Source.

    ``revision`` is the Source's lifecycle version and ``sequence`` orders its
    events. Both are positive integers, and ``available`` is a real boolean,
    so a caller cannot smuggle a truthy value into the eligibility state.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    node_id: StrictStr
    revision: StrictInt = Field(ge=1)
    sequence: StrictInt = Field(ge=1)
    available: StrictBool
    reason: StrictStr

    @field_validator("node_id")
    @classmethod
    def require_node_id(cls, value: str) -> str:
        return _require_node_id(value)

    @field_validator("node_id", "reason")
    @classmethod
    def require_non_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")  # noqa: TRY003
        return value


class SourceLifecycleStore(Protocol):
    """Persist the lifecycle nodes of one Scope."""

    async def pending_scopes(self) -> tuple[str, ...]: ...

    async def prepare(self, scope_id: str, nodes: Sequence[SourceLifecycleNode], /) -> None: ...

    async def pending(self, scope_id: str, /) -> tuple[SourceLifecycleNode, ...]: ...

    async def complete(self, scope_id: str, /) -> None: ...

    async def load(self, scope_id: str, /) -> tuple[SourceLifecycleNode, ...]: ...

    async def save(self, scope_id: str, nodes: Sequence[SourceLifecycleNode], /) -> None: ...


class SourceLifecycleApplication:
    """Select the lifecycle application service for one Scope."""

    def __init__(self, runtime: BuiltinRuntime) -> None:
        self._runtime = runtime
        self._locks: dict[str, asyncio.Lock] = {}

    def lock(self, scope_id: str) -> asyncio.Lock:
        """Serialize complete transitions within the contracted single Scope writer."""
        return self._locks.setdefault(scope_id, asyncio.Lock())

    async def recover(self) -> None:
        """Finish durable intents before the Runtime becomes readable."""
        for scope_id in await self._runtime._source_lifecycle_store().pending_scopes():
            scope = self.for_scope(scope_id)
            async with self.lock(scope_id):
                await scope._recover()

    def for_scope(self, scope_id: str, /) -> SourceLifecycleScope:
        return SourceLifecycleScope(self._runtime, scope_id)


class SourceLifecycleScope:
    """Operate the Source lifecycle graph of one Scope."""

    def __init__(self, runtime: BuiltinRuntime, scope_id: str) -> None:
        self._runtime = runtime
        self.scope_id = validate_scope_id(scope_id)

    async def register_source(
        self,
        node_id: str,
        source_ref: SourceRef,
        revision: int,
    ) -> None:
        """Register one Source and the lifecycle version its events must match."""

        identity = _require_node_id(node_id)
        if not isinstance(source_ref, SourceRef):
            raise SourceLifecycleError("source-ref")
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
            raise SourceLifecycleError("revision")
        await self._require_readable_source(source_ref)
        reference = {"source_type": source_ref.source_type, "source_id": source_ref.source_id}
        await self._register(
            identity,
            kind="source",
            reference=reference,
            artifact_id="",
            parents=(),
            policy=SOURCE_LIFECYCLE_POLICY_ALL,
            lifecycle_revision=revision,
        )

    async def register_memory(
        self,
        node_id: str,
        citation: MemoryCitation,
        parents: Sequence[str],
        policy: str,
    ) -> None:
        """Register one Memory entry and the parents that support its body."""

        identity = _require_node_id(node_id)
        if not isinstance(citation, MemoryCitation):
            raise SourceLifecycleError("citation")
        await self._require_readable_memory(citation)
        reference = {
            "memory_ref": citation.memory_ref.model_dump(mode="json"),
            "entry_id": citation.entry_id,
            "entry_version_id": citation.entry_version_id,
        }
        await self._register(
            identity,
            kind="memory",
            reference=reference,
            artifact_id=citation.memory_ref.artifact_id,
            parents=_require_parents(identity, parents),
            policy=_require_policy(policy),
            lifecycle_revision=None,
        )

    async def register_topic(
        self,
        node_id: str,
        artifact_ref: ArtifactRef,
        parents: Sequence[str],
        policy: str,
    ) -> None:
        """Register one Topic Memory artifact and the parents that support it."""

        identity = _require_node_id(node_id)
        if not isinstance(artifact_ref, ArtifactRef):
            raise SourceLifecycleError("artifact-ref")
        if artifact_ref.family != "topic-memory":
            raise SourceLifecycleError("topic-family", artifact_ref.family)
        await self._require_readable_topic(artifact_ref)
        reference = artifact_ref.model_dump(mode="json")
        await self._register(
            identity,
            kind="topic",
            reference=reference,
            artifact_id=artifact_ref.artifact_id,
            parents=_require_parents(identity, parents),
            policy=_require_policy(policy),
            lifecycle_revision=None,
        )

    async def apply(self, event: SourceLifecycleEvent) -> list[str]:
        async with self._runtime.lifecycle.lock(self.scope_id):
            return await self._apply(event)

    async def _apply(self, event: SourceLifecycleEvent) -> list[str]:
        """Apply one Source event and return every available node, sorted."""

        if not isinstance(event, SourceLifecycleEvent):
            raise SourceLifecycleError("event")
        stored = await self._load()
        node = stored.get(event.node_id)
        if node is None or node.kind != "source":
            raise SourceLifecycleError("unknown-source", event.node_id)
        if node.lifecycle_revision != event.revision:
            raise SourceLifecycleError("revision-mismatch", str(event.revision))
        if event.sequence < node.last_sequence:
            raise SourceLifecycleError("stale-sequence")
        replay = event.sequence == node.last_sequence
        if replay and (node.available != event.available or node.last_reason != event.reason):
            raise SourceLifecycleError("conflicting-event")

        pending = dict(stored)
        if not replay:
            pending[event.node_id] = replace(
                node,
                available=event.available,
                last_sequence=event.sequence,
                last_reason=event.reason,
            )
        target = self._availability(pending)
        await self._transition(stored, pending, target, reason=event.reason)
        return sorted(node_id for node_id, available in target.items() if available)

    async def resolve(
        self, node_id: str, *, purpose: Literal["generation", "audit"]
    ) -> SourceRef | MemoryCitation | ArtifactRef:
        async with self._runtime.lifecycle.lock(self.scope_id):
            return await self._resolve(node_id, purpose=purpose)

    async def _resolve(
        self,
        node_id: str,
        *,
        purpose: Literal["generation", "audit"],
    ) -> SourceRef | MemoryCitation | ArtifactRef:
        """Return one node's original reference for the requested purpose.

        ``generation`` only resolves a node that currently holds support, while
        ``audit`` resolves the original reference of any registered node so a
        withdrawn body stays exactly readable.
        """

        if purpose not in _LIFECYCLE_PURPOSES:
            raise SourceLifecycleError("unknown-purpose")
        identity = _require_node_id(node_id)
        stored = await self._load()
        node = stored.get(identity)
        if node is None:
            raise SourceLifecycleError("unknown-node", identity)
        if purpose == "generation" and not node.available:
            raise SourceLifecycleError("unavailable-node", identity)
        return _decode_reference(node)

    async def _register(
        self,
        node_id: str,
        *,
        kind: str,
        reference: dict[str, Any],
        artifact_id: str,
        parents: tuple[str, ...],
        policy: str,
        lifecycle_revision: int | None,
    ) -> None:
        """Register one node, rejecting a conflicting binding for the same identity."""

        async with self._runtime.lifecycle.lock(self.scope_id):
            await self._register_locked(
                node_id,
                kind=kind,
                reference=reference,
                artifact_id=artifact_id,
                parents=parents,
                policy=policy,
                lifecycle_revision=lifecycle_revision,
            )

    async def _register_locked(
        self,
        node_id: str,
        *,
        kind: str,
        reference: dict[str, Any],
        artifact_id: str,
        parents: tuple[str, ...],
        policy: str,
        lifecycle_revision: int | None,
    ) -> None:
        loaded = await self._load()
        existing = loaded.get(node_id)
        if existing is not None:
            if (
                existing.kind != kind
                or existing.reference != reference
                or existing.parents != parents
                or existing.policy != policy
                or existing.lifecycle_revision != lifecycle_revision
            ):
                raise SourceLifecycleError("conflicting-registration", node_id)
            pending = loaded
        else:
            for parent in parents:
                if parent not in loaded:
                    raise SourceLifecycleError("unknown-parent", parent)
            if would_create_cycle(_bindings(loaded), node_id, parents):
                raise SourceLifecycleError("cycle", node_id)
            pending = {
                **loaded,
                node_id: SourceLifecycleNode(
                    scope_id=self.scope_id,
                    node_id=node_id,
                    kind=kind,
                    artifact_id=artifact_id,
                    reference=reference,
                    parents=parents,
                    policy=policy,
                    available=True,
                    last_sequence=0,
                    last_reason=None,
                    lifecycle_revision=lifecycle_revision,
                ),
            }
        target = self._availability(pending)
        await self._transition(loaded, pending, target, reason=_SOURCE_LIFECYCLE_REASON)

    def _availability(self, nodes: dict[str, SourceLifecycleNode]) -> dict[str, bool]:
        """Compute the availability every node holds under the current policy."""

        bindings = _bindings(nodes)
        states = {node_id: node.available for node_id, node in nodes.items() if node.kind == "source"}
        return compute_availability(bindings, states)

    async def _load(self) -> dict[str, SourceLifecycleNode]:
        await self._recover()
        rows = await self._runtime._source_lifecycle_store().load(self.scope_id)
        return {row.node_id: row for row in rows}

    async def _recover(self) -> None:
        store = self._runtime._source_lifecycle_store()
        rows = await store.pending(self.scope_id)
        if not rows:
            return
        pending = {row.node_id: row for row in rows}
        target = self._availability(pending)
        async with self._runtime._context(self.scope_id), self._runtime._locked(self.scope_id):
            await self._apply_native(pending, target, reason=_SOURCE_LIFECYCLE_REASON)
            await self._persist({}, pending, target)
            await store.complete(self.scope_id)

    async def _transition(
        self,
        stored: dict[str, SourceLifecycleNode],
        pending: dict[str, SourceLifecycleNode],
        target: dict[str, bool],
        *,
        reason: str,
    ) -> None:
        # The intent is committed before any native write. Until completion it is
        # authoritative for recovery, including a crash after native commit.
        store = self._runtime._source_lifecycle_store()
        async with self._runtime._context(self.scope_id), self._runtime._locked(self.scope_id):
            # Capacity rejection must precede the durable intent, and the same
            # writer lock prevents a remember/compaction between check and write.
            await self._apply_native(pending, target, reason=reason, preflight=True)
            await store.prepare(self.scope_id, tuple(pending.values()))
            await self._apply_native(pending, target, reason=reason)
            await self._persist(stored, pending, target)
            await store.complete(self.scope_id)

    async def _persist(
        self,
        stored: dict[str, SourceLifecycleNode],
        pending: dict[str, SourceLifecycleNode],
        target: dict[str, bool],
    ) -> None:
        """Persist the nodes whose availability or event state actually changed."""

        changed: list[SourceLifecycleNode] = []
        for node_id, node in pending.items():
            resolved = replace(node, available=target.get(node_id, node.available))
            if stored.get(node_id) == resolved:
                continue
            changed.append(resolved)
        if changed:
            await self._runtime._source_lifecycle_store().save(self.scope_id, tuple(changed))

    async def _apply_native(
        self,
        nodes: dict[str, SourceLifecycleNode],
        target: dict[str, bool],
        *,
        reason: str,
        preflight: bool = False,
    ) -> None:
        """Bring the native Memory entries in line with the computed availability.

        Native Memory keeps the authoritative body, so a withdrawn entry is
        deactivated and a restored entry is reactivated without rewriting any
        entry version. A transition that is already satisfied writes nothing
        and therefore adds no Memory revision.
        """

        memory_nodes = {node_id: node for node_id, node in nodes.items() if node.kind == "memory"}
        if not memory_nodes:
            return
        owners: dict[str, list[str]] = {}
        for node_id, node in memory_nodes.items():
            owners.setdefault(str(node.reference.get("entry_id")), []).append(node_id)
        async with self._runtime._context(self.scope_id) as context:
            service = context.artifacts.memory
            current = await _head_or_none(service, context.artifacts.memory_artifact_id)
            if current is None:
                return
            states = {item.entry_id: item.state for item in current.content.manifest.entries}
            deactivate, activate = _native_entry_changes(await service.entries(current), owners, target, states)
            normalized = _native_reason(reason)
            missing = [
                MemoryCitation.model_validate(memory_nodes[node_ids[0]].reference)
                for entry_id, node_ids in owners.items()
                if entry_id not in states and any(target.get(node_id, True) for node_id in node_ids)
            ]
            if preflight:
                await service.validate_restore_capacity(
                    current,
                    citations=tuple(missing),
                    entries=tuple(activate),
                    deactivate=tuple(deactivate),
                    reason=normalized,
                )
                return
            if missing:
                current = await service.restore_compacted(current, citations=tuple(missing), reason=normalized)
            if deactivate:
                current = await service.forget(current, entries=tuple(deactivate), reason=normalized)
            if activate:
                await service.reactivate(current, entries=tuple(activate), reason=normalized)

    async def _require_readable_source(self, source_ref: SourceRef) -> None:
        """Require the registered Source to exist and stay readable."""

        async with self._runtime._context(self.scope_id) as context:
            reader = cast(_SourceReader, context.sources.store)
            try:
                await reader.get_ref(source_ref)
            except Exception as error:
                raise SourceLifecycleError("source-unreadable", source_ref.source_id) from error

    async def _require_readable_memory(self, citation: MemoryCitation) -> None:
        """Require the registered Memory entry to exist and stay readable."""

        try:
            await self._runtime.memory.for_scope(self.scope_id).get(GetMemoryEntryRequest(citation=citation))
        except Exception as error:
            raise SourceLifecycleError("memory-unreadable", citation.entry_id) from error

    async def _require_readable_topic(self, artifact_ref: ArtifactRef) -> None:
        """Require the registered Topic Memory revision to exist and stay readable."""

        try:
            await self._runtime.records.for_scope(self.scope_id).get_artifact_revision(
                artifact_ref.family,
                artifact_ref.artifact_id,
                artifact_ref.revision,
            )
        except Exception as error:
            raise SourceLifecycleError("topic-unreadable", artifact_ref.artifact_id) from error


def _native_entry_changes(
    entries: Sequence[Any],
    owners: dict[str, list[str]],
    target: dict[str, bool],
    states: dict[str, str],
) -> tuple[list[Any], list[Any]]:
    """Keep an entry usable while any of its registered bindings holds support."""
    deactivate: list[Any] = []
    activate: list[Any] = []
    for entry in entries:
        node_ids = owners.get(entry.entry_id)
        if node_ids is None:
            continue
        supported = any(target.get(node_id, True) for node_id in node_ids)
        active = states.get(entry.entry_id) == "active"
        if supported != active:
            (activate if supported else deactivate).append(entry)
    return deactivate, activate


def _bindings(nodes: dict[str, SourceLifecycleNode]) -> dict[str, LifecycleBinding]:
    return {
        node_id: LifecycleBinding(node_id=node_id, parents=node.parents, policy=node.policy)
        for node_id, node in nodes.items()
    }


def _decode_reference(node: SourceLifecycleNode) -> SourceRef | MemoryCitation | ArtifactRef:
    """Return the exact reference a node was registered with."""

    if node.kind == "source":
        return SourceRef.model_validate(node.reference)
    if node.kind == "memory":
        return MemoryCitation.model_validate(node.reference)
    return ArtifactRef.model_validate(node.reference)


def _require_node_id(node_id: str) -> str:
    if not isinstance(node_id, str) or not node_id.strip() or len(node_id) > MAX_LIFECYCLE_NODE_ID_LENGTH:
        raise SourceLifecycleError("node-id", node_id)
    return node_id


def _require_parents(node_id: str, parents: Sequence[str]) -> tuple[str, ...]:
    try:
        return validate_parents(node_id, parents)
    except SourceLifecycleGraphError as error:
        raise SourceLifecycleError(error.code, error.detail) from error


def _require_policy(policy: str) -> str:
    try:
        return validate_policy(policy)
    except SourceLifecycleGraphError as error:
        raise SourceLifecycleError(error.code, error.detail) from error


def _native_reason(reason: str) -> str:
    """Bound the audit reason that native Memory stores with a state change."""

    return reason[:MAX_LIFECYCLE_REASON_LENGTH]


async def _head_or_none(service: Any, artifact_id: str) -> Any:
    """Read the current Memory head of one Scope, or nothing when absent."""

    from powercontext.errors import ArtifactNotFoundError

    try:
        return await service.head(artifact_id)
    except ArtifactNotFoundError:
        return None


__all__ = [
    "SourceLifecycleApplication",
    "SourceLifecycleError",
    "SourceLifecycleEvent",
    "SourceLifecycleScope",
    "SourceLifecycleStore",
]
