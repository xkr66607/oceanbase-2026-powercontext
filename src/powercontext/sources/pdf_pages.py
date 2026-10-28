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

"""Page-level capture and evidence retrieval for offline PDF documents.

A PDF document is read once and exposed as one captured Source per physical
page. Every page keeps its document identity, the digest of the whole input
file and its 1-based physical page number, so a retrieval citation resolves
back to an exact page of an exact document revision. Empty pages are kept as
pages with empty text, because a physical page that carries no extractable
text is still a physical page of the document.

The retrieval side answers a natural-language question with the pages that
support it. It searches the scoped Memory that already holds the captured
pages, so every returned citation is a real Memory entry that can be read
back through the public Memory API.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol
from urllib.parse import quote

from pydantic import BaseModel
from pypdf import PageObject, PdfReader

from powercontext.limits import MAX_SOURCE_ID_LENGTH
from powercontext.sources.definitions import AdapterSourceDefinition, SourceDefinition
from powercontext.sources.models import Source, SourceMaterialization, SourceRef
from powercontext.sources.projections import TEXT_EVIDENCE_PROJECTION_KEY, TextEvidence

if TYPE_CHECKING:
    from powercontext.artifacts import MemoryCitation
    from powercontext.builtin.artifacts.memory.models import MemoryHit
    from powercontext.builtin.runtime import (
        GetMemoryEntryRequest,
        MemoryEntryRecord,
        MemorySearchPage,
        SearchMemoryRequest,
    )

PDF_PAGE_SOURCE_NAME = "pdf-page"
PDF_PAGE_SOURCE_VERSION = "1"

_IDENTITY_PREFIX = "pdf:"
_HASHED_IDENTITY_PREFIX = "pdf-h:"
_IDENTITY_SEPARATOR = ":"

_TOKEN = re.compile(r"[a-z0-9]+")

# Question-frame words carry no evidence signal for a financial report. A rare
# but useless term would otherwise dominate an inverse-document-weighted
# score, because rarity is exactly what such a term looks like.
_QUERY_STOP_WORDS = frozenset({
    "a",
    "about",
    "above",
    "after",
    "again",
    "all",
    "also",
    "am",
    "an",
    "and",
    "any",
    "are",
    "as",
    "at",
    "be",
    "because",
    "been",
    "before",
    "being",
    "below",
    "between",
    "both",
    "but",
    "by",
    "can",
    "could",
    "did",
    "do",
    "does",
    "doing",
    "don",
    "down",
    "during",
    "each",
    "few",
    "for",
    "from",
    "further",
    "had",
    "has",
    "have",
    "having",
    "he",
    "her",
    "here",
    "hers",
    "herself",
    "him",
    "himself",
    "his",
    "how",
    "i",
    "if",
    "in",
    "into",
    "is",
    "it",
    "its",
    "itself",
    "just",
    "me",
    "more",
    "most",
    "my",
    "myself",
    "no",
    "nor",
    "not",
    "now",
    "of",
    "off",
    "on",
    "once",
    "only",
    "or",
    "other",
    "ought",
    "our",
    "ours",
    "ourselves",
    "out",
    "over",
    "own",
    "same",
    "she",
    "should",
    "so",
    "some",
    "such",
    "than",
    "that",
    "the",
    "their",
    "theirs",
    "them",
    "themselves",
    "then",
    "there",
    "these",
    "they",
    "this",
    "those",
    "through",
    "to",
    "too",
    "under",
    "until",
    "up",
    "very",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "which",
    "while",
    "who",
    "whom",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
    "yours",
    "yourself",
    "yourselves",
    # question frame
    "answer",
    "calculate",
    "defining",
    "details",
    "given",
    "give",
    "mean",
    "means",
    "perspective",
    "provide",
    "question",
    "questions",
    "report",
    "respond",
    "response",
    "shown",
    "show",
    "state",
    "use",
    "used",
    "using",
    "within",
})

_MAX_QUERY_TERMS = 20
_MAX_SEARCHES = 24
_MAX_LOOKUPS = 32
_CANDIDATES_PER_TERM = 40

# Financial concepts and the surface forms a report uses for them. The list
# describes the language of financial statements in general, so a question that
# names one concept in the vocabulary of an analyst can still reach the page
# that documents it in the vocabulary of the filing.
_FINANCE_CONCEPT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("revenue", "revenues", "sales"),
    ("income", "profit", "earnings"),
    ("ebitda", "depreciation", "amortization"),
    ("capex", "capital", "expenditure", "expenditures", "spending"),
    ("restructuring", "impairment", "severance"),
    ("pension", "retirement", "postretirement", "benefits"),
    ("tax", "taxes"),
    ("cash", "flow", "flows"),
    ("debt", "borrowings", "credit"),
    ("liquidity",),
    ("equity", "stockholders"),
    ("assets", "liabilities"),
    ("segment", "segments", "division", "divisions"),
    ("geography", "geographies", "geographic", "region", "regions"),
    ("competition", "competitors", "competitive"),
    ("market", "markets", "risk", "risks"),
    ("legal", "litigation", "claim", "claims", "dispute", "disputes"),
    ("property", "properties", "facility", "facilities", "plant", "plants"),
    ("employee", "employees", "workforce"),
    ("share", "shares", "stock", "dividend", "dividends"),
    ("lease", "leases"),
    ("goodwill",),
    ("inventory", "inventories"),
    ("receivable", "receivables", "payable", "payables"),
    ("acquisition", "acquisitions", "divestiture"),
    ("commodity", "commodities"),
    ("currency", "currencies", "exchange"),
    ("insurance",),
    ("compensation",),
    ("compliance",),
)


def _singular(term: str) -> str:
    """Reduce one term to its singular form for concept lookup."""

    if len(term) > 4 and term.endswith("ies"):
        return term[:-3] + "y"
    if len(term) > 4 and term.endswith("sses"):
        return term[:-2]
    if len(term) > 3 and term.endswith("s") and not term.endswith(("ss", "us", "is")):
        return term[:-1]
    return term


def _finance_concepts() -> dict[str, tuple[str, ...]]:
    """Index every surface form of every financial concept by its variants."""

    index: dict[str, tuple[str, ...]] = {}
    for group in _FINANCE_CONCEPT_GROUPS:
        for member in group:
            index[_singular(member)] = tuple(form for form in group if form != member)
    return index


_FINANCE_CONCEPTS = _finance_concepts()


def _finance_related(term: str) -> tuple[str, ...]:
    """Return the other surface forms of the financial concept of one term."""

    for key in (_singular(term), term, _stem(term)):
        related = _FINANCE_CONCEPTS.get(key)
        if related:
            return related
    return ()


class PDFDocumentInput(BaseModel):
    """One offline PDF document offered for page-level capture."""

    document_id: str
    content: bytes


class PDFPageInput(BaseModel):
    """One physical page of an offline PDF document."""

    document_id: str
    document_sha256: str
    page_number: int
    text: str


class PDFPageSource(Source):
    """A captured physical page that keeps its complete document identity."""

    source_id: str
    document_id: str
    document_sha256: str
    page_number: int
    text: str


def pdf_page_source_id(document_id: str, document_sha256: str, page_number: int) -> str:
    """Build the stable, delimiter-safe identity of one physical PDF page.

    The identity is determined by the document id, the digest of the whole
    input file and the physical page number, so a revised file produces new
    identities while old citations keep pointing at the original revision.
    Both components are percent-encoded, which keeps the ``:`` separator from
    becoming ambiguous.

    >>> pdf_page_source_id("report", "0" * 64, 3)
    'pdf:report:0000000000000000000000000000000000000000000000000000000000000000:3'
    """

    identity = (
        f"{_IDENTITY_PREFIX}{quote(document_id, safe='')}{_IDENTITY_SEPARATOR}"
        f"{document_sha256}{_IDENTITY_SEPARATOR}{page_number}"
    )
    if len(identity) <= MAX_SOURCE_ID_LENGTH:
        return identity
    return f"{_HASHED_IDENTITY_PREFIX}{_identity_digest(document_id, document_sha256, page_number)}"


def _identity_digest(document_id: str, document_sha256: str, page_number: int) -> str:
    """Digest one identity triple without letting the components be ambiguous.

    The triple is encoded as a JSON array, so an id that contains a NUL or
    another separator can never be read as a different triple.
    """

    encoded = json.dumps([document_id, document_sha256, page_number], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def parse_pdf_document(value: PDFDocumentInput) -> tuple[PDFPageInput, ...]:
    """Parse one offline PDF document into its validated physical pages.

    The whole document is read and every page is extracted before any page is
    returned, so a damaged document never yields a partial result. Physical
    pages are returned in document order and numbered from one, and a page
    without extractable text is returned with empty text instead of being
    dropped.

    >>> from io import BytesIO
    >>> from pypdf import PdfWriter
    >>> writer = PdfWriter()
    >>> _ = writer.add_blank_page(width=100, height=200)
    >>> buffer = BytesIO()
    >>> _ = writer.write(buffer)
    >>> pages = parse_pdf_document(PDFDocumentInput(document_id="doc", content=buffer.getvalue()))
    >>> [(page.page_number, page.text) for page in pages]
    [(1, '')]
    """

    document_id = value.document_id
    _validate_document_id(document_id)
    content = value.content
    if not content:
        raise ValueError("PDF document must not be empty")  # noqa: TRY003

    digest = hashlib.sha256(content).hexdigest()
    texts = _extract_pages(content)
    return tuple(
        PDFPageInput(
            document_id=document_id,
            document_sha256=digest,
            page_number=number,
            text=text,
        )
        for number, text in enumerate(texts, start=1)
    )


class PDFPageSourceAdapter:
    """Resolve and read the runtime's page-level PDF Source."""

    input_class = PDFPageInput
    name = PDF_PAGE_SOURCE_NAME
    source_class = PDFPageSource

    async def resolve(self, value: PDFPageInput, /) -> PDFPageSource:
        source_id = pdf_page_source_id(value.document_id, value.document_sha256, value.page_number)
        return PDFPageSource(
            name=source_id,
            source_id=source_id,
            materialization=SourceMaterialization.CAPTURED,
            document_id=value.document_id,
            document_sha256=value.document_sha256,
            page_number=value.page_number,
            text=value.text,
        )

    async def read(self, source: PDFPageSource, /) -> PDFPageInput:
        return PDFPageInput(
            document_id=source.document_id,
            document_sha256=source.document_sha256,
            page_number=source.page_number,
            text=source.text,
        )


class PDFPageTextEvidenceProjection:
    """Expose one captured PDF page as standard textual evidence."""

    name = TEXT_EVIDENCE_PROJECTION_KEY.name
    version = TEXT_EVIDENCE_PROJECTION_KEY.version
    source_class = PDFPageSource
    output_class: type[BaseModel] = TextEvidence

    def project(self, source: PDFPageSource, /) -> TextEvidence:
        return TextEvidence(
            source_type=PDF_PAGE_SOURCE_NAME,
            source_id=source.source_id,
            content=f"{source.document_id}\n{source.text}",
            metadata={
                "document_id": source.document_id,
                "document_sha256": source.document_sha256,
                "page_number": source.page_number,
            },
        )


PDF_PAGE_SOURCE_ADAPTER = PDFPageSourceAdapter()
PDF_PAGE_SOURCE_DEFINITION: SourceDefinition[PDFPageInput, PDFPageSource, PDFPageInput] = AdapterSourceDefinition(
    PDF_PAGE_SOURCE_ADAPTER,
    version=PDF_PAGE_SOURCE_VERSION,
    projections=(PDFPageTextEvidenceProjection(),),
)


class _ScopedMemory(Protocol):
    """The scoped Memory surface used to retrieve page evidence."""

    async def search(self, request: SearchMemoryRequest, /) -> MemorySearchPage: ...

    async def get(self, request: GetMemoryEntryRequest, /) -> MemoryEntryRecord: ...


async def search_pdf_pages(
    memory: _ScopedMemory,
    question: str,
    limit: int = 10,
) -> tuple[MemoryCitation, ...]:
    """Return exact page citations for one natural-language question.

    Candidates come from the scoped Memory that already holds the captured
    pages. Every query term is looked up on its own and the per-term rankings
    are fused, because a page that answers the question with one decisive term
    is otherwise dropped by a coverage gate that expects the whole question.
    A question that names a financial concept in the vocabulary of an analyst
    also looks up the other surface forms of that concept, because a report
    documents the concept in its own words. Each returned citation is
    resolved back to the Memory entry that owns it, and one physical page is
    returned at most once.
    """

    from powercontext.artifacts import MemoryCitation
    from powercontext.builtin.runtime import GetMemoryEntryRequest

    if limit < 1:
        return ()
    terms = _query_terms(question)
    if not terms:
        return ()

    candidates = await _collect_candidates(memory, _concept_lookups(terms))
    if not candidates:
        return ()

    citations: list[MemoryCitation] = []
    seen_sources: set[str] = set()
    for hit in _rank(candidates):
        citation = MemoryCitation(
            memory_ref=hit.memory_ref,
            entry_id=hit.entry_id,
            entry_version_id=hit.entry_version_id,
        )
        record = await memory.get(GetMemoryEntryRequest(citation=citation))
        page_source = _single_page_source(record.entry.sources)
        if page_source is None:
            continue
        source_id = page_source.source_id
        if source_id in seen_sources:
            continue
        seen_sources.add(source_id)
        citations.append(citation)
        if len(citations) >= limit:
            break
    return tuple(citations)


def _single_page_source(sources: Sequence[SourceRef]) -> SourceRef | None:
    """Return the one captured page of an entry, when the entry holds exactly one.

    An entry that carries another kind of Source is not a page citation, so it
    never becomes one.
    """

    pages = [source for source in sources if source.source_type == PDF_PAGE_SOURCE_NAME]
    if len(pages) != 1:
        return None
    return pages[0]


async def _collect_candidates(
    memory: _ScopedMemory, lookups: Sequence[str]
) -> dict[tuple[str, str], tuple[float, MemoryHit]]:
    """Gather the page candidates that mention any query term.

    Every term is looked up on its own, so the scoped Memory keeps all pages
    that mention it instead of only the pages that cover a quarter of the
    whole question. The per-term rankings are fused by reciprocal rank
    fusion, which is the score the Memory service already reports per hit.
    """

    from powercontext.builtin.runtime import SearchMemoryRequest

    collected: dict[tuple[str, str], tuple[float, MemoryHit]] = {}
    for variant in lookups:
        page = await memory.search(SearchMemoryRequest(query=variant, mode="fts", limit=_CANDIDATES_PER_TERM))
        for hit in page.hits:
            key = (hit.entry_id, hit.entry_version_id)
            score, existing = collected.get(key, (0.0, hit))
            collected[key] = (score + float(hit.score), existing)
    return collected


def _rank(candidates: dict[tuple[str, str], tuple[float, MemoryHit]]) -> list[MemoryHit]:
    """Order the fused candidates, breaking ties deterministically."""

    ordered = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))
    return [hit for _, (_, hit) in ordered]


def _lookups(terms: Sequence[str]) -> list[str]:
    """Return the distinct search terms, including a stemmed variant."""

    lookups: list[str] = []
    for term in terms:
        for variant in (term, _stem(term)):
            if variant and variant not in lookups:
                lookups.append(variant)
    return lookups


def _concept_lookups(terms: Sequence[str]) -> tuple[str, ...]:
    """Return the lookups of one question, including its financial concepts.

    A question often names a financial concept in the vocabulary of an
    analyst, while the report documents that concept in its own words. The
    other surface forms of every concept the question mentions are added as
    further lookups, so the page that carries the concept is reachable even
    when the question never repeats the wording of the report.
    """

    lookups = list(_lookups(terms)[:_MAX_SEARCHES])
    seen = set(lookups)
    for term in terms:
        for related in _finance_related(term):
            if related in seen:
                continue
            seen.add(related)
            lookups.append(related)
    return tuple(lookups[:_MAX_LOOKUPS])


def _query_terms(question: str) -> tuple[str, ...]:
    """Extract the distinct content terms of one question."""

    terms: list[str] = []
    for token in _TOKEN.findall(question.lower()):
        if token in _QUERY_STOP_WORDS:
            continue
        if len(token) < 2 and not token.isdigit():
            continue
        if token not in terms:
            terms.append(token)
    return tuple(terms[:_MAX_QUERY_TERMS])


def _stem(token: str) -> str:
    """Reduce one token to a comparable form so related wordings still match."""

    value = token
    if len(value) > 4 and value.endswith("ies"):
        return value[:-3] + "y"
    if len(value) > 4 and value.endswith("sses"):
        return value[:-2]
    if len(value) > 3 and value.endswith("s") and not value.endswith(("ss", "us", "is")):
        value = value[:-1]
    if len(value) > 6 and value.endswith("ally"):
        return value[:-4] + "al"
    if len(value) > 5 and value.endswith("ing"):
        return value[:-3]
    if len(value) > 5 and value.endswith("ed"):
        return value[:-2]
    if len(value) > 5 and value.endswith("ly"):
        return value[:-2]
    return value


def _validate_document_id(document_id: str) -> None:
    if not document_id:
        raise ValueError("document_id must not be empty")  # noqa: TRY003
    if not document_id.strip():
        raise ValueError("document_id must not be blank")  # noqa: TRY003
    if document_id != document_id.strip():
        raise ValueError("document_id must not contain leading or trailing whitespace")  # noqa: TRY003


def _extract_pages(content: bytes) -> list[str]:
    """Extract every physical page of one PDF document, or fail atomically."""

    reader = _open_reader(content)
    pages = _read_pages(reader)
    if not pages:
        raise ValueError("PDF document must contain at least one page")  # noqa: TRY003

    texts: list[str] = []
    for number, page in enumerate(pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception as error:
            raise ValueError(f"PDF page {number} could not be parsed: {type(error).__name__}") from error  # noqa: TRY003
        texts.append(text)
    return texts


def _open_reader(content: bytes) -> PdfReader:
    """Open one PDF document, unlocking it when it only needs an empty password."""

    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as error:
        raise ValueError(f"PDF document could not be read: {type(error).__name__}") from error  # noqa: TRY003
    if not reader.is_encrypted:
        return reader
    try:
        opened = reader.decrypt("")
    except Exception as error:
        raise ValueError(f"PDF document could not be read: {type(error).__name__}") from error  # noqa: TRY003
    if not opened:
        raise ValueError("PDF document requires a password")  # noqa: TRY003
    return reader


def _read_pages(reader: PdfReader) -> list[PageObject]:
    """Read the physical pages of one opened PDF document."""

    try:
        return list(reader.pages)
    except Exception as error:
        raise ValueError(f"PDF document could not be read: {type(error).__name__}") from error  # noqa: TRY003


__all__ = [
    "PDF_PAGE_SOURCE_ADAPTER",
    "PDF_PAGE_SOURCE_DEFINITION",
    "PDF_PAGE_SOURCE_NAME",
    "PDF_PAGE_SOURCE_VERSION",
    "PDFDocumentInput",
    "PDFPageInput",
    "PDFPageSource",
    "PDFPageSourceAdapter",
    "PDFPageTextEvidenceProjection",
    "parse_pdf_document",
    "pdf_page_source_id",
    "search_pdf_pages",
]
