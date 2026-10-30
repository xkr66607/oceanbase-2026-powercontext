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

"""Behavior tests for PowerContext Memory reranking."""

from __future__ import annotations

import asyncio
import json

import httpx

from powercontext.artifacts import ArtifactRef
from powercontext.builtin.artifacts.memory import (
    LLMMemoryReranker,
    MemoryEntryInput,
    MemoryHit,
    MemoryRerankCandidate,
    MemoryRerankInput,
    MemoryRerankOutput,
)
from powercontext.builtin.artifacts.memory.http_reranker import HTTPMemoryReranker
from powercontext.builtin.inference import GenerationResult, InferenceUsage
from powercontext.builtin.runtime import BuiltinConfig, open_builtin_contexts
from powercontext.builtin.runtime.config import RuntimeConfig


class _RecordingGenerator:
    def __init__(self, selected_ranks: tuple[int, ...]) -> None:
        self._selected_ranks = selected_ranks
        self.inputs: list[MemoryRerankInput] = []

    async def generate(self, value: MemoryRerankInput, /) -> GenerationResult[MemoryRerankOutput]:
        self.inputs.append(value)
        return GenerationResult(
            output=MemoryRerankOutput(selected_ranks=self._selected_ranks),
            usage=InferenceUsage(requests=1, input_tokens=30, output_tokens=5),
        )


def _hit(rank: int) -> MemoryHit:
    return MemoryHit(
        memory_ref=ArtifactRef(family="memory", artifact_id="memory", revision=1),
        entry_id=f"entry-{rank}",
        entry_version_id=f"entry-{rank}-v1",
        text=f"Candidate {rank}",
        score=1 / rank,
        matched_by=("fts",),
    )


def test_llm_reranker_preserves_identity_and_normalizes_selected_ranks() -> None:
    async def scenario() -> None:
        generator = _RecordingGenerator((3, 3, 99, 1))
        reranker = LLMMemoryReranker(generator)
        candidates = tuple(_hit(rank) for rank in range(1, 5))

        decision = await reranker.rerank("Which candidate matters?", candidates, 2)

        assert decision.selected_ranks == (3, 1)
        assert decision.discarded_rank_count == 2
        assert decision.used_fallback is False
        assert decision.usage.requests == 1
        assert generator.inputs == [
            MemoryRerankInput(
                query="Which candidate matters?",
                max_results=2,
                candidates=tuple(MemoryRerankCandidate(rank=rank, text=f"Candidate {rank}") for rank in range(1, 5)),
            )
        ]

    asyncio.run(scenario())


def test_llm_reranker_falls_back_to_coarse_order_when_no_rank_is_valid() -> None:
    async def scenario() -> None:
        reranker = LLMMemoryReranker(_RecordingGenerator((0, 8, 8)))

        decision = await reranker.rerank("query", tuple(_hit(rank) for rank in range(1, 4)), 2)

        assert decision.selected_ranks == (1, 2)
        assert decision.discarded_rank_count == 3
        assert decision.used_fallback is True

    asyncio.run(scenario())


def test_http_reranker_keeps_entry_identity_and_leaves_the_memory_artifact_untouched() -> None:
    sent: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        return httpx.Response(
            200,
            json={"scores": [{"rank": item["rank"], "score": float(item["rank"])} for item in body["candidates"]]},
        )

    async def scenario() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reranker = HTTPMemoryReranker("https://reranker.invalid/score", client=client, batch_size=2)
            config = BuiltinConfig(runtime=RuntimeConfig(memory_rerank_candidate_limit=4))
            async with open_builtin_contexts(config, memory_reranker=reranker) as contexts:
                service = (await contexts.get("http-rerank-native")).artifacts.memory
                memory = await service.remember(
                    memory=None,
                    entries=(
                        MemoryEntryInput(kind="fact", text="Project alpha fact."),
                        MemoryEntryInput(kind="fact", text="Project beta fact."),
                        MemoryEntryInput(kind="fact", text="Project gamma fact."),
                    ),
                    mode="append",
                )
                assert memory is not None
                revision_before = memory.revision
                manifest_before = memory.content.manifest.entries
                versions = {version.entry_version_id: version for version in await service.entries(memory)}

                result = await service.search("project", memories=(memory,), limit=2, mode="fts")

                assert result.rerank is not None
                assert result.rerank.policy_id == "http-cross-encoder-v1"
                assert result.rerank.usage.requests == len(sent)
                assert result.rerank.usage.requests == 2
                assert result.rerank.used_fallback is False
                assert result.rerank.discarded_rank_count == 0

                # The selected hits are the original candidates, only reordered.
                assert tuple(result.hits) == tuple(
                    result.rerank.candidate_hits[rank - 1] for rank in result.rerank.selected_ranks
                )
                assert result.rerank.selected_ranks == (3, 2)
                for hit in result.hits:
                    assert hit.entry_id
                    assert hit.entry_version_id in versions
                    assert hit.text == versions[hit.entry_version_id].text

                # The Memory artifact itself is untouched by the reranked search.
                reloaded = await service.head(memory.artifact_id)
                assert reloaded.revision == revision_before
                assert reloaded.content.manifest.entries == manifest_before
                assert reloaded.content == memory.content

    asyncio.run(scenario())
