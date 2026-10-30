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

"""Rank literal sentences inside recalled Memory bodies for one query.

The module is pure: text in, character spans out. It never rewrites, translates, or
summarizes a source body, and every span it returns is a Python character range over the
exact input text. Callers remain responsible for rendering, citation, and the byte budget.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

_TOKEN = re.compile(r"[a-z0-9]+")
_BOUNDARY = re.compile(r"[.!?][\"')\]]*(?=\s)|\n")

# Sentence-final periods after these tokens do not end a sentence. The list is deliberately
# short: it only needs scientific abbreviations that actually appear inside abstract bodies.
_ABBREVIATIONS = frozenset({
    "al",
    "approx",
    "ca",
    "cf",
    "dr",
    "e.g",
    "eq",
    "etc",
    "fig",
    "figs",
    "i.e",
    "no",
    "prof",
    "ref",
    "refs",
    "resp",
    "sec",
    "spp",
    "vs",
})

_STOPWORDS = frozenset({
    "a",
    "about",
    "above",
    "after",
    "again",
    "against",
    "all",
    "also",
    "am",
    "among",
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
    "may",
    "me",
    "might",
    "more",
    "most",
    "must",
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
})

_STEP2_SUFFIXES = (
    ("ational", "ate"),
    ("tional", "tion"),
    ("enci", "ence"),
    ("anci", "ance"),
    ("izer", "ize"),
    ("bli", "ble"),
    ("alli", "al"),
    ("entli", "ent"),
    ("eli", "e"),
    ("ousli", "ous"),
    ("ization", "ize"),
    ("ation", "ate"),
    ("ator", "ate"),
    ("alism", "al"),
    ("iveness", "ive"),
    ("fulness", "ful"),
    ("ousness", "ous"),
    ("aliti", "al"),
    ("iviti", "ive"),
    ("biliti", "ble"),
    ("logi", "log"),
)

_STEP3_SUFFIXES = (
    ("icate", "ic"),
    ("ative", ""),
    ("alize", "al"),
    ("iciti", "ic"),
    ("ical", "ic"),
    ("ful", ""),
    ("ness", ""),
)

_STEP4_SUFFIXES = (
    "al",
    "ance",
    "ence",
    "er",
    "ic",
    "able",
    "ible",
    "ant",
    "ement",
    "ment",
    "ent",
    "ism",
    "ate",
    "iti",
    "ous",
    "ive",
    "ize",
)

_VOWELS = frozenset("aeiou")


@dataclass(frozen=True)
class EvidenceSpan:
    """One literal character range of one candidate body, with its relevance score."""

    entry_index: int
    start: int
    end: int
    text: str
    score: float


@dataclass(frozen=True)
class _Segment:
    entry_index: int
    start: int
    end: int
    text: str
    terms: tuple[str, ...]
    term_set: frozenset[str]
    adjacency: frozenset[tuple[str, str]]


def rank_evidence_spans(query: str, texts: Sequence[str]) -> tuple[EvidenceSpan, ...]:
    """Rank whole sentences of ``texts`` by how much of ``query`` each one restates.

    The result contains every non-blank sentence, ordered by descending score, then by
    entry index and character offset so repeated calls are deterministic. Zero-score
    sentences stay in the result: they are only selected if the byte budget allows and no
    promoted sentence does, which keeps a non-empty candidate set from producing an
    arbitrary empty answer.
    """

    query_terms = _query_terms(query)
    segments = tuple(segment for index, text in enumerate(texts) for segment in _segments(index, text))
    if not segments:
        return ()
    document_frequency = Counter(term for segment in segments for term in segment.term_set)
    idf = {term: math.log((len(segments) + 1.0) / (document_frequency[term] + 0.5)) for term in document_frequency}
    bigrams = _query_bigrams(query_terms)
    spans = [
        EvidenceSpan(
            entry_index=segment.entry_index,
            start=segment.start,
            end=segment.end,
            text=segment.text,
            score=_score(segment, query_terms, bigrams, idf),
        )
        for segment in segments
    ]
    spans.sort(key=lambda span: (-span.score, span.entry_index, span.start))
    return tuple(spans)


def sentence_ranges(text: str) -> tuple[tuple[int, int], ...]:
    """Return the literal, whitespace-trimmed sentence ranges of ``text``.

    Offsets are exact positions in ``text``, so callers can extend an already selected
    range to its neighbouring sentences without rebuilding the body.
    """

    ranges: list[tuple[int, int]] = []
    start = 0
    for match in _BOUNDARY.finditer(text):
        if text[match.start()] in ".!?" and not _is_sentence_end(text, match.start()):
            continue
        _append_range(ranges, text, start, match.end())
        start = match.end()
    _append_range(ranges, text, start, len(text))
    return tuple(ranges)


def _query_terms(query: str) -> tuple[str, ...]:
    """Return the distinct content stems of ``query`` in their original order."""

    terms: list[str] = []
    seen: set[str] = set()
    for token in _TOKEN.findall(query.lower()):
        if token in _STOPWORDS or (len(token) == 1 and not token.isdigit()):
            continue
        stem = _stem(token)
        if stem in seen:
            continue
        seen.add(stem)
        terms.append(stem)
    return tuple(terms)


def _query_bigrams(query_terms: Sequence[str]) -> frozenset[tuple[str, str]]:
    return frozenset(pairwise(query_terms))


def _score(
    segment: _Segment,
    query_terms: Sequence[str],
    bigrams: frozenset[tuple[str, str]],
    idf: dict[str, float],
) -> float:
    matched = tuple(term for term in query_terms if _matches(term, segment.term_set))
    if not matched:
        return 0.0
    base = sum(idf.get(term, 0.0) for term in matched)
    coverage = len(matched) / len(query_terms)
    pair_hits = sum(1 for pair in bigrams if _pair_present(pair, segment.term_set, segment.adjacency))
    average_weight = base / len(matched)
    # Coverage rewards a sentence that restates the whole query; the bigram term rewards
    # phrase-level agreement without letting a long sentence win on raw term volume alone.
    return base * (0.65 + 0.75 * coverage) + 0.6 * average_weight * pair_hits


def _pair_present(
    pair: tuple[str, str],
    term_set: frozenset[str],
    adjacency: frozenset[tuple[str, str]],
) -> bool:
    left, right = pair
    if left in term_set and right in term_set and (left, right) in adjacency:
        return True
    return any(
        _matches(left, frozenset({first})) and _matches(right, frozenset({second}))
        for first, second in adjacency
        if first in term_set and second in term_set
    )


def _matches(term: str, term_set: frozenset[str]) -> bool:
    """Return whether ``term`` occurs in ``term_set`` exactly or after light morphology.

    Stemming already folds most inflections. The prefix relaxation additionally keeps
    derivationally related pairs such as "induce"/"induct" or "activate"/"activation"
    comparable without a second full lemma table.
    """

    if term in term_set:
        return True
    if len(term) < 5:
        return False
    return any(len(other) >= 5 and _related(term, other) for other in term_set)


def _related(left: str, right: str) -> bool:
    if left.startswith(right) or right.startswith(left):
        return True
    shared = 0
    for first, second in zip(left, right, strict=False):
        if first != second:
            break
        shared += 1
    return shared >= 5 and abs(len(left) - len(right)) <= 2


def _segments(entry_index: int, text: str) -> tuple[_Segment, ...]:
    """Split one body into literal, whitespace-trimmed sentences with exact offsets."""

    segments: list[_Segment] = []
    for start, end in sentence_ranges(text):
        body = text[start:end]
        tokens = tuple(_stem(token) for token in _TOKEN.findall(body.lower()))
        if not tokens:
            continue
        segments.append(
            _Segment(
                entry_index=entry_index,
                start=start,
                end=end,
                text=body,
                terms=tokens,
                term_set=frozenset(tokens),
                adjacency=frozenset(pairwise(tokens)),
            )
        )
    return tuple(segments)


def _append_range(ranges: list[tuple[int, int]], text: str, start: int, end: int) -> None:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    if start < end:
        ranges.append((start, end))


def _is_sentence_end(text: str, position: int) -> bool:
    """Return whether the ``.``/``!``/``?`` at ``position`` really closes a sentence."""

    end = position + 1
    while end < len(text) and text[end] in "\"')]":
        end += 1
    following = end
    while following < len(text) and text[following].isspace():
        following += 1
    if following >= len(text):
        return True
    # An ASCII lowercase start means the period was an abbreviation or an ordinal, not a
    # sentence end. Non-ASCII text (for example CJK prose) needs no such guard.
    if text[following].isascii() and text[following].islower():
        return False
    if text[position] != ".":
        return True
    word = re.search(r"([A-Za-z][A-Za-z.]*)$", text[:position])
    if word is None:
        return True
    token = word.group(1).lower()
    return not (token in _ABBREVIATIONS or token.endswith(".") or len(token) == 1)


def _stem(word: str) -> str:
    """Reduce one lowercase word with Porter's algorithm, keeping digits untouched."""

    if not word.isalpha() or len(word) <= 2:
        return word
    word = _step1a(word)
    word, removed = _step1b(word)
    if removed:
        word = _after_verb_removal(word)
    word = _step1c(word)
    word = _replace(word, _STEP2_SUFFIXES, minimum_measure=0)
    word = _replace(word, _STEP3_SUFFIXES, minimum_measure=0)
    word = _step4(word)
    return _step5(word)


def _step1a(word: str) -> str:
    if word.endswith("sses"):
        return word[:-2]
    if word.endswith("ies"):
        return f"{word[:-3]}i"
    if word.endswith("ss"):
        return word
    if word.endswith("s"):
        return word[:-1]
    return word


def _step1b(word: str) -> tuple[str, bool]:
    if word.endswith("eed"):
        stem = word[:-3]
        return (f"{stem}ee", False) if _measure(stem) > 0 else (word, False)
    for suffix in ("ed", "ing"):
        if word.endswith(suffix):
            stem = word[: -len(suffix)]
            return (stem, True) if _contains_vowel(stem) else (word, False)
    return word, False


def _after_verb_removal(word: str) -> str:
    if word.endswith(("at", "bl", "iz")):
        return f"{word}e"
    if _ends_double_consonant(word) and word[-1] not in "lsz":
        return word[:-1]
    if _measure(word) == 1 and _ends_cvc(word):
        return f"{word}e"
    return word


def _step1c(word: str) -> str:
    if word.endswith("y") and _contains_vowel(word[:-1]):
        return f"{word[:-1]}i"
    return word


def _step4(word: str) -> str:
    for suffix in _STEP4_SUFFIXES:
        if word.endswith(suffix):
            stem = word[: -len(suffix)]
            if _measure(stem) > 1:
                return stem
            return word
    if word.endswith("ion"):
        stem = word[:-3]
        if stem.endswith(("s", "t")) and _measure(stem) > 1:
            return stem
    return word


def _step5(word: str) -> str:
    if word.endswith("e"):
        stem = word[:-1]
        measure = _measure(stem)
        if measure > 1 or (measure == 1 and not _ends_cvc(stem)):
            word = stem
    if _measure(word) > 1 and word.endswith("ll"):
        return word[:-1]
    return word


def _replace(word: str, rules: Sequence[tuple[str, str]], *, minimum_measure: int) -> str:
    for suffix, replacement in rules:
        if word.endswith(suffix):
            stem = word[: -len(suffix)]
            if _measure(stem) > minimum_measure:
                return f"{stem}{replacement}"
            return word
    return word


def _is_consonant(word: str, index: int) -> bool:
    char = word[index]
    if char in _VOWELS:
        return False
    if char == "y":
        return index == 0 or not _is_consonant(word, index - 1)
    return True


def _measure(word: str) -> int:
    """Count the VC sequences of a word, Porter's ``m``."""

    count = 0
    index = 0
    length = len(word)
    while index < length and _is_consonant(word, index):
        index += 1
    while index < length:
        while index < length and not _is_consonant(word, index):
            index += 1
        if index >= length:
            break
        count += 1
        while index < length and _is_consonant(word, index):
            index += 1
    return count


def _contains_vowel(word: str) -> bool:
    return any(not _is_consonant(word, index) for index in range(len(word)))


def _ends_double_consonant(word: str) -> bool:
    return len(word) >= 2 and word[-1] == word[-2] and _is_consonant(word, len(word) - 1)


def _ends_cvc(word: str) -> bool:
    if len(word) < 3:
        return False
    return (
        _is_consonant(word, len(word) - 3)
        and not _is_consonant(word, len(word) - 2)
        and _is_consonant(word, len(word) - 1)
        and word[-1] not in "wxy"
    )
