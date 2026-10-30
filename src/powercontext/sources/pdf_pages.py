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
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol
from urllib.parse import quote

from pydantic import BaseModel
from pypdf import PageObject, PdfReader
from pypdf._utils import read_non_whitespace, skip_over_comment
from pypdf.errors import PdfReadError
from pypdf.generic import (
    ArrayObject,
    IndirectObject,
    NameObject,
    NullObject,
    NumberObject,
    PdfObject,
    StreamObject,
    read_object,
)
from typing_extensions import override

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
_ALNUM_PARTS = re.compile(r"[a-z]+|[0-9]+")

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
    # question frame of a retrieval request
    "according",
    "based",
    "contained",
    "contains",
    "describe",
    "described",
    "describes",
    "explain",
    "explained",
    "explains",
    "include",
    "included",
    "includes",
    "including",
    "know",
    "list",
    "listed",
    "lists",
    "many",
    "may",
    "might",
    "much",
    "must",
    "please",
    "refer",
    "referred",
    "tell",
    "want",
})

_MAX_ALIAS_LOOKUPS = 6
_MAX_VARIANT_LOOKUPS = 6
_MAX_CONCEPT_LOOKUPS = 10
_MAX_LOOKUPS = 40
# Reject over-budget input atomically, rather than silently truncating words.
_MAX_SEARCH_CALLS = 256
# Count occurrences before deduplication; 256 searches at up to 40 hits each.
_MAX_CANDIDATE_HITS = 10240
_MAX_MEMORY_GETS = 10240
_MAX_SOURCES_PER_RECORD = 256
_CANDIDATES_PER_TERM = 40

# An ordering lookup only has to separate the pages that the evidence leaves
# equal, and it never decides the answer on its own. It therefore asks for
# fewer candidates than a decisive lookup, which keeps the cost of a year or
# an abbreviation small.
_CANDIDATES_PER_ORDERING = 10

# How much a lookup weighs in the fused score, and whether it decides the
# evidence or only orders the pages the evidence cannot tell apart.
#
# The words of the question decide the evidence. The other wordings of the
# financial concepts the question names decide it as well, because a report
# documents a concept in its own words. A year and the wording an abbreviation
# stands for only order the pages: a year appears on most pages of a report and
# an abbreviation is a guess about a wording, so neither of them may outrank
# the words of the question.
_WEIGHT_TERM = 1.0
_WEIGHT_YEAR = 0.25
_WEIGHT_ALIAS = 0.5
_WEIGHT_VARIANT = 1.0
_WEIGHT_CONCEPT = 1.0

# Financial concepts and the surface forms a report uses for them. Each group
# holds one concept and the wordings that mean the same thing, so a question
# that names a concept in the vocabulary of an analyst can still reach the page
# that documents it in the vocabulary of the filing.
_FINANCE_CONCEPT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("revenue", "revenues", "sales"),
    ("income", "profit", "earnings"),
    ("ebitda", "depreciation", "amortization"),
    ("capex", "capital", "spending"),
    ("restructuring", "impairment", "severance"),
    ("pension", "retirement", "benefits"),
    ("tax", "taxes"),
    ("debt", "borrowings"),
    ("equity", "stockholders"),
    ("segment", "segments", "division", "divisions"),
    ("geography", "geographies", "geographic", "region", "regions"),
    ("competition", "competitors", "competitive"),
    ("legal", "litigation", "claim", "claims", "dispute", "disputes", "proceedings"),
    ("property", "properties", "facility", "facilities"),
    ("employee", "employees", "workforce"),
    ("share", "shares", "stock"),
    ("dividend", "dividends"),
    ("lease", "leases"),
    ("goodwill",),
    ("inventory", "inventories"),
    ("receivable", "receivables"),
    ("payable", "payables"),
    ("acquisition", "acquisitions"),
    ("divestiture", "divestitures"),
    ("commodity", "commodities"),
    ("currency", "currencies"),
    ("insurance",),
    ("compensation",),
    ("compliance",),
)

# Abbreviations an analyst uses for a financial concept, with the wordings a
# report uses for it. The list stays generic: it names no document, no page
# and no question.
_FINANCIAL_ABBREVIATIONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("d&a", ("depreciation", "amortization")),
    ("p&l", ("profit", "loss", "income")),
)

_ABBREVIATION_PATTERN = re.compile(r"(?<![a-z0-9])(d\s*&\s*a|p\s*&\s*l)(?![a-z0-9])")


def _singular(term: str) -> str:
    """Reduce one term to its singular form for concept lookup."""

    if len(term) > 4 and term.endswith("xes"):
        return term[:-2]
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
            index[_singular(member)] = group
    return index


_FINANCE_CONCEPTS = _finance_concepts()


def _finance_related(term: str) -> tuple[str, ...]:
    """Return the other surface forms of the financial concept of one term."""

    for key in (_singular(term), term):
        related = _FINANCE_CONCEPTS.get(key)
        if related:
            return tuple(form for form in related if form != term)
    return ()


class _Lookup(NamedTuple):
    """One lookup of one question and the role its hits play in the ranking.

    A decisive lookup carries the evidence of the question. An ordering lookup
    only breaks the tie between pages that the decisive lookups cannot tell
    apart, so a word that appears on most pages of a report cannot push the
    pages that answer the question out of the answer.
    """

    query: str
    weight: float
    decisive: bool = True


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
    pages. Every term of the question is looked up on its own and the
    per-term rankings are fused, because a page that answers the question with
    one decisive term is otherwise dropped by a coverage gate that expects the
    whole question. The terms of the question are looked up first and are
    never dropped, and the wordings a report may use instead are looked up
    afterwards: the abbreviations an analyst writes and the other surface
    forms of the financial concepts the question names. The words of the
    question and the wordings of its financial concepts decide the evidence;
    a year and an abbreviation only order the pages that carry the same
    evidence, because a year appears on most pages of a report and an
    abbreviation is a guess about a wording. Every returned citation is
    resolved back to the Memory entry that owns it, and one physical page is
    returned at most once.

    A question requiring more than 256 lookups raises ValueError before any
    Memory search. Within that budget no original content term is discarded.
    Searches are sequential; caller cancellation propagates without returning
    partial citations. At most 10240 hit occurrences (including duplicates)
    and 10240 Memory gets are allowed, with at most 256 sources per record;
    oversized responses fail explicitly.
    This function adds no wall-clock timeout of its own.
    """

    from powercontext.artifacts import MemoryCitation
    from powercontext.builtin.runtime import GetMemoryEntryRequest

    if limit < 1:
        return ()
    lookups = _query_lookups(question)
    if len(lookups) > _MAX_SEARCH_CALLS:
        raise ValueError(f"PDF query requires {len(lookups)} searches; limit is {_MAX_SEARCH_CALLS}")  # noqa: TRY003
    if not lookups:
        return ()

    candidates = await _collect_candidates(memory, lookups)
    if not candidates:
        return ()

    citations: list[MemoryCitation] = []
    seen_sources: set[str] = set()
    for index, hit in enumerate(_rank(candidates)):
        if index >= _MAX_MEMORY_GETS:
            raise ValueError("PDF query exceeds Memory get budget")  # noqa: TRY003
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

    if len(sources) > _MAX_SOURCES_PER_RECORD:
        raise ValueError("PDF query exceeds source fan-out budget")  # noqa: TRY003
    page = None
    for source in sources:
        if source.source_type == PDF_PAGE_SOURCE_NAME:
            if page is not None:
                return None
            page = source
    return page


async def _collect_candidates(
    memory: _ScopedMemory, lookups: Sequence[_Lookup]
) -> dict[tuple[str, str], tuple[float, float, MemoryHit]]:
    """Gather the page candidates that mention any query term.

    Every term is looked up on its own, so the scoped Memory keeps all pages
    that mention it instead of only the pages that cover a quarter of the
    whole question. The per-term rankings are fused by reciprocal rank
    fusion, which is the score the Memory service already reports per hit.
    The decisive lookups build the evidence of a page and the ordering lookups
    only order the pages that carry the same evidence.
    """

    from powercontext.builtin.runtime import SearchMemoryRequest

    collected: dict[tuple[str, str], tuple[float, float, MemoryHit]] = {}
    total_hits = 0
    for lookup in lookups:
        limit = _CANDIDATES_PER_TERM if lookup.decisive else _CANDIDATES_PER_ORDERING
        page = await memory.search(SearchMemoryRequest(query=lookup.query, mode="fts", limit=limit))
        total_hits += len(page.hits)
        if len(page.hits) > limit or total_hits > _MAX_CANDIDATE_HITS:
            raise ValueError("PDF query exceeds candidate hit budget")  # noqa: TRY003
        for hit in page.hits:
            key = (hit.entry_id, hit.entry_version_id)
            evidence, order, existing = collected.get(key, (0.0, 0.0, hit))
            if lookup.decisive:
                collected[key] = (evidence + lookup.weight * float(hit.score), order, existing)
            else:
                collected[key] = (evidence, order + lookup.weight * float(hit.score), existing)
    return collected


def _rank(candidates: dict[tuple[str, str], tuple[float, float, MemoryHit]]) -> list[MemoryHit]:
    """Order the fused candidates, breaking ties deterministically."""

    ordered = sorted(candidates.items(), key=lambda item: (-item[1][0], -item[1][1], item[0]))
    return [hit for _, (_, _, hit) in ordered]


def _query_lookups(question: str) -> tuple[_Lookup, ...]:
    """Return every lookup of one question with the role it plays.

    The original terms of the question come first and are never dropped, so a
    long question cannot lose a keyword to the budget of the steps that
    follow it. The steps that follow add the wordings a report may use
    instead: one morphological variant per term, the other surface forms of the
    financial concepts the question names, and the abbreviations an analyst
    writes. Expansion has a fixed budget; if the question itself exceeds that
    budget, every original term is retained and no expansions are added.

    The words of the question, their morphological variants and the other
    wordings of the financial concepts they name decide the evidence. A year
    and the wording an abbreviation stands for only order the pages that
    carry the same evidence, so they never push the pages that answer the
    question out of the answer.
    """

    terms = _query_terms(question)
    seen: set[str] = set()
    decisive: list[_Lookup] = []
    ordering: list[_Lookup] = []

    _collect_terms(terms, seen, decisive, ordering)
    originals = decisive + ordering
    decisive = []
    ordering = []
    _collect_variants(terms, seen, decisive)
    _collect_concepts(terms, seen, decisive)
    _collect_aliases(question, seen, ordering)

    expansion_budget = max(0, _MAX_LOOKUPS - len(originals))
    return tuple(originals + (decisive + ordering)[:expansion_budget])


def _collect_terms(terms: Sequence[str], seen: set[str], decisive: list[_Lookup], ordering: list[_Lookup]) -> None:
    """Collect the lookup of every word of the question.

    A word of the question decides the evidence. A year is a word of the
    question as well, but it appears on most pages of a report, so it only
    orders the pages.
    """

    for term in terms:
        if term in seen:
            continue
        seen.add(term)
        if term.isalpha():
            decisive.append(_Lookup(term, _WEIGHT_TERM))
        else:
            ordering.append(_Lookup(term, _WEIGHT_YEAR, decisive=False))


def _collect_variants(terms: Sequence[str], seen: set[str], decisive: list[_Lookup]) -> None:
    """Collect the comparable form of the words of the question."""

    variants = 0
    for term in terms:
        if variants >= _MAX_VARIANT_LOOKUPS:
            break
        for variant in _variants(term):
            if variants >= _MAX_VARIANT_LOOKUPS:
                break
            if variant in seen:
                continue
            seen.add(variant)
            decisive.append(_Lookup(variant, _WEIGHT_VARIANT))
            variants += 1


def _collect_concepts(terms: Sequence[str], seen: set[str], decisive: list[_Lookup]) -> None:
    """Collect the other wordings of the financial concepts of the question."""

    for related in _concept_lookups(terms)[:_MAX_CONCEPT_LOOKUPS]:
        if related in seen:
            continue
        seen.add(related)
        decisive.append(_Lookup(related, _WEIGHT_CONCEPT))


def _collect_aliases(question: str, seen: set[str], ordering: list[_Lookup]) -> None:
    """Collect the wordings the abbreviations of the question stand for.

    An abbreviation is a guess about the wording of a report, so the wordings
    it stands for only order the pages that the evidence cannot tell apart.
    """

    for alias in _abbreviation_lookups(question)[:_MAX_ALIAS_LOOKUPS]:
        if alias in seen:
            continue
        seen.add(alias)
        ordering.append(_Lookup(alias, _WEIGHT_ALIAS, decisive=False))


def _abbreviation_lookups(question: str) -> tuple[str, ...]:
    """Return the wordings that the abbreviations of a question stand for."""

    lookups: list[str] = []
    for match in _ABBREVIATION_PATTERN.findall(question.lower()):
        key = re.sub(r"\s+", "", match)
        for expansion in dict(_FINANCIAL_ABBREVIATIONS).get(key, ()):
            if expansion not in lookups:
                lookups.append(expansion)
    return tuple(lookups)


def _concept_lookups(terms: Sequence[str]) -> tuple[str, ...]:
    """Return the other surface forms of the financial concepts of the terms.

    A question often names a financial concept in the vocabulary of an
    analyst, while the report documents that concept in its own words. The
    other surface forms of every concept the question mentions are added as
    further lookups, so the page that carries the concept is reachable even
    when the question never repeats the wording of the report.
    """

    lookups: list[str] = []
    seen: set[str] = set()
    for term in terms:
        for related in _finance_related(term):
            if related not in seen:
                seen.add(related)
                lookups.append(related)
    return tuple(lookups)


def _query_terms(question: str) -> tuple[str, ...]:
    """Extract the distinct content terms of one question.

    A token that mixes letters and digits carries a year the document states
    on its own, so ``fy2022`` contributes ``2022`` rather than a word that no
    report contains. Numbers too short to carry a year are dropped, because
    they are mostly fragments of the formatted figures a question quotes.
    """

    terms: list[str] = []
    seen: set[str] = set()
    for token in _tokens(question.lower()):
        if token in _QUERY_STOP_WORDS:
            continue
        if token.isalpha() and len(token) < 3:
            continue
        if token.isdigit() and len(token) < 4:
            continue
        if token not in seen:
            seen.add(token)
            terms.append(token)
    return tuple(terms)


def _tokens(text: str) -> list[str]:
    """Split one text into the tokens a document could contain."""

    tokens: list[str] = []
    for raw in _TOKEN.findall(text):
        if raw.isalpha():
            tokens.append(raw)
            continue
        tokens.extend(_ALNUM_PARTS.findall(raw))
    return tokens


def _variants(term: str) -> tuple[str, ...]:
    """Return the comparable form of one content term, when it has one.

    Only one form is produced, because a term that already has a comparable
    form rarely needs a second one. A kept form is the same word written
    another way: the singular of a plural, the base of an adverb that ends in
    ``ally`` and the base of a past participle. An adverb that ends in ``ly``
    or ``ing`` is left alone, because dropping that ending does not leave the
    same word: it leaves another word, which the report uses in an unrelated
    sense, or a fragment that no page of the report contains at all.
    """

    singular = _singular(term)
    if singular != term:
        return (singular,)
    if len(term) > 6 and term.endswith("ally"):
        return (term[:-4] + "al",)
    if len(term) > 5 and term.endswith("ed"):
        return (term[:-2],)
    return ()


def _validate_document_id(document_id: str) -> None:
    if not document_id:
        raise ValueError("document_id must not be empty")  # noqa: TRY003
    if not document_id.strip():
        raise ValueError("document_id must not be blank")  # noqa: TRY003


def _extract_pages(content: bytes) -> list[str]:
    """Extract every physical page of one PDF document, or fail atomically."""

    reader = _open_reader(content)
    pages = _read_pages(reader)
    if not pages:
        raise ValueError("PDF document must contain at least one page")  # noqa: TRY003

    texts: list[str] = []
    for number, page in enumerate(pages, start=1):
        try:
            _validate_page_contents(page)
            text = page.extract_text() or ""
        except Exception as error:
            raise ValueError(f"PDF page {number} could not be parsed: {type(error).__name__}") from error  # noqa: TRY003
        # A page that carries no word of its own is a page without text, and
        # the whitespace around it is not part of the report.
        texts.append(text if text.strip() else "")
    return texts


def _validate_page_contents(page: PageObject) -> None:
    """Reject broken content references that pypdf otherwise treats as blank.

    Missing or explicitly null Contents is legal for a blank page. A present
    reference must resolve to a stream (or an array of streams), including
    every member of an array, before any extracted pages can be returned.
    """

    if "/Contents" not in page:
        return
    contents = page.raw_get("/Contents").get_object()
    if isinstance(contents, NullObject):
        return
    streams = contents if isinstance(contents, ArrayObject) else (contents,)
    for stream in streams:
        if not isinstance(stream.get_object() if stream is not None else None, StreamObject):
            raise TypeError("PDF page content reference does not resolve to a stream")  # noqa: TRY003


def _open_reader(content: bytes) -> PdfReader:
    """Open one PDF document, unlocking it when it only needs an empty password."""

    try:
        reader = _PDFReader(io.BytesIO(content), strict=True)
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
        pages = list(reader.pages)
        references = [
            (p.indirect_reference.idnum, p.indirect_reference.generation)
            for p in pages
            if p.indirect_reference is not None
        ]
        if len(set(references)) != len(references):
            raise PdfReadError("Duplicate page object reference")  # noqa: TRY003, TRY301
        root: Any = reader.trailer["/Root"]
        if len(pages) != int(root["/Pages"]["/Count"]):
            raise PdfReadError("Page tree count does not match physical pages")  # noqa: TRY003, TRY301
    except Exception as error:
        raise ValueError(f"PDF document could not be read: {type(error).__name__}") from error  # noqa: TRY003
    return pages


class _PDFReader(PdfReader):
    """Keep newest object states that pypdf 6.19 drops while walking /Prev.

    The xref hooks are covered against pypdf 6.19.0 and 6.21.3.
    Strict mode also rejects missing objects inside an advertised ObjStm.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._page_object_states: dict[int, tuple[int, int]] = {}
        self._xref_offsets: set[int] = set()
        self._xref_chain_error: Exception | None = None
        self._xref_input: Any = None
        self._companion_overrides: set[int] = set()
        self._xref_depth = 0
        self._xref_length_target: IndirectObject | None = None
        self._bootstrap_lengths: dict[tuple[int, int], tuple[int, NumberObject]] = {}
        self._verified_objects: dict[tuple[int, int], tuple[Any, PdfObject]] = {}
        super().__init__(*args, **kwargs)
        if self._xref_chain_error is not None:
            raise PdfReadError(f"Invalid cross-reference chain: {self._xref_chain_error}") from self._xref_chain_error  # noqa: TRY003
        for (generation, number), (offset, expected) in self._bootstrap_lengths.items():
            actual = self.get_object(IndirectObject(number, generation, self))
            if self.xref.get(generation, {}).get(number) != offset or actual != expected:
                raise PdfReadError("Xref stream Length disagrees with authoritative object")  # noqa: TRY003

    @staticmethod
    def _canonical_xref_offset(stream: Any, offset: int) -> int:
        position = stream.tell()
        try:
            stream.seek(offset)
            token = stream.read(1)
            if not token:
                raise PdfReadError("Cross-reference offset reaches end of file")  # noqa: TRY003
            if token != b"x" and not token.isdigit():
                raise PdfReadError("Invalid cross-reference target: exact offset required")  # noqa: TRY003
            if offset > 0:
                stream.seek(offset - 1)
                if stream.read(1) not in b"\x00\t\n\x0c\r ()<>[]{}/%":
                    raise PdfReadError("Invalid cross-reference target: exact token boundary required")  # noqa: TRY003
            return offset
        finally:
            stream.seek(position)

    @override
    def _find_startxref_pos(self, stream: Any) -> int:
        self._xref_input = stream
        return self._canonical_xref_offset(stream, super()._find_startxref_pos(stream))

    def _check_previous_xref(self, previous: Any) -> int | None:
        if previous is None:
            return None
        offset = self._canonical_xref_offset(self._xref_input, int(previous))
        if offset in self._xref_offsets:
            error = PdfReadError("Circular cross-reference chain")
            self._xref_chain_error = error
            raise error
        return offset

    @override
    def _read_xref(self, stream: Any) -> Any:
        offset = self._canonical_xref_offset(stream, stream.tell() - 1)
        self._enter_xref(offset)
        try:
            stream.seek(offset + 1)
            previous = super()._read_xref(stream)
            return self._check_previous_xref(previous)
        finally:
            self._companion_overrides = set()
            self._xref_depth -= 1

    @override
    def _read_pdf15_xref_stream(self, stream: Any) -> StreamObject:
        entered = False
        previous_length_target = self._xref_length_target
        try:
            offset = self._canonical_xref_offset(stream, stream.tell() - 1)
            self._enter_xref(offset)
            entered = True
            stream.seek(offset + 1)
            self._xref_length_target = self._xref_stream_length_target(stream)
            result = super()._read_pdf15_xref_stream(stream)
            self._xref_length_target = previous_length_target
            # A companion stream supplements this revision. Stream entries
            # override its classic placeholders, never a newer revision.
            companion = result.get("/XRefStm")
            if companion is not None:
                target = self._canonical_xref_offset(stream, int(companion))
                stream.seek(target + 1)
                self._read_pdf15_xref_stream(stream)
            previous = self._check_previous_xref(result.get("/Prev"))
            if previous is not None:
                result[NameObject("/Prev")] = NumberObject(previous)
        except Exception as error:
            # pypdf can swallow an unreadable older trailer once a newer
            # /Root exists. Remember the failure across that recovery path.
            self._xref_chain_error = error
            raise
        finally:
            self._xref_length_target = previous_length_target
            if entered:
                self._xref_depth -= 1
        return result

    def _xref_stream_length_target(self, stream: Any) -> IndirectObject | None:
        """Read only the xref dictionary, without triggering its stream data read."""
        position = stream.tell()
        try:
            stream.seek(position - 1)
            self.read_object_header(stream)
            if read_non_whitespace(stream) != b"<" or stream.read(1) != b"<":
                raise PdfReadError("Xref stream dictionary is missing")  # noqa: TRY003
            target = None
            while True:
                token = read_non_whitespace(stream)
                if token == b"%":
                    stream.seek(-1, 1)
                    skip_over_comment(stream)
                    continue
                if token == b">" and stream.read(1) == b">":
                    return target
                if not token:
                    raise PdfReadError("Unterminated xref stream dictionary")  # noqa: TRY003
                stream.seek(-1, 1)
                key = read_object(stream, self)
                if not isinstance(key, NameObject):
                    raise PdfReadError("Invalid xref stream dictionary key")  # noqa: TRY003
                read_non_whitespace(stream)
                stream.seek(-1, 1)
                value = read_object(stream, self)
                if key == "/Length" and isinstance(value, IndirectObject):
                    target = value
        finally:
            stream.seek(position)

    def _bootstrap_xref_length(self, reference: IndirectObject) -> NumberObject:
        """Provisionally read one unique, uncompressed integer; verify after xref load.

        No other unknown reference can use this path, and no provisional value
        is installed in pypdf's ordinary object cache or authoritative states.
        """
        key = (reference.generation, reference.idnum)
        if key in self._bootstrap_lengths:
            return self._bootstrap_lengths[key][1]
        raw = self._xref_input.getvalue()
        whitespace = rb"[\x00\t\n\x0c\r ]"
        comments = rb"(?:[\x00\t\n\x0c\r ]|%[^\r\n]*(?:\r|\n))+"
        pattern = re.compile(
            rb"(?<![^\x00\t\n\x0c\r ()<>\[\]{}/%])"
            + str(reference.idnum).encode()
            + whitespace
            + rb"+"
            + str(reference.generation).encode()
            + whitespace
            + rb"+obj\b"
            + comments
            + rb"([+]?[0-9]+)"
            + comments
            + rb"endobj\b"
        )
        matches = pattern.finditer(raw)
        match = next(matches, None)
        if match is None or next(matches, None) is not None:
            raise PdfReadError("Xref stream Length requires one unambiguous integer object")  # noqa: TRY003
        value = NumberObject(int(match[1]))
        if value > len(raw):
            raise PdfReadError("Xref stream Length exceeds document size")  # noqa: TRY003
        self._bootstrap_lengths[key] = (match.start(), value)
        return value

    def _enter_xref(self, offset: int) -> None:
        if offset in self._xref_offsets:
            raise PdfReadError("Circular cross-reference chain")  # noqa: TRY003
        if self._xref_depth >= 64:
            raise PdfReadError("Cross-reference nesting exceeds 64")  # noqa: TRY003
        self._xref_offsets.add(offset)
        self._xref_depth += 1

    @override
    def _read_standard_xref_table(self, stream: Any) -> None:
        previous_states = set(self._page_object_states)
        super()._read_standard_xref_table(stream)
        for generation, entries in self.xref_free_entry.items():
            if generation == 65535:
                continue
            for number, free in entries.items():
                self._page_object_states.setdefault(number, (0 if free else 1, generation))
        self._companion_overrides = set(self._page_object_states) - previous_states

    @override
    def _load_recovery_cache(self, data: bytes) -> dict[int, tuple[int, int]]:
        raise PdfReadError("Malformed xref entries must not be recovered by scanning")  # noqa: TRY003

    @override
    def _rebuild_xref_table(self, stream: Any) -> None:
        raise PdfReadError("Broken cross-reference tables must not be rebuilt")  # noqa: TRY003

    @override
    def _read_xref_subsections(self, idx_pairs: Any, get_entry: Any, used_before: Any) -> None:
        for start, size in self._pairs(idx_pairs):
            for number in range(start, start + size):
                kind, first, second = (get_entry(i) for i in range(3))
                if kind not in (0, 1, 2):
                    raise PdfReadError("Unknown cross-reference entry type")  # noqa: TRY003
                if number in self._page_object_states and number not in self._companion_overrides:
                    continue
                self._companion_overrides.discard(number)
                self._page_object_states[number] = (kind, second if kind != 2 else 0)
                if kind == 1:
                    self.xref.setdefault(second, {})[number] = first
                elif kind == 2:
                    self.xref_objStm[number] = (first, second)

    def _validate_object_offset(self, indirect_reference: IndirectObject) -> None:
        offset = self.xref[indirect_reference.generation][indirect_reference.idnum]
        position = self.stream.tell()
        try:
            if offset > 0:
                self.stream.seek(offset - 1)
                if self.stream.read(1) not in b"\x00\t\n\x0c\r ()<>[]{}/%":
                    raise PdfReadError("Object xref offset is not at a token boundary")  # noqa: TRY003
            self.stream.seek(offset)
            header = self.stream.read(80)
        finally:
            self.stream.seek(position)
        expected = (
            rb"\s*"
            + str(indirect_reference.idnum).encode()
            + rb"\s+"
            + str(indirect_reference.generation).encode()
            + rb"\s+obj\b"
        )
        if not re.match(expected, header):
            raise PdfReadError("Cross-reference offset does not identify the advertised object")  # noqa: TRY003

    @override
    def get_object(self, indirect_reference: int | IndirectObject) -> PdfObject | None:
        if isinstance(indirect_reference, int):
            indirect_reference = IndirectObject(indirect_reference, 0, self)
        state = self._page_object_states.get(indirect_reference.idnum)
        if state is None:
            if indirect_reference == self._xref_length_target:
                return self._bootstrap_xref_length(indirect_reference)
            raise PdfReadError("Reference targets an absent object")  # noqa: TRY003
        if state[0] == 0:
            raise PdfReadError("Reference targets a freed object")  # noqa: TRY003
        if state[1] != indirect_reference.generation:
            raise PdfReadError("Reference targets a superseded generation")  # noqa: TRY003
        key = (indirect_reference.generation, indirect_reference.idnum)
        location = (state, self.xref.get(key[0], {}).get(key[1]), self.xref_objStm.get(key[1]))
        cached = self.cache_get_indirect_object(*key)
        verified = self._verified_objects.get(key)
        if cached is not None and verified is not None and verified[0] == location and verified[1] is cached:
            return cached
        if state[0] == 1:
            self._validate_object_offset(indirect_reference)
        result = super().get_object(indirect_reference)
        if result is not None:
            self._verified_objects[key] = (location, result)
        return result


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
