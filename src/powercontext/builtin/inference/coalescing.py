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

"""Cross-call embedding request coalescing and bounded vector reuse.

Concurrent callers that need the same text share one provider request, and
successful vectors are reused from a bounded LRU cache. Every caller keeps its
own input order, its own duplicate positions, and its own usage accounting.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

from powercontext.builtin.inference.models import EmbeddingResult, EmbeddingVector, InferenceUsage
from powercontext.builtin.inference.protocols import EmbeddingModel, QueryEmbeddingModel, embed_query

if TYPE_CHECKING:
    from powercontext.builtin.artifacts.memory.models import EmbeddingProfile

_DOCUMENT_KIND = "document"
_QUERY_KIND = "query"


class _Pending:
    """One text whose provider result is still outstanding."""

    __slots__ = ("batch", "future", "kind", "text")

    def __init__(self, text: str, kind: str) -> None:
        self.text = text
        self.kind = kind
        self.future: asyncio.Future[EmbeddingVector] = asyncio.get_running_loop().create_future()
        self.batch: _Batch | None = None
        self.future.add_done_callback(_settle_outcome)


class _Batch:
    """One provider request shared by every caller that needs its texts."""

    __slots__ = ("kind", "pending", "usage")

    def __init__(self, kind: str, pending: Sequence[_Pending]) -> None:
        self.kind = kind
        self.pending = tuple(pending)
        self.usage: InferenceUsage | None = None


class CoalescingEmbeddingModel:
    """Share provider work across concurrent calls and reuse successful vectors.

    The wrapper deduplicates the texts of one call, merges the texts of calls
    that overlap in time, and lets a late caller join a request that is already
    running. Provider requests never carry more than ``max_batch_size`` distinct
    texts, and every caller receives its vectors in its own input order.
    """

    def __init__(
        self,
        model: EmbeddingModel,
        *,
        max_batch_size: int = 64,
        coalesce_ms: float = 5.0,
        cache_size: int = 1024,
    ) -> None:
        if isinstance(max_batch_size, bool) or not isinstance(max_batch_size, int) or max_batch_size < 1:
            raise ValueError("max_batch_size must be a positive integer")  # noqa: TRY003
        if isinstance(cache_size, bool) or not isinstance(cache_size, int) or cache_size < 0:
            raise ValueError("cache_size must be a non-negative integer")  # noqa: TRY003
        if isinstance(coalesce_ms, bool) or not isinstance(coalesce_ms, (int, float)):
            raise TypeError("coalesce_ms must be a number")  # noqa: TRY003
        self._model = model
        self._max_batch_size = max_batch_size
        self._coalesce_seconds = max(float(coalesce_ms), 0.0) / 1000.0
        self._cache_size = cache_size
        self._query_distinct = isinstance(model, QueryEmbeddingModel)
        self._cache: dict[str, OrderedDict[str, EmbeddingVector]] = {
            _DOCUMENT_KIND: OrderedDict(),
            _QUERY_KIND: OrderedDict(),
        }
        self._inflight: dict[tuple[str, str], _Pending] = {}
        self._queued: dict[str, OrderedDict[str, _Pending]] = {
            _DOCUMENT_KIND: OrderedDict(),
            _QUERY_KIND: OrderedDict(),
        }
        self._scheduler: asyncio.Task[None] | None = None
        self._signal: asyncio.Future[None] | None = None
        self._batches: set[asyncio.Task[None]] = set()
        self._closed = False

    async def aclose(self) -> None:
        """Drain accepted provider work and stop the loop-local scheduler."""
        self._closed = True
        scheduler = self._scheduler
        if scheduler is not None and not scheduler.done():
            scheduler.cancel()
            await asyncio.gather(scheduler, return_exceptions=True)
        self._dispatch_queued()
        while self._batches:
            await asyncio.gather(*tuple(self._batches), return_exceptions=True)

    @property
    def profile(self) -> EmbeddingProfile:
        """Expose the wrapped model's embedding profile."""

        return self._model.profile

    async def embed(self, texts: tuple[str, ...]) -> EmbeddingResult:
        """Embed ordered texts, sharing provider work with overlapping calls."""

        return await self._embed(texts, kind=_DOCUMENT_KIND)

    async def embed_query(self, texts: tuple[str, ...]) -> EmbeddingResult:
        """Embed retrieval queries with the provider's query semantics when it has them."""

        kind = _QUERY_KIND if self._query_distinct else _DOCUMENT_KIND
        return await self._embed(texts, kind=kind)

    async def _embed(self, texts: tuple[str, ...], *, kind: str) -> EmbeddingResult:
        if self._closed:
            raise RuntimeError("embedding model is closed")  # noqa: TRY003
        ordered = tuple(texts)
        if not ordered:
            return EmbeddingResult(vectors=(), usage=InferenceUsage(requests=0))

        cache = self._cache[kind]
        vectors: dict[str, EmbeddingVector] = {}
        waiting: list[_Pending] = []
        loop = asyncio.get_running_loop()
        for text in dict.fromkeys(ordered):
            cached = cache.get(text)
            if cached is not None:
                cache.move_to_end(text)
                vectors[text] = cached
                continue
            pending = self._inflight.get((kind, text))
            if pending is not None and pending.future.get_loop() is not loop:
                self._drop(pending)
                pending = None
            if pending is None:
                pending = _Pending(text, kind)
                self._inflight[(kind, text)] = pending
                self._queued[kind][text] = pending
                self._ensure_scheduler()
            waiting.append(pending)

        if waiting:
            outcomes = await asyncio.gather(
                *(asyncio.shield(pending.future) for pending in waiting),
                return_exceptions=True,
            )
            for pending, outcome in zip(waiting, outcomes, strict=True):
                if isinstance(outcome, BaseException):
                    raise outcome
                vectors[pending.text] = outcome

        return EmbeddingResult(
            vectors=tuple(vectors[text] for text in ordered),
            usage=self._usage_for(waiting),
        )

    def _ensure_scheduler(self) -> None:
        """Keep one scheduler running so queued texts reach the provider."""

        loop = asyncio.get_running_loop()
        if self._scheduler is None or self._scheduler.done() or self._scheduler.get_loop() is not loop:
            self._scheduler = asyncio.create_task(self._schedule_batches())
        self._notify_work()

    def _notify_work(self) -> None:
        """Wake the scheduler when it waits for queued work."""

        signal = self._signal
        if signal is not None and not signal.done():
            signal.set_result(None)

    def _work_signal(self) -> asyncio.Future[None]:
        """Return the loop-local future the scheduler waits on."""

        loop = asyncio.get_running_loop()
        signal = self._signal
        if signal is None or signal.done() or signal.get_loop() is not loop:
            signal = loop.create_future()
            self._signal = signal
        return signal

    async def _schedule_batches(self) -> None:
        while True:
            if not self._has_queued():
                await self._work_signal()
                continue
            await asyncio.sleep(self._coalesce_seconds)
            self._dispatch_queued()

    def _has_queued(self) -> bool:
        return any(self._queued[kind] for kind in self._queued)

    def _dispatch_queued(self) -> None:
        for kind in tuple(self._queued):
            queued = self._queued[kind]
            if not queued:
                continue
            items = list(queued.values())
            queued.clear()
            for start in range(0, len(items), self._max_batch_size):
                self._dispatch_batch(kind, items[start : start + self._max_batch_size])

    def _dispatch_batch(self, kind: str, items: Sequence[_Pending]) -> None:
        batch = _Batch(kind, items)
        for item in items:
            item.batch = batch
        task = asyncio.create_task(self._run_batch(batch))
        self._batches.add(task)
        task.add_done_callback(self._batches.discard)

    async def _run_batch(self, batch: _Batch) -> None:
        texts = tuple(item.text for item in batch.pending)
        try:
            result = await self._call_provider(batch.kind, texts)
            # Validate the complete response before publishing vectors or caching them.
            validated = EmbeddingResult(vectors=tuple(result.vectors), usage=result.usage)
            vectors = validated.vectors
            if len(vectors) != len(texts):
                raise ValueError(  # noqa: TRY003, TRY301
                    f"embedding provider returned {len(vectors)} vectors for {len(texts)} texts"
                )
            batch.usage = validated.usage
            self._store(batch.kind, texts, vectors)
            for item, vector in zip(batch.pending, vectors, strict=True):
                if not item.future.done():
                    item.future.set_result(vector)
        except asyncio.CancelledError:
            for item in batch.pending:
                item.future.cancel()
            raise
        except Exception as error:
            self._fail(batch, error)
        finally:
            self._release(batch)

    async def _call_provider(self, kind: str, texts: tuple[str, ...]) -> EmbeddingResult:
        if kind == _QUERY_KIND:
            return await embed_query(self._model, texts)
        return await self._model.embed(texts)

    def _fail(self, batch: _Batch, error: Exception) -> None:
        """Fail only the callers that depend on this batch and keep nothing cached."""

        for item in batch.pending:
            self._cache[batch.kind].pop(item.text, None)
            if not item.future.done():
                item.future.set_exception(error)

    def _release(self, batch: _Batch) -> None:
        """Drop finished texts so a later call may retry them."""

        for item in batch.pending:
            self._drop(item)

    def _drop(self, item: _Pending) -> None:
        """Forget one text that is no longer owned by a running request."""

        key = (item.kind, item.text)
        if self._inflight.get(key) is item:
            del self._inflight[key]
        queued = self._queued[item.kind]
        if queued.get(item.text) is item:
            del queued[item.text]

    def _store(self, kind: str, texts: tuple[str, ...], vectors: tuple[EmbeddingVector, ...]) -> None:
        """Cache successful vectors in a bounded LRU cache."""

        if self._cache_size == 0:
            return
        cache = self._cache[kind]
        for text, vector in zip(texts, vectors, strict=True):
            cache[text] = vector
            cache.move_to_end(text)
        while len(cache) > self._cache_size:
            cache.popitem(last=False)

    def _usage_for(self, waiting: Sequence[_Pending]) -> InferenceUsage:
        """Sum the usage of the distinct batches this call waited for."""

        batches: list[_Batch] = []
        usages: list[InferenceUsage] = []
        for item in waiting:
            batch = item.batch
            if batch is None:
                continue
            usage = batch.usage
            if usage is None:
                continue
            if any(known is batch for known in batches):
                continue
            batches.append(batch)
            usages.append(usage)
        if not usages:
            return InferenceUsage(requests=0)
        return InferenceUsage(
            requests=sum(usage.requests for usage in usages),
            input_tokens=_sum_tokens(usage.input_tokens for usage in usages),
            output_tokens=_sum_tokens(usage.output_tokens for usage in usages),
        )


def _sum_tokens(values: Iterable[int | None]) -> int | None:
    """Return a total only when every batch reported its token count."""

    reported = tuple(values)
    if not reported or any(value is None for value in reported):
        return None
    return sum(value for value in reported if value is not None)


def _settle_outcome(future: asyncio.Future[EmbeddingVector]) -> None:
    """Mark a settled provider outcome as retrieved so asyncio stays quiet."""

    if not future.cancelled():
        future.exception()


__all__ = ["CoalescingEmbeddingModel"]
