"""Financial aliases and identifiers use real scoped Memory and exact citations."""

from __future__ import annotations

import asyncio

import pytest

from powercontext.builtin.runtime import GetMemoryEntryRequest, SubmitSourceObservation, open_builtin_runtime
from powercontext.builtin.scope import ScopeDraft
from powercontext.sources import manifest_for_definition
from powercontext.sources.pdf_pages import (
    PDF_PAGE_SOURCE_DEFINITION,
    PDFDocumentInput,
    parse_pdf_document,
    search_pdf_pages,
)
from tests.e2e.test_pdf_pages_evidence import _config, _observations, _PDFPagePipeline
from tests.test_pdf_pages import _pdf_with_text


async def _store(runtime, documents, key):
    assert runtime.scopes is not None
    scope = await runtime.scopes.create(ScopeDraft(title=key, summary="Directed evidence", idempotency_key=key))
    for document_id, texts in documents:
        pages = parse_pdf_document(PDFDocumentInput(document_id=document_id, content=_pdf_with_text(texts)))
        for observation in await _observations(pages):
            await runtime.ingestion.submit(SubmitSourceObservation(scope_id=scope.scope_id, observation=observation))
    memory = runtime.memory.for_scope(scope.scope_id)
    for _ in range(sum(len(texts) for _, texts in documents) + 1):
        if not (await memory.flush()).processed:
            break
    return memory


@pytest.mark.parametrize(
    ("question", "target", "distractor"),
    [
        ("US", "U.S. revenue 123", "U.K. revenue 456"),
        ("U.S.", "US revenue 123", "UK revenue 456"),
        ("u.s.", "us revenue 123", "uk revenue 456"),
        ("US", "us revenue 123", "UK revenue 456"),
        ("IT", "IT services revenue 123", "It is a pronoun in this sentence"),
        ("IT spending", "IT spending 123", "It is recorded as spending"),
        ("3M", "3m revenue 123", "3N revenue 456"),
        ("D&A", "Depreciation and amortization 123", "D and A are separate labels"),
        ("depreciation and amortization", "D&A 123", "D and A are separate labels"),
        ("d & a", "DEPRECIATION AND AMORTIZATION 123", "Depreciation alone is 456"),
        ("P&L", "Profit and loss 123", "P and L are separate labels"),
        ("profit and loss", "P & L 123", "P and L are separate labels"),
        ("p & l", "PROFIT AND LOSS 123", "Profit alone is 456"),
        ("capex", "Capital spending 123", "Capital stock 456"),
        ("capital spending", "Capex 123", "Spending on payroll 456"),
        ("year-over-year revenue", "Year over year revenue 123", "Revenue for the year ended 456"),
        ("year over year revenue", "Year-over-year revenue 123", "Revenue for the year ended 456"),
    ],
)
def test_query_formats_find_the_same_evidence_without_boosting_nearby_symbols(tmp_path, question, target, distractor):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("evidence", [target]), ("other", [distractor] * 21)], "formats")
            citations = await search_pdf_pages(memory, question, limit=20)
            assert citations
            assert len(citations) == 1
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                assert record.entry.sources[0].source_id.startswith("pdf:evidence:")
                assert target in record.entry.text

    asyncio.run(scenario())


DISJOINT = [
    ("ebitda", "depreciation"),
    ("ebitda", "amortization"),
    ("capex", "capital"),
    ("capex", "spending"),
    ("restructuring", "impairment"),
    ("restructuring", "severance"),
    ("impairment", "severance"),
    ("pension", "retirement"),
    ("pension", "benefits"),
    ("retirement", "benefits"),
    ("equity", "stockholders"),
]


@pytest.mark.parametrize(("left", "right"), DISJOINT)
def test_distinct_financial_concepts_are_not_bidirectional_synonyms(tmp_path, left, right):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            first = await _store(runtime, [("left", [f"{left} 123"])], "left")
            second = await _store(runtime, [("right", [f"{right} 456"])], "right")
            assert await search_pdf_pages(first, left)
            assert await search_pdf_pages(second, right)
            assert await search_pdf_pages(first, right) == ()
            assert await search_pdf_pages(second, left) == ()

    asyncio.run(scenario())


def test_case_fallback_and_limits_keep_scope_and_physical_page_identity(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            allowed = await _store(
                runtime, [("first", ["3m revenue 123"] * 12), ("second", ["3m revenue 456"] * 12)], "allowed"
            )
            forbidden = await _store(runtime, [("private", ["3M forbidden-only"] * 22)], "private")
            default = await search_pdf_pages(allowed, "3M")
            assert len(default) == 10
            assert len(await search_pdf_pages(allowed, "3M", 7)) == 7
            twenty = await search_pdf_pages(allowed, "3M", 20)
            all_pages = await search_pdf_pages(allowed, "3M", 30)
            assert len(twenty) == 20 and len(all_pages) == 24
            sources = [
                (await allowed.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in all_pages
            ]
            assert len(set(sources)) == 24
            assert any(s.startswith("pdf:first:") and s.endswith(":1") for s in sources)
            assert any(s.startswith("pdf:second:") and s.endswith(":1") for s in sources)
            assert all("private" not in s for s in sources)
            assert await search_pdf_pages(allowed, "forbidden-only") == ()
            assert await search_pdf_pages(forbidden, "forbidden-only")

    asyncio.run(scenario())


def test_dotted_and_case_variants_remain_equivalent_when_they_coexist(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime, [("country", ["US revenue 123", "U.S. revenue 456", "us revenue 789"])], "mixed"
            )
            for question in ("US", "U.S.", "u.s."):
                citations = await search_pdf_pages(memory, question, 20)
                assert len(citations) == 3
                sources = [
                    (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
                ]
                assert len(set(sources)) == 3

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("question", "text"),
    [
        ("year-over-year", "Year over year growth 123"),
        ("year over year", "Year-over-year growth 123"),
    ],
)
def test_year_over_year_phrase_does_not_mean_any_mention_of_year(tmp_path, question, text):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("comparison", [text]), ("date", ["Year ended 2022"] * 21)], "comparison")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:comparison:")

    asyncio.run(scenario())
