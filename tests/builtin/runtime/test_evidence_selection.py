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

from __future__ import annotations

import json
from typing import Any, cast

import pytest
from pydantic import ValidationError

from powercontext.artifacts import ArtifactAddress, ArtifactRef
from powercontext.builtin.artifacts.memory import MemoryCitation, MemoryHit
from powercontext.builtin.runtime import (
    ContextAssembly,
    ContextAssemblySection,
    PrepareContextRequest,
)
from powercontext.builtin.runtime.errors import PreparedContextInvariantError
from powercontext.builtin.runtime.evidence_selection import rank_evidence_spans
from powercontext.builtin.runtime.prepared_context import (
    MemoryEntryAddress,
    PreparedContextBuild,
    PreparedContextBuilder,
    PreparedContextFragment,
    PreparedMemoryCandidates,
)
from powercontext.builtin.runtime.prepared_text import TRUST_POLICY

MEMORY_REF = ArtifactRef(family="memory", artifact_id="memory", revision=3)
SCOPE_ID = "project:evidence"


def _hit(entry_id: str, text: str, *, memory_ref: ArtifactRef = MEMORY_REF) -> MemoryHit:
    return MemoryHit(
        memory_ref=memory_ref,
        entry_id=entry_id,
        entry_version_id=f"{entry_id}-v1",
        text=text,
        score=1.0,
        matched_by=("fts",),
    )


def _candidates(
    *hits: MemoryHit,
    scope_id: str = SCOPE_ID,
    memory_ref: ArtifactRef | None = MEMORY_REF,
) -> PreparedMemoryCandidates:
    return PreparedMemoryCandidates(scope_id=scope_id, memory_ref=memory_ref, hits=tuple(hits))


def _build(
    *,
    query: str,
    max_bytes: int = 1200,
    candidates: tuple[PreparedMemoryCandidates, ...],
    current_scope_id: str | None = SCOPE_ID,
    assembly: ContextAssembly | None = None,
    include_code: bool = False,
) -> PreparedContextBuild:
    if assembly is None:
        request = PrepareContextRequest(
            query=query,
            max_bytes=max_bytes,
            evidence_selection=True,
            include_code=include_code,
        )
    else:
        request = PrepareContextRequest(
            query=query,
            max_bytes=max_bytes,
            evidence_selection=True,
            include_code=include_code,
            assembly=assembly,
        )
    return PreparedContextBuilder().build_scopes_result(
        request=request,
        current_scope_id=current_scope_id,
        memory_candidates=candidates,
    )


def _items(content: str | None) -> list[dict[str, object]]:
    assert content is not None
    decoded = json.loads(content.splitlines()[-2])
    assert decoded["trust"] == "untrusted_history"
    return cast(list[dict[str, object]], decoded["items"])


def _citation_of(fragment: PreparedContextFragment) -> MemoryCitation:
    return MemoryCitation(
        memory_ref=fragment.address.memory.artifact,
        entry_id=fragment.address.entry_id,
        entry_version_id=fragment.address.entry_version_id,
    )


def _assert_literal_fragments(
    build: PreparedContextBuild,
    texts: dict[tuple[str, str], str],
) -> None:
    assert build.fragments
    content = build.context.content
    assert content is not None
    assert content.startswith(TRUST_POLICY)
    assert "BEGIN_POWERCONTEXT_PREPARED_CONTEXT_V1" in content
    assert "END_POWERCONTEXT_PREPARED_CONTEXT_V1" in content
    assert build.context.status == "ready"
    assert build.context.content_bytes == len(content.encode("utf-8"))
    items = _items(content)
    assert len(items) == len(build.fragments) == len(build.origins)
    for item, fragment, origin in zip(items, build.fragments, build.origins, strict=True):
        source = texts[(fragment.address.memory.scope_id, fragment.address.entry_id)]
        assert type(fragment.start) is int
        assert type(fragment.end) is int
        assert 0 <= fragment.start < fragment.end <= len(source)
        assert fragment.text == source[fragment.start : fragment.end]
        assert item["content"] == fragment.text
        assert item["start"] == fragment.start
        assert item["end"] == fragment.end
        assert item["citation"] == {
            "scope_id": fragment.address.memory.scope_id,
            "memory_ref": fragment.address.memory.artifact.model_dump(mode="json"),
            "entry_id": fragment.address.entry_id,
            "entry_version_id": fragment.address.entry_version_id,
        }
        assert origin in (_citation_of(fragment), fragment.address)


def test_evidence_selection_off_keeps_the_ordinary_prepare_output() -> None:
    text = "The station records the temperature every hour."
    candidates = (_candidates(_hit("entry-1", text)),)
    ordinary = PreparedContextBuilder().build_scopes_result(
        request=PrepareContextRequest(query="temperature", max_bytes=1200),
        current_scope_id=SCOPE_ID,
        memory_candidates=candidates,
    )
    explicit_off = PreparedContextBuilder().build_scopes_result(
        request=PrepareContextRequest(query="temperature", max_bytes=1200, evidence_selection=False),
        current_scope_id=SCOPE_ID,
        memory_candidates=candidates,
    )

    assert ordinary == explicit_off
    assert ordinary.fragments == ()
    item = _items(ordinary.context.content)[0]
    assert item["content"] == text
    assert item["truncated"] is False


def test_evidence_selection_follows_the_query_to_late_literal_evidence() -> None:
    prefix = "General administrative notes. " * 70
    alpha = prefix + "The cobalt sensor is calibrated at 37 degrees."
    beta = prefix + "The amber valve opens at 19 degrees."
    alpha_hit, beta_hit = _hit("entry-alpha", alpha), _hit("entry-beta", beta)
    candidates = (_candidates(alpha_hit, beta_hit),)
    texts = {(SCOPE_ID, "entry-alpha"): alpha, (SCOPE_ID, "entry-beta"): beta}

    cobalt = _build(query="cobalt sensor calibrated", candidates=candidates)
    amber = _build(query="amber valve opens", candidates=candidates)

    assert [fragment.address.entry_id for fragment in cobalt.fragments] == ["entry-alpha"]
    assert "37" in cobalt.fragments[0].text
    assert [fragment.address.entry_id for fragment in amber.fragments] == ["entry-beta"]
    assert "19" in amber.fragments[0].text
    _assert_literal_fragments(cobalt, texts)
    _assert_literal_fragments(amber, texts)
    assert cobalt.context.content_bytes <= 1200
    assert amber.context.content_bytes <= 1200


def test_evidence_selection_counts_the_whole_utf8_output_against_the_budget() -> None:
    title = "海洋观测"
    text = f"{title} station records temperatures and pressure. " * 20
    candidates = (_candidates(_hit("entry-unicode", text)),)
    texts = {(SCOPE_ID, "entry-unicode"): text}

    build = _build(query=f"{title} station pressure", max_bytes=1200, candidates=candidates)

    _assert_literal_fragments(build, texts)
    assert build.context.content_bytes <= 1200
    assert any(title in fragment.text for fragment in build.fragments)
    # The reported byte count must be the entire rendered body, not just the selected text.
    selected_bytes = sum(len(fragment.text.encode("utf-8")) for fragment in build.fragments)
    assert build.context.content_bytes > selected_bytes


def test_evidence_selection_reports_empty_for_an_unusable_candidate_set() -> None:
    empty = PreparedContextBuilder().build_scopes_result(
        request=PrepareContextRequest(query="cobalt", max_bytes=1200, evidence_selection=True),
        current_scope_id=SCOPE_ID,
        memory_candidates=(),
    )

    assert empty.context.status == "empty"
    assert empty.context.content is None
    assert empty.context.content_bytes == 0
    assert empty.fragments == ()
    assert empty.origins == ()


def test_evidence_selection_returns_empty_when_no_range_fits_the_budget() -> None:
    long_id = "entry-" + "x" * 400
    text = "The cobalt sensor is calibrated at 37 degrees."
    build = _build(
        query="cobalt sensor calibrated",
        max_bytes=512,
        candidates=(_candidates(_hit(long_id, text)),),
    )

    assert build.context.status == "empty"
    assert build.fragments == ()
    assert build.origins == ()


def test_evidence_selection_can_take_several_ranges_from_one_entry() -> None:
    filler = "A long and deliberately unrelated paragraph reports nothing of interest. " * 12
    text = (
        "The cobalt sensor records the first chamber temperature. "
        + filler
        + "The amber valve controls the second chamber pressure. "
        + filler
        + "A third sentence mentions neither of the two measured quantities. "
    )
    build = _build(
        query="cobalt amber chamber",
        max_bytes=1400,
        candidates=(_candidates(_hit("entry-multi", text)),),
    )
    texts = {(SCOPE_ID, "entry-multi"): text}

    _assert_literal_fragments(build, texts)
    assert len(build.fragments) >= 2
    ranges = sorted((fragment.start, fragment.end) for fragment in build.fragments)
    assert ranges[0][1] < ranges[1][0]
    joined = " ".join(fragment.text for fragment in build.fragments)
    assert "cobalt" in joined
    assert "amber" in joined


def test_evidence_selection_keeps_cross_scope_identity_separate() -> None:
    text = "The cobalt sensor is calibrated at 37 degrees."
    current = SCOPE_ID
    other = "project:other"
    build = _build(
        query="cobalt sensor calibrated",
        max_bytes=2400,
        candidates=(
            _candidates(_hit("entry-shared", text), scope_id=current),
            _candidates(_hit("entry-shared", text), scope_id=other),
        ),
    )
    texts = {(current, "entry-shared"): text, (other, "entry-shared"): text}

    _assert_literal_fragments(build, texts)
    addresses = {fragment.address.memory.scope_id for fragment in build.fragments}
    assert addresses == {current, other}
    for fragment, origin in zip(build.fragments, build.origins, strict=True):
        if fragment.address.memory.scope_id == current:
            assert isinstance(origin, MemoryCitation)
        else:
            assert isinstance(origin, MemoryEntryAddress)
            assert origin == fragment.address


def test_evidence_selection_deduplicates_repeated_hits() -> None:
    text = "The cobalt sensor is calibrated at 37 degrees."
    hit = _hit("entry-1", text)
    build = _build(query="cobalt sensor calibrated", candidates=(_candidates(hit, hit),))

    assert len(build.fragments) == 1
    assert len(build.origins) == 1


def test_evidence_selection_rejects_a_hit_from_another_memory_head() -> None:
    other_ref = ArtifactRef(family="memory", artifact_id="other", revision=1)
    with pytest.raises(PreparedContextInvariantError):
        _build(
            query="cobalt",
            candidates=(_candidates(_hit("entry-1", "The cobalt sensor.", memory_ref=other_ref)),),
        )


def test_evidence_selection_wins_over_assembly_and_code_requests() -> None:
    text = "The cobalt sensor is calibrated at 37 degrees. The amber valve opens at 19 degrees."
    candidates = (_candidates(_hit("entry-1", text)),)
    assembly = ContextAssembly(sections=(ContextAssemblySection(family="memory", limit=4),))

    selected = _build(
        query="amber valve",
        max_bytes=1200,
        candidates=candidates,
        assembly=assembly,
        include_code=True,
    )

    assert selected.fragments
    items = _items(selected.context.content)
    assert all("start" in item and "end" in item for item in items)
    content = selected.context.content
    assert content is not None
    assert "19" in content


def test_evidence_selection_uses_zero_score_ranges_only_as_a_fallback() -> None:
    text = "Nothing here shares a term with the question asked by the caller."
    candidates = (_candidates(_hit("entry-1", text)),)

    build = _build(query="quantum entanglement", candidates=candidates)

    assert build.fragments
    assert build.fragments[0].text == text


def test_evidence_selection_deduplicates_across_repeated_candidate_groups() -> None:
    text = "The cobalt sensor is calibrated at 37 degrees."
    candidates = (_candidates(_hit("entry-1", text)), _candidates(_hit("entry-1", text)))

    build = _build(query="cobalt sensor calibrated", candidates=candidates)

    assert len(build.fragments) == 1
    assert build.fragments[0].text == text


def test_evidence_selection_falls_back_to_a_literal_prefix_of_a_long_body() -> None:
    text = "The cobalt sensor " + "records calibrated readings inside the chamber " * 40
    candidates = (_candidates(_hit("entry-1", text)),)

    build = _build(query="cobalt sensor calibrated", max_bytes=1000, candidates=candidates)

    assert build.fragments
    fragment = build.fragments[0]
    assert fragment.start == 0
    assert 0 < fragment.end < len(text)
    assert text.startswith(fragment.text)
    assert text[fragment.end - 1].isspace() or text[fragment.end].isspace()
    assert build.context.content_bytes <= 1000


def test_prepared_context_fragment_rejects_invalid_literal_ranges() -> None:
    address = MemoryEntryAddress(
        memory=ArtifactAddress(scope_id=SCOPE_ID, artifact=MEMORY_REF),
        entry_id="entry-1",
        entry_version_id="entry-1-v1",
    )

    invalid_starts: tuple[Any, ...] = (True, 0.0)
    for invalid_start in invalid_starts:
        with pytest.raises(TypeError):
            PreparedContextFragment(address=address, start=invalid_start, end=3, text="The")
    with pytest.raises(ValueError):
        PreparedContextFragment(address=address, start=3, end=3, text="")
    with pytest.raises(ValueError):
        PreparedContextFragment(address=address, start=0, end=4, text="The")

    fragment = PreparedContextFragment(address=address, start=0, end=3, text="The")
    assert fragment.start == 0
    assert fragment.end == 3


def test_rank_evidence_spans_selects_the_sentence_that_restates_the_query() -> None:
    text = (
        "The first measurement was inconclusive. "
        "The cobalt sensor reached 37 degrees after calibration. "
        "Nothing else changed."
    )
    spans = rank_evidence_spans("cobalt sensor calibration", (text,))
    start = text.index("The cobalt sensor")
    expected = "The cobalt sensor reached 37 degrees after calibration."

    assert spans[0].entry_index == 0
    assert spans[0].start == start
    assert spans[0].end == start + len(expected)
    assert spans[0].text == expected
    assert spans[0].score > spans[1].score


def test_rank_evidence_spans_keeps_abbreviations_and_decimals_inside_one_sentence() -> None:
    text = "We treated the mice with 3.5 mg, e.g. in two arms. The effect was strong."
    spans = rank_evidence_spans("effect strong", (text,))
    second = text.index("The effect")

    assert spans[0].start == second
    assert spans[0].text == "The effect was strong."
    assert spans[0].end == len(text)


def test_rank_evidence_spans_keeps_unicode_offsets_exact() -> None:
    text = "海洋观测 station records temperatures. 海洋观测 station records pressure."
    spans = rank_evidence_spans("海洋观测 pressure", (text,))
    second = text.index("海洋观测 station records pressure.")

    assert spans[0].start == second
    assert spans[0].text == text[second : spans[0].end]


def test_rank_evidence_spans_changes_with_the_query_and_is_deterministic() -> None:
    texts = (
        "The cobalt sensor is calibrated at 37 degrees.",
        "The amber valve opens at 19 degrees.",
    )
    first = rank_evidence_spans("cobalt sensor", texts)
    second = rank_evidence_spans("cobalt sensor", texts)
    amber = rank_evidence_spans("amber valve", texts)

    assert first == second
    assert first[0].entry_index == 0
    assert amber[0].entry_index == 1
    assert rank_evidence_spans("zzz", texts)  # no query term still yields literal ranges


def test_prepare_request_accepts_only_a_json_boolean_for_evidence_selection() -> None:
    with pytest.raises(ValidationError):
        PrepareContextRequest.model_validate({"query": "query", "evidence_selection": "yes"})

    request = PrepareContextRequest(query="query")
    assert request.evidence_selection is False
