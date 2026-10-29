# Copyright (c) 2026 OceanBase.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from powercontext.builtin.artifacts.memory import EmbeddingProfile, MemoryEntryInput
from powercontext.builtin.inference import EmbeddingResult, InferenceUsage
from powercontext.builtin.inference.coalescing import CoalescingEmbeddingModel
from powercontext.builtin.inference.protocols import embed_query
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.runtime import BuiltinConfig, open_builtin_contexts


class RecordingEmbedding:
    """Offline provider that answers immediately and records every request."""

    profile = EmbeddingProfile(profile_id="coalescing-recording", model="local", dimension=2)

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
        ordered = tuple(texts)
        self.calls.append(ordered)
        return EmbeddingResult(
            vectors=tuple((float(len(text)), 1.0) for text in ordered),
            usage=InferenceUsage(requests=1, input_tokens=len(ordered) * 3, output_tokens=0),
        )


class GatedEmbedding:
    """Offline provider whose requests finish only when the test releases them.

    Every request gets its own arrival signal and its own release gate, so a
    test can hold the provider at a known point instead of racing a timer.
    """

    profile = EmbeddingProfile(profile_id="coalescing-gated", model="local", dimension=1)

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.cancelled = False
        self.failures: dict[int, Exception] = {}
        self._arrived: dict[int, asyncio.Event] = {}
        self._gates: dict[int, asyncio.Event] = {}

    def release(self, index: int) -> None:
        self._gates.setdefault(index, asyncio.Event()).set()

    def fail(self, index: int, error: Exception) -> None:
        self.failures[index] = error

    async def wait_for_call(self, index: int) -> None:
        await self._arrived.setdefault(index, asyncio.Event()).wait()

    async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
        ordered = tuple(texts)
        index = len(self.calls)
        self.calls.append(ordered)
        self._arrived.setdefault(index, asyncio.Event()).set()
        gate = self._gates.setdefault(index, asyncio.Event())
        try:
            await gate.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        failure = self.failures.get(index)
        if failure is not None:
            raise failure
        return EmbeddingResult(
            vectors=tuple((float(len(text)),) for text in ordered),
            usage=InferenceUsage(requests=1, input_tokens=len(ordered) * 5, output_tokens=0),
        )


@pytest.mark.parametrize(
    ("inputs", "outputs", "expected_input", "expected_output"),
    [
        ((5, None), (2, 3), None, 5),
        ((5, 7), (None, 3), 12, None),
        ((0, 0), (0, 0), 0, 0),
        ((None, None), (None, None), None, None),
    ],
)
def test_mixed_batch_token_reporting(inputs, outputs, expected_input, expected_output) -> None:
    class TokenEmbedding(RecordingEmbedding):
        async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
            index = len(self.calls)
            result = await super().embed(texts)
            return EmbeddingResult(
                vectors=result.vectors,
                usage=InferenceUsage(requests=1, input_tokens=inputs[index], output_tokens=outputs[index]),
            )

    async def scenario() -> None:
        base = TokenEmbedding()
        model = CoalescingEmbeddingModel(base, max_batch_size=1, coalesce_ms=0)
        result = await model.embed(("alpha", "beta", "alpha"))
        assert result.usage == InferenceUsage(requests=2, input_tokens=expected_input, output_tokens=expected_output)
        assert (await model.embed(("alpha", "beta"))).usage.requests == 0
        assert len(base.calls) == 2

    asyncio.run(scenario())


class BrokenResult:
    @property
    def vectors(self):
        raise RuntimeError("cannot read vectors")  # noqa: TRY003


class BrokenUsage:
    vectors = ((1.0, 1.0),)

    @property
    def usage(self):
        raise RuntimeError("cannot read usage")  # noqa: TRY003


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        object(),
        BrokenResult(),
        BrokenUsage(),
        SimpleNamespace(vectors=None, usage=InferenceUsage(requests=1)),
        SimpleNamespace(vectors=((object(),),), usage=InferenceUsage(requests=1)),
        SimpleNamespace(vectors=((1.0, 1.0),), usage=None),
        EmbeddingResult(vectors=()),
    ],
    ids=["none", "object", "vectors-property", "usage-property", "no-vectors", "bad-vector", "bad-usage", "count"],
)
def test_invalid_provider_result_fails_promptly_and_allows_retry(invalid) -> None:
    class InvalidOnce(RecordingEmbedding):
        async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
            if texts == ("bad",) and not self.calls:
                self.calls.append(texts)
                return cast(EmbeddingResult, invalid)
            return await super().embed(texts)

    async def scenario() -> None:
        base = InvalidOnce()
        model = CoalescingEmbeddingModel(base, max_batch_size=1, coalesce_ms=0)
        failed, shared, healthy = await asyncio.wait_for(
            asyncio.gather(
                model.embed(("bad",)),
                model.embed(("bad",)),
                model.embed(("good",)),
                return_exceptions=True,
            ),
            timeout=2,
        )
        assert isinstance(failed, Exception)
        assert shared is failed
        assert isinstance(healthy, EmbeddingResult)
        assert healthy.vectors == ((4.0, 1.0),)
        retry = await asyncio.wait_for(model.embed(("bad",)), timeout=2)
        assert retry.vectors == ((3.0, 1.0),)
        assert base.calls == [("bad",), ("good",), ("bad",)]
        assert (await model.embed(("good",))).usage.requests == 0

    asyncio.run(scenario())


def test_cache_write_failure_is_not_published_and_can_retry(monkeypatch) -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)
        store = model._store

        def broken_store(kind, texts, vectors):
            store(kind, texts, vectors)
            raise RuntimeError("cache write failed")  # noqa: TRY003

        with monkeypatch.context() as patch:
            patch.setattr(model, "_store", broken_store)
            with pytest.raises(RuntimeError, match="cache write failed"):
                await asyncio.wait_for(model.embed(("alpha", "beta")), timeout=2)
        result = await asyncio.wait_for(model.embed(("alpha", "beta")), timeout=2)
        assert result.vectors == ((5.0, 1.0), (4.0, 1.0))
        assert len(base.calls) == 2

    asyncio.run(scenario())


def test_provider_cancellation_reaches_waiters_and_allows_retry() -> None:
    class CancelOnce(RecordingEmbedding):
        async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
            if not self.calls:
                self.calls.append(texts)
                raise asyncio.CancelledError
            return await super().embed(texts)

    async def scenario() -> None:
        base = CancelOnce()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)
        results = await asyncio.wait_for(
            asyncio.gather(model.embed(("same",)), model.embed(("same",)), return_exceptions=True),
            timeout=2,
        )
        assert all(isinstance(result, asyncio.CancelledError) for result in results)
        assert (await asyncio.wait_for(model.embed(("same",)), timeout=2)).vectors == ((4.0, 1.0),)
        assert len(base.calls) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("failed", [False, True])
@pytest.mark.parametrize("cancelled", [False, True])
def test_settled_internal_future_does_not_block_batch_cleanup(failed, cancelled) -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)
        call = asyncio.create_task(model.embed(("first", "second")))
        await asyncio.wait_for(base.wait_for_call(0), timeout=2)
        # Exercise defensive cleanup of a terminal Future before the provider returns.
        future = model._inflight[("document", "first")].future
        if cancelled:
            future.cancel()
        else:
            future.set_result((99.0,))
        if failed:
            base.fail(0, RuntimeError("failed"))
        base.release(0)
        result = (await asyncio.wait_for(asyncio.gather(call, return_exceptions=True), timeout=2))[0]
        if cancelled:
            assert isinstance(result, asyncio.CancelledError)
        elif failed:
            assert isinstance(result, RuntimeError)
        else:
            assert isinstance(result, EmbeddingResult)
            assert result.vectors == ((99.0,), (6.0,))
        assert not model._inflight
        retry = asyncio.create_task(model.embed(("second",)))
        if failed:
            await asyncio.wait_for(base.wait_for_call(1), timeout=2)
            base.release(1)
        assert (await asyncio.wait_for(retry, timeout=2)).vectors == ((6.0,),)

    asyncio.run(scenario())


def test_query_provider_method_and_document_cache_are_isolated() -> None:
    class AsymmetricEmbedding(RecordingEmbedding):
        def __init__(self) -> None:
            super().__init__()
            self.query_calls: list[tuple[str, ...]] = []

        async def embed_query(self, texts: tuple[str, ...]) -> EmbeddingResult:
            self.query_calls.append(texts)
            return EmbeddingResult(
                vectors=tuple((-float(len(text)), 1.0) for text in texts),
                usage=InferenceUsage(requests=1),
            )

    async def scenario() -> None:
        base = AsymmetricEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)
        document, query = await asyncio.gather(model.embed(("same",)), embed_query(model, ("same",)))
        assert document.vectors == ((4.0, 1.0),)
        assert query.vectors == ((-4.0, 1.0),)
        for _ in range(2):
            assert (await model.embed(("same",))).vectors == document.vectors
            cached = await embed_query(model, ("same",))
            assert cached.vectors == query.vectors
            assert cached.usage.requests == 0
        assert base.calls == [("same",)]
        assert base.query_calls == [("same",)]

    asyncio.run(scenario())


def test_query_fallback_shares_inflight_and_cached_document_vectors() -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)
        query, document = await asyncio.gather(embed_query(model, ("same",)), model.embed(("same",)))
        assert query.vectors == document.vectors
        assert base.calls == [("same",)]
        assert (await embed_query(model, ("same",))).usage.requests == 0
        assert (await model.embed(("same",))).usage.requests == 0
        assert len(base.calls) == 1

    asyncio.run(scenario())


def test_empty_input_never_reaches_the_provider() -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)

        result = await model.embed(())

        assert result.vectors == ()
        assert result.usage.requests == 0
        assert base.calls == []

    asyncio.run(scenario())


def test_duplicate_texts_share_one_request_and_keep_every_position() -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)

        result = await model.embed(("alpha", "beta", "alpha", "beta", "alpha"))

        assert base.calls == [("alpha", "beta")]
        assert result.vectors == ((5.0, 1.0), (4.0, 1.0), (5.0, 1.0), (4.0, 1.0), (5.0, 1.0))
        assert result.usage.requests == 1

    asyncio.run(scenario())


def test_batch_size_limit_holds_for_partial_and_single_text_batches() -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, max_batch_size=2, coalesce_ms=0)

        result = await model.embed(("one", "two", "three", "four", "five"))

        assert [len(call) for call in base.calls] == [2, 2, 1]
        assert sorted(text for call in base.calls for text in call) == ["five", "four", "one", "three", "two"]
        assert result.usage.requests == 3

        single = RecordingEmbedding()
        strict = CoalescingEmbeddingModel(single, max_batch_size=1, coalesce_ms=0)
        await strict.embed(("solo", "duo"))
        assert single.calls == [("solo",), ("duo",)]

    asyncio.run(scenario())


def test_late_caller_joins_a_request_that_is_already_running() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0, cache_size=4)

        first = asyncio.create_task(model.embed(("shared",)))
        await base.wait_for_call(0)

        late = asyncio.create_task(model.embed(("shared", "extra")))
        await base.wait_for_call(1)
        base.release(0)
        base.release(1)

        assert (await first).vectors == ((6.0,),)
        assert (await late).vectors == ((6.0,), (5.0,))
        assert base.calls == [("shared",), ("extra",)]

    asyncio.run(scenario())


def test_cancelled_waiter_keeps_the_shared_request_alive() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)

        cancelled = asyncio.create_task(model.embed(("shared",)))
        survivor = asyncio.create_task(model.embed(("shared",)))
        await base.wait_for_call(0)

        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled

        base.release(0)

        assert (await survivor).vectors == ((6.0,),)
        assert base.calls == [("shared",)]
        assert base.cancelled is False

    asyncio.run(scenario())


def test_partial_failure_only_reaches_the_callers_that_need_that_batch() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, max_batch_size=1, coalesce_ms=0)

        failing = asyncio.create_task(model.embed(("bad",)))
        healthy = asyncio.create_task(model.embed(("good",)))
        await base.wait_for_call(0)
        await base.wait_for_call(1)

        base.fail(0, RuntimeError("provider refused bad"))
        base.release(0)
        base.release(1)

        with pytest.raises(RuntimeError):
            await failing
        assert (await healthy).vectors == ((4.0,),)
        assert base.calls == [("bad",), ("good",)]

    asyncio.run(scenario())


def test_failed_batch_is_not_cached_and_a_retry_succeeds() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)

        first = asyncio.create_task(model.embed(("retry",)))
        await base.wait_for_call(0)
        base.fail(0, RuntimeError("temporary"))
        base.release(0)
        with pytest.raises(RuntimeError):
            await first

        retry = asyncio.create_task(model.embed(("retry",)))
        await base.wait_for_call(1)
        base.release(1)

        assert base.calls == [("retry",), ("retry",)]
        assert (await retry).vectors == ((5.0,),)

    asyncio.run(scenario())


def test_lru_cache_refreshes_on_access_and_evicts_the_least_recent_text() -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0, cache_size=2)

        await model.embed(("alpha",))
        await model.embed(("beta",))
        await model.embed(("alpha",))
        await model.embed(("gamma",))
        await model.embed(("beta",))

        assert base.calls == [("alpha",), ("beta",), ("gamma",), ("beta",)]

    asyncio.run(scenario())


def test_disabled_cache_still_shares_a_running_request() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0, cache_size=0)

        first = asyncio.create_task(model.embed(("shared",)))
        second = asyncio.create_task(model.embed(("shared",)))
        await base.wait_for_call(0)

        base.release(0)

        assert (await first).vectors == ((6.0,),)
        assert (await second).vectors == ((6.0,),)
        assert base.calls == [("shared",)]

        third = asyncio.create_task(model.embed(("shared",)))
        await base.wait_for_call(1)
        base.release(1)

        assert base.calls == [("shared",), ("shared",)]
        assert (await third).vectors == ((6.0,),)

    asyncio.run(scenario())


def test_usage_counts_a_shared_batch_once_per_caller_and_charges_no_cache_hit() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, max_batch_size=1, coalesce_ms=0)

        first = asyncio.create_task(model.embed(("alpha", "beta")))
        second = asyncio.create_task(model.embed(("beta", "gamma")))
        await base.wait_for_call(0)
        await base.wait_for_call(1)
        await base.wait_for_call(2)
        for index in range(3):
            base.release(index)

        first_result = await first
        second_result = await second

        assert first_result.usage.requests == 2
        assert first_result.usage.input_tokens == 10
        assert second_result.usage.requests == 2
        assert second_result.usage.input_tokens == 10

        cached = await model.embed(("alpha",))
        assert cached.usage.requests == 0
        assert cached.usage.input_tokens in (None, 0)

    asyncio.run(scenario())


def test_provider_vector_count_mismatch_raises_value_error() -> None:
    class ShortEmbedding(RecordingEmbedding):
        async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
            self.calls.append(tuple(texts))
            return EmbeddingResult(vectors=())

    async def scenario() -> None:
        base = ShortEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)

        with pytest.raises(ValueError):
            await model.embed(("broken",))

        assert base.calls == [("broken",)]

    asyncio.run(scenario())


def test_batches_may_finish_out_of_order_without_mixing_their_vectors() -> None:
    async def scenario() -> None:
        base = GatedEmbedding()
        model = CoalescingEmbeddingModel(base, max_batch_size=1, coalesce_ms=0)

        first = asyncio.create_task(model.embed(("alpha",)))
        second = asyncio.create_task(model.embed(("beta",)))
        await base.wait_for_call(0)
        await base.wait_for_call(1)

        base.release(1)
        base.release(0)

        assert (await first).vectors == ((5.0,),)
        assert (await second).vectors == ((4.0,),)

    asyncio.run(scenario())


def test_zero_coalesce_window_merges_callers_that_overlap() -> None:
    async def scenario() -> None:
        base = RecordingEmbedding()
        model = CoalescingEmbeddingModel(base, max_batch_size=8, coalesce_ms=0)

        results = await asyncio.gather(
            model.embed(("alpha", "beta")),
            model.embed(("beta", "gamma")),
        )

        assert base.calls == [("alpha", "beta", "gamma")]
        assert results[0].vectors == ((5.0, 1.0), (4.0, 1.0))
        assert results[1].vectors == ((4.0, 1.0), (5.0, 1.0))

    asyncio.run(scenario())


def test_one_model_serves_two_event_loops() -> None:
    base = RecordingEmbedding()
    model = CoalescingEmbeddingModel(base, coalesce_ms=0)

    async def first_run() -> None:
        result = await model.embed(("alpha",))
        assert result.vectors == ((5.0, 1.0),)

    async def second_run() -> None:
        cached = await model.embed(("alpha",))
        fresh = await model.embed(("beta",))
        assert cached.vectors == ((5.0, 1.0),)
        assert fresh.vectors == ((4.0, 1.0),)

    asyncio.run(first_run())
    asyncio.run(second_run())

    assert base.calls == [("alpha",), ("beta",)]


def test_native_search_reuses_cached_vectors_without_a_provider_request(tmp_path: Path) -> None:
    class CountingEmbedding:
        profile = EmbeddingProfile(profile_id="coalescing-native-cache", model="local", dimension=2)

        def __init__(self) -> None:
            self.calls: list[tuple[str, ...]] = []

        async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
            ordered = tuple(texts)
            self.calls.append(ordered)
            return EmbeddingResult(
                vectors=tuple((1.0, 0.0) if "alpha" in text.lower() else (0.0, 1.0) for text in ordered)
            )

    async def scenario() -> None:
        base = CountingEmbedding()
        model = CoalescingEmbeddingModel(base, coalesce_ms=0)
        config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'cache.db'}"))
        async with open_builtin_contexts(config, embedding_model=model) as contexts:
            service = (await contexts.get("scope-direct")).artifacts.memory
            memory = await service.remember(
                memory=None,
                entries=(
                    MemoryEntryInput(kind="fact", text="Alpha launch decision."),
                    MemoryEntryInput(kind="fact", text="Beta operational note."),
                ),
                mode="append",
            )
            assert memory is not None
            assert len(base.calls) == 1
            assert set(base.calls[0]) == {"Alpha launch decision.", "Beta operational note."}

            hit = await service.search("Alpha launch decision.", memories=(memory,), limit=1, mode="vector")

            assert hit.hits[0].text == "Alpha launch decision."
            assert len(base.calls) == 1

    asyncio.run(scenario())


def test_native_memory_keeps_scopes_isolated_and_searchable(tmp_path: Path) -> None:
    class SemanticEmbedding:
        profile = EmbeddingProfile(profile_id="coalescing-native", model="local", dimension=2)

        async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
            return EmbeddingResult(
                vectors=tuple((1.0, 0.0) if "alpha" in text.lower() else (0.0, 1.0) for text in texts)
            )

    async def scenario() -> None:
        model = CoalescingEmbeddingModel(SemanticEmbedding(), coalesce_ms=0)
        config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'scopes.db'}"))
        async with open_builtin_contexts(config, embedding_model=model) as contexts:
            first = (await contexts.get("scope-alpha")).artifacts.memory
            second = (await contexts.get("scope-beta")).artifacts.memory

            alpha_memory = await first.remember(
                memory=None,
                entries=(MemoryEntryInput(kind="fact", text="Alpha launch decision."),),
                mode="append",
            )
            beta_memory = await second.remember(
                memory=None,
                entries=(MemoryEntryInput(kind="fact", text="Beta operational note."),),
                mode="append",
            )

            assert alpha_memory is not None
            assert beta_memory is not None

            alpha_hit = await first.search("alpha", memories=(alpha_memory,), limit=1, mode="vector")
            beta_hit = await second.search("beta", memories=(beta_memory,), limit=1, mode="vector")

            assert alpha_hit.hits[0].text == "Alpha launch decision."
            assert beta_hit.hits[0].text == "Beta operational note."

    asyncio.run(scenario())
