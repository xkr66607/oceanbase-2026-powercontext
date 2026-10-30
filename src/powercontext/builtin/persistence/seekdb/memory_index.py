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

"""seekdb Memory search index with a native single-statement hybrid candidate query.

A hybrid candidate query answers both channels from one statement. The lexical
branch reads the full-text index of the active-head projection and the vector
branch reads the vector index of the embedding projection; seekdb executes each
branch with its own native index and the statement returns both ranked candidate
lists for the shared fusion step.
"""

from __future__ import annotations

from pyobvector import VECTOR
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.sql.elements import TextClause

from powercontext.artifacts import ArtifactRef
from powercontext.builtin.artifacts.memory import (
    EmbeddingProfile,
    MemoryCapabilities,
    MemoryProjection,
    MemorySearchChannels,
    MemorySearchRequest,
)
from powercontext.builtin.persistence.memory_index import memory_channel_hits
from powercontext.builtin.persistence.oceanbase.memory_index import (
    OceanBaseMemoryFTSIndex,
    OceanBaseMemoryVectorIndex,
)
from powercontext.builtin.persistence.tags import memory_tag_join_sql, memory_tag_parameters

_FTS_BRANCH_SQL = """
SELECT
    f.memory_artifact_id AS memory_artifact_id,
    f.head_revision AS head_revision,
    f.entry_id AS entry_id,
    f.entry_version_id AS entry_version_id,
    fv.text AS text,
    CAST(NULL AS DOUBLE) AS distance,
    'fts' AS channel
FROM pc_memory_entry_heads AS f
JOIN pc_memory_entry_versions AS fv
  ON fv.scope_id = f.scope_id
 AND fv.memory_artifact_id = f.memory_artifact_id
 AND fv.entry_version_id = f.entry_version_id
{tag_join}
WHERE f.scope_id = :scope_id
  AND f.memory_artifact_id IN :memory_artifact_ids
  AND MATCH(f.searchable_text) AGAINST (:query IN NATURAL LANGUAGE MODE)
ORDER BY MATCH(f.searchable_text) AGAINST (:query IN NATURAL LANGUAGE MODE) DESC,
         f.memory_artifact_id,
         f.entry_id,
         f.entry_version_id
LIMIT :candidate_limit
"""

_VECTOR_BRANCH_SQL = """
SELECT
    m.memory_artifact_id AS memory_artifact_id,
    m.head_revision AS head_revision,
    m.entry_id AS entry_id,
    m.entry_version_id AS entry_version_id,
    mv.text AS text,
    l2_distance(m.embedding, :query_vector) AS distance,
    'vector' AS channel
FROM pc_memory_vector_entries AS m
JOIN pc_memory_entry_versions AS mv
  ON mv.scope_id = m.scope_id
 AND mv.memory_artifact_id = m.memory_artifact_id
 AND mv.entry_version_id = m.entry_version_id
{tag_join}
WHERE m.scope_id = :scope_id
  AND m.memory_artifact_id IN :memory_artifact_ids
ORDER BY l2_distance(m.embedding, :query_vector) APPROXIMATE
LIMIT :candidate_limit
"""


_HYBRID_SQL = """
SELECT * FROM ({fts_branch}) AS fts_candidates
UNION ALL
SELECT * FROM ({vector_branch}) AS vector_candidates
"""


def _hybrid_statement(fts_tag_join: str, vector_tag_join: str, dimension: int) -> TextClause:
    """Build the one-statement candidate query for both channels."""

    fts = _FTS_BRANCH_SQL.format(tag_join=fts_tag_join)
    vector = _VECTOR_BRANCH_SQL.format(tag_join=vector_tag_join)
    statement = text(_HYBRID_SQL.format(fts_branch=fts, vector_branch=vector)).bindparams(
        bindparam("memory_artifact_ids", expanding=True),
        bindparam("query_vector", type_=VECTOR(dimension)),
    )
    if not fts_tag_join:
        return statement
    return statement.bindparams(
        bindparam("tag_keys", expanding=True),
        bindparam("tag_hashes", expanding=True),
    )


class SeekDBMemoryIndex:
    """Memory search index whose hybrid candidate query is one seekdb statement.

    Single-channel searches keep using their own index, so the public behaviour
    of the lexical and vector channels is unchanged. A hybrid search validates
    the vector projection exactly like the vector channel does, then runs one
    statement that returns the ranked candidates of both channels.
    """

    def __init__(self, fts: OceanBaseMemoryFTSIndex, vector: OceanBaseMemoryVectorIndex) -> None:
        self._fts = fts
        self._vector = vector
        self.capabilities = MemoryCapabilities(
            fts=fts.capabilities.fts,
            vector=vector.capabilities.vector,
            hybrid=fts.capabilities.fts and vector.capabilities.vector,
            embedding_profile=vector.capabilities.embedding_profile,
            tag_filter=fts.capabilities.tag_filter and vector.capabilities.tag_filter,
        )
        self.tables = fts.tables + vector.tables
        dimension = vector.profile.dimension
        self._hybrid_sql = _hybrid_statement("", "", dimension)
        self._tagged_hybrid_sql = _hybrid_statement(
            memory_tag_join_sql("f"),
            memory_tag_join_sql("m"),
            dimension,
        )

    async def initialize(self, connection: AsyncConnection, /) -> None:
        await self._fts.initialize(connection)
        await self._vector.initialize(connection)

    async def replace(
        self,
        connection: AsyncConnection,
        scope_id: str,
        memory_ref: ArtifactRef,
        projections: tuple[MemoryProjection, ...],
        /,
    ) -> None:
        await self._fts.replace(connection, scope_id, memory_ref, projections)
        await self._vector.replace(connection, scope_id, memory_ref, projections)

    async def delete(
        self,
        connection: AsyncConnection,
        scope_id: str,
        memory_ref: ArtifactRef,
        entry_ids: tuple[str, ...],
        /,
    ) -> None:
        await self._fts.delete(connection, scope_id, memory_ref, entry_ids)
        await self._vector.delete(connection, scope_id, memory_ref, entry_ids)

    async def upsert(
        self,
        connection: AsyncConnection,
        scope_id: str,
        memory_ref: ArtifactRef,
        projections: tuple[MemoryProjection, ...],
        /,
    ) -> None:
        await self._fts.upsert(connection, scope_id, memory_ref, projections)
        await self._vector.upsert(connection, scope_id, memory_ref, projections)

    async def search(
        self,
        connection: AsyncConnection,
        scope_id: str,
        request: MemorySearchRequest,
        /,
    ) -> MemorySearchChannels:
        if request.mode == "hybrid":
            return await self._hybrid_search(connection, scope_id, request)
        if request.mode == "fts":
            return await self._fts.search(connection, scope_id, request)
        if request.mode == "vector":
            return await self._vector.search(connection, scope_id, request)
        return MemorySearchChannels()

    async def vector_complete(
        self,
        connection: AsyncConnection,
        scope_id: str,
        memories: tuple[ArtifactRef, ...],
        profile: EmbeddingProfile,
        /,
    ) -> bool:
        return await self._vector.vector_complete(connection, scope_id, memories, profile)

    async def hydrate(
        self,
        connection: AsyncConnection,
        scope_id: str,
        projections: tuple[MemoryProjection, ...],
        /,
    ) -> tuple[MemoryProjection, ...]:
        projections = await self._fts.hydrate(connection, scope_id, projections)
        return await self._vector.hydrate(connection, scope_id, projections)

    async def _hybrid_search(
        self,
        connection: AsyncConnection,
        scope_id: str,
        request: MemorySearchRequest,
        /,
    ) -> MemorySearchChannels:
        query_vector = await self._vector.require_query_vector(connection, scope_id, request)
        rows = tuple(
            (
                await connection.execute(
                    self._tagged_hybrid_sql if request.tag_filter is not None else self._hybrid_sql,
                    {
                        "scope_id": scope_id,
                        "memory_artifact_ids": tuple(memory.artifact_id for memory in request.memories),
                        "query": request.analyzed_query,
                        "query_vector": query_vector,
                        "candidate_limit": request.candidate_limit,
                        **memory_tag_parameters(request.tag_filter),
                    },
                )
            )
            .mappings()
            .all()
        )
        return MemorySearchChannels(
            fts=memory_channel_hits(
                (row for row in rows if row["channel"] == "fts"),
                request.memories,
            ),
            vector=memory_channel_hits(
                (row for row in rows if row["channel"] == "vector"),
                request.memories,
            ),
        )
