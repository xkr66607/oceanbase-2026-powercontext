from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from powercontext.artifacts import ArtifactRef
from powercontext.builtin.artifacts.memory.http_reranker import HTTPMemoryReranker
from powercontext.builtin.artifacts.memory.models import MemoryHit


def _hit(rank: int) -> MemoryHit:
    return MemoryHit(
        memory_ref=ArtifactRef(family="memory", artifact_id="test-memory", revision=1),
        entry_id=f"entry-{rank}",
        entry_version_id=f"version-{rank}",
        text=f"candidate text {rank}",
        score=1.0 / rank,
        matched_by=("fts",),
    )


def test_batches_keep_global_ranks_and_use_one_global_stable_sort() -> None:
    seen: list[dict[str, Any]] = []
    score_by_rank = {1: 0.4, 2: 0.9, 3: 0.9, 4: 0.95, 5: 0.1, 6: 0.6, 7: 0.9, 8: 0.2}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        scores = [{"rank": item["rank"], "score": score_by_rank[item["rank"]]} for item in reversed(body["candidates"])]
        return httpx.Response(200, json={"scores": scores})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=3)
            decision = await reranker.rerank("query text", tuple(_hit(i) for i in range(1, 9)), 4)

        assert decision.selected_ranks == (4, 2, 3, 7)
        assert decision.usage.requests == 3
        assert len(seen) == 3
        sent = [item for request in seen for item in request["candidates"]]
        assert [item["rank"] for item in sent] == list(range(1, 9))
        assert [item["text"] for item in sent] == [_hit(i).text for i in range(1, 9)]
        assert all(request["query"] == "query text" for request in seen)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "body",
    [
        {"scores": [{"rank": 2, "score": 0.5}]},
        {"scores": [{"rank": 1, "score": 0.5}, {"rank": 1, "score": 0.4}]},
        {"scores": [{"rank": True, "score": 0.5}]},
        {"scores": [{"rank": 1, "score": True}]},
        {"scores": [{"rank": 1, "score": "0.5"}]},
        {"scores": [{"rank": 1, "score": float("nan")}]},
        {"scores": [{"rank": 1, "score": float("inf")}]},
        {"scores": [{"rank": 1, "score": float("-inf")}]},
        {"scores": [{"rank": 1.0, "score": 0.5}]},
        {"scores": [{"rank": "1", "score": 0.5}]},
        {"scores": [{"rank": 1}]},
        {"scores": [{"score": 0.5}]},
        {"scores": [None]},
        {"scores": None},
        {"scores": [{"rank": 1, "score": 0.5, "extra": True}]},
        {"scores": [{"rank": 1, "score": 0.5}], "extra": True},
    ],
)
def test_rejects_invalid_score_payloads(body: dict[str, object]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=json.dumps(body).encode())

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            with pytest.raises(ValueError):
                await reranker.rerank("q", (_hit(1),), 1)

    asyncio.run(scenario())


def test_large_integer_scores_keep_exact_order() -> None:
    score_by_rank = {1: 2**60, 2: 2**60 + 1}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "scores": [{"rank": item["rank"], "score": score_by_rank[item["rank"]]} for item in body["candidates"]]
            },
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            decision = await reranker.rerank("q", (_hit(1), _hit(2)), 1)

        assert decision.selected_ranks == (2,)
        assert decision.usage.requests == 1

    asyncio.run(scenario())


def test_rejects_invalid_json_and_preserves_http_status_errors() -> None:
    async def invalid_json() -> None:
        transport = httpx.MockTransport(lambda _request: httpx.Response(200, content=b"{"))
        async with httpx.AsyncClient(transport=transport) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            with pytest.raises(ValueError, match="valid JSON"):
                await reranker.rerank("q", (_hit(1),), 1)

    async def http_error() -> None:
        transport = httpx.MockTransport(lambda _request: httpx.Response(503, text="unavailable"))
        async with httpx.AsyncClient(transport=transport) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            with pytest.raises(httpx.HTTPStatusError):
                await reranker.rerank("q", (_hit(1),), 1)

    asyncio.run(invalid_json())
    asyncio.run(http_error())


@pytest.mark.parametrize("batch_size", [0, -1, True])
def test_rejects_invalid_batch_size(batch_size: int) -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient() as client:
            with pytest.raises(ValueError):
                HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=batch_size)

    asyncio.run(scenario())


@pytest.mark.parametrize("limit", [0, 2, True])
def test_rejects_invalid_limit(limit: int) -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient() as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            with pytest.raises(ValueError):
                await reranker.rerank("q", (_hit(1),), limit)

    asyncio.run(scenario())


def test_rejects_duplicate_rank_when_response_length_is_correct() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert len(body["candidates"]) == 2
        return httpx.Response(
            200,
            json={"scores": [{"rank": 1, "score": 0.5}, {"rank": 1, "score": 0.4}]},
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=2)
            with pytest.raises(ValueError, match="duplicate rank"):
                await reranker.rerank("q", (_hit(1), _hit(2)), 1)

    asyncio.run(scenario())


def test_rejects_cross_batch_rank_when_response_length_is_correct() -> None:
    seen: list[list[int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ranks = [item["rank"] for item in body["candidates"]]
        seen.append(ranks)
        if ranks == [1, 2]:
            return httpx.Response(
                200,
                json={"scores": [{"rank": 1, "score": 0.5}, {"rank": 2, "score": 0.4}]},
            )
        return httpx.Response(200, json={"scores": [{"rank": 2, "score": 0.9}]})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=2)
            with pytest.raises(ValueError, match="invalid, foreign, or duplicate rank"):
                await reranker.rerank("q", (_hit(1), _hit(2), _hit(3)), 1)

        assert seen == [[1, 2], [3]]

    asyncio.run(scenario())


def test_default_batch_size_and_policy_id() -> None:
    seen: list[list[int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ranks = [item["rank"] for item in body["candidates"]]
        seen.append(ranks)
        return httpx.Response(
            200,
            json={"scores": [{"rank": rank, "score": rank} for rank in ranks]},
        )

    async def scenario() -> None:
        candidates = tuple(_hit(rank) for rank in range(1, 34))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            assert reranker.batch_size == 32
            assert reranker.policy_id == "http-cross-encoder-v1"
            decision = await reranker.rerank("q", candidates, 2)

        assert seen == [list(range(1, 33)), [33]]
        assert decision.selected_ranks == (33, 32)
        assert decision.usage.requests == 2

    asyncio.run(scenario())


def test_fewer_candidates_than_batch_size_sends_one_request() -> None:
    seen: list[list[int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ranks = [item["rank"] for item in body["candidates"]]
        seen.append(ranks)
        return httpx.Response(200, json={"scores": [{"rank": rank, "score": 0.5} for rank in ranks]})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=8)
            decision = await reranker.rerank("q", tuple(_hit(rank) for rank in range(1, 4)), 2)

        assert seen == [[1, 2, 3]]
        assert decision.selected_ranks == (1, 2)
        assert decision.usage.requests == 1

    asyncio.run(scenario())


def test_candidate_count_equal_to_batch_size_sends_one_request() -> None:
    seen: list[list[int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ranks = [item["rank"] for item in body["candidates"]]
        seen.append(ranks)
        return httpx.Response(200, json={"scores": [{"rank": rank, "score": 0.5} for rank in ranks]})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=7)
            decision = await reranker.rerank("q", tuple(_hit(rank) for rank in range(1, 8)), 7)

        assert seen == [list(range(1, 8))]
        assert decision.selected_ranks == (1, 2, 3, 4, 5, 6, 7)
        assert decision.usage.requests == 1

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("candidate_count", "batch_size", "expected_requests"),
    [
        (1, 7, 1),
        (6, 7, 1),
        (7, 7, 1),
        (8, 7, 2),
        (14, 7, 2),
        (15, 7, 3),
        (173, 7, 25),
    ],
)
def test_request_count_follows_the_batch_ceiling(candidate_count: int, batch_size: int, expected_requests: int) -> None:
    seen: list[list[int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ranks = [item["rank"] for item in body["candidates"]]
        seen.append(ranks)
        return httpx.Response(200, json={"scores": [{"rank": rank, "score": 0.5} for rank in ranks]})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=batch_size)
            decision = await reranker.rerank("q", tuple(_hit(rank) for rank in range(1, candidate_count + 1)), 1)

        assert len(seen) == expected_requests
        assert decision.usage.requests == expected_requests
        assert all(len(ranks) <= batch_size for ranks in seen)
        assert [rank for ranks in seen for rank in ranks] == list(range(1, candidate_count + 1))

    asyncio.run(scenario())


def test_cross_batch_ties_break_on_the_original_global_rank() -> None:
    score_by_rank = {1: 0.1, 2: 0.9, 3: 0.5, 4: 0.9, 5: 0.8, 6: 0.9}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "scores": [{"rank": item["rank"], "score": score_by_rank[item["rank"]]} for item in body["candidates"]]
            },
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=2)
            decision = await reranker.rerank("q", tuple(_hit(rank) for rank in range(1, 7)), 4)

        assert decision.selected_ranks == (2, 4, 6, 5)
        assert decision.usage.requests == 3

    asyncio.run(scenario())


def test_a_failing_later_batch_is_not_swallowed() -> None:
    seen: list[list[int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        ranks = [item["rank"] for item in body["candidates"]]
        seen.append(ranks)
        if ranks == [1, 2]:
            return httpx.Response(200, json={"scores": [{"rank": rank, "score": 0.5} for rank in ranks]})
        return httpx.Response(503, text="unavailable")

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=2)
            with pytest.raises(httpx.HTTPStatusError):
                await reranker.rerank("q", tuple(_hit(rank) for rank in range(1, 6)), 1)

        assert seen == [[1, 2], [3, 4]]

    asyncio.run(scenario())


def test_cancellation_propagates_to_the_caller() -> None:
    started = asyncio.Event()

    async def handler(_request: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            task = asyncio.create_task(reranker.rerank("q", (_hit(1),), 1))
            await started.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_request_body_carries_the_unchanged_candidate_text() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        ranks = [item["rank"] for item in body["candidates"]]
        return httpx.Response(200, json={"scores": [{"rank": rank, "score": 0.5} for rank in ranks]})

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=2)
            await reranker.rerank("query text", tuple(_hit(rank) for rank in range(1, 4)), 2)

    asyncio.run(scenario())

    assert [body["query"] for body in bodies] == ["query text", "query text"]
    assert [item["text"] for body in bodies for item in body["candidates"]] == [_hit(rank).text for rank in range(1, 4)]
    assert all(set(body) == {"query", "candidates"} for body in bodies)


def test_rejects_a_non_string_query() -> None:
    async def scenario() -> None:
        async with httpx.AsyncClient() as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client)
            with pytest.raises(ValueError):
                await reranker.rerank(123, (_hit(1),), 1)  # ty: ignore[invalid-argument-type]

    asyncio.run(scenario())
