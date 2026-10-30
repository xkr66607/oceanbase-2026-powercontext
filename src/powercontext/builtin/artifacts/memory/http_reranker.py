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

"""HTTP score-service adapter for identity-preserving Memory reranking."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

import httpx

from powercontext.builtin.artifacts.memory.models import MemoryHit
from powercontext.builtin.artifacts.memory.reranking import MemoryRerankDecision
from powercontext.builtin.inference import InferenceUsage


class HTTPMemoryReranker:
    """Score bounded candidate batches over HTTP and select from one global pool."""

    def __init__(
        self,
        endpoint: str,
        *,
        client: httpx.AsyncClient,
        batch_size: int = 32,
        policy_id: str = "http-cross-encoder-v1",
    ) -> None:
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")  # noqa: TRY003
        self.endpoint = endpoint
        self._client = client
        self.batch_size = batch_size
        self.policy_id = policy_id

    async def rerank(
        self,
        query: str,
        candidates: tuple[MemoryHit, ...],
        limit: int,
        /,
    ) -> MemoryRerankDecision:
        """Return globally ranked original candidate positions and actual request usage."""
        candidate_count = len(candidates)
        if candidate_count < 1:
            raise ValueError("rerank requires at least one candidate")  # noqa: TRY003
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= candidate_count:
            raise ValueError("limit must be between one and the candidate count")  # noqa: TRY003
        if not isinstance(query, str):
            # The rerank contract reports every invalid parameter as a ValueError.
            raise ValueError("query must be a string")  # noqa: TRY003, TRY004

        batches = _split_batches(candidate_count, self.batch_size)
        scores_by_rank: dict[int, int | float] = {}
        for ranks in batches:
            scores_by_rank.update(await self._score_batch(query, candidates, ranks))

        selected_ranks = tuple(sorted(scores_by_rank, key=lambda rank: (-scores_by_rank[rank], rank))[:limit])
        return MemoryRerankDecision(
            selected_ranks=selected_ranks,
            usage=InferenceUsage(requests=len(batches)),
        )

    async def _score_batch(
        self,
        query: str,
        candidates: tuple[MemoryHit, ...],
        ranks: tuple[int, ...],
    ) -> dict[int, int | float]:
        """Score one batch and return its validated scores keyed by global rank."""
        payload = {
            "query": query,
            "candidates": [{"rank": rank, "text": candidates[rank - 1].text} for rank in ranks],
        }
        response = await self._client.post(self.endpoint, json=payload)
        response.raise_for_status()
        try:
            body = response.json()
        except ValueError as error:
            raise ValueError("reranker response must be valid JSON") from error  # noqa: TRY003
        return _parse_batch_scores(body, set(ranks))


def _split_batches(candidate_count: int, batch_size: int) -> tuple[tuple[int, ...], ...]:
    """Split the global one-based ranks into consecutive batches of at most ``batch_size`` ranks.

    Batches keep the original pool numbering: the first batch owns ranks ``1..batch_size`` and
    every later batch continues where the previous one stopped, so a rank is never renumbered.
    """
    return tuple(
        tuple(range(start + 1, min(start + batch_size, candidate_count) + 1))
        for start in range(0, candidate_count, batch_size)
    )


def _parse_batch_scores(body: Any, expected_ranks: set[int]) -> dict[int, int | float]:
    """Validate one response against exactly the global ranks sent in its request."""
    if not isinstance(body, Mapping) or set(body) != {"scores"}:
        raise ValueError("reranker response must contain only a scores field")  # noqa: TRY003
    scores = body["scores"]
    if not isinstance(scores, list) or len(scores) != len(expected_ranks):
        raise ValueError("reranker scores must cover the requested batch exactly")  # noqa: TRY003

    parsed: dict[int, int | float] = {}
    for item in scores:
        if not isinstance(item, Mapping) or set(item) != {"rank", "score"}:
            raise ValueError("each reranker score must contain only rank and score")  # noqa: TRY003
        rank = item["rank"]
        score = item["score"]
        if type(rank) is not int or rank not in expected_ranks or rank in parsed:
            raise ValueError("reranker scores contain an invalid, foreign, or duplicate rank")  # noqa: TRY003
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise ValueError("reranker score must be a finite number")  # noqa: TRY003, TRY004
        if isinstance(score, float) and not math.isfinite(score):
            raise ValueError("reranker score must be a finite number")  # noqa: TRY003
        parsed[rank] = score

    if parsed.keys() != expected_ranks:
        raise ValueError("reranker scores do not cover the requested batch exactly")  # noqa: TRY003
    return parsed


__all__ = ["HTTPMemoryReranker"]
