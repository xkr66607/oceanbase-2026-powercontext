"""Whole citation-set precision on real scoped Memory, not just the first hit."""

import asyncio

import pytest

from powercontext.builtin.runtime import GetMemoryEntryRequest, open_builtin_runtime
from powercontext.sources import manifest_for_definition
from powercontext.sources.pdf_pages import PDF_PAGE_SOURCE_DEFINITION, search_pdf_pages
from tests.e2e.test_pdf_pages_evidence import _config, _PDFPagePipeline
from tests.e2e.test_pdf_query_edges_runtime import _store


@pytest.mark.parametrize(
    ("question", "good", "bad"),
    [
        ("US", ["US revenue", "U.S. revenue", "us revenue"], "Customers pay us and give us information"),
        ("U.S. revenue", ["US revenue", "U.S. revenue"], "Revenue was paid to us by customers"),
        ("UK", ["UK revenue", "U.K. revenue"], "US revenue and us as a pronoun"),
        ("U.K.", ["UK revenue", "U.K. revenue"], "US revenue and us as a pronoun"),
        ("D&A 2023", ["Depreciation and amortization 2023", "D&A 2023"], "Depreciation 2023 without amortization"),
        ("P&L 2023", ["Profit and loss 2023", "P&L 2023"], "Profit 2023 without a loss statement"),
        ("depreciation, and amortization", ["D&A 2023"], "Amortization only 2023"),
        ("D&A", ["Depreciation, amortization 2023"], "Depreciation alone 2023"),
        ("3M", ["3M revenue", "3m revenue"], "3N revenue"),
        (
            "Operating income and D&A 2023",
            ["Operating income 2023", "Depreciation and amortization 2023"],
            "Revenue 2023",
        ),
        ("D&A and P&L 2023", ["D&A 2023", "P&L 2023"], "Revenue 2023"),
    ],
)
def test_all_returned_citations_are_relevant_and_scoped(tmp_path, question, good, bad):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("good", good), ("bad", [bad] * 22)], "allowed")
            await _store(runtime, [("private", good)], "forbidden")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == len(good)
            sources = []
            for citation in citations:
                entry = (await memory.get(GetMemoryEntryRequest(citation=citation))).entry
                source = entry.sources[0].source_id
                assert source.startswith("pdf:good:"), entry.text
                assert entry.text.split("\n", 1)[1] in good
                sources.append(source)
            assert len(set(sources)) == len(good)

    asyncio.run(scenario())


@pytest.mark.parametrize("question", ["e.g.", "i.e.", '"us"', '"it"'])
def test_examples_and_quoted_pronouns_are_not_business_identifiers(tmp_path, question):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("noise", ["e.g. i.e. give us it as an example"] * 22)], "examples")
            assert await search_pdf_pages(memory, question, 20) == ()

    asyncio.run(scenario())


@pytest.mark.parametrize("date", ["December 31, 2023", "Dec. 31, 2023", "12/31/2023", "31 December 2023", "2023-12-31"])
def test_dates_do_not_outvote_the_textual_evidence(tmp_path, date):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime, [("target", ["Pension obligation for employees"]), ("noise", [f"Revenue {date}"] * 25)], "date"
            )
            citations = await search_pdf_pages(memory, f"Pension {date}", 20)
            assert citations
            first = (await memory.get(GetMemoryEntryRequest(citation=citations[0]))).entry
            assert first.sources[0].source_id.startswith("pdf:target:")

    asyncio.run(scenario())
