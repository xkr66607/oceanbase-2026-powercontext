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

"""Native integration of the incremental Context Pack transfer."""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass

import pytest

from powercontext.builtin.artifacts.memory import MemoryCandidateRequest, MemoryEntryInput
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.runtime import (
    BuiltinConfig,
    CaptureSource,
    PrepareContextRequest,
    open_builtin_runtime,
)
from powercontext.builtin.runtime.context_pack import (
    ContextPack,
    ContextPackDelta,
    apply_context_pack_delta,
)
from powercontext.builtin.scope import ScopeDraft
from powercontext.builtin.sources import ContentSource

MEETING_TURNS = (
    "Project Manager: What are your experiences with the remote control ? We had the amplifier and a screen set up",
    "Project Manager: That was quite good , you did not have six remote controls sitting in front of you .",
    "Engineer: The remote control firmware is unreliable when the amplifier reports a late handshake .",
    "Engineer: We should measure the latency between the remote control and the amplifier .",
    "Product Manager: The screen shows a menu that the customer cannot read from three metres away .",
    "Engineer: The camera drops frames whenever the amplifier mixes two video sources .",
    "Product Manager: Can the customer rename a remote control from the interface without a support call ?",
    "Engineer: The projector firmware shipped last night , so the amplifier handshake is better today .",
)

QUERIES = ("remote control", "amplifier", "screen")


class _CandidatePipeline:
    async def extract(self, request: MemoryCandidateRequest, /) -> tuple[MemoryEntryInput, ...]:
        return tuple(
            MemoryEntryInput(kind="conversation-turn", text=source.content, sources=(source,))
            for source in request.sources
            if isinstance(source, ContentSource)
        )


@dataclass(frozen=True)
class _Turn:
    index: int
    text: str


async def _open_scope(runtime, turns: list[_Turn]) -> tuple[object, object, object, object]:
    scope = await runtime.scopes.create(
        ScopeDraft(
            title="Incremental pack",
            summary="Runtime integration",
            idempotency_key="context-02-incremental-pack-runtime",
        )
    )
    sources = runtime.sources.for_scope(scope.scope_id)
    memory = runtime.memory.for_scope(scope.scope_id)
    context = runtime.context.for_scope(scope.scope_id)
    for turn in turns:
        await sources.capture(CaptureSource(source_id=f"turn-{turn.index}", content=turn.text, metadata={}))
    while (await memory.flush()).processed:
        pass
    return scope, sources, memory, context


@pytest.mark.asyncio
async def test_prepare_incremental_returns_a_full_pack_then_a_delta(tmp_path) -> None:
    config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'runtime.db'}"))
    async with open_builtin_runtime(config, candidate_pipeline=_CandidatePipeline()) as runtime:
        scope, sources, memory, context = await _open_scope(
            runtime, [_Turn(index=index, text=text) for index, text in enumerate(MEETING_TURNS[:4])]
        )
        request = PrepareContextRequest(query=QUERIES[0], max_bytes=4096)

        first = await context.prepare_incremental(request)

        assert isinstance(first, ContextPack)
        assert first.items
        first_body = b"".join(first.items).decode("utf-8")
        assert first_body == (await context.prepare(request)).content

        await sources.capture(CaptureSource(source_id="turn-4", content=MEETING_TURNS[4], metadata={}))
        while (await memory.flush()).processed:
            pass

        second = await context.prepare_incremental(request, base_pack=first)

        assert isinstance(second, ContextPackDelta)
        expected = await context.prepare(request)
        rebuilt = apply_context_pack_delta(
            ContextPack.from_bytes(first.to_bytes()),
            ContextPackDelta.from_bytes(second.to_bytes()),
        )
        assert b"".join(rebuilt.items).decode("utf-8") == expected.content
        assert expected.content != first_body
        assert len(second.to_bytes()) == second.byte_count

        # A different query is a different target, and it still rebuilds.
        switched = await context.prepare_incremental(
            PrepareContextRequest(query=QUERIES[1], max_bytes=4096),
            base_pack=ContextPack.from_bytes(first.to_bytes()),
        )
        assert isinstance(switched, ContextPackDelta)
        switched_expected = await context.prepare(PrepareContextRequest(query=QUERIES[1], max_bytes=4096))
        switched_rebuilt = apply_context_pack_delta(
            ContextPack.from_bytes(first.to_bytes()),
            ContextPackDelta.from_bytes(switched.to_bytes()),
        )
        assert b"".join(switched_rebuilt.items).decode("utf-8") == switched_expected.content

        del scope, memory


@pytest.mark.asyncio
async def test_prepare_incremental_reports_an_empty_context_as_an_empty_pack(tmp_path) -> None:
    config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'runtime.db'}"))
    async with open_builtin_runtime(config, candidate_pipeline=_CandidatePipeline()) as runtime:
        scope = await runtime.scopes.create(
            ScopeDraft(title="Empty", summary="Empty scope", idempotency_key="context-02-empty-pack")
        )
        context = runtime.context.for_scope(scope.scope_id)

        pack = await context.prepare_incremental(PrepareContextRequest(query="remote control", max_bytes=4096))

        assert isinstance(pack, ContextPack)
        assert pack.items == ()
        assert b"".join(pack.items) == b""
        assert ContextPack.from_bytes(pack.to_bytes()) == pack


@pytest.mark.asyncio
async def test_a_forty_round_transfer_reuses_the_prefix_it_can(tmp_path, capsys) -> None:
    """Measure one transfer sequence and report its cost.

    The sequence starts from eight meeting turns and runs forty rounds. Appends
    and query switches happen at controlled moments, which is the shape a
    client-driven transfer protocol takes: most rounds continue the same
    context, and only a few change it.
    """

    config = BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'runtime.db'}"))
    turns = [_Turn(index=index, text=text) for index, text in enumerate(MEETING_TURNS)]
    raw_full_bytes = 0
    incremental_bytes = 0
    full_pack_bytes = 0
    gzip_bytes = 0
    contexts: set[str] = set()
    base: ContextPack | None = None

    async with open_builtin_runtime(config, candidate_pipeline=_CandidatePipeline()) as runtime:
        scope, sources, memory, context = await _open_scope(runtime, turns[:8])
        for round_index in range(40):
            if round_index and round_index % 10 == 0:
                extra = _Turn(
                    index=8 + round_index // 10 - 1, text=f"Engineer: Follow up {round_index} on the screen latency ."
                )
                await sources.capture(CaptureSource(source_id=f"turn-{extra.index}", content=extra.text, metadata={}))
                while (await memory.flush()).processed:
                    pass
            request = PrepareContextRequest(query=QUERIES[(round_index // 10) % len(QUERIES)], max_bytes=4096)
            result = await context.prepare_incremental(request, base_pack=base)
            prepared = await context.prepare(request)
            body = (prepared.content or "").encode("utf-8")

            raw_full_bytes += len(body)
            contexts.add(prepared.content or "")
            full_pack_bytes += len(ContextPack.from_content(prepared.content).to_bytes())
            gzip_bytes += len(gzip.compress(body, compresslevel=9, mtime=0))

            if isinstance(result, ContextPack):
                incremental_bytes += len(result.to_bytes())
                base = result
            else:
                incremental_bytes += len(result.to_bytes())
                restored = apply_context_pack_delta(
                    ContextPack.from_bytes(base.to_bytes()),
                    ContextPackDelta.from_bytes(result.to_bytes()),
                )
                assert b"".join(restored.items).decode("utf-8") == prepared.content
                base = restored
        del scope, sources, memory

    savings = 1 - incremental_bytes / raw_full_bytes
    report = {
        "rounds": 40,
        "distinct_contexts": len(contexts),
        "raw_full_bytes": raw_full_bytes,
        "incremental_bytes": incremental_bytes,
        "savings_vs_raw": savings,
        "full_pack_bytes": full_pack_bytes,
        "gzip_bytes": gzip_bytes,
    }
    with capsys.disabled():
        print(json.dumps(report, indent=2))

    assert len(contexts) >= 4
    assert raw_full_bytes > 0
    assert savings >= 0.45
