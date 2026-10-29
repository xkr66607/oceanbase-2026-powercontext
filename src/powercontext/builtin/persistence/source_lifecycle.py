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

"""Source lifecycle node persistence.

The rows here are the authoritative record of one Scope's dependency graph:
every registered node, the parents it depends on, and the availability that
the graph currently assigns to it. Native Memory revisions stay authoritative
for entry bodies, so a restarted Runtime rebuilds the same graph and the same
eligibility state without rewriting any stored content.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncConnection

from powercontext.builtin.persistence.errors import InvalidRepositoryArgumentError
from powercontext.builtin.persistence.tables import SOURCE_LIFECYCLE_NODES_TABLE

SOURCE_LIFECYCLE_KINDS = ("source", "memory", "topic")
SOURCE_LIFECYCLE_POLICIES = ("all", "any")


@dataclass(frozen=True, slots=True)
class SourceLifecycleNode:
    """One registered lifecycle node and its current availability."""

    scope_id: str
    node_id: str
    kind: str
    artifact_id: str
    reference: dict[str, Any]
    parents: tuple[str, ...]
    policy: str
    available: bool
    last_sequence: int
    last_reason: str | None
    lifecycle_revision: int | None


class SourceLifecycleRepository:
    """Persist lifecycle nodes and read the eligibility they grant."""

    async def nodes(
        self,
        connection: AsyncConnection,
        scope_id: str,
        /,
    ) -> tuple[SourceLifecycleNode, ...]:
        """Return every node registered in one Scope, ordered by node identity."""

        _require_scope_id(scope_id)
        rows = (
            await connection.execute(
                select(SOURCE_LIFECYCLE_NODES_TABLE)
                .where(SOURCE_LIFECYCLE_NODES_TABLE.c.scope_id == scope_id)
                .order_by(SOURCE_LIFECYCLE_NODES_TABLE.c.node_id)
            )
        ).mappings()
        return tuple(_decode_row(row) for row in rows)

    async def upsert(
        self,
        connection: AsyncConnection,
        node: SourceLifecycleNode,
        /,
    ) -> None:
        """Insert or replace one node row inside the caller's transaction."""

        _require_scope_id(node.scope_id)
        if node.kind not in SOURCE_LIFECYCLE_KINDS:
            raise InvalidRepositoryArgumentError("kind", f"must be one of {SOURCE_LIFECYCLE_KINDS}")
        if node.policy not in SOURCE_LIFECYCLE_POLICIES:
            raise InvalidRepositoryArgumentError("policy", f"must be one of {SOURCE_LIFECYCLE_POLICIES}")
        values = {
            "scope_id": node.scope_id,
            "node_id": node.node_id,
            "kind": node.kind,
            "artifact_id": node.artifact_id,
            "reference": json.dumps(node.reference, ensure_ascii=False, sort_keys=True),
            "parents": json.dumps(list(node.parents), ensure_ascii=False),
            "policy": node.policy,
            "available": node.available,
            "last_sequence": node.last_sequence,
            "last_reason": node.last_reason,
            "lifecycle_revision": node.lifecycle_revision,
        }
        await connection.execute(
            delete(SOURCE_LIFECYCLE_NODES_TABLE).where(
                SOURCE_LIFECYCLE_NODES_TABLE.c.scope_id == node.scope_id,
                SOURCE_LIFECYCLE_NODES_TABLE.c.node_id == node.node_id,
            )
        )
        await connection.execute(SOURCE_LIFECYCLE_NODES_TABLE.insert().values(**values))

    async def save_all(
        self,
        connection: AsyncConnection,
        nodes: Iterable[SourceLifecycleNode],
        /,
    ) -> None:
        """Replace the whole node set of one Scope inside the caller's transaction."""

        for node in nodes:
            await self.upsert(connection, node)

    async def unavailable_topic_ids(
        self,
        connection: AsyncConnection,
        scope_id: str,
        /,
    ) -> tuple[str, ...]:
        """Return the Topic artifacts whose evidence no longer supports them.

        Topic Memory search and Context read this set to keep withdrawn Topics
        out of generation while their exact published revision stays readable.
        """

        _require_scope_id(scope_id)
        rows = (
            await connection.execute(
                select(SOURCE_LIFECYCLE_NODES_TABLE.c.artifact_id).where(
                    SOURCE_LIFECYCLE_NODES_TABLE.c.scope_id == scope_id,
                    SOURCE_LIFECYCLE_NODES_TABLE.c.kind == "topic",
                    SOURCE_LIFECYCLE_NODES_TABLE.c.available == False,  # noqa: E712 - SQL boolean comparison
                )
            )
        ).all()
        return tuple(str(row[0]) for row in rows)


def _decode_row(row: Mapping[Any, Any]) -> SourceLifecycleNode:
    return SourceLifecycleNode(
        scope_id=str(row["scope_id"]),
        node_id=str(row["node_id"]),
        kind=str(row["kind"]),
        artifact_id=str(row["artifact_id"] or ""),
        reference=_decode_json(row["reference"], "reference"),
        parents=tuple(_decode_json(row["parents"], "parents")),
        policy=str(row["policy"]),
        available=bool(row["available"]),
        last_sequence=int(row["last_sequence"]),
        last_reason=None if row["last_reason"] is None else str(row["last_reason"]),
        lifecycle_revision=None if row["lifecycle_revision"] is None else int(row["lifecycle_revision"]),
    )


def _decode_json(value: object, field: str) -> Any:
    if not isinstance(value, str):
        raise InvalidRepositoryArgumentError(field, "must be stored JSON text")
    try:
        return json.loads(value)
    except ValueError as error:
        raise InvalidRepositoryArgumentError(field, "must be stored JSON text") from error


def _require_scope_id(scope_id: str) -> None:
    if not isinstance(scope_id, str) or not scope_id.strip():
        raise InvalidRepositoryArgumentError("scope_id", "must be a non-empty string")


__all__ = [
    "SOURCE_LIFECYCLE_KINDS",
    "SOURCE_LIFECYCLE_POLICIES",
    "SourceLifecycleNode",
    "SourceLifecycleRepository",
]
