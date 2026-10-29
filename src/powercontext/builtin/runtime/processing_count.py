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

"""Count admission from the Source journal identities a Scope still owes.

The count is the number of persisted Source identities published after the
family's last successfully committed cursor. It never measures content length,
tokens, generated results, or the number of journal events: a repeated capture
of one identity keeps a single journal row, and a receipt that only upgrades an
existing Source keeps its original position. A lineage-only Source published by
the server occupies one journal identity and therefore counts once.
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from powercontext.builtin.persistence.cursors import SourceCursorRepository
from powercontext.builtin.persistence.processing_intents import ArtifactProcessingIntentRepository
from powercontext.builtin.persistence.tables import SOURCES_TABLE


class SourceCountAdmission:
    """Decide admission from the pending Source identities of one Scope."""

    def __init__(self) -> None:
        self._cursors = SourceCursorRepository()
        self._intents = ArtifactProcessingIntentRepository()

    async def pending_count(
        self,
        connection: AsyncConnection,
        scope_id: str,
        binding_name: str,
        /,
    ) -> int:
        """Count the journal identities published after one family's cursor."""

        cursor = await self._cursors.load(connection, scope_id, binding_name)
        after = 0 if cursor is None else cursor.cursor.sequence
        value = await connection.scalar(
            select(func.count())
            .select_from(SOURCES_TABLE)
            .where(SOURCES_TABLE.c.scope_id == scope_id, SOURCES_TABLE.c.journal_position > after)
        )
        return int(value or 0)

    async def admit_if_reached(
        self,
        connection: AsyncConnection,
        scope_id: str,
        binding_name: str,
        threshold: int,
        /,
    ) -> bool:
        """Accept one invocation when the pending identities reach the threshold."""

        if await self.pending_count(connection, scope_id, binding_name) < threshold:
            return False
        return await self._intents.request_pending(connection, scope_id, binding_name)


__all__ = ["SourceCountAdmission"]
