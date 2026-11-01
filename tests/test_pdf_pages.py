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

"""Observable behavior of page-level PDF capture."""

from __future__ import annotations

import asyncio
import hashlib
import io
import re
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NullObject

from powercontext.artifacts import ArtifactRef
from powercontext.builtin.artifacts.memory import MemoryHit
from powercontext.builtin.runtime import MemoryEntryRecord, MemorySearchPage
from powercontext.sources import SourceDefinitionRegistry, TextEvidence, project_source_for_transport
from powercontext.sources.pdf_pages import (
    PDF_PAGE_SOURCE_DEFINITION,
    PDF_PAGE_SOURCE_NAME,
    PDF_PAGE_SOURCE_VERSION,
    PDFDocumentInput,
    PDFPageInput,
    PDFPageSource,
    parse_pdf_document,
    pdf_page_source_id,
    search_pdf_pages,
)
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY


class _RecordingMemory:
    """A scoped Memory that records the lookups a retrieval performs."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, request, /) -> MemorySearchPage:
        self.queries.append(request.query)
        return MemorySearchPage(memory_ref=None, mode=None)

    async def get(self, request, /) -> MemoryEntryRecord:
        raise AssertionError


def _lookups_of(question: str) -> list[str]:
    """Return the lookups the product sends to the Memory for one question."""

    memory = _RecordingMemory()
    assert asyncio.run(search_pdf_pages(memory, question, limit=5)) == ()
    return memory.queries


def _pdf_with_text(page_texts: list[str]) -> bytes:
    """Build a minimal PDF whose pages carry the given text lines."""

    count = len(page_texts)
    page_ids = [4 + index for index in range(count)]
    content_ids = [4 + count + index for index in range(count)]
    objects: dict[int, bytes] = {}
    kids = " ".join(f"{page_id} 0 R" for page_id in page_ids)
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode()
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    for index, text in enumerate(page_texts):
        objects[page_ids[index]] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_ids[index]} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        ).encode()
        escaped = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        draws = " ".join(f"({line}) Tj 0 -14 Td" for line in escaped.split("\n"))
        stream = f"BT /F1 12 Tf 72 720 Td {draws} ET".encode("latin-1")
        objects[content_ids[index]] = (
            b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"
        )

    document = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(objects):
        offsets[number] = len(document)
        document += f"{number} 0 obj\n".encode() + objects[number] + b"\nendobj\n"
    xref_offset = len(document)
    size = max(objects) + 1
    document += f"xref\n0 {size}\n".encode()
    document += b"0000000000 65535 f \n"
    for number in range(1, size):
        document += f"{offsets[number]:010d} 00000 n \n".encode()
    document += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode()
    return bytes(document)


def _blank_pdf(count: int) -> bytes:
    writer = PdfWriter()
    for _ in range(count):
        writer.add_blank_page(width=100, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def _parse(content: bytes, document_id: str = "report"):
    return parse_pdf_document(PDFDocumentInput(document_id=document_id, content=content))


def test_every_physical_page_is_kept_in_document_order() -> None:
    pages = _parse(_pdf_with_text(["First page", "Second page", "Third page"]))

    assert [page.page_number for page in pages] == [1, 2, 3]
    assert all(page.document_id == "report" for page in pages)
    assert "First page" in pages[0].text
    assert "Third page" in pages[2].text


def test_document_digest_covers_the_whole_input_file() -> None:
    content = _pdf_with_text(["Only page"])

    pages = _parse(content)

    assert pages[0].document_sha256 == hashlib.sha256(content).hexdigest()
    assert pages[0].document_sha256 == pages[0].document_sha256.lower()


def test_blank_pages_are_kept_as_empty_pages() -> None:
    pages = _parse(_blank_pdf(3))

    assert [page.page_number for page in pages] == [1, 2, 3]
    assert [page.text for page in pages] == ["", "", ""]


def test_a_blank_page_keeps_its_physical_position_between_text_pages() -> None:
    pages = _parse(_pdf_with_text(["First page", "", "Third page"]))

    assert [page.page_number for page in pages] == [1, 2, 3]
    assert "First page" in pages[0].text
    assert pages[1].text.strip() == ""
    assert "Third page" in pages[2].text


@pytest.mark.parametrize("raw", [b"", b"not a PDF", b"%PDF-1.7\ntruncated"])
def test_unusable_documents_fail_atomically(raw: bytes) -> None:
    with pytest.raises(ValueError):
        _parse(raw)


def test_a_missing_later_page_stream_fails_atomically_and_valid_retry_succeeds() -> None:
    original = _pdf_with_text(["First page revenue 123", "Second page assets 456"])
    assert b"/Contents 7 0 R" in original
    damaged = original.replace(b"/Contents 7 0 R", b"/Contents 9 0 R")

    with pytest.raises(ValueError, match="PDF page 2 could not be parsed"):
        _parse(damaged)

    retried = _parse(original)
    assert len(retried) == 2
    assert "assets 456" in retried[1].text


@pytest.mark.parametrize("generation", [0, 1])
@pytest.mark.parametrize("in_array", [False, True])
@pytest.mark.parametrize("stale_generation", [False, True])
def test_a_freed_later_page_stream_is_not_a_blank_page(generation, in_array, stale_generation) -> None:
    raw = _pdf_with_text(["First page", "Second page must not disappear"])
    head, tail = raw.split(b"xref\n", 1)
    lines = tail.splitlines(keepends=True)
    reference = f"7 {0 if stale_generation else generation} R".encode()
    replacement = b"/Contents " + (b"[" + reference + b"]" if in_array else reference)
    head = head.replace(b"/Contents 7 0 R", replacement)
    for number in range(1, 8):
        offset = head.index(f"{number} 0 obj\n".encode())
        lines[number + 1] = f"{offset:010d} 00000 n \n".encode()
    lines[8] = f"0000000000 {generation:05d} f \n".encode()
    # Changing the page dictionary length requires updating the xref offset.
    raw = head + b"xref\n" + b"".join(lines)
    raw = re.sub(rb"startxref\n\d+", b"startxref\n" + str(len(head)).encode(), raw)

    with pytest.raises(ValueError, match="PDF page 2 could not be parsed"):
        _parse(raw)


def test_a_missing_reference_in_a_contents_array_is_rejected() -> None:
    raw = _pdf_with_text(["Must not disappear"])
    raw = raw.replace(b"/Contents 5 0 R", b"/Contents [5 0 R 9 0 R]")
    with pytest.raises(ValueError):
        _parse(raw)


@pytest.mark.parametrize("contents", [NullObject(), ArrayObject(), ArrayObject([DecodedStreamObject()])])
def test_legal_empty_content_stream_forms_remain_readable(contents) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=200)
    page[NameObject("/Contents")] = contents
    buffer = io.BytesIO()
    writer.write(buffer)

    assert _parse(buffer.getvalue())[0].text == ""


def test_a_content_dictionary_without_a_stream_is_rejected() -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=200)
    page[NameObject("/Contents")] = DictionaryObject()
    buffer = io.BytesIO()
    writer.write(buffer)

    with pytest.raises(ValueError, match="PDF page 1 could not be parsed"):
        _parse(buffer.getvalue())


def test_a_live_indirect_null_contents_is_still_a_legal_blank_page() -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=100, height=200)
    page[NameObject("/Contents")] = writer._add_object(NullObject())
    buffer = io.BytesIO()
    writer.write(buffer)
    assert _parse(buffer.getvalue())[0].text == ""


def test_long_page_text_and_table_numbers_are_not_truncated_or_moved() -> None:
    body = "Revenue 12345 Assets 67890 Cafe " * 350
    pages = _parse(_pdf_with_text([body, "Separate page 98765"]))

    assert len(pages[0].text.encode("utf-8")) > 8192
    assert pages[0].text.count("12345") == 350
    assert pages[0].text.count("67890") == 350
    assert "98765" not in pages[0].text
    assert "12345" not in pages[1].text


def test_extractable_accented_text_and_punctuation_are_preserved() -> None:
    pages = _parse(_pdf_with_text(["Café résumé (123.45) 6,789", "Next page"]))

    assert "Café" in pages[0].text
    assert "résumé" in pages[0].text
    assert "(123.45)" in pages[0].text
    assert "6,789" in pages[0].text
    assert "Café" not in pages[1].text


@pytest.mark.parametrize("document_id", ["", "   "])
def test_a_blank_document_id_is_rejected(document_id: str) -> None:
    with pytest.raises(ValueError):
        parse_pdf_document(PDFDocumentInput(document_id=document_id, content=_blank_pdf(1)))


def test_a_document_without_pages_is_rejected() -> None:
    writer = PdfWriter()
    buffer = io.BytesIO()
    writer.write(buffer)

    with pytest.raises(ValueError):
        _parse(buffer.getvalue())


def test_a_pdf_that_needs_a_real_password_is_rejected() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=200)
    writer.encrypt(user_password="secret", owner_password="owner")  # noqa: S106 - test PDF credential, not a secret.
    buffer = io.BytesIO()
    writer.write(buffer)

    with pytest.raises(ValueError):
        _parse(buffer.getvalue())


def test_a_pdf_with_an_empty_user_password_is_readable() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=200)
    writer.encrypt(user_password="", owner_password="owner")  # noqa: S106 - test PDF credential, not a secret.
    buffer = io.BytesIO()
    writer.write(buffer)

    pages = _parse(buffer.getvalue())

    assert [page.page_number for page in pages] == [1]
    assert pages[0].text == ""


def test_a_revised_document_produces_new_page_identities() -> None:
    original = _pdf_with_text(["First page"])
    revised = _pdf_with_text(["First page", "Second page"])

    original_pages = _parse(original)
    revised_pages = _parse(revised)

    original_source = pdf_page_source_id(original_pages[0].document_id, original_pages[0].document_sha256, 1)
    revised_source = pdf_page_source_id(revised_pages[0].document_id, revised_pages[0].document_sha256, 1)
    assert original_source != revised_source


def test_page_identity_is_stable_and_separates_documents() -> None:
    digest = "a" * 64

    first = pdf_page_source_id("report", digest, 7)
    again = pdf_page_source_id("report", digest, 7)

    assert first == again
    assert first != pdf_page_source_id("report", digest, 8)
    assert first != pdf_page_source_id("other", digest, 7)


def test_page_identity_separates_documents_that_contain_the_separator() -> None:
    digest = "b" * 64

    assert pdf_page_source_id("a:b", digest, 1) != pdf_page_source_id("a", digest, 1)


def test_page_identity_stays_within_the_source_id_limit() -> None:
    digest = "c" * 64

    identity = pdf_page_source_id("d" * 400, digest, 12)

    assert len(identity) <= 256
    assert identity != pdf_page_source_id("e" * 400, digest, 12)


def test_the_definition_describes_the_page_source() -> None:
    assert PDF_PAGE_SOURCE_NAME == "pdf-page"
    assert PDF_PAGE_SOURCE_VERSION == "1"
    assert PDF_PAGE_SOURCE_DEFINITION.name == "pdf-page"
    assert PDF_PAGE_SOURCE_DEFINITION.version == "1"
    assert PDF_PAGE_SOURCE_DEFINITION.input_class is PDFPageInput
    assert PDF_PAGE_SOURCE_DEFINITION.source_class is PDFPageSource


def test_a_captured_page_exposes_its_document_identity_and_text() -> None:
    page = _parse(_pdf_with_text(["Net revenue 86,392"]))[0]
    registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))

    source = asyncio.run(registry.resolve(page))

    assert source.name == pdf_page_source_id(page.document_id, page.document_sha256, page.page_number)
    assert source.materialization.value == "captured"
    assert asyncio.run(registry.read(source)) == page
    assert asyncio.run(registry.resolve(page)).name == source.name


def test_the_text_evidence_projection_matches_the_page_contract() -> None:
    page = _parse(_pdf_with_text(["Net revenue 86,392"]))[0]
    registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))
    source = asyncio.run(registry.resolve(page))

    observation = project_source_for_transport(registry, source)
    evidence = TextEvidence.model_validate(observation.projection(TEXT_EVIDENCE_PROJECTION_KEY))

    assert evidence.source_type == "pdf-page"
    assert evidence.source_id == source.name
    assert evidence.content == f"{page.document_id}\n{page.text}"
    assert evidence.metadata == {
        "document_id": page.document_id,
        "document_sha256": page.document_sha256,
        "page_number": page.page_number,
    }


def test_distinct_pages_of_one_document_have_distinct_identities() -> None:
    pages = _parse(_pdf_with_text(["First page", "Second page"]))
    registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))

    names = {asyncio.run(registry.resolve(page)).name for page in pages}

    assert len(names) == len(pages)


def test_every_original_keyword_of_a_long_question_is_looked_up() -> None:
    """A long question must not lose a keyword to the budget of the steps after it."""

    keywords = [
        "alphas",
        "bravos",
        "charlies",
        "deltas",
        "echos",
        "foxtrots",
        "gammas",
        "hotels",
        "indias",
        "juliets",
        "kilos",
        "lambdas",
        "mikes",
        "novas",
        "osagas",
        "papas",
        "queens",
        "romeos",
        "santas",
        "tangos",
    ]

    queries = _lookups_of(" ".join(keywords))

    for keyword in keywords:
        assert keyword in queries, f"the keyword {keyword} must reach the Memory"
    assert len(queries) <= 40, "the number of lookups must stay bounded"


def test_plural_concept_wording_is_reachable_from_a_singular_question() -> None:
    assert "dividends" in _lookups_of("dividend")
    assert "revenues" in _lookups_of("revenue")


def test_question_keywords_after_the_twentieth_and_fortieth_word_are_kept() -> None:
    keywords = [f"keyword{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(45)]
    queries = _lookups_of(" ".join(keywords))
    assert set(keywords) <= set(queries)


def test_a_fiscal_year_is_looked_up_as_the_year_the_document_states() -> None:
    queries = _lookups_of("What was the FY2022 net revenue?")

    assert "2022" in queries
    assert "fy2022" not in queries


def test_a_financial_abbreviation_is_looked_up_as_the_concept_it_names() -> None:
    depreciation_queries = _lookups_of("How much was the D&A charge in FY2022?")

    assert "depreciation" in depreciation_queries
    assert "amortization" in depreciation_queries

    profit_queries = _lookups_of("Where does the filing present the P&L?")

    assert "profit" in profit_queries
    assert "loss" in profit_queries
    assert "income" in profit_queries


def test_a_term_is_not_looked_up_as_a_different_word() -> None:
    """An adverb must not reach the pages that only use another word."""

    queries = _lookups_of("Which geographies does the company primarily operate in?")

    assert "primarily" in queries
    assert "primary" not in queries
    assert "operate" in queries


def test_a_document_id_with_surrounding_whitespace_is_kept_as_it_is() -> None:
    pages = _parse(_pdf_with_text(["Only page"]), document_id=" annual report ")
    registry = SourceDefinitionRegistry((PDF_PAGE_SOURCE_DEFINITION,))

    source = asyncio.run(registry.resolve(pages[0]))

    assert pages[0].document_id == " annual report "
    assert source.name == pdf_page_source_id(" annual report ", pages[0].document_sha256, 1)
    observation = project_source_for_transport(registry, source)
    evidence = TextEvidence.model_validate(observation.projection(TEXT_EVIDENCE_PROJECTION_KEY))
    assert evidence.content == f"{pages[0].document_id}\n{pages[0].text}"
    assert evidence.metadata["document_id"] == " annual report "


def test_a_page_that_carries_only_whitespace_has_no_text() -> None:
    pages = _parse(_pdf_with_text(["   \t  ", "Real content"]))

    assert pages[0].text == ""
    assert "Real content" in pages[1].text


@pytest.mark.parametrize(("word", "wanted", "unwanted"), [("taxes", "tax", "taxe"), ("boxes", "box", "boxe")])
def test_es_plural_lookup_does_not_generate_a_nonword(word, wanted, unwanted):
    queries = _lookups_of(word)
    assert wanted in queries
    assert unwanted not in queries


@pytest.mark.parametrize("count", [45, 100, 256])
def test_long_question_preserves_all_words_with_a_finite_lookup_budget(count):
    words = [f"word{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(count)]
    queries = _lookups_of(" ".join(words))
    assert set(words) <= set(queries)
    assert len(queries) <= 256


def test_over_budget_question_fails_before_any_memory_search():
    words = [f"word{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(257)]
    memory = _RecordingMemory()
    with pytest.raises(ValueError, match="requires 257 searches; limit is 256"):
        asyncio.run(search_pdf_pages(memory, " ".join(words)))
    assert memory.queries == []


def test_search_cancellation_is_propagated_without_returning_partial_results():
    class WaitingMemory(_RecordingMemory):
        async def search(self, request, /):
            self.queries.append(request.query)
            await asyncio.Event().wait()

    async def scenario():
        memory = WaitingMemory()
        task = asyncio.create_task(search_pdf_pages(memory, "revenue"))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(memory.queries) == 1

    asyncio.run(scenario())


class _BudgetMemory:
    def __init__(self, *, duplicates=False, width=40, sources=(), wait_get=False):
        self.searches = 0
        self.gets = 0
        self.duplicates = duplicates
        self.width = width
        self.sources = sources
        self.wait_get = wait_get
        self.get_started = asyncio.Event()

    async def search(self, request, /):
        offset = 0 if self.duplicates else self.searches * self.width
        self.searches += 1
        return MemorySearchPage(
            memory_ref=None,
            mode=None,
            hits=tuple(
                MemoryHit(
                    memory_ref=ArtifactRef(family="memory", artifact_id="budget", revision=1),
                    entry_id=f"entry-{offset + i}",
                    entry_version_id=f"version-{offset + i}",
                    text="candidate",
                    score=1.0,
                    matched_by=(),
                )
                for i in range(self.width)
            ),
        )

    async def get(self, request, /):
        self.gets += 1
        self.get_started.set()
        if self.wait_get:
            await asyncio.Event().wait()
        return SimpleNamespace(entry=SimpleNamespace(sources=self.sources))


def _budget_question():
    return " ".join(f"word{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(256))


@pytest.mark.parametrize("duplicates", [False, True])
def test_full_search_budget_with_hits_bounds_duplicates_and_nonpage_gets(duplicates):
    memory = _BudgetMemory(duplicates=duplicates)
    assert asyncio.run(search_pdf_pages(memory, _budget_question())) == ()
    assert memory.searches == 256
    assert memory.gets == (40 if duplicates else 10240)


def test_oversized_search_response_fails_before_get():
    memory = _BudgetMemory(width=41)
    with pytest.raises(ValueError, match="candidate hit budget"):
        asyncio.run(search_pdf_pages(memory, "unique"))
    assert memory.searches == 1 and memory.gets == 0


def test_candidate_total_overflow_is_explicit(monkeypatch):
    monkeypatch.setattr("powercontext.sources.pdf_pages._MAX_CANDIDATE_HITS", 40)
    memory = _BudgetMemory()
    with pytest.raises(ValueError, match="candidate hit budget"):
        asyncio.run(search_pdf_pages(memory, "unique another"))
    assert memory.searches == 2 and memory.gets == 0


def test_get_overflow_returns_no_partial_citations(monkeypatch):
    monkeypatch.setattr("powercontext.sources.pdf_pages._MAX_MEMORY_GETS", 2)
    source = SimpleNamespace(source_type="pdf-page", source_id="page")
    memory = _BudgetMemory(sources=(source,))
    with pytest.raises(ValueError, match="Memory get budget"):
        asyncio.run(search_pdf_pages(memory, "unique", limit=20))
    assert memory.gets == 2


def test_source_fanout_overflow_is_explicit():
    source = SimpleNamespace(source_type="non-page", source_id="unrelated")
    memory = _BudgetMemory(sources=(source,) * 257)
    with pytest.raises(ValueError, match="source fan-out budget"):
        asyncio.run(search_pdf_pages(memory, "unique"))
    assert memory.gets == 1


def test_get_cancellation_propagates_without_partial_citations():
    async def scenario():
        memory = _BudgetMemory(wait_get=True)
        task = asyncio.create_task(search_pdf_pages(memory, "unique"))
        await memory.get_started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert memory.gets == 1

    asyncio.run(scenario())
