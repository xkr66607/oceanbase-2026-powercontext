"""Exercise lifecycle alongside incremental transfer and scheduled extraction."""

import asyncio

import pytest

from powercontext.builtin.artifacts.memory import EmbeddingProfile, MemoryEntryInput
from powercontext.builtin.inference import EmbeddingResult, InferenceUsage
from powercontext.builtin.inference.coalescing import CoalescingEmbeddingModel
from powercontext.builtin.persistence.cursors import SourceCursorRepository
from powercontext.builtin.runtime import (
    CaptureSource,
    PrepareContextRequest,
    RememberMemoryRequest,
    open_builtin_runtime,
)
from powercontext.builtin.runtime.artifact_processing import ArtifactProcessingBinding
from powercontext.builtin.runtime.context_pack import ContextPack, ContextPackDelta, apply_context_pack_delta
from powercontext.builtin.runtime.processing_count import SourceCountAdmission
from powercontext.builtin.runtime.source_lifecycle import SourceLifecycleError
from powercontext.builtin.triggers import SOURCE_WINDOW_TRIGGER_NAME
from tests.builtin.runtime.test_processing_scheduler import _intent, _Launcher
from tests.builtin.runtime.test_source_lifecycle import _config, _event, _register, _scope, _Spec
from tests.test_embedding_coalescing import GatedEmbedding


class _Candidates:
    async def extract(self, request, /):
        return tuple(MemoryEntryInput(kind="fact", text=s.content, sources=(s,)) for s in request.sources)


class _Provider:
    profile = EmbeddingProfile(
        profile_id="integration", model="offline", dimension=2, distance="l2", normalization="unit"
    )

    def __init__(self):
        self.calls = []
        self.fail = False

    async def embed(self, texts):
        self.calls.append(texts)
        if self.fail and any("bad" in text for text in texts):
            raise RuntimeError("provider batch failed")  # noqa: TRY003
        return EmbeddingResult(
            vectors=tuple((1.0, 0.0) for _ in texts), usage=InferenceUsage(requests=1, input_tokens=len(texts))
        )


class _UsageModel(CoalescingEmbeddingModel):
    def __init__(self, provider):
        super().__init__(provider, max_batch_size=1, coalesce_ms=20)
        self.usages = []

    async def embed(self, texts):
        result = await super().embed(texts)
        self.usages.append(result.usage)
        return result


class _RuntimeLauncher(_Launcher):
    """Run actual native extraction in process so an injected model can be used."""

    def __init__(self):
        super().__init__(None, on_work=self.process)
        self.runtime = None

    async def process(self, work):
        assert self.runtime is not None
        await self.runtime.memory.for_scope(work.scope_id).flush()

    def bind(self, runtime):
        self.runtime = runtime
        self.database = runtime._provider.database

    def binding(self, threshold):
        return ArtifactProcessingBinding(
            SOURCE_WINDOW_TRIGGER_NAME, "memory", self, max_workers=3, count_threshold=threshold
        )


async def _wait_memory(runtime, scope):
    async with asyncio.timeout(20):
        while not (await runtime.memory.for_scope(scope).list()).entries:  # noqa: ASYNC110
            await asyncio.sleep(0.05)


async def _progress(runtime, scope):
    async with runtime._provider.database.transaction() as connection:
        cursor = await SourceCursorRepository().load(connection, scope, SOURCE_WINDOW_TRIGGER_NAME)
        count = await SourceCountAdmission().pending_count(connection, scope, SOURCE_WINDOW_TRIGGER_NAME)
    intent = await _intent(runtime._provider.database, SOURCE_WINDOW_TRIGGER_NAME, scope)
    return (0 if cursor is None else cursor.cursor.sequence), count, intent


@pytest.mark.asyncio
async def test_withdrawn_source_count_obeys_journal_contract(tmp_path):
    launcher = _RuntimeLauncher()
    config = _config(tmp_path)
    async with open_builtin_runtime(
        config, candidate_pipeline=_Candidates(), artifact_processing_bindings=(launcher.binding(2),)
    ) as runtime:
        launcher.bind(runtime)
        scope = await _scope(runtime, "withdraw-count")
        await _register(runtime, scope, (_Spec("s", "source"), _Spec("a", "memory", ("s",))))
        before = await _progress(runtime, scope)
        await runtime.lifecycle.for_scope(scope).apply(_event("s", 1, False))
        assert await _progress(runtime, scope) == before
        assert before[:2] == (0, 1)
        await asyncio.sleep(1.2)
        assert not launcher.assignments
        assert not (await runtime.memory.for_scope(scope).list()).entries
        await runtime.lifecycle.for_scope(scope).apply(_event("s", 2, True))
        assert await _progress(runtime, scope) == before
        await runtime.sources.for_scope(scope).capture(
            CaptureSource(source_id="second", content="count evidence", metadata={})
        )
        async with asyncio.timeout(20):
            while (await _progress(runtime, scope))[:2] != (2, 0):  # noqa: ASYNC110
                await asyncio.sleep(0.05)
        _, _, intent = await _progress(runtime, scope)
        assert intent.dirty_generation == intent.clean_generation
        assert launcher.assignments


@pytest.mark.asyncio
async def test_incremental_lifecycle_and_all_features_restart(tmp_path):
    provider = _Provider()
    model = _UsageModel(provider)
    config = _config(tmp_path)
    config = config.model_copy(
        update={
            "runtime": config.runtime.model_copy(
                update={
                    "memory_source_count_threshold": 2,
                    "topic_memory_source_count_threshold": 2,
                    "artifact_processing_families": ("memory",),
                }
            )
        }
    )
    launcher = _RuntimeLauncher()
    async with open_builtin_runtime(
        config,
        embedding_model=model,
        candidate_pipeline=_Candidates(),
        artifact_processing_bindings=(launcher.binding(2),),
    ) as runtime:
        launcher.bind(runtime)
        scope = await _scope(runtime, "combined")
        graph = await _register(
            runtime,
            scope,
            (
                _Spec("s", "source"),
                _Spec("a", "memory", ("s",)),
                _Spec("topic", "topic", ("a",)),
            ),
        )
        context = runtime.context.for_scope(scope)
        request = PrepareContextRequest(query="evidence", max_bytes=8192)
        base = await context.prepare_incremental(request)
        assert isinstance(base, ContextPack) and base.items
        await runtime.memory.for_scope(scope).remember(
            RememberMemoryRequest(entries=(MemoryEntryInput(kind="fact", text="additional evidence"),))
        )

        async def check_delta():
            delta = await context.prepare_incremental(request, base_pack=ContextPack.from_bytes(base.to_bytes()))
            assert isinstance(delta, ContextPackDelta)
            rebuilt = apply_context_pack_delta(base, ContextPackDelta.from_bytes(delta.to_bytes()))
            full = await context.prepare_incremental(request)
            assert isinstance(full, ContextPack)
            assert rebuilt.items == full.items
            assert rebuilt.digest == full.digest
            assert rebuilt.byte_count == full.byte_count == len(full.to_bytes())
            return full

        appended = await check_delta()
        assert appended.items != base.items
        # Second journal entry admits the real Memory worker.
        await runtime.sources.for_scope(scope).capture(
            CaptureSource(source_id="next", content="counted evidence", metadata={})
        )
        last = await runtime.sources.for_scope(scope).capture(
            CaptureSource(source_id="third", content="another counted evidence", metadata={})
        )
        async with asyncio.timeout(20):
            while not any(  # noqa: ASYNC110
                r.entry.text == "counted evidence" for r in (await runtime.memory.for_scope(scope).list()).entries
            ):
                await asyncio.sleep(0.05)
        await runtime.lifecycle.for_scope(scope).apply(_event("s", 1, False))
        withdrawn = await check_delta()
        assert withdrawn.items != appended.items
        saved = withdrawn.to_bytes()
        progress = await _progress(runtime, scope)
        assert progress[:2] == (last.sequence, 0)
        states = {
            r.entry.entry_id: r.state
            for r in (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
        }
        assert states[graph.references["a"].entry_id] == "inactive"
        with pytest.raises(SourceLifecycleError):
            await runtime.lifecycle.for_scope(scope).resolve("topic", purpose="generation")
    launcher = _RuntimeLauncher()
    async with open_builtin_runtime(
        config,
        embedding_model=_UsageModel(provider),
        candidate_pipeline=_Candidates(),
        artifact_processing_bindings=(launcher.binding(2),),
    ) as runtime:
        launcher.bind(runtime)
        assert (await _progress(runtime, scope))[:2] == progress[:2]
        context = runtime.context.for_scope(scope)
        assert await context.prepare_incremental(request) == ContextPack.from_bytes(saved)
        assert {
            r.entry.entry_id: r.state
            for r in (await runtime.memory.for_scope(scope).list(include_inactive=True)).entries
        } == states
        with pytest.raises(SourceLifecycleError):
            await runtime.lifecycle.for_scope(scope).resolve("topic", purpose="generation")
        await runtime.lifecycle.for_scope(scope).apply(_event("s", 2, True))
        delta = await context.prepare_incremental(request, base_pack=base)
        assert isinstance(delta, ContextPackDelta)
        rebuilt = apply_context_pack_delta(base, delta)
        assert rebuilt == await context.prepare_incremental(request)
        assert rebuilt.items != ContextPack.from_bytes(saved).items


@pytest.mark.asyncio
async def test_embedding_batches_in_count_scheduled_runtime(tmp_path):
    provider = _Provider()
    provider.fail = True
    model = _UsageModel(provider)
    config = _config(tmp_path)
    config = config.model_copy(
        update={
            "runtime": config.runtime.model_copy(
                update={
                    "memory_source_count_threshold": 1,
                    "artifact_processing_families": ("memory",),
                }
            )
        }
    )
    launcher = _RuntimeLauncher()
    async with open_builtin_runtime(
        config,
        embedding_model=model,
        candidate_pipeline=_Candidates(),
        artifact_processing_bindings=(launcher.binding(1),),
    ) as runtime:
        launcher.bind(runtime)
        scopes = [await _scope(runtime, f"batch-{i}") for i in range(3)]
        await asyncio.gather(
            *(
                runtime.sources.for_scope(s).capture(CaptureSource(source_id="input", content=text, metadata={}))
                for s, text in zip(scopes, ("same evidence", "same evidence", "bad evidence"), strict=True)
            )
        )
        await asyncio.gather(*(_wait_memory(runtime, s) for s in scopes[:2]))
        async with asyncio.timeout(20):
            while not any("bad evidence" in batch for batch in provider.calls):  # noqa: ASYNC110
                await asyncio.sleep(0.05)
        assert sum(text == "same evidence" for batch in provider.calls for text in batch) == 1
        assert any("bad evidence" in batch for batch in provider.calls)
        for s in scopes[:2]:
            assert (await runtime.memory.for_scope(s).list()).entries
            assert (await _progress(runtime, s))[:2] == (1, 0)
        assert not (await runtime.memory.for_scope(scopes[2]).list()).entries
        assert (await _progress(runtime, scopes[2]))[:2] == (0, 1)
        assert sum(u.requests for u in model.usages) == 1
        assert sum(u.input_tokens or 0 for u in model.usages) == 1
    # Runtime shutdown must settle the wrapper's scheduled provider work.
    await asyncio.sleep(0)
    assert not model._inflight
    assert not model._batches
    assert model._scheduler is None or model._scheduler.done()


@pytest.mark.asyncio
async def test_embedding_close_drains_accepted_work():
    provider = GatedEmbedding()
    model = CoalescingEmbeddingModel(provider, coalesce_ms=0)
    caller = asyncio.create_task(model.embed(("pending",)))
    await provider.wait_for_call(0)
    closing = asyncio.create_task(model.aclose())
    await asyncio.sleep(0)
    assert not closing.done()
    provider.release(0)
    assert (await caller).vectors == ((7.0,),)
    await closing
    await model.aclose()
    assert not provider.cancelled
    with pytest.raises(RuntimeError, match="closed"):
        await model.embed(("late",))
