"""Indirect page-tree fields survive real ingestion, idempotency and restarts."""

import asyncio

import pytest

from powercontext.artifacts import MemoryCitation
from powercontext.builtin.artifacts.memory.canonical import normalize_text
from powercontext.builtin.runtime import GetMemoryEntryRequest, SubmitSourceObservation, open_builtin_runtime
from powercontext.builtin.scope import ScopeDraft
from powercontext.sources import manifest_for_definition
from powercontext.sources.pdf_pages import (
    PDF_PAGE_SOURCE_DEFINITION,
    PDFDocumentInput,
    parse_pdf_document,
    pdf_page_source_id,
    search_pdf_pages,
)
from tests.e2e.test_pdf_pages_evidence import _config, _observations, _PDFPagePipeline
from tests.test_pdf_page_tree_indirection import _document


@pytest.mark.parametrize("encrypted", [False, True])
def test_indirect_tree_pages_survive_duplicate_capture_and_two_restarts(tmp_path, encrypted):
    pages = parse_pdf_document(
        PDFDocumentInput(document_id="indirect-tree", content=_document(("/Count", "/Kids", "/Type"), encrypted))
    )
    expected = {
        pdf_page_source_id(p.document_id, p.document_sha256, p.page_number): normalize_text(
            f"{p.document_id}\n{p.text}"
        )
        for p in pages
    }
    config = _config(tmp_path)

    async def scenario():
        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(ScopeDraft(title="Allowed", summary="Pages", idempotency_key="allowed"))
            other = await runtime.scopes.create(ScopeDraft(title="Other", summary="Empty", idempotency_key="other"))
            observations = await _observations(pages)
            for observation in observations:
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break
            listing = await memory.list()
            assert len(listing.entries) == 3
            head = listing.memory_ref
            assert head is not None
            for observation in observations:
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            assert not (await memory.flush()).processed
            assert (await memory.list()).memory_ref == head

        for _ in range(2):
            async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
                memory = runtime.memory.for_scope(scope.scope_id)
                listing = await memory.list()
                assert listing.memory_ref == head and len(listing.entries) == 3
                actual = {}
                for record in listing.entries:
                    entry = record.entry
                    citation = MemoryCitation(
                        memory_ref=head, entry_id=entry.entry_id, entry_version_id=entry.entry_version_id
                    )
                    stored = (await memory.get(GetMemoryEntryRequest(citation=citation))).entry
                    actual[stored.sources[0].source_id] = stored.text
                assert actual == expected
                citations = await search_pdf_pages(memory, "Second", 20)
                assert len(citations) == 1
                entry = (await memory.get(GetMemoryEntryRequest(citation=citations[0]))).entry
                assert entry.sources[0].source_id == pdf_page_source_id("indirect-tree", pages[1].document_sha256, 2)
                assert entry.text == expected[entry.sources[0].source_id]
                assert await search_pdf_pages(runtime.memory.for_scope(other.scope_id), "Second", 20) == ()

    asyncio.run(scenario())
