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

"""Count admission starts processing from pending Source identities."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import ValidationError

from powercontext.builtin.artifacts.topic_memory import TOPIC_MEMORY_SOURCE_WINDOW_BINDING
from powercontext.builtin.persistence.cursors import SourceCursorRepository
from powercontext.builtin.persistence.sqlite import SQLiteConfig, SQLiteProfile
from powercontext.builtin.persistence.tables import BUILTIN_TABLES
from powercontext.builtin.runtime.artifact_processing import ArtifactProcessingBinding, ArtifactProcessingSupervisor
from powercontext.builtin.runtime.config import RuntimeConfig
from powercontext.builtin.runtime.processing_count import SourceCountAdmission
from powercontext.builtin.runtime.relational import RelationalContexts
from powercontext.builtin.scope import ScopeDraft
from powercontext.builtin.sources import SourceCursor
from powercontext.builtin.triggers import SOURCE_WINDOW_TRIGGER_NAME
from tests.builtin.runtime.test_processing_scheduler import _intent, _Launcher

MEMORY_BINDING = SOURCE_WINDOW_TRIGGER_NAME
TOPIC_BINDING = TOPIC_MEMORY_SOURCE_WINDOW_BINDING


def _profile(tmp_path, name):
    return SQLiteProfile.open(
        SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / (name + '.db')}"), tables=BUILTIN_TABLES
    )


async def _scope(contexts, name):
    draft = ScopeDraft(title=name, summary=name, idempotency_key=name)
    return (await contexts.scopes.create(draft)).scope_id


async def _pending_count(profile, scope, binding):
    admission = SourceCountAdmission()
    async with profile.database.transaction() as connection:
        return await admission.pending_count(connection, scope, binding)


async def _dispatch(supervisor, state):
    """Start the accepted work and let the Worker acknowledge its request."""

    await supervisor._dispatch(state)
    await asyncio.gather(*(worker.task for worker in state.running.values()), return_exceptions=True)
    await supervisor._reap(state)


@pytest.mark.parametrize("field", ["memory_source_count_threshold", "topic_memory_source_count_threshold"])
def test_source_count_threshold_requires_a_strict_positive_integer(field):
    assert getattr(RuntimeConfig(), field) is None
    for value in (1, 3, 100):
        assert getattr(RuntimeConfig.model_validate({field: value}), field) == value
    for value in (True, False, 0, -1, 1.0, "3"):
        with pytest.raises(ValidationError):
            RuntimeConfig.model_validate({field: value})


def test_pending_count_follows_journal_identities_and_each_family_cursor(tmp_path):
    async def scenario():
        async with _profile(tmp_path, "count") as profile:
            contexts = RelationalContexts(database=profile.database)
            scope = await _scope(contexts, "count")
            assert await _pending_count(profile, scope, MEMORY_BINDING) == 0

            await contexts.records.capture_source(scope, "content", "first", "first", {})
            await contexts.records.capture_source(scope, "content", "second", "second", {})
            assert await _pending_count(profile, scope, MEMORY_BINDING) == 2

            # A repeated capture of one identity keeps a single journal row.
            await contexts.records.capture_source(scope, "content", "first", "first", {})
            assert await _pending_count(profile, scope, MEMORY_BINDING) == 2

            # Each family reads its own last successful cursor.
            async with profile.database.transaction() as connection:
                await SourceCursorRepository().save(
                    connection,
                    scope,
                    MEMORY_BINDING,
                    SourceCursor(sequence=1),
                    expected_generation=None,
                )
            assert await _pending_count(profile, scope, MEMORY_BINDING) == 1
            assert await _pending_count(profile, scope, TOPIC_BINDING) == 2

    asyncio.run(scenario())


def test_supervisor_admits_a_scope_only_when_its_pending_count_reaches_the_threshold(tmp_path):
    async def scenario():
        async with _profile(tmp_path, "admission") as profile:
            contexts = RelationalContexts(database=profile.database)
            scope = await _scope(contexts, "admission")
            launcher = _Launcher(profile.database)
            supervisor = ArtifactProcessingSupervisor(
                database=profile.database,
                bindings=(ArtifactProcessingBinding(MEMORY_BINDING, "memory", launcher, count_threshold=3),),
                lease_mode="single-process",
            )
            await supervisor._acquire()
            state = supervisor._families[MEMORY_BINDING]
            try:
                for index in range(2):
                    await contexts.records.capture_source(scope, "content", f"evidence-{index}", "text", {})
                    await supervisor._discover_counted(state)
                assert launcher.assignments == []

                await contexts.records.capture_source(scope, "content", "evidence-2", "text", {})
                await supervisor._discover_counted(state)
                await _dispatch(supervisor, state)
                assert [work.scope_id for work in launcher.assignments] == [scope]
                intent = await _intent(profile.database, MEMORY_BINDING, scope)
                assert intent is not None and intent.requested_generation == 1
                assert intent.handled_generation == 1
            finally:
                await supervisor._lose_leadership()

    asyncio.run(scenario())


def test_count_admission_keeps_scopes_and_families_independent(tmp_path):
    async def scenario():
        async with _profile(tmp_path, "isolation") as profile:
            contexts = RelationalContexts(database=profile.database)
            left = await _scope(contexts, "left")
            right = await _scope(contexts, "right")
            memory = _Launcher(profile.database)
            topic = _Launcher(profile.database)
            supervisor = ArtifactProcessingSupervisor(
                database=profile.database,
                bindings=(
                    ArtifactProcessingBinding(MEMORY_BINDING, "memory", memory, count_threshold=2),
                    ArtifactProcessingBinding(TOPIC_BINDING, "topic-memory", topic, count_threshold=3),
                ),
                lease_mode="single-process",
            )
            await supervisor._acquire()
            memory_state = supervisor._families[MEMORY_BINDING]
            topic_state = supervisor._families[TOPIC_BINDING]
            try:
                await contexts.records.capture_source(left, "content", "left-one", "text", {})
                await contexts.records.capture_source(right, "content", "right-one", "text", {})
                await supervisor._discover_counted(memory_state)
                await supervisor._discover_counted(topic_state)
                assert memory.assignments == [] and topic.assignments == []

                # The left Scope alone reaches the Memory threshold.
                await contexts.records.capture_source(left, "content", "left-two", "text", {})
                await supervisor._discover_counted(memory_state)
                await supervisor._discover_counted(topic_state)
                await _dispatch(supervisor, memory_state)
                assert [work.scope_id for work in memory.assignments] == [left]
                assert topic.assignments == []

                # The right Scope alone reaches the Topic threshold.
                await contexts.records.capture_source(right, "content", "right-two", "text", {})
                await contexts.records.capture_source(right, "content", "right-three", "text", {})
                await supervisor._discover_counted(topic_state)
                await _dispatch(supervisor, topic_state)
                assert [work.scope_id for work in topic.assignments] == [right]
                assert [work.scope_id for work in memory.assignments] == [left]
            finally:
                await supervisor._lose_leadership()

    asyncio.run(scenario())
