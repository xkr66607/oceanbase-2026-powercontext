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

import asyncio
import hashlib
import io
import json
import math
import re
import unicodedata
from collections.abc import Sequence
from itertools import zip_longest
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol
from urllib.parse import quote, unquote

from pydantic import BaseModel
from pypdf import PageObject, PdfReader
from pypdf._utils import read_non_whitespace, skip_over_comment
from pypdf.errors import PdfReadError
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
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
    ("ebitda",),
    ("depreciation",),
    ("amortization",),
    ("capex", "capital spending", "capital expenditures"),
    ("restructuring",),
    ("impairment",),
    ("severance",),
    ("pension",),
    ("retirement",),
    ("benefits",),
    ("tax", "taxes"),
    ("debt", "borrowings"),
    ("equity",),
    ("stockholders",),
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
    original: bool = False
    anchor: bool = False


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


class _PageContext(NamedTuple):
    document: str | None
    revision: str
    body: str | None


async def _cached_page_record(
    memory: _ScopedMemory, hit: MemoryHit, cache: dict[tuple[str, str], MemoryEntryRecord]
) -> MemoryEntryRecord:
    from powercontext.artifacts import MemoryCitation
    from powercontext.builtin.runtime import GetMemoryEntryRequest

    key = (hit.entry_id, hit.entry_version_id)
    if key not in cache:
        if len(cache) >= _MAX_MEMORY_GETS:
            raise ValueError("PDF query exceeds Memory get budget")  # noqa: TRY003
        citation = MemoryCitation(
            memory_ref=hit.memory_ref, entry_id=hit.entry_id, entry_version_id=hit.entry_version_id
        )
        cache[key] = await memory.get(GetMemoryEntryRequest(citation=citation))
    return cache[key]


def _page_context(hit: MemoryHit, record: MemoryEntryRecord) -> _PageContext:
    source = _single_page_source(record.entry.sources)
    unknown = _PageContext(None, source.source_id if source else hit.entry_id, None)
    if source is None:
        return unknown
    text = getattr(record.entry, "text", hit.text)
    if re.fullmatch(r"pdf-h:[0-9a-f]{64}", source.source_id):
        # The public Memory record cannot recover this legacy document label.
        # Preserve single-page projection retrieval, but never infer a shared
        # document/revision or promote a heading/issuer from this identity.
        return _PageContext(None, source.source_id, text)
    match = re.fullmatch(r"pdf:([^:]*):([0-9a-f]{64}):[1-9][0-9]*", source.source_id)
    if match is None:
        # Historical opaque identities cannot safely be joined across pages.
        return unknown
    try:
        document = unquote(match[1], errors="strict")
    except ValueError:
        return unknown
    prefix = unicodedata.normalize("NFC", document).lstrip() + "\n"
    if text.startswith(prefix):
        return _PageContext(document, match[2], text[len(prefix) :])
    if text == unicodedata.normalize("NFC", document).strip():
        return _PageContext(document, match[2], "")
    return unknown


async def _candidate_contexts(
    memory: _ScopedMemory,
    candidates: dict[tuple[str, str], tuple[float, float, MemoryHit, float, float]],
    cache: dict[tuple[str, str], MemoryEntryRecord],
) -> dict[tuple[str, str], _PageContext]:
    """Resolve exact candidate records using the caller's public scoped API.

    A large pool can reuse one current-head snapshot instead of reopening the
    Runtime for every entry. Only identical revisions, entry versions and text
    are reused; historical hits fall back to exact citation reads. Small pools
    and Memory adapters without list keep the bounded get path.
    """
    snapshot = getattr(memory, "list", None)
    if len(candidates) > _CANDIDATES_PER_TERM and callable(snapshot):
        page = await snapshot()
        for record in page.entries:
            key = (record.entry.entry_id, record.entry.entry_version_id)
            candidate = candidates.get(key)
            if (
                candidate is not None
                and record.state == "active"
                and record.memory_ref == page.memory_ref == candidate[2].memory_ref
                and record.entry.text == candidate[2].text
            ):
                if key not in cache and len(cache) >= _MAX_MEMORY_GETS:
                    raise ValueError("PDF query exceeds Memory get budget")  # noqa: TRY003
                cache[key] = record
    contexts = {key: _page_context(value[2], cache[key]) for key, value in candidates.items() if key in cache}
    items = [(key, value) for key, value in candidates.items() if key not in cache]
    offset = 0
    while offset < len(items):
        remaining = _MAX_MEMORY_GETS - len(cache)
        if remaining < 1:
            raise ValueError("PDF query exceeds Memory get budget")  # noqa: TRY003
        # Validate the first response before scheduling bounded parallel reads.
        # Each batch reserves no more than the remaining unique-get budget.
        width = 1 if offset == 0 else min(4, remaining)
        batch = items[offset : offset + width]
        records = await _read_page_batch(memory, [value[2] for _key, value in batch], cache)
        for (key, value), record in zip(batch, records, strict=True):
            contexts[key] = _page_context(value[2], record)
        offset += len(batch)
    return contexts


async def _read_page_batch(
    memory: _ScopedMemory, hits: Sequence[MemoryHit], cache: dict[tuple[str, str], MemoryEntryRecord]
) -> list[MemoryEntryRecord]:
    if len(hits) == 1:
        return [await _cached_page_record(memory, hits[0], cache)]
    tasks = [asyncio.create_task(_cached_page_record(memory, hit, cache)) for hit in hits]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


async def search_pdf_pages(
    memory: _ScopedMemory,
    question: str,
    limit: int = 10,
) -> tuple[MemoryCitation, ...]:
    """Return exact page citations for one natural-language question.

    Original terms and alternate wordings retrieve candidates from scoped
    Memory. A full-question lookup supplements recall without receiving a
    privileged ranking tier. Candidate text supplies distinct query concepts,
    including synonyms, even when a per-term result window omitted a page.
    Each concept votes once; rarer concepts within this candidate pool carry
    more weight. Full-query native rank supplies a bounded multiplier;
    term rank and ordering signals break remaining ties.
    Section headings supplement evidence diversity after the strongest hits.
    Returned citations resolve to actual, distinct captured pages.

    A question requiring more than 256 lookups raises ValueError before any
    Memory search. Within that budget no original content term is discarded.
    Searches are sequential; at most four exact citation reads run concurrently.
    Large candidate pools may reuse one public scoped Memory.list snapshot;
    its whole-scope cost depends on that scope's size. Different-revision hits
    still use exact get. Opaque legacy IDs support single-page projection
    matching, with no inferred document grouping or verified body boundary.
    Cancellation joins pending reads without returning partial citations.
    At most 10240 hit occurrences (including duplicates)
    and 10240 Memory gets are allowed, with at most 256 sources per record;
    oversized responses fail explicitly.
    This function adds no wall-clock timeout of its own.
    """

    from powercontext.artifacts import MemoryCitation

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
    cache: dict[tuple[str, str], MemoryEntryRecord] = {}
    terms = _query_terms(question)
    ordering = _ordering_terms(question)
    # Removing a document label cannot create a missing positive qualifier.
    # Reject these impossible matches before reading any Source identity;
    # candidates that pass still need verified context for body filtering.
    inspect = {key: value for key, value in candidates.items() if _qualifier_evidence(value[2].text, terms, ordering)}
    contexts = await _candidate_contexts(memory, inspect, cache)
    for hit in _rank(candidates, question, contexts):
        citation = MemoryCitation(
            memory_ref=hit.memory_ref,
            entry_id=hit.entry_id,
            entry_version_id=hit.entry_version_id,
        )
        record = await _cached_page_record(memory, hit, cache)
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
) -> dict[tuple[str, str], tuple[float, float, MemoryHit, float, float]]:
    """Gather the page candidates that mention any query term.

    Term lookups avoid the full-question lexical admission gate. Their
    strongest native rank breaks ties after text-based concept coverage;
    repeated expansion channels cannot accumulate additional votes.
    """

    from powercontext.builtin.runtime import SearchMemoryRequest

    collected: dict[tuple[str, str], tuple[float, float, MemoryHit, float, float]] = {}
    total_hits = 0
    for lookup in lookups:
        limit = _CANDIDATES_PER_TERM if lookup.decisive else _CANDIDATES_PER_ORDERING
        page = await memory.search(SearchMemoryRequest(query=lookup.query, mode="fts", limit=limit))
        total_hits += len(page.hits)
        if len(page.hits) > limit or total_hits > _MAX_CANDIDATE_HITS:
            raise ValueError("PDF query exceeds candidate hit budget")  # noqa: TRY003
        for rank, hit in enumerate(page.hits, start=1):
            key = (hit.entry_id, hit.entry_version_id)
            evidence, order, existing, anchor, lexical = collected.get(key, (0.0, 0.0, hit, 0.0, 0.0))
            if lookup.original and lookup.decisive:
                lexical += lookup.weight * float(hit.score)
            if lookup.anchor:
                anchor = max(anchor, 1.0 / rank)
            if lookup.decisive:
                collected[key] = (max(evidence, lookup.weight * float(hit.score)), order, existing, anchor, lexical)
            else:
                collected[key] = (evidence, order + lookup.weight * float(hit.score), existing, anchor, lexical)
    return collected


def _rank(
    candidates: dict[tuple[str, str], tuple[float, float, MemoryHit, float, float]],
    question: str,
    contexts: dict[tuple[str, str], _PageContext] | None = None,
) -> list[MemoryHit]:
    """Score unique concepts against stored text, not truncated lookup membership.

    Synonyms share a vote rather than outvoting an original company or topic.
    Pool frequency weights evidence without requiring every query word: a
    paraphrase may omit a literal word, and a comparison may span two pages.
    Full-query rank multiplies this evidence by 1 + 1/rank (at most two),
    rather than unconditionally outranking a page absent from that channel.
    A bounded section-diversity step preserves concise requested statements.
    """
    groups = _query_groups(question)
    tokens = {key: {_singular(t) for t in _tokens(value[2].text)} for key, value in candidates.items()}
    matched = {group: {key for key, terms in tokens.items() if group.intersection(terms)} for group in groups}
    weights = {group: math.log1p(len(candidates) / len(keys)) for group, keys in matched.items() if keys}
    coverage = {key: math.fsum(weights[g] for g in weights if key in matched[g]) for key in candidates}
    eligible = _eligible_candidates(candidates, question, contexts)
    ordered = sorted(
        eligible, key=lambda item: (-coverage[item[0]] * (1.0 + item[1][3]), -item[1][0], -item[1][1], item[0])
    )
    lexical = sorted(eligible, key=lambda item: (-item[1][4], -item[1][1], item[0]))
    ranked = _merge_page_rankings([item[1][2] for item in lexical], [item[1][2] for item in ordered])
    diversified = _retain_section_evidence(ranked, candidates, groups, contexts)
    return _document_evidence_first(diversified, question, contexts)


def _query_groups(question: str) -> set[frozenset[str]]:
    ordering = _ordering_terms(question)
    return {
        frozenset(_singular(f) for f in _FINANCE_CONCEPTS.get(_singular(t), (t, *_variants(t))))
        for t in _query_terms(question)
        if t not in ordering
    }


def _names_filing(document: str, question: str) -> bool:
    """Recognize an explicit filing reference, without inferring an issuer.

    A quoted label, possessive, subject reference or full filing ID can order results.
    A filename shape and ordinary question-word overlap alone cannot.
    """
    match = re.fullmatch(
        r"([A-Za-z0-9][A-Za-z0-9_.& -]*?)[_-](?:19|20)[0-9]{2}[_-]10[-_ ]?[KQ](?:\.pdf)?", document, re.IGNORECASE
    )
    if match is None:
        return False
    words = re.findall(r"[A-Za-z0-9]+", match[1])
    pattern = r"(?<![A-Za-z0-9])" + r"[\s_.&-]+".join(re.escape(w) for w in words) + r"(?![A-Za-z0-9])"
    explicit = pattern + r"['\u2019]s\b|[\"“]" + pattern + r"[\"”]"
    subject = r"\b(?:did|does|do|has|have|had|is|are|was|were|for|at|by|from|of)\s+" + pattern
    return bool(
        words
        and (
            re.search(explicit, question, re.IGNORECASE)
            or re.search(subject, question, re.IGNORECASE)
            or re.search(r"(?<![A-Za-z0-9])" + re.escape(document) + r"(?![A-Za-z0-9])", question, re.IGNORECASE)
        )
    )


def _document_evidence_first(
    ranked: Sequence[MemoryHit], question: str, contexts: dict[tuple[str, str], _PageContext] | None = None
) -> list[MemoryHit]:
    """Use filing labels only when the page also supplies independent evidence.

    A filename shape does not establish an issuer. A label match alone must
    not promote pages containing no query evidence outside that label.
    """
    documents = contexts or {}
    groups = _query_groups(question)
    return sorted(
        ranked,
        key=lambda h: not _filing_body_evidence(documents.get((h.entry_id, h.entry_version_id)), question, groups),
    )


def _filing_body_evidence(context: _PageContext | None, question: str, groups: set[frozenset[str]]) -> bool:
    if context is None or context.document is None or context.body is None:
        return False
    if not _names_filing(context.document, question):
        return False
    label = {_singular(t) for t in _tokens(context.document)}
    independent = [g for g in groups if not g.intersection(label)]
    body = {_singular(t) for t in _tokens(context.body)}
    return any(g.intersection(body) for g in independent)


def _retain_section_evidence(
    ranked: Sequence[MemoryHit],
    candidates: dict[tuple[str, str], tuple[float, float, MemoryHit, float, float]],
    groups: set[frozenset[str]],
    contexts: dict[tuple[str, str], _PageContext] | None = None,
) -> list[MemoryHit]:
    """Keep a bounded set of distinct section facets in the recall window.

    Whole-page coverage favors narratives over concise statements, including
    statements that correctly omit an item asked about. Keep the first ten
    fused hits, then admit at most four heading-supported alternatives. This
    changes neither admission nor the two evidence routes, and never drops a
    candidate from the complete ranking. Each heading facet contributes once
    per document, so a comparison can keep the same statement in two filings.
    """
    topics = {group for group in groups if group.intersection(_FINANCE_CONCEPTS)}
    best: dict[tuple[tuple[str | None, str], frozenset[frozenset[str]]], tuple[tuple[float, ...], MemoryHit]] = {}
    for position, hit in enumerate(ranked):
        key = (hit.entry_id, hit.entry_version_id)
        context = (contexts or {}).get(key)
        if context is not None and context.document is None:
            continue
        document = (context.document, context.revision) if context else (None, hit.entry_id)
        text = "\n" + context.body if context and context.body is not None else hit.text
        for profile, heading_priority in _matching_headings(text, groups, topics):
            priority = (*heading_priority, candidates[key][0], -float(position))
            facet = (document, profile)
            if facet not in best or priority > best[facet][0]:
                best[facet] = (priority, hit)
    prefix_hits = list(ranked[:10])
    seen = {(hit.entry_id, hit.entry_version_id) for hit in prefix_hits}
    promoted = []
    for _priority, hit in sorted(best.values(), key=lambda item: item[0], reverse=True):
        key = (hit.entry_id, hit.entry_version_id)
        if key not in seen:
            seen.add(key)
            promoted.append(hit)
            if len(promoted) == 4:
                break
    return [*prefix_hits, *promoted, *(hit for hit in ranked[10:] if (hit.entry_id, hit.entry_version_id) not in seen)]


def _matching_headings(
    text: str, groups: set[frozenset[str]], topics: set[frozenset[str]]
) -> list[tuple[frozenset[frozenset[str]], tuple[float, ...]]]:
    """Read short initial titles or explicit numbered section boundaries.

    Once prose or a numeric table begins, an unnumbered phrase inside that
    body is not a document title. Text and persisted projections stay intact.
    """
    headings = []
    title_block = True
    for line in text.splitlines()[1:]:
        prefix = re.match(r"\s*(?:item|note)\s+[0-9]+[a-z]?\s*[.\-—:]?\s*", line, re.IGNORECASE)
        heading = line[prefix.end() :].rstrip(".") if prefix else line.strip()
        prose = len(heading) > 120 or (len(heading.split()) > 6 and bool(re.search(r"[.;,:]$", heading)))
        if not prefix and (prose or len(re.findall(r"\b[0-9]+\b", heading)) > 1):
            title_block = False
        if (not prefix and not title_block) or re.search(r"[0-9]|[.;,]$", heading):
            continue
        terms = {_singular(term) for term in _query_terms(heading)}
        if not terms or len(terms) > 12:
            continue
        matched = frozenset(group for group in groups if group.intersection(terms))
        if not matched or (len(topics) == 1 and len(matched) == 1 and not matched.intersection(topics)):
            continue
        fraction = len(terms.intersection(set().union(*matched))) / len(terms)
        if fraction >= 0.5:
            headings.append((matched, (float(len(matched)), float(prefix is not None), fraction)))
    return headings


def _merge_page_rankings(lexical: Sequence[MemoryHit], conceptual: Sequence[MemoryHit]) -> list[MemoryHit]:
    """Merge complete over-sampled rankings, including their joint agreement.

    Alternation alone can omit a page ranked eleventh in both routes. Add an
    agreement ordering from their complete union. At depth twenty, reserve up
    to ten slots for agreement and split the remaining slots between the two
    routes. Disjoint top tens and additional consensus cannot all fit in twenty;
    each route retains at least five unique slots when ten consensus pages exist.
    """
    positions = []
    hits: dict[tuple[str, str], MemoryHit] = {}
    for ranking in (lexical, conceptual):
        ranks: dict[tuple[str, str], int] = {}
        for hit in ranking:
            key = (hit.entry_id, hit.entry_version_id)
            ranks.setdefault(key, len(ranks) + 1)
            hits.setdefault(key, hit)
        positions.append(ranks)
    left_ranks, right_ranks = positions
    agreement = sorted(
        left_ranks.keys() & right_ranks.keys(),
        key=lambda key: (max(left_ranks[key], right_ranks[key]), left_ranks[key] + right_ranks[key], key),
    )
    reserved = set(agreement[:10])
    selected = set(reserved)
    for row in zip_longest(conceptual, lexical):
        for hit in row:
            if hit is not None and len(selected) < 20:
                selected.add((hit.entry_id, hit.entry_version_id))
    seen: set[tuple[str, str]] = set()
    merged: list[MemoryHit] = []
    for row in zip_longest(conceptual, lexical, [hits[key] for key in agreement]):
        for hit in row:
            if hit is None:
                continue
            key = (hit.entry_id, hit.entry_version_id)
            if key not in seen:
                seen.add(key)
                merged.append(hit)
    return [hit for hit in merged if (hit.entry_id, hit.entry_version_id) in selected] + [
        hit for hit in merged if (hit.entry_id, hit.entry_version_id) not in selected
    ]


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

    _collect_terms(terms, seen, decisive, ordering, _ordering_terms(question))
    originals = decisive + ordering
    decisive = []
    ordering = []
    _collect_variants(terms, seen, decisive)
    _collect_concepts(terms, seen, decisive)
    _collect_aliases(question, seen, ordering)
    for alias in _retrieval_aliases(question):
        if alias not in seen:
            seen.add(alias)
            decisive.append(_Lookup(alias, 0.0))

    expansion_budget = max(0, _MAX_LOOKUPS - len(originals))
    lookups = originals + (decisive + ordering)[:expansion_budget]
    # Supplement recall, never silently displace an original term or exceed
    # the public work budget. A partial full-query match is not a ranking gate.
    if len(terms) > 1 and len(lookups) < _MAX_SEARCH_CALLS and question not in seen:
        lookups.append(_Lookup(question, 0.0, anchor=True))
    return tuple(lookups)


def _collect_terms(
    terms: Sequence[str], seen: set[str], decisive: list[_Lookup], ordering: list[_Lookup], ordering_terms: set[str]
) -> None:
    """Collect the lookup of every word of the question.

    A word of the question decides the evidence. A year is a word of the
    question as well, but it appears on most pages of a report, so it only
    orders the pages.
    """

    for term in terms:
        if term in seen:
            continue
        seen.add(term)
        if term not in ordering_terms:
            decisive.append(_Lookup(term, _WEIGHT_TERM, original=True))
        else:
            ordering.append(_Lookup(term, _WEIGHT_YEAR, decisive=False, original=True))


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
        ordering.append(_Lookup(alias, 0.0 if alias == "income" else _WEIGHT_ALIAS, decisive=False))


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


_COMPOUND_FORMS = (
    (
        "depreciation and amortization",
        r"\bd\s*&\s*a\b|\bdepreciation(?:\s*,\s*(?:(?:and|&)\s+)?|\s+(?:and|&)\s+)amortization\b",
        ("D&A", "depreciation, amortization", "depreciation, and amortization"),
    ),
    ("profit and loss", r"\bp\s*&\s*l\b|\bprofit\s+(?:and|&)\s+loss\b", ("P&L",)),
    ("capex", r"\bcapex\b|\bcapital\s+(?:spending|expenditures?)\b", ("capital spending", "capital expenditures")),
    ("year over year", r"\byear(?:\s*-\s*|\s+)over(?:\s*-\s*|\s+)year\b", ()),
)
_INITIALISM = re.compile(r"(?<![A-Za-z0-9])(?:[A-Za-z]\s*\.\s*){2,5}")
_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)


def _normalize_initialisms(text: str) -> str:
    """Normalize dotted letter acronyms for retrieval only; keep other punctuation."""

    def normalize(match: re.Match[str]) -> str:
        letters = "".join(re.findall(r"[A-Za-z]", match[0]))
        return " " if letters.lower() in {"eg", "ie"} else letters.upper() + " "

    return _INITIALISM.sub(normalize, text)


def _compound_terms(text: str) -> tuple[str, list[str]]:
    compounds = []
    for canonical, pattern, _aliases in _COMPOUND_FORMS:
        if re.search(pattern, text, re.IGNORECASE):
            compounds.append(canonical)
            text = re.sub(pattern, " ", text, flags=re.IGNORECASE)
    return text, compounds


def _query_terms(question: str) -> tuple[str, ...]:
    """Preserve explicit identifiers and financial phrases without single-letter aliases."""
    normalized = _normalize_amounts(_normalize_initialisms(question))
    remaining, terms = _compound_terms(normalized)
    seen = set(terms)
    quoted = {t.lower() for t in re.findall(r'["“]([A-Za-z0-9.\-]+)["”]', question)}
    context = bool(re.search(r"\b(segment|region|ticker|symbol|code|model)\b", question, re.IGNORECASE))
    lower_countries = _lower_country_terms(question)
    for raw in re.findall(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*", remaining):
        token = "IT" if raw == "IT" else raw.lower()
        if re.fullmatch(r"fy[0-9]{4}", token):
            token = token[2:]
        explicit = (
            (token.lower() in quoted and token.lower() not in {"us", "it"})
            or (raw.isupper() and context)
            or raw == "IT"
            or token in lower_countries
        )
        if token.lower() in _QUERY_STOP_WORDS and not explicit:
            continue
        if token.isalpha() and len(token) < 3 and not (raw.isupper() or explicit):
            continue
        if token not in seen:
            seen.add(token)
            terms.append(token)
    for name, canonical in (("United States", "us"), ("United Kingdom", "uk"), ("Information Technology", "IT")):
        if re.search(_phrase_pattern(name), question, re.IGNORECASE) and canonical not in seen:
            terms.append(canonical)
    return tuple(terms)


def _phrase_pattern(phrase: str) -> str:
    return r"\b" + r"\s+".join(re.escape(p) for p in phrase.split()) + r"\b"


def _lower_country_terms(question: str) -> set[str]:
    """Recognize financial country qualifiers, without converting requests to us."""
    nouns = r"(?:revenues?|sales|income|profits?|earnings|assets|spending|operations|regions?|segments?)"
    result = set()
    for match in re.finditer(
        r"\b(us|uk)\s+(?:(?:net|total|operating|regional)\s+)?" + nouns + r"\b", question, re.IGNORECASE
    ):
        previous = re.findall(r"[A-Za-z]+", question[: match.start()])
        if not previous or previous[-1].lower() not in {"tell", "give", "show", "provide", "send", "inform", "ask"}:
            result.add(match[1].lower())
    pair = re.search(
        r"\b(us|uk)\s+(?:and|versus|vs\.?|&)\s+(us|uk)\s+(?:(?:net|total|operating|regional)\s+)?" + nouns + r"\b",
        question,
        re.IGNORECASE,
    )
    if pair:
        previous = re.findall(r"[A-Za-z]+", question[: pair.start()])
        if not previous or previous[-1].lower() not in {"tell", "give", "show", "provide", "send", "inform", "ask"}:
            result.update(p.lower() for p in pair.groups())
    if question.strip().lower() == "uk":
        result.add("uk")
    return result


def _ordering_terms(question: str) -> set[str]:
    """Keep temporal/percentage qualifiers, but do not let them dominate text evidence."""
    terms = _query_terms(question)
    ordering = {term for term in terms if re.fullmatch(r"(?:19|20)[0-9]{2}", term)}
    ordering.update(re.findall(r"(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*%", question))
    ordering.update(_output_numbers(question))
    for match in re.finditer(r"\b(?:[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{4})\b", question):
        ordering.add(match[0])
        ordering.update(re.split(r"[-/]", match[0]))
    date = rf"\b(?:({_MONTHS})\.?\s+([0-9]{{1,2}}),?\s+([0-9]{{4}})|([0-9]{{1,2}})\s+({_MONTHS})\.?\s+([0-9]{{4}}))\b"
    for match in re.finditer(date, question, re.IGNORECASE):
        ordering.update(part.lower() for part in match.groups() if part is not None)
    for term in tuple(ordering):
        if re.search(r"[$€£]\s*" + re.escape(term) + r"\b", question):
            ordering.discard(term)
    return ordering


def _output_numbers(question: str) -> set[str]:
    """Keep response defaults and format counts out of document-value constraints.

    The original terms are still searched. A conditional instruction to return
    a value is not evidence that the PDF contains it; neither is answer precision.
    """
    normalized = _normalize_amounts(question)
    spans: dict[str, list[tuple[int, int]]] = {}
    verbs = r"(?:answer|say|provide|use|state|return|output|write|give|respond|list)"
    fillers = r"(?:\s+(?:a|the|value|of|with|answer))*"
    command = rf"\b{verbs}{fillers}\s+([0-9]+(?:\.[0-9]+)?)\b"
    for match in re.finditer(command, normalized, re.IGNORECASE):
        prefix = re.split(r"[?!;\n]|\.\s+", normalized[: match.start()])[-1].strip(" \t,:—-")
        suffix = normalized[match.end() :]
        conditional = re.match(r"(?:if|when|where|unless)\b", prefix, re.IGNORECASE)
        trailing = re.fullmatch(r"(?:please|then)?", prefix, re.IGNORECASE) and re.match(
            r"\s*[,;:]?\s*(?:if|when|unless|otherwise|else)\b", suffix, re.IGNORECASE
        )
        default = re.fullmatch(r"(?:please|then)?", prefix, re.IGNORECASE) and re.match(
            r"\s+as\s+(?:(?:a|the)\s+)?default\b", suffix, re.IGNORECASE
        )
        if conditional or trailing or default or prefix.lower() in {"otherwise", "else"}:
            spans.setdefault(match[1], []).append(match.span(1))
    for pattern in (
        r"\b(?:to|with|use|using)\s+([0-9]+)\s+(?:decimal\s+places?|significant\s+(?:digits?|figures?))\b",
        rf"\b{verbs}{fillers}\s+([0-9]+)\s+(?:examples?|items?|sentences?|words?|bullets?)\b",
    ):
        for match in re.finditer(pattern, normalized, re.IGNORECASE):
            spans.setdefault(match[1], []).append(match.span(1))
    # The same value can occur as both a document fact and an output default.
    # Only downgrade it when every occurrence belongs to an instruction.
    return {
        value
        for value, positions in spans.items()
        if all(
            match.span() in positions
            for match in re.finditer(_literal_evidence_pattern(value), normalized, re.IGNORECASE)
        )
    }


def _retrieval_aliases(question: str) -> tuple[str, ...]:
    normalized = _normalize_initialisms(question)
    aliases = []
    for country, name in (("us", "United States"), ("uk", "United Kingdom"), ("IT", "Information Technology")):
        if country in _query_terms(question):
            aliases.append(name)
    for term in _query_terms(question):
        value = re.fullmatch(r"([0-9]{4,})(\.[0-9]+)?", term)
        if value and term not in _ordering_terms(question):
            integer = value[1]
            first = len(integer) % 3 or 3
            aliases.append(
                integer[:first]
                + "".join("," + integer[i : i + 3] for i in range(first, len(integer), 3))
                + (value[2] or "")
            )
    for _canonical, pattern, forms in _COMPOUND_FORMS:
        if re.search(pattern, normalized, re.IGNORECASE):
            aliases.extend(forms)
    for acronym in re.findall(r"(?<![A-Za-z0-9])[A-Z]{2,3}(?![A-Za-z0-9])", normalized):
        if acronym.lower() not in _QUERY_STOP_WORDS or acronym == "IT":
            aliases.append(".".join(acronym.lower()) + ".")
    return tuple(dict.fromkeys(aliases))


def _eligible_candidates(
    candidates: dict[tuple[str, str], tuple[float, float, MemoryHit, float, float]],
    question: str,
    contexts: dict[tuple[str, str], _PageContext] | None = None,
) -> list[tuple[tuple[str, str], tuple[float, float, MemoryHit, float, float]]]:
    terms = _query_terms(question)
    eligible = list(candidates.items())
    compounds = (set(terms) & {form[0] for form in _COMPOUND_FORMS}) - {"year over year"}
    phrases = _hyphenated_phrases(question)
    row_components: dict[tuple[str, str], set[str]] = {}
    documents = contexts or {}
    if contexts is not None and _requires_page_body(question):
        # Reversible identities use verified bodies. Opaque legacy identities
        # retain their stored-projection compatibility, without cross-page use.
        eligible = [(k, v) for k, v in eligible if k in documents and documents[k].body is not None]
    groups = _query_groups(question)
    eligible = [(k, v) for k, v in eligible if not _label_only_evidence(documents.get(k), groups)]
    texts = {}
    for key, value in candidates.items():
        context = documents.get(key)
        texts[key] = context.body if context is not None and context.body is not None else value[2].text
    if "depreciation and amortization" in compounds:
        row_components = _revision_rows(documents)
    if compounds:
        # A compound with only temporal qualifiers must match as a whole.
        # Multi-evidence questions may require different pages for cash flow,
        # income and capex; admit independent original evidence, not half a
        # compound or a year alone, rather than requiring all concepts per page.
        independent = set(terms) - compounds - _ordering_terms(question)
        groups = [set(_FINANCE_CONCEPTS.get(_singular(term), (term, *_variants(term)))) for term in independent]
        eligible = [
            (key, value)
            for key, value in eligible
            if (tokens := set(_tokens(texts[key]))) & compounds
            or any(tokens & group for group in groups)
            or any(re.search(_hyphen_pattern(p), texts[key], re.IGNORECASE) for p in phrases)
            or (
                "depreciation and amortization" in compounds
                and key in documents
                and documents[key].document is not None
                and row_components.get((documents[key].document, documents[key].revision))
                == {"depreciation", "amortization"}
                and _accounting_rows(texts[key])
            )
        ]
    ordering = _ordering_terms(question)
    eligible = [(key, value) for key, value in eligible if _qualifier_evidence(texts[key], terms, ordering)]
    if phrases:
        eligible = [
            (key, value)
            for key, value in eligible
            if _hyphen_evidence(
                texts[key],
                phrases,
                terms,
                accounting_pair=(
                    "depreciation and amortization" in compounds
                    and key in documents
                    and documents[key].document is not None
                    and row_components.get((documents[key].document, documents[key].revision))
                    == {"depreciation", "amortization"}
                ),
            )
        ]
    countries = set(terms) & {"us", "uk"}
    literal = _normalize_initialisms(question.strip().strip('"“”')).strip()
    literal = _normalize_amounts(literal)
    if (
        countries
        or literal == "IT"
        or (not literal.isupper() and "-" in literal and all(p.isalpha() and len(p) >= 3 for p in literal.split("-")))
    ):
        return [
            (key, value)
            for key, value in eligible
            if countries or literal == "IT" or re.search(_hyphen_pattern(literal), texts[key], re.IGNORECASE)
        ]
    exact = bool(re.fullmatch(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*", literal)) and (
        len(literal) < 3 or not literal.isalpha()
    )
    if not exact or literal.lower() not in {term.lower() for term in terms}:
        return eligible
    pattern = _literal_evidence_pattern(literal)
    # Letter acronyms share case variants; IT remains distinct from the pronoun.
    sensitive = literal.isupper() and (not literal.isalpha() or literal == "IT")
    flags = 0 if sensitive else re.IGNORECASE
    strict = [(key, value) for key, value in eligible if re.search(pattern, _normalize_initialisms(texts[key]), flags)]
    if literal == "IT":
        return strict
    # Case-insensitive identifiers may coexist with exact-case hits. The same
    # scoped candidate pool and country/pronoun gates apply to both paths.
    return [
        (key, value)
        for key, value in eligible
        if re.search(pattern, _normalize_amounts(_normalize_initialisms(texts[key])), re.IGNORECASE)
    ]


def _revision_rows(contexts: dict[tuple[str, str], _PageContext]) -> dict[tuple[str, str], set[str]]:
    rows: dict[tuple[str, str], set[str]] = {}
    for context in contexts.values():
        if context.document is not None and context.body is not None:
            rows.setdefault((context.document, context.revision), set()).update(_accounting_rows(context.body))
    return rows


def _label_only_evidence(context: _PageContext | None, groups: set[frozenset[str]]) -> bool:
    if context is None or context.document is None or context.body is None:
        return False
    label = {_singular(t) for t in _tokens(context.document)}
    independent = [g for g in groups if not g.intersection(label)]
    body = {_singular(t) for t in _tokens(context.body)}
    concepts = set(_FINANCE_CONCEPTS) | {canonical for canonical, _pattern, _aliases in _COMPOUND_FORMS}
    return (
        bool(independent)
        and any(g.intersection(label) for g in groups)
        # A real financial concept in the body remains independent evidence,
        # even when the document label happens to contain that same concept.
        and not any(g.intersection(concepts) and g.intersection(body) for g in groups)
        and not any(g.intersection(body) for g in independent)
    )


def _hyphen_pattern(literal: str) -> str:
    return r"(?<![A-Za-z0-9])" + r"[\s-]+".join(re.escape(p) for p in literal.split("-")) + r"(?![A-Za-z0-9])"


def _hyphenated_phrases(question: str) -> tuple[str, ...]:
    return tuple(
        t
        for t in re.findall(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*", question)
        if re.fullmatch(r"[A-Za-z]{3,}(?:-[A-Za-z]{3,})+", t) and not _compound_terms(t)[1]
    )


def _hyphen_evidence(text: str, phrases: Sequence[str], terms: Sequence[str], *, accounting_pair: bool = False) -> bool:
    financial = [p for p in phrases if any(_singular(t.lower()) in _FINANCE_CONCEPTS for t in p.split("-"))]
    if any(not re.search(_hyphen_pattern(p), text, re.IGNORECASE) for p in phrases if p not in financial):
        return False
    if not financial or any(re.search(_hyphen_pattern(p), text, re.IGNORECASE) for p in financial):
        return True
    # A question can ask for income and capex on different pages. A page
    # may supply that separate requested concept, never half the hyphen phrase.
    tokens = set(_tokens(text))
    compounds = {canonical for canonical, _pattern, _aliases in _COMPOUND_FORMS} - {"year over year"}
    return any(
        tokens.intersection(_FINANCE_CONCEPTS.get(_singular(t), (t,)))
        for t in terms
        if t not in phrases and (_singular(t) in _FINANCE_CONCEPTS or t in compounds)
    ) or (accounting_pair and bool(_accounting_rows(text)))


def _requires_page_body(question: str) -> bool:
    terms = set(_query_terms(question))
    return bool(
        terms.intersection({"us", "uk", "IT", *(form[0] for form in _COMPOUND_FORMS)})
        or _hyphenated_phrases(question)
        or any(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", t) for t in terms - _ordering_terms(question))
    )


def _qualifier_evidence(text: str, terms: Sequence[str], ordering: set[str]) -> bool:
    countries = set(terms) & {"us", "uk"}
    return (
        ("year over year" not in terms or (_comparative_evidence(text) and _subject_evidence(text, terms)))
        and (not countries or (any(_country_mention(text, c) for c in countries) and _subject_evidence(text, terms)))
        and ("IT" not in terms or "IT" in _tokens(text))
        and _numeric_evidence(text, terms, ordering)
    )


def _numeric_evidence(text: str, terms: Sequence[str], ordering: set[str]) -> bool:
    """A decisive value needs an exact match; different pages may supply different values."""
    values = {t for t in terms if t not in ordering and re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", t)}
    if not values:
        return True
    normalized = _normalize_amounts(text)
    return any(re.search(_literal_evidence_pattern(v), normalized) for v in values)


def _literal_evidence_pattern(literal: str) -> str:
    """Match whole identifiers or values, including fractional boundaries."""
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", literal):
        return r"(?<![A-Za-z0-9.])" + re.escape(literal) + r"(?![A-Za-z0-9]|\.[0-9])"
    return r"(?<![A-Za-z0-9])" + re.escape(literal) + r"(?![A-Za-z0-9])"


def _normalize_amounts(text: str) -> str:
    grouped = re.sub(
        r"(?<![A-Za-z0-9])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![A-Za-z0-9])", lambda m: m[0].replace(",", ""), text
    )
    return re.sub(
        r"(?<![A-Za-z0-9.])([0-9]+)\.([0-9]+)(?![A-Za-z0-9.])",
        lambda m: m[1] + ("." + m[2].rstrip("0") if m[2].rstrip("0") else ""),
        grouped,
    )


def _accounting_rows(text: str) -> set[str]:
    rows = re.findall(r"^\s*(depreciation|amortization)(?:\s+expense)?\s+[$(\d]", text, re.IGNORECASE | re.MULTILINE)
    return {row.lower() for row in rows}


def _subject_evidence(text: str, terms: Sequence[str]) -> bool:
    groups = [_FINANCE_CONCEPTS[_singular(t)] for t in terms if _singular(t) in _FINANCE_CONCEPTS]
    tokens = set(_tokens(text))
    return not groups or any(tokens.intersection(group) for group in groups)


def _comparative_evidence(text: str) -> bool:
    return (
        "year over year" in _tokens(text)
        or len(set(re.findall(r"\b(?:19|20)\d{2}\b", text))) >= 2
        or bool(re.search(r"\b(?:grew|growth|increased|decreased|declined)\b.*\d", text, re.IGNORECASE))
    )


def _country_mention(text: str, country: str) -> bool:
    """Require an explicit country marker, or a lowercase table-style heading.

    Bare lowercase 'us' in prose is a pronoun. A lowercase financial heading
    such as 'us revenue' remains readable without admitting 'paid to us'.
    """
    normalized = _normalize_initialisms(text)
    name = "United States" if country == "us" else "United Kingdom"
    if re.search(_phrase_pattern(name), text, re.IGNORECASE):
        return True
    if re.search(r"\b" + country.upper() + r"\b", normalized):
        return True
    return bool(
        re.search(r"(?:^|\n|[:;|])\s*" + country + r"\s+(?:revenue|sales|segment|operations)\b", text, re.IGNORECASE)
    )


def _tokens(text: str) -> list[str]:
    """Represent explicit compounds as one concept while retaining literal word tokens."""
    normalized = _normalize_amounts(_normalize_initialisms(text))
    _remaining, compounds = _compound_terms(normalized)
    tokens = list(compounds)
    for name, canonical in (("United States", "us"), ("United Kingdom", "uk")):
        if re.search(_phrase_pattern(name), normalized, re.IGNORECASE):
            tokens.append(canonical)
    if re.search(r"\bIT\b", normalized) or re.search(r"\binformation\s+technology\b", normalized, re.IGNORECASE):
        tokens.append("IT")
    if re.search(r"\b(?:statement\s+of\s+income|income\s+statement)\b", normalized, re.IGNORECASE):
        tokens.append("profit and loss")
    lowered = normalized.lower()
    tokens.extend(re.findall(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*", lowered))
    # Decimal values are indivisible numeric evidence, not integer prefixes.
    legacy = re.sub(r"(?<![A-Za-z0-9.])[0-9]+\.[0-9]+(?![A-Za-z0-9.])", " ", lowered)
    for raw in _TOKEN.findall(legacy):
        if raw.isalpha():
            tokens.append(raw)
        else:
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
        physical_count = _validate_page_tree(reader)
        # get_num_pages() trusts /Count on encrypted PDFs. Flatten only after
        # independently validating every /Kids node, then use the actual list.
        reader._flatten(False)
        pages = list(reader.flattened_pages or ())
        references = [
            (p.indirect_reference.idnum, p.indirect_reference.generation)
            for p in pages
            if p.indirect_reference is not None
        ]
        if len(set(references)) != len(references):
            raise PdfReadError("Duplicate page object reference")  # noqa: TRY003, TRY301
        if len(pages) != physical_count:
            raise PdfReadError("Page tree count does not match physical pages")  # noqa: TRY003, TRY301
    except Exception as error:
        raise ValueError(f"PDF document could not be read: {type(error).__name__}") from error  # noqa: TRY003
    return pages


def _validate_page_tree(reader: PdfReader) -> int:
    """Count physical leaves independently of pypdf's permissive flattening."""
    root = reader.root_object
    seen: set[tuple[int, int]] = set()

    def walk(reference: Any, depth: int) -> int:
        if depth > 256 or not isinstance(reference, IndirectObject):
            raise PdfReadError("Invalid page tree: /Kids must contain indirect page nodes")  # noqa: TRY003
        key = (reference.idnum, reference.generation)
        if key in seen:
            raise PdfReadError("Duplicate page object reference or circular page tree")  # noqa: TRY003
        seen.add(key)
        node = reference.get_object()
        if not isinstance(node, DictionaryObject):
            raise PdfReadError("Invalid page tree: node is not a dictionary")  # noqa: TRY003
        node_type = node.get("/Type", NullObject()).get_object()
        if node_type == "/Page":
            if "/Kids" in node:
                raise PdfReadError("Invalid page tree: leaf contains /Kids")  # noqa: TRY003
            return 1
        kids = node.get("/Kids", NullObject()).get_object()
        if node_type != "/Pages" or not isinstance(kids, ArrayObject):
            raise PdfReadError("Invalid page tree: expected /Pages or /Page")  # noqa: TRY003
        count = node.get("/Count", NullObject()).get_object()
        if not isinstance(count, NumberObject) or count < 0:
            raise PdfReadError("Page tree count must be a nonnegative integer")  # noqa: TRY003
        actual = sum(walk(child, depth + 1) for child in kids)
        if actual != count:
            raise PdfReadError("Page tree count does not match physical pages")  # noqa: TRY003
        return actual

    return walk(root.get("/Pages"), 0)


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
        self._xref_stack: list[int] = []
        self._xref_sections: dict[int, dict[int, tuple[int, int, int]]] = {}
        self._xref_revision: dict[int, int] = {}
        self._revision_order: dict[int, int] = {}
        self._bootstrap_lengths: dict[tuple[int, int, int], tuple[int, NumberObject]] = {}
        self._verified_objects: dict[tuple[int, int], tuple[Any, PdfObject]] = {}
        super().__init__(*args, **kwargs)
        if self._xref_chain_error is not None:
            raise PdfReadError(f"Invalid cross-reference chain: {self._xref_chain_error}") from self._xref_chain_error  # noqa: TRY003
        for (revision, generation, number), (offset, _expected) in self._bootstrap_lengths.items():
            # Each older stream uses its own revision's Length, not the latest
            # revision's overwritten value. Verify against the recorded xrefs.
            declared = next(
                (
                    self._xref_sections[section][number]
                    for section in sorted(
                        self._xref_sections,
                        key=lambda section: (
                            self._revision_order[self._xref_revision[section]],
                            section == self._xref_revision[section],
                            section,
                        ),
                    )
                    if self._revision_order[self._xref_revision[section]]
                    >= self._revision_order[self._xref_revision[revision]]
                    and number in self._xref_sections[section]
                ),
                None,
            )
            if declared is None:
                raise PdfReadError("Reference targets an absent object")  # noqa: TRY003
            if declared[0] == 0:
                raise PdfReadError("Reference targets a freed object")  # noqa: TRY003
            if declared[2] != generation:
                raise PdfReadError("Reference targets a superseded generation")  # noqa: TRY003
            if declared[0] == 1:
                self._validate_object_offset(IndirectObject(number, generation, self), declared[1])
            if declared != (1, offset, generation):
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
            self._xref_stack.pop()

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
                if self._xref_depth == 1:
                    raise PdfReadError("Main xref stream must not contain /XRefStm")  # noqa: TRY003, TRY301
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
                self._xref_stack.pop()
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
                if key == "/Length":
                    if isinstance(value, IndirectObject):
                        target = value
                    elif not isinstance(value, NumberObject) or value < 0:
                        raise PdfReadError("Xref stream Length must be an integer or indirect reference")  # noqa: TRY003
        finally:
            stream.seek(position)

    def _bootstrap_xref_length(self, reference: IndirectObject) -> NumberObject:
        """Provisionally read one unique, uncompressed integer; verify after xref load.

        No other unknown reference can use this path, and no provisional value
        is installed in pypdf's ordinary object cache or authoritative states.
        """
        key = (self._xref_stack[-1], reference.generation, reference.idnum)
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
        matches = list(pattern.finditer(raw))
        preceding = [match for match in matches if match.start() < key[0]]
        match = preceding[-1] if preceding else (matches[0] if len(matches) == 1 else None)
        if match is None:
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
        if not self._xref_stack:
            self._revision_order[offset] = len(self._revision_order)
        self._xref_revision[offset] = self._xref_stack[0] if self._xref_stack else offset
        self._xref_stack.append(offset)
        self._xref_sections[offset] = {}

    @override
    def _read_standard_xref_table(self, stream: Any) -> None:
        # Inspect this section before pypdf folds entries into its newest-first
        # maps (and silently treats an unknown classic flag as live).
        raw = self._xref_input.getvalue()
        offset = self._xref_stack[-1]
        end = raw.find(b"trailer", offset)
        if end < 0:
            raise PdfReadError("Classic cross-reference trailer is missing")  # noqa: TRY003
        lines = iter(raw[offset + 4 : end].splitlines())
        section = self._xref_sections[offset]
        for line in lines:
            line = line.strip()
            if not line or line.startswith(b"%"):
                continue
            header = re.fullmatch(rb"([0-9]+)\s+([0-9]+)", line)
            if header is None:
                raise PdfReadError("Malformed xref entries")  # noqa: TRY003
            start, size = map(int, header.groups())
            for number in range(start, start + size):
                entry = re.fullmatch(rb"([0-9]{10}) ([0-9]{5}) (\S)\s*", next(lines, b""))
                if entry is None:
                    raise PdfReadError("Malformed xref entries")  # noqa: TRY003
                first, generation = int(entry[1]), int(entry[2])
                if entry[3] not in (b"f", b"n"):
                    raise PdfReadError("Invalid classic cross-reference entry flag")  # noqa: TRY003
                kind = int(entry[3] == b"n")
                if kind and generation >= 65535:
                    raise PdfReadError("Invalid live cross-reference generation")  # noqa: TRY003
                section[number] = (kind, first, generation)
        previous_states = set(self._page_object_states)
        super()._read_standard_xref_table(stream)
        for number, (kind, _first, generation) in section.items():
            self._page_object_states.setdefault(number, (kind, generation))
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
                if kind == 1 and second >= 65535:
                    raise PdfReadError("Invalid live cross-reference generation")  # noqa: TRY003
                self._xref_sections[self._xref_stack[-1]][number] = (kind, first, second)
                self._install_xref_entry(number, kind, first, second)

    def _install_xref_entry(self, number: int, kind: int, first: int, second: int) -> None:
        if number in self._page_object_states and number not in self._companion_overrides:
            return
        if number in self._companion_overrides:
            old_kind, generation = self._page_object_states[number]
            if old_kind == 0 and generation > 0 and kind != 0:
                raise PdfReadError("Hybrid cross-reference generation conflict")  # noqa: TRY003
        # Companion entries take precedence within their revision. Keep every
        # native index consistent: stale free entries silently yield NullObject.
        for entries in self.xref.values():
            entries.pop(number, None)
        for entries in self.xref_free_entry.values():
            entries.pop(number, None)
        self.xref_objStm.pop(number, None)
        for cache_key in tuple(self.resolved_objects):
            if cache_key[1] == number:
                self.resolved_objects.pop(cache_key)
        self._companion_overrides.discard(number)
        self._page_object_states[number] = (kind, second if kind != 2 else 0)
        if kind == 1:
            self.xref.setdefault(second, {})[number] = first
        elif kind == 2:
            self.xref_objStm[number] = (first, second)

    def _validate_object_offset(self, indirect_reference: IndirectObject, offset: int | None = None) -> None:
        if offset is None:
            offset = self.xref[indirect_reference.generation][indirect_reference.idnum]
        stream = self._xref_input
        position = stream.tell()
        try:
            if offset > 0:
                stream.seek(offset - 1)
                if stream.read(1) not in b"\x00\t\n\x0c\r ()<>[]{}/%":
                    raise PdfReadError("Object xref offset is not at a token boundary")  # noqa: TRY003
            stream.seek(offset)
            header = stream.read(80)
        finally:
            stream.seek(position)
        matched = re.match(rb"[\x00\t\n\x0c\r ]*([0-9]+)[\x00\t\n\x0c\r ]+([0-9]+)[\x00\t\n\x0c\r ]+obj\b", header)
        if matched is None or (int(matched[1]), int(matched[2])) != (
            indirect_reference.idnum,
            indirect_reference.generation,
        ):
            raise PdfReadError("Cross-reference offset does not identify the advertised object")  # noqa: TRY003

    @override
    def get_object(self, indirect_reference: int | IndirectObject) -> PdfObject | None:
        if isinstance(indirect_reference, int):
            indirect_reference = IndirectObject(indirect_reference, 0, self)
        if self._xref_length_target is not None and indirect_reference == self._xref_length_target:
            return self._bootstrap_xref_length(indirect_reference)
        state = self._page_object_states.get(indirect_reference.idnum)
        if state is None:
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
