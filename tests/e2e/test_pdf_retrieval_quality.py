"""Original and paraphrased evidence compete in the same persisted collection."""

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


@pytest.mark.parametrize(
    ("question", "target", "competitor", "count"),
    [
        (
            "What was AlderCo operating income in 2022?",
            "AlderCo operating income 2022 123",
            "BirchCo operating income profit earnings 2022 456 " * 8,
            21,
        ),
        (
            "AlderCo consolidated adjusted operating income",
            "AlderCo consolidated adjusted operating income 123",
            "BirchCo consolidated adjusted operating income profit earnings " * 8,
            45,
        ),
        ("What was AlderCo's capex amount?", "AlderCo capital spending 500", "BirchCo capex amount 600", 21),
        ("What was AlderCo capex in 2022?", "AlderCo capital spending 2022 500", "BirchCo capex 2022 600", 21),
        ("3M", "3M revenue 123", "3N revenue 456", 21),
        ("US", "US revenue 123", "UK revenue 456", 21),
        ("17", "Note 17 revenue 123", "Note 18 revenue 456", 21),
    ],
)
def test_original_and_paraphrased_pages_survive_competition_and_restart(tmp_path, question, target, competitor, count):
    async def scenario():
        config = _config(tmp_path)
        pages = tuple(
            page
            for name, texts in [("first", [target]), ("second", [competitor] * count)]
            for page in parse_pdf_document(PDFDocumentInput(document_id=name, content=_pdf_with_text(texts)))
        )
        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Competition", summary="PDF", idempotency_key="quality")
            )
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break
            assert len((await memory.list()).entries) == len(pages)
        async with open_builtin_runtime(config) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            citations = await search_pdf_pages(memory, question, limit=20)
            assert citations
            first = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert first.entry.sources[0].source_id.endswith(f":{pages[0].document_sha256}:1")
            assert first.entry.text == f"first\n{pages[0].text}".strip()

    asyncio.run(scenario())
