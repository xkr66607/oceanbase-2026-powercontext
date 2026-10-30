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

"""Dependency-graph rules for Source lifecycle eligibility.

The graph is a directed acyclic graph over one Scope. Every derived node names
its parents and one policy: ``all`` requires every parent to stay available,
``any`` accepts one available parent as sufficient support for the whole body.
The rules here are graph-only: they never look at stored content, so they hold
for any legal evidence graph rather than one fixed node set.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

SOURCE_LIFECYCLE_POLICY_ALL = "all"
SOURCE_LIFECYCLE_POLICY_ANY = "any"
SOURCE_LIFECYCLE_POLICIES = (SOURCE_LIFECYCLE_POLICY_ALL, SOURCE_LIFECYCLE_POLICY_ANY)


class SourceLifecycleGraphError(ValueError):
    """Report one rejected dependency graph."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        self.code = code
        self.detail = detail
        messages = {
            "policy": "policy must be 'all' or 'any'",
            "no-parents": "a derived node requires at least one parent",
            "invalid-parent": "every parent must be a non-empty node identity",
            "repeated-parent": "a parent must not be repeated",
            "self-dependency": "a node cannot depend on itself",
            "unknown-parent": "every parent must be registered first",
            "cycle": "the dependency graph contains a cycle",
        }
        message = messages.get(code, f"invalid Source lifecycle graph: {code}")
        super().__init__(message if detail is None else f"{message}: {detail}")


@dataclass(frozen=True, slots=True)
class LifecycleBinding:
    """One node's dependency edge and the policy that combines it."""

    node_id: str
    parents: tuple[str, ...]
    policy: str


def validate_policy(policy: str) -> str:
    """Accept only the two supported dependency policies."""

    if policy not in SOURCE_LIFECYCLE_POLICIES:
        raise SourceLifecycleGraphError("policy")
    return policy


def validate_parents(node_id: str, parents: Sequence[str]) -> tuple[str, ...]:
    """Accept a non-empty, duplicate-free parent list that excludes the node itself."""

    if isinstance(parents, (str, bytes)):
        raise SourceLifecycleGraphError("invalid-parent")
    if not parents:
        raise SourceLifecycleGraphError("no-parents")
    seen: set[str] = set()
    for parent in parents:
        if not isinstance(parent, str) or not parent.strip():
            raise SourceLifecycleGraphError("invalid-parent")
        if parent == node_id:
            raise SourceLifecycleGraphError("self-dependency", node_id)
        if parent in seen:
            raise SourceLifecycleGraphError("repeated-parent", parent)
        seen.add(parent)
    return tuple(parents)


def topological_order(bindings: Mapping[str, LifecycleBinding]) -> tuple[str, ...]:
    """Order nodes so every parent is decided before its children.

    Raises when the bindings contain a cycle, which registration rejects but a
    corrupted stored graph would still have to survive.
    """

    pending: dict[str, int] = {}
    children: dict[str, list[str]] = {node_id: [] for node_id in bindings}
    for node_id, binding in bindings.items():
        if binding.policy not in SOURCE_LIFECYCLE_POLICIES:
            raise SourceLifecycleGraphError("policy", node_id)
        pending[node_id] = 0
        for parent in binding.parents:
            if parent not in bindings:
                raise SourceLifecycleGraphError("unknown-parent", parent)
            pending[node_id] += 1
            children[parent].append(node_id)
    ready = sorted(node_id for node_id, count in pending.items() if count == 0)
    ordered: list[str] = []
    while ready:
        node_id = ready.pop(0)
        ordered.append(node_id)
        for child in children[node_id]:
            pending[child] -= 1
            if pending[child] == 0:
                ready.append(child)
                ready.sort()
    if len(ordered) != len(bindings):
        raise SourceLifecycleGraphError("cycle")
    return tuple(ordered)


def would_create_cycle(
    bindings: Mapping[str, LifecycleBinding],
    node_id: str,
    parents: Sequence[str],
) -> bool:
    """Report whether adding one node with these parents would close a cycle."""

    candidate = dict(bindings)
    candidate[node_id] = LifecycleBinding(node_id=node_id, parents=tuple(parents), policy="all")
    try:
        topological_order(candidate)
    except SourceLifecycleGraphError as error:
        return error.code == "cycle"
    return False


def compute_availability(
    bindings: Mapping[str, LifecycleBinding],
    source_states: Mapping[str, bool],
) -> dict[str, bool]:
    """Return the availability every node currently holds.

    A Source carries the state of its own latest lifecycle event. A derived
    node carries the result of its policy over its parents' availability.
    """

    ordered = topological_order(bindings)
    availability: dict[str, bool] = {}
    for node_id in ordered:
        binding = bindings[node_id]
        if not binding.parents:
            availability[node_id] = bool(source_states.get(node_id, True))
            continue
        parents = [availability[parent] for parent in binding.parents]
        if binding.policy == SOURCE_LIFECYCLE_POLICY_ALL:
            availability[node_id] = all(parents)
        else:
            availability[node_id] = any(parents)
    return availability


__all__ = [
    "SOURCE_LIFECYCLE_POLICIES",
    "SOURCE_LIFECYCLE_POLICY_ALL",
    "SOURCE_LIFECYCLE_POLICY_ANY",
    "LifecycleBinding",
    "SourceLifecycleGraphError",
    "compute_availability",
    "topological_order",
    "validate_parents",
    "validate_policy",
    "would_create_cycle",
]
