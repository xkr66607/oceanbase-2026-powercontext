"""Evidence may use tables, full names, or several pages instead of query wording."""

import asyncio

import pytest

from powercontext.builtin.runtime import GetMemoryEntryRequest, open_builtin_runtime
from powercontext.sources import manifest_for_definition
from powercontext.sources.pdf_pages import PDF_PAGE_SOURCE_DEFINITION, search_pdf_pages
from tests.e2e.test_pdf_pages_evidence import _config, _PDFPagePipeline
from tests.e2e.test_pdf_query_edges_runtime import _store


@pytest.mark.parametrize(
    ("question", "pages", "bad"),
    [
        (
            "Year-over-year revenue growth in 2023",
            ["Revenue 2023 120\nRevenue 2022 100"],
            "Year-over-year hiring growth 2023",
        ),
        ("US revenue 2023", ["United States\nRevenue 2023 100"], "Revenue was paid to us by customers"),
        ("UK revenue 2023", ["United Kingdom\nRevenue 2023 100"], "US revenue 2023 200"),
        ("IT spending 2023", ["Information Technology\nSpending 2023 100"], "It is marketing spending 2023"),
        ("IT", ["Information Technology spending"], "It is a pronoun"),
        ("US", ["United States revenue"], "Please contact us"),
        ("Compare US and UK revenue 2023", ["US Revenue 2023 100", "UK Revenue 2023 200"], "US and UK headcount 2023"),
        ("D&A 2023", ["Depreciation 2023 100\nAmortization 2023 30"], "Depreciation 2023 without amortization"),
        ("D&A 2023", ["Depreciation 2023 100", "Amortization 2023 30"], "Depreciation alone 2023 70"),
        (
            "P&L 2023",
            ["Consolidated Statement of Income\nRevenue 500\nNet income 100\n2023"],
            "Recruitment policies 2023",
        ),
        ("operating-income", ["Operating income 100"], "Unrelated facilities"),
        ("1234", ["Total amount 1,234"], "Total amount 5678"),
        ("1,234", ["Total amount 1234"], "Total amount 5678"),
        pytest.param("1234", ["Total amount 1,234"], "Total amount 1,234.56", id="decimal-not-equal"),
        ("United States revenue 2023", ["US Revenue 2023 100"], "UK Revenue 2023 200"),
        ("Information Technology spending", ["IT spending 100"], "It is marketing spending"),
    ],
)
def test_semantic_evidence_survives_scoped_retrieval(tmp_path, question, pages, bad):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("evidence", pages), ("distractor", [bad] * 22)], "allowed")
            await _store(runtime, [("private", pages)], "private")
            citations = await search_pdf_pages(memory, question, 20)
            sources = []
            for citation in citations:
                entry = (await memory.get(GetMemoryEntryRequest(citation=citation))).entry
                sources.append(entry.sources[0].source_id)
            assert len(sources) == len(pages)
            assert all(s.startswith("pdf:evidence:") for s in sources)
            assert len(set(sources)) == len(pages)

    asyncio.run(scenario())
