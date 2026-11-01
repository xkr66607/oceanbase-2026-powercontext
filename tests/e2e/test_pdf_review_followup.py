"""Independent concepts and response instructions retain exact page evidence."""

import asyncio

import pytest

from powercontext.builtin.artifacts.memory import MemoryEntryInput
from powercontext.builtin.runtime import GetMemoryEntryRequest, RememberMemoryRequest, open_builtin_runtime
from powercontext.sources import manifest_for_definition
from powercontext.sources.pdf_pages import PDF_PAGE_SOURCE_DEFINITION, search_pdf_pages
from tests.e2e.test_pdf_pages_evidence import _config, _PDFPagePipeline
from tests.e2e.test_pdf_query_edges_runtime import _store


@pytest.mark.parametrize(
    ("question", "pages"),
    [
        ("Compare operating-income and D&A in 2023", ["Operating income 2023 100", "D&A 2023 50"]),
        (
            "Compare operating-income and depreciation and amortization in 2023",
            ["Operating income 2023 100", "Depreciation and amortization 2023 50"],
        ),
        ("Compare P&L and operating-income in 2023", ["Operating income 2023 100", "Profit and loss 2023 50"]),
        (
            "Compare profit and loss and OPERATING-INCOME in 2023",
            ["Operating income 2023 100", "P&L 2023 50"],
        ),
        (
            "Compare operating-income and D&A in 2023",
            ["Operating income 2023 100", "Depreciation 2023 40", "Amortization 2023 10"],
        ),
    ],
)
def test_hyphen_and_compound_keep_all_independent_pages(tmp_path, question, pages):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime,
                [("evidence", pages), ("noise", ["Operating expenses 2023 100"] * 22)],
                "allowed",
            )
            await _store(runtime, [("private", pages)], "private")
            citations = await search_pdf_pages(memory, question, 20)
            sources = [
                (await memory.get(GetMemoryEntryRequest(citation=c))).entry.sources[0].source_id for c in citations
            ]
            assert len(sources) == len(pages)
            assert len(set(sources)) == len(pages)
            assert all(source.startswith("pdf:evidence:") for source in sources)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "instruction",
    [
        "If unavailable, answer 0.",
        "If not stated, say 0.",
        "If not stated, provide 0.",
        "If missing, use 0.",
        "Otherwise, return 0.",
        "Else, return 0.",
        "Answer 0 if not stated.",
        "Say 0 if missing.",
        "Provide 0 if unavailable.",
        "Use 0 as the default.",
        "Return 0 otherwise.",
        "If unavailable, please answer with the value 0.",
        "If unavailable, answer 999.",
        "Answer with 3 examples.",
        "Please provide 3 examples.",
        "Answer to 2 decimal places.",
    ],
)
def test_response_instruction_does_not_admit_a_wrong_amount(tmp_path, instruction):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime,
                [("evidence", ["Total amount 1,234"]), ("noise", ["Total amount 0 999 3 2"] * 22)],
                "amounts",
            )
            citations = await search_pdf_pages(memory, "What was the total amount 1234? " + instruction, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "question",
    [
        "Was the total amount 0? If missing, say 0.",
        "Did the total amount return 0 in 2023?",
        "Answer whether the total amount was 0 in 2023.",
    ],
)
def test_a_fact_number_is_retained_even_if_it_is_also_a_response_default(tmp_path, question):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime,
                [("evidence", ["Total amount 0 in 2023"]), ("noise", ["Total amount 9999 in 2023"] * 22)],
                "facts",
            )
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("question", "body"),
    [
        ("What was the total amount 1234?", "Financial notes\nTotal amount 1234"),
        ("US revenue 2023", "Regional notes\nU.S. revenue 2023 100"),
        ("operating-income", "Statement\nOperating income 100"),
        ("D&A 2023", "Cash flows\nDepreciation and amortization 2023 100"),
    ],
)
def test_long_document_id_keeps_single_page_query_compatibility(tmp_path, question, body):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("long-" + "x" * 300, [body])], "opaque")
            citations = await search_pdf_pages(memory, question, 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf-h:")
            assert record.entry.text.endswith(body)

    asyncio.run(scenario())


def test_opaque_records_never_supply_unverified_cross_page_accounting_pairs(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime, [("long-" + "x" * 300, ["Depreciation 2023 100", "Amortization 2023 50"])], "opaque"
            )
            assert await search_pdf_pages(memory, "D&A 2023", 20) == ()

    asyncio.run(scenario())


@pytest.mark.parametrize("new_head", [False, True])
def test_large_candidate_pool_uses_only_exact_scoped_snapshot_records(tmp_path, new_head):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime,
                [("revenues", ["Revenue 2023 100"] * 35), ("assets", ["Assets 2023 200"] * 35)],
                "public",
            )
            await _store(runtime, [("private", ["Revenue and assets 2023 100"] * 30)], "private")
            before = (await memory.list()).memory_ref

            class SnapshotMemory:
                gets = 0
                lists = 0

                async def search(self, request, /):
                    return await memory.search(request)

                async def get(self, request, /):
                    self.gets += 1
                    return await memory.get(request)

                async def list(self):
                    self.lists += 1
                    if new_head:
                        await memory.remember(
                            RememberMemoryRequest(entries=(MemoryEntryInput(kind="note", text="New head marker"),))
                        )
                    return await memory.list()

            traced = SnapshotMemory()
            citations = await search_pdf_pages(traced, "Compare revenue and assets in 2023", 20)
            assert len(citations) == 20
            assert len({(c.entry_id, c.entry_version_id) for c in citations}) == 20
            assert all(c.memory_ref == before for c in citations)
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                assert record.entry.sources[0].source_id.startswith(("pdf:revenues:", "pdf:assets:"))
            assert traced.lists == 1
            assert traced.gets == (70 if new_head else 0)

    asyncio.run(scenario())


def test_obviously_wrong_numeric_candidates_do_not_expand_get_failure_boundary(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime, [("evidence", ["Total amount 1234"]), ("noise", ["Total amount 0"] * 22)], "allowed"
            )

            class SelectiveFailure:
                async def search(self, request, /):
                    return await memory.search(request)

                async def get(self, request, /):
                    record = await memory.get(request)
                    if record.entry.sources[0].source_id.startswith("pdf:noise:"):
                        message = "injected failure on an ineligible page"
                        raise LookupError(message)
                    return record

            citations = await search_pdf_pages(SelectiveFailure(), "What was the total amount 1234?", 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


@pytest.mark.parametrize("code", ["Us", "Uk"])
def test_mixed_case_country_after_a_heading_delimiter_is_not_a_prose_pronoun(tmp_path, code):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(
                runtime,
                [
                    ("evidence", [f"Regional results: {code} Revenue 2023 100"]),
                    ("noise", ["Revenue paid to Us in 2023"] * 22),
                ],
                "regions",
            )
            citations = await search_pdf_pages(memory, f"{code.upper()} revenue 2023", 20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id.startswith("pdf:evidence:")

    asyncio.run(scenario())


def test_cancelled_snapshot_read_propagates_and_allows_retry(tmp_path):
    async def scenario():
        async with open_builtin_runtime(_config(tmp_path), candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            memory = await _store(runtime, [("left", ["Revenue 100"] * 30), ("right", ["Assets 200"] * 30)], "allowed")
            head = (await memory.list()).memory_ref
            started = asyncio.Event()

            class PausedSnapshot:
                async def search(self, request, /):
                    return await memory.search(request)

                async def get(self, request, /):
                    return await memory.get(request)

                async def list(self):
                    started.set()
                    await asyncio.Event().wait()

            task = asyncio.create_task(search_pdf_pages(PausedSnapshot(), "Compare revenue and assets", 20))
            try:
                await asyncio.wait_for(started.wait(), timeout=5)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            assert (await memory.list()).memory_ref == head
            citations = await search_pdf_pages(memory, "Compare revenue and assets", 20)
            assert len(citations) == 20
            for citation in citations:
                assert (await memory.get(GetMemoryEntryRequest(citation=citation))).entry.sources

    asyncio.run(scenario())
