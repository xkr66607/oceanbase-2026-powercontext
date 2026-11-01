"""Strong semantic negatives and actual revision identity, not surface-only tests."""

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
        ("operating-income", "Operating income 100", "Operating expenses 100"),
        ("operating-income", "Operating\nIncome 100", "Income taxes 100"),
        ("US revenue 2023", "United\nStates Revenue 2023 100", "UK Revenue 2023 200"),
        ("UK revenue 2023", "United  Kingdom Revenue 2023 100", "US Revenue 2023 200"),
        ("United\tStates revenue 2023", "US Revenue 2023 100", "UK Revenue 2023 200"),
        ("What was the total amount 1234?", "Total amount 1,234", "Total amount 1,234.56"),
        ("us revenue 2023", "US Revenue 2023 100", "Revenue was paid to us by customers in 2023"),
        ("uk revenue 2023", "UK Revenue 2023 100", "US Revenue 2023 200"),
        ("Tell us the revenue", "Revenue 100", "Unrelated recruitment"),
        ("Tell us revenue", "Revenue 100", "Unrelated recruitment"),
        ("What was the total amount 1234?", "Total amount 1,234.00", "Total amount 1,234.56"),
    ],
)
def test_strong_negatives_and_layout_variants(tmp_path, question, good, bad):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("evidence", [good]), ("distractor", [bad] * 22)], "allowed")
            await _store(rt, [("private", [good])], "private")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


@pytest.mark.parametrize("document_id", ["issuer", "issuer\nnorth", "long-" + "x" * 300])
def test_distinct_revisions_do_not_complete_each_others_accounting_rows(tmp_path, document_id):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                rt, [(document_id, ["Depreciation 2023 100"]), (document_id, ["Amortization 2023 30"])], "revisions"
            )
            assert len((await memory.list()).entries) == 2
            assert await search_pdf_pages(memory, "D&A 2023", 20) == ()

    asyncio.run(scenario())


def test_multiline_document_id_keeps_real_cross_page_evidence(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("issuer\nnorth", ["Depreciation 2023 100", "Amortization 2023 30"])], "pages")
            citations = await search_pdf_pages(memory, "D&A 2023", 20)
            assert len(citations) == 2
            sources = [
                (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
            ]
            assert len(set(sources)) == 2

    asyncio.run(scenario())


def test_ordinary_document_name_does_not_override_full_financial_evidence(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                rt,
                [
                    ("target", ["Total financial assets 2022 123"]),
                    ("financial_report", ["Financial context 2022"] * 25),
                ],
                "names",
            )
            citations = await search_pdf_pages(memory, "total financial assets 2022", 20)
            first = (await memory.get(GetMemoryEntryRequest(citation=citations[0]))).entry
            assert first.sources[0].source_id.startswith("pdf:target:")
            sources = [
                (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
            ]
            assert len(set(sources)) == len(sources) <= 20
            assert all(s.startswith(("pdf:target:", "pdf:financial_report:")) for s in sources)
            assert sum(s.startswith("pdf:target:") for s in sources) == 1
            assert len(sources) == 1

    asyncio.run(scenario())


def test_document_label_is_not_country_body_evidence(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("US\nissuer", ["Revenue 2023 100"])], "labels")
            assert await search_pdf_pages(memory, "US revenue 2023", 20) == ()

    asyncio.run(scenario())


def test_independent_numeric_evidence_is_not_required_on_every_page(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("amounts", ["Total amount 1234", "Total amount 5678"])], "amounts")
            citations = await search_pdf_pages(memory, "Compare total amounts 1234 and 5678", 20)
            assert len(citations) == 2
            assert len({(c.entry_id, c.entry_version_id) for c in citations}) == 2

    asyncio.run(scenario())


def test_opaque_source_keeps_single_page_projection_retrieval(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                rt, [("long-" + "x" * 300, ["Depreciation and amortization expense 2023 100"])], "opaque"
            )
            # The public projection cannot prove the label/body boundary, but
            # a legal opaque identity must retain single-page retrieval.
            assert len(await search_pdf_pages(memory, "D&A 2023", 20)) == 1
            citations = await search_pdf_pages(memory, "expense", 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf-h:")

    asyncio.run(scenario())
