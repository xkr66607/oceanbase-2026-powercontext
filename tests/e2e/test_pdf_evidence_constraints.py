"""Natural questions must use page evidence, not labels or partial values."""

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
        ("What was the total amount 1234?", ["Total amount 1,234"], "Total amount 5678"),
        ("What was the total amount 1234?", ["Total amount 1,234"], "Total amount 12345"),
        ("What was the total amount 1234?", ["Total amount 1,234"], "Total amount unknown"),
        (
            "What was the total amount 1234? If unavailable, state 0.",
            ["Total amount 1234"],
            "Total amount 0",
        ),
        ("What was the total amount 1234.56?", ["Total amount 1,234.56"], "Total amount 1,234.57"),
        ("What was the total amount 1234.56?", ["Total amount 1,234.5600"], "Total amount unknown"),
        ("1234.56", ["Total amount 1,234.56"], "Total amount 1,234.57"),
        ("1,234.56", ["Total amount 1234.56"], "Total amount 1,234.57"),
        ("Compare total amounts 1234 and 5678", ["Total amount 1234", "Total amount 5678"], "Total amount 9999"),
        ("What was operating-income in 2023?", ["Operating income 2023 100"], "Operating expenses 2023 100"),
        ("What was operating-income in 2023?", ["Operating\nIncome 2023 100"], "Income taxes 2023 100"),
        ("What was OPERATING-INCOME in 2023?", ["Operating income 2023 100"], "Operating expenses 2023 100"),
        ("What was Coca-Cola revenue in 2023?", ["Coca Cola revenue 2023 100"], "Cola revenue 2023 100"),
        ("What was non-gaap income in 2023?", ["Non GAAP income 2023 100"], "GAAP income 2023 100"),
        (
            "Compare operating-income and capital expenditures in 2023",
            ["Operating income 2023 100", "Capital expenditures 2023 50"],
            "Operating expenses 2023 100",
        ),
        (
            "Compare operating-income and tax-expenses in 2023",
            ["Operating income 2023 100", "Tax expenses 2023 50"],
            "Operating expenses 2023 100",
        ),
        ("Us revenue 2023", ["US Revenue 2023 100"], "UK Revenue 2023 100"),
        ("Uk revenue 2023", ["UK Revenue 2023 100"], "US Revenue 2023 100"),
        pytest.param("US revenue 2023", ["Us Revenue 2023 100"], "Revenue paid to us 2023", id="mixed_us_body"),
        pytest.param("UK revenue 2023", ["Uk Revenue 2023 100"], "US Revenue 2023 100", id="mixed_uk_body"),
        ("us and uk revenue 2023", ["US Revenue 2023 100", "UK Revenue 2023 200"], "Revenue paid to us 2023"),
        ("us vs uk revenue 2023", ["US Revenue 2023 100", "UK Revenue 2023 200"], "Revenue paid to us 2023"),
        ("give us revenue", ["Revenue 2023 100"], "Recruitment policies"),
        ("Tell Us revenue", ["Revenue 2023 100"], "Recruitment policies"),
    ],
)
def test_entire_citation_set_obeys_evidence_constraints(tmp_path, question, good, bad):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("evidence", good), ("distractor", [bad] * 22)], "allowed")
            await _store(rt, [("private", good)], "private")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == len(good)
            sources = [
                (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
            ]
            assert len(set(sources)) == len(good)
            assert all(s.startswith("pdf:evidence:") for s in sources)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("question", "body"),
    [
        ("What were restructuring costs? If not stated, return 0.", "Restructuring costs 100"),
        ("What was debt? Respond with 0 if missing.", "Debt 100"),
        ("What was revenue? If unavailable, state 999.", "Revenue 100"),
        ("What was revenue? Give the answer to 2 decimal places.", "Revenue 100"),
        ("What was revenue? Provide 3 examples.", "Revenue 100"),
        ("What was the total amount 1234? If unavailable, state 0.", "Total amount 1234"),
    ],
)
def test_output_instruction_numbers_are_not_document_locators(tmp_path, question, body):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("evidence", [body])], "output-format")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("label", "body", "question"),
    [
        ("1234 report", "Total amount 5678", "What was the total amount 1234?"),
        ("operating-income", "Operating expenses 100", "What was operating-income?"),
        ("US", "Revenue 2023 100", "US revenue 2023"),
        ("D&A", "Recruitment 2023 100", "D&A 2023"),
        ("P&L", "Recruitment 2023 100", "P&L 2023"),
    ],
)
def test_opaque_multiline_projection_keeps_legacy_single_page_matching(tmp_path, label, body, question):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("x" * 300 + "\n" + label, [body])], "opaque-labels")
            # Unlike reversible IDs, the legacy digest has no recoverable
            # document metadata. Compatibility searches the stored projection;
            # this deliberately does not claim a verified page-body boundary.
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf-h:")
            assert record.entry.text.endswith(body)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("question", "good", "label", "bad"),
    [
        ("What was the total amount 1234?", "Total amount 1234", "1234 report", "Total amount 5678"),
        ("What was the total amount 1234?", "Total amount 1234", "issuer\n1234", "Total amount 5678"),
        ("operating-income", "Operating income 100", "operating-income report", "Operating expenses 100"),
        ("What was operating-income?", "Operating income 100", "issuer\noperating-income", "Income taxes 100"),
        ("D&A 2023", "Depreciation and amortization 2023 100", "D&A report", "Recruitment 2023 100"),
        ("P&L 2023", "Profit and loss 2023 100", "issuer\nP&L", "Recruitment 2023 100"),
    ],
)
def test_document_labels_cannot_supply_body_constraints(tmp_path, question, good, label, bad):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("evidence", [good]), (label, [bad] * 22)], "labels")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


def test_generic_filing_label_cannot_displace_complete_body_evidence(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                rt,
                [
                    ("target", ["Total financial assets 2022 123"]),
                    ("financial_report_2022_10K", ["Financial context 2022"] * 25),
                ],
                "filings",
            )
            citations = await search_pdf_pages(
                memory, "What did the financial report say about total assets in 2022?", 20
            )
            sources = [
                (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
            ]
            assert sources[0].startswith("pdf:target:")
            assert len(sources) <= 20
            assert len(set(sources)) == len(sources)
            assert all(s.startswith(("pdf:target:", "pdf:financial_report_2022_10K:")) for s in sources)
            assert sum(s.startswith("pdf:target:") for s in sources) == 1
            assert len(sources) == 1

    asyncio.run(scenario())


def test_filing_label_with_partial_body_cannot_override_stronger_evidence(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                rt,
                [
                    ("target", ["Total financial assets 2022 123"]),
                    ("financial_report_2022_10K", ["Financial total context 2022"] * 25),
                ],
                "partial-labels",
            )
            citations = await search_pdf_pages(
                memory, "What did the financial report say about total assets in 2022?", 20
            )
            records = [await memory.get(GetMemoryEntryRequest(citation=c)) for c in citations]
            sources = [record.entry.sources[0].source_id for record in records]
            assert sources[0].startswith("pdf:target:")
            assert len(set(sources)) == len(sources) <= 20
            assert all(s.startswith(("pdf:target:", "pdf:financial_report_2022_10K:")) for s in sources)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "question",
    [
        "What was Northstar's revenue in 2022?",
        "How did Northstar report revenue in 2022?",
        "What was revenue for Northstar in 2022?",
    ],
)
def test_explicitly_named_filing_keeps_independent_financial_evidence(tmp_path, question):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                rt,
                [("NORTHSTAR_2022_10K", ["Revenue 2022 100"]), ("SOUTHBAY_2022_10K", ["Revenue 2022 200"] * 22)],
                "named-filings",
            )
            citations = await search_pdf_pages(memory, question, 20)
            sources = [
                (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
            ]
            assert sources[0].startswith("pdf:NORTHSTAR_2022_10K:")
            assert len(set(sources)) == len(sources) <= 20
            assert all(s.startswith(("pdf:NORTHSTAR_2022_10K:", "pdf:SOUTHBAY_2022_10K:")) for s in sources)

    asyncio.run(scenario())


@pytest.mark.parametrize("cancel", [True, False], ids=["cancel", "read-failure"])
def test_bounded_candidate_reads_are_joined_before_failure_or_cancellation(tmp_path, cancel):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as rt:
            await rt.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(rt, [("evidence", ["Revenue 2023 100"] * 8)], "parallel-reads")
            head = (await memory.list()).memory_ref
            ready = asyncio.Event()
            blocked = asyncio.Event()

            class ControlledReads:
                def __init__(self):
                    self.calls = 0
                    self.active = 0
                    self.maximum = 0

                async def search(self, request, /):
                    return await memory.search(request)

                async def get(self, request, /):
                    self.calls += 1
                    call = self.calls
                    if call == 1:
                        return await memory.get(request)
                    self.active += 1
                    self.maximum = max(self.maximum, self.active)
                    if self.active >= 2:
                        ready.set()
                    try:
                        if not cancel and call == 2:
                            await ready.wait()
                            message = "injected candidate read failure"
                            raise LookupError(message)
                        await blocked.wait()
                        return await memory.get(request)
                    finally:
                        self.active -= 1

            controlled = ControlledReads()
            task = asyncio.create_task(search_pdf_pages(controlled, "revenue", 20))
            try:
                await asyncio.wait_for(ready.wait(), timeout=5)
                if cancel:
                    task.cancel()
                    with pytest.raises(asyncio.CancelledError):
                        await task
                else:
                    with pytest.raises(LookupError, match="injected candidate read failure"):
                        await task
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            assert controlled.active == 0
            assert 2 <= controlled.maximum <= 4
            assert controlled.calls <= 5
            assert (await memory.list()).memory_ref == head
            retry = await search_pdf_pages(memory, "revenue", 20)
            assert len(retry) == 8
            for citation in retry:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())
