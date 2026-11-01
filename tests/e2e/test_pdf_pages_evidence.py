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

"""Captured PDF pages survive Runtime persistence and stay retrievable by citation."""

from __future__ import annotations

import asyncio

import pytest

from powercontext.builtin.artifacts.memory import MemoryEntryInput
from powercontext.builtin.persistence.sqlite import SQLiteConfig
from powercontext.builtin.runtime import (
    BuiltinConfig,
    GetMemoryEntryRequest,
    SubmitSourceObservation,
    open_builtin_contexts,
    open_builtin_runtime,
)
from powercontext.builtin.scope import ScopeDraft
from powercontext.sources import (
    SourceDefinitionRegistry,
    SourceObservation,
    TextEvidence,
    manifest_for_definition,
    project_source_for_transport,
)
from powercontext.sources.csv_rows import (
    CSV_ROW_SOURCE_DEFINITION,
    CSVDocumentInput,
    parse_csv_document,
)
from powercontext.sources.pdf_pages import (
    PDF_PAGE_SOURCE_DEFINITION,
    PDFPageInput,
    pdf_page_source_id,
    search_pdf_pages,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY

DOCUMENT_ID = "annual-report"
OTHER_DOCUMENT_ID = "other-report"
PAGE_TEXT = (
    "Consolidated Statement of Income\n"
    "Net Revenue 86,392\n"
    "Operating Profit 11,512\n"
    "Net Income Attributable to PepsiCo 8,910\n"
)
OTHER_PAGE_TEXT = "Unrelated exhibit about indenture agreements between the parties.\n"


class _PDFPagePipeline:
    """Turn every captured page into one memory entry backed by its own Source."""

    async def extract(self, request, /) -> tuple[MemoryEntryInput, ...]:
        return tuple(
            MemoryEntryInput(
                kind="pdf-page",
                text=source.projection(TEXT_EVIDENCE_PROJECTION_KEY)["content"],
                sources=(source,),
            )
            for source in request.sources
        )


class _MixedPipeline:
    """Store captured pages and captured rows the way the Runtime receives them."""

    async def extract(self, request, /) -> tuple[MemoryEntryInput, ...]:
        return tuple(
            MemoryEntryInput(
                kind=source.source_type,
                text=source.projection(TEXT_EVIDENCE_PROJECTION_KEY)["content"],
                sources=(source,),
            )
            for source in request.sources
        )


def _page(document_id: str, digest: str, page_number: int, text: str) -> PDFPageInput:
    return PDFPageInput(
        document_id=document_id,
        document_sha256=digest,
        page_number=page_number,
        text=text,
    )


async def _observations(pages: tuple[PDFPageInput, ...]) -> list[SourceObservation]:
    registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))
    observations = []
    for page in pages:
        source = await registry.resolve(page)
        observations.append(project_source_for_transport(registry, source))
    return observations


def _config(tmp_path) -> BuiltinConfig:
    return BuiltinConfig(database=SQLiteConfig(url=f"sqlite+aiosqlite:///{tmp_path / 'pdf-pages.db'}"))


def test_captured_pdf_pages_persist_across_restart_and_are_retrievable_by_citation(tmp_path) -> None:
    pages = (
        _page(DOCUMENT_ID, "a" * 64, 1, PAGE_TEXT),
        _page(DOCUMENT_ID, "a" * 64, 2, ""),
        _page(DOCUMENT_ID, "a" * 64, 3, "Net cash provided by operating activities 10,811\n"),
    )
    config = _config(tmp_path)

    async def submit(scope_id: str) -> None:
        async with open_builtin_runtime(config) as runtime:
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(SubmitSourceObservation(scope_id=scope_id, observation=observation))

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Report", summary="PDF pages", idempotency_key="pdf-pages-report")
            )
            await submit(scope.scope_id)
            # A repeated submission must not add a second Source for the same page.
            await submit(scope.scope_id)

        async with open_builtin_contexts(config) as contexts:
            entries = await (await contexts.get(scope.scope_id)).sources.journal.entries()

        assert len(entries) == len(pages)
        persisted = {entry.source_ref.source_id: entry.source for entry in entries}
        assert set(persisted) == {
            pdf_page_source_id(page.document_id, page.document_sha256, page.page_number) for page in pages
        }

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            processed = 0
            for _ in range(len(pages) + 1):
                result = await memory.flush()
                if not result.processed:
                    break
                processed += result.source_count
            assert processed == len(pages)

            citations = await search_pdf_pages(memory, "net revenue operating profit", limit=20)

            assert citations
            assert len(citations) <= 20
            locations = set()
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                assert record.entry.sources
                for reference in record.entry.sources:
                    source = persisted[reference.source_id]
                    assert isinstance(source, SourceObservation)
                    evidence = TextEvidence.model_validate(source.projection(TEXT_EVIDENCE_PROJECTION_KEY))
                    assert evidence.source_type == "pdf-page"
                    assert record.entry.text == evidence.content.strip()
                    locations.add((evidence.metadata["document_id"], evidence.metadata["page_number"]))
            assert len(locations) == len(citations), "every citation must be a distinct page"
            assert ("annual-report", 1) in locations, "the supporting page must be retrievable"

    asyncio.run(scenario())


def test_search_pdf_pages_honours_the_limit_and_returns_distinct_pages(tmp_path) -> None:
    pages = tuple(
        _page(DOCUMENT_ID, "d" * 64, number, f"Operating profit and net revenue for page {number}\n")
        for number in range(1, 6)
    )
    config = _config(tmp_path)

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Report", summary="PDF pages", idempotency_key="pdf-pages-limit")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break

            limited = await search_pdf_pages(memory, "operating profit net revenue", limit=2)

            assert len(limited) == 2
            numbers = []
            for citation in limited:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                numbers.extend(reference.source_id.rsplit(":", 1)[1] for reference in record.entry.sources)
            assert len(set(numbers)) == len(numbers), "a page may not be returned twice"

            assert await search_pdf_pages(memory, "operating profit net revenue", limit=0) == ()

    asyncio.run(scenario())


def test_search_pdf_pages_returns_nothing_for_a_question_without_evidence(tmp_path) -> None:
    pages = (_page(DOCUMENT_ID, "e" * 64, 1, PAGE_TEXT),)
    config = _config(tmp_path)

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Report", summary="PDF pages", idempotency_key="pdf-pages-empty")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break

            assert await search_pdf_pages(memory, "zzzz qqqq xxxx", limit=10) == ()

    asyncio.run(scenario())


def test_a_scope_that_also_holds_other_sources_returns_only_pages(tmp_path) -> None:
    pages = (_page(DOCUMENT_ID, "9" * 64, 1, PAGE_TEXT),)
    config = _config(tmp_path)

    async def scenario() -> None:
        registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION, CSV_ROW_SOURCE_DEFINITION))
        row = parse_csv_document(
            CSVDocumentInput(document_id="rows", primary_key="code", content=b"code,label\n1,Net revenue\n")
        )
        row_observations = [project_source_for_transport(registry, await registry.resolve(value)) for value in row]

        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Mixed", summary="PDF pages and CSV rows", idempotency_key="pdf-pages-mixed")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            await runtime.ingestion.register(manifest_for_definition(CSV_ROW_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            for observation in row_observations:
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )

        async with open_builtin_runtime(config, candidate_pipeline=_MixedPipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + len(row_observations) + 1):
                if not (await memory.flush()).processed:
                    break

            citations = await search_pdf_pages(memory, "net revenue operating profit", limit=20)

            assert citations
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                assert [source.source_type for source in record.entry.sources] == ["pdf-page"]

    asyncio.run(scenario())


def test_a_question_in_analyst_vocabulary_reaches_the_page_that_documents_it(tmp_path) -> None:
    """A report states a concept in its own words, so the question must reach it anyway."""

    pages = (
        _page(DOCUMENT_ID, "7" * 64, 1, "Consolidated Statement of Cash Flows\nCapital spending (5,207)\n"),
        _page(DOCUMENT_ID, "7" * 64, 2, "Unrelated exhibit about indenture agreements between the parties.\n"),
    )
    config = _config(tmp_path)

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Report", summary="PDF pages", idempotency_key="pdf-pages-concept")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break

            citations = await search_pdf_pages(memory, "What was the FY2022 capex of the company?", limit=10)

            assert citations
            numbers = set()
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                numbers.update(reference.source_id.rsplit(":", 1)[1] for reference in record.entry.sources)
            assert numbers == {"1"}, "the page that documents capital spending must be reachable"

    asyncio.run(scenario())


def test_a_year_never_outranks_the_words_of_the_question(tmp_path) -> None:
    """A year appears on most pages of a report, so it may only order the pages."""

    filler = " ".join(f"exhibit {index} indenture agreements" for index in range(12))
    pages = (
        _page(DOCUMENT_ID, "e" * 64, 1, "Revenue Revenue Revenue Revenue Revenue\n"),
        _page(DOCUMENT_ID, "e" * 64, 2, f"Revenue 2022 2022 2022 {filler}\n"),
        *(
            _page(DOCUMENT_ID, "e" * 64, number, f"Schedule {number} of the indenture agreements.\n")
            for number in range(3, 15)
        ),
    )
    config = _config(tmp_path)

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Report", summary="PDF pages", idempotency_key="pdf-pages-year-order")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break

            citations = await search_pdf_pages(memory, "revenue 2022", limit=10)

            assert citations
            first = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            page = first.entry.sources[0].source_id.rsplit(":", 1)[1]
            assert page == "1", "the page that carries the words of the question must come first"

    asyncio.run(scenario())


def test_a_scope_that_holds_two_documents_keeps_every_citation_on_its_own_page(tmp_path) -> None:
    """A scope may hold several documents, and a citation still names one page of one document."""

    pages = (
        _page(
            DOCUMENT_ID, "b" * 64, 1, "Consolidated Statement of Income\nNet Revenue 86,392\nOperating Profit 11,512\n"
        ),
        _page(OTHER_DOCUMENT_ID, "c" * 64, 1, "Consolidated Statement of Income\nNet Revenue 4,321\n"),
    )
    config = _config(tmp_path)

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Report", summary="PDF pages", idempotency_key="pdf-pages-two-documents")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )

        async with open_builtin_contexts(config) as contexts:
            entries = await (await contexts.get(scope.scope_id)).sources.journal.entries()
        persisted = {entry.source_ref.source_id: entry.source for entry in entries}

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(len(pages) + 1):
                if not (await memory.flush()).processed:
                    break

            citations = await search_pdf_pages(memory, "operating profit net revenue", limit=10)

            assert citations
            locations = set()
            for citation in citations:
                record = await memory.get(GetMemoryEntryRequest(citation=citation))
                for reference in record.entry.sources:
                    source = persisted[reference.source_id]
                    assert isinstance(source, SourceObservation)
                    evidence = TextEvidence.model_validate(source.projection(TEXT_EVIDENCE_PROJECTION_KEY))
                    assert record.entry.text == evidence.content.strip()
                    locations.add((evidence.metadata["document_id"], evidence.metadata["page_number"]))
            assert ("annual-report", 1) in locations, "the page of the first document must be reachable"
            for document_id, _page_number in locations:
                assert document_id in {DOCUMENT_ID, OTHER_DOCUMENT_ID}

    asyncio.run(scenario())


def test_scoped_memories_keep_their_own_documents(tmp_path) -> None:
    first = (_page(DOCUMENT_ID, "f" * 64, 1, PAGE_TEXT),)
    second = (_page(OTHER_DOCUMENT_ID, "0" * 64, 1, OTHER_PAGE_TEXT),)
    config = _config(tmp_path)

    async def scenario() -> None:
        async with open_builtin_runtime(config) as runtime:
            assert runtime.scopes is not None
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            first_scope = await runtime.scopes.create(
                ScopeDraft(title="First", summary="PDF pages", idempotency_key="pdf-pages-first")
            )
            second_scope = await runtime.scopes.create(
                ScopeDraft(title="Second", summary="PDF pages", idempotency_key="pdf-pages-second")
            )
            for observation in await _observations(first):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=first_scope.scope_id, observation=observation)
                )
            for observation in await _observations(second):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=second_scope.scope_id, observation=observation)
                )

        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            first_memory = runtime.memory.for_scope(first_scope.scope_id)
            second_memory = runtime.memory.for_scope(second_scope.scope_id)
            for _ in range(3):
                for memory in (first_memory, second_memory):
                    if not (await memory.flush()).processed:
                        break

            first_citations = await search_pdf_pages(first_memory, "net revenue operating profit", limit=10)
            second_citations = await search_pdf_pages(second_memory, "net revenue operating profit", limit=10)

            assert first_citations
            assert not second_citations, "the other document must not leak into this scope"

            for citation in first_citations:
                record = await first_memory.get(GetMemoryEntryRequest(citation=citation))
                for reference in record.entry.sources:
                    assert reference.source_id.startswith("pdf:annual-report:")

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "question",
    ["dividend", " ".join(f"keyword{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(45)) + " tailneedle"],
)
def test_plural_wording_and_late_keywords_reach_real_stored_pages(tmp_path, question):
    pages = (_page("independent-report", "8" * 64, 1, "Dividends declared 123 tailneedle"),)
    config = _config(tmp_path)

    async def scenario():
        async with open_builtin_runtime(config, candidate_pipeline=_PDFPagePipeline()) as runtime:
            assert runtime.scopes is not None
            scope = await runtime.scopes.create(
                ScopeDraft(title="Evidence", summary="Independent wording", idempotency_key="wording")
            )
            await runtime.ingestion.register(manifest_for_definition(PDF_PAGE_SOURCE_DEFINITION))
            for observation in await _observations(pages):
                await runtime.ingestion.submit(
                    SubmitSourceObservation(scope_id=scope.scope_id, observation=observation)
                )
            memory = runtime.memory.for_scope(scope.scope_id)
            for _ in range(2):
                if not (await memory.flush()).processed:
                    break
        async with open_builtin_runtime(config) as runtime:
            memory = runtime.memory.for_scope(scope.scope_id)
            citations = await search_pdf_pages(memory, question, limit=20)
            assert len(citations) == 1
            record = await memory.get(GetMemoryEntryRequest(citation=citations[0]))
            assert record.entry.sources[0].source_id == pdf_page_source_id("independent-report", "8" * 64, 1)

    asyncio.run(scenario())
