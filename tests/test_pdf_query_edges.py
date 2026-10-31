"""Boundary cases for combining the two PDF evidence rankings."""

from __future__ import annotations

import inspect

import pytest

from powercontext.artifacts import ArtifactRef
from powercontext.builtin.artifacts.memory import MemoryHit
from powercontext.sources.pdf_pages import _merge_page_rankings, _query_lookups, _query_terms, search_pdf_pages


def _hit(number: int) -> MemoryHit:
    return MemoryHit(
        memory_ref=ArtifactRef(family="memory", artifact_id="ranks", revision=1),
        entry_id=f"entry-{number:03}",
        entry_version_id=f"version-{number:03}",
        text="Stored page",
        score=1.0,
        matched_by=(),
    )


@pytest.mark.parametrize("reverse", [False, True])
def test_agreement_at_eleventh_rank_is_not_lost_at_twenty(reverse):
    hits = [_hit(i) for i in range(21)]
    other = list(reversed(hits)) if reverse else [*hits[11:], hits[10], *hits[:10]]
    assert other.index(hits[10]) == 10
    merged = _merge_page_rankings(hits, other)
    assert hits[10] in merged[:20]
    assert len({h.entry_id for h in merged}) == 21


def test_single_route_and_duplicate_hits_keep_their_identities():
    first, second = _hit(1), _hit(2)
    result = _merge_page_rankings([first] * 30, [first, second] * 30)
    assert {h.entry_id for h in result} == {first.entry_id, second.entry_id}


@pytest.mark.parametrize("count", [1, 7, 10])
def test_top_twenty_reserves_capacity_for_multiple_joint_evidence_pages(count):
    left = [_hit(i) for i in range(10)]
    right = [_hit(i + 10) for i in range(10)]
    common = [_hit(i + 20) for i in range(count)]
    merged = _merge_page_rankings([*left, *common, *right], [*right, *common, *left])[:20]
    assert {h.entry_id for h in common}.issubset(h.entry_id for h in merged)
    assert len({h.entry_id for h in merged}) == 20
    assert len({h.entry_id for h in left} & {h.entry_id for h in merged}) >= 5
    assert len({h.entry_id for h in right} & {h.entry_id for h in merged}) >= 5


@pytest.mark.parametrize(
    "question, number",
    [
        ("Revenue as of December 31, 2022", "31"),
        ("Revenue as of 2022-12-31", "2022-12-31"),
        ("Which revenue line had a 17% margin?", "17"),
    ],
)
def test_date_and_percent_numbers_are_retained_without_deciding_textual_evidence(question, number):
    lookups = _query_lookups(question)
    matching = [lookup for lookup in lookups if lookup.query == number]
    assert matching, "the original numeric constraint must reach scoped Memory"
    assert not matching[0].decisive


@pytest.mark.parametrize("question, number", [("Note 17", "17"), ("Revenue of $1234 million", "1234")])
def test_explicit_identifiers_and_financial_amounts_remain_evidence(question, number):
    assert any(lookup.query == number and lookup.decisive for lookup in _query_lookups(question))


def test_search_default_limit_keeps_the_public_signature():
    assert inspect.signature(search_pdf_pages).parameters["limit"].default == 10


@pytest.mark.parametrize("question", ["e.g.", "i.e.", "E.G.", "I.E.", '"us"', '"it"'])
def test_linguistic_examples_and_quoted_pronouns_do_not_create_identifiers(question):
    assert _query_terms(question) == ()


@pytest.mark.parametrize("date", ["December 31, 2023", "Dec. 31, 2023", "12/31/2023", "31 December 2023", "2023-12-31"])
def test_date_components_are_only_ordering_signals(date):
    # A zero-weight full-question anchor is not an original date component.
    assert all(not lookup.decisive for lookup in _query_lookups(date) if lookup.original)
