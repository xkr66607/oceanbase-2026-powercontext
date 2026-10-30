"""Shared sentence splitting and IDF-weighted relevance helpers."""

from __future__ import annotations

import math
import re

from . import embedding

SENTENCE_RE = re.compile(r"(?<=[。！？!?；;])\s*|\n+")


def split_sentences(text: str) -> list[str]:
    parts = [part.strip(" \t-•·") for part in SENTENCE_RE.split(text or "")]
    return [
        part
        for part in parts
        if len(part) >= 10
        and not part.startswith("|")
        and not part.startswith("#")
        and not re.fullmatch(r"[-—\s]+", part)
    ]


def token_weights(question: str, idf: dict[str, int] | None, n_chunks: int) -> tuple[dict[str, float], float]:
    tokens = set(embedding.analyze(question))
    total_corpus = max(n_chunks, 1)
    weights: dict[str, float] = {}
    for token in tokens:
        df = (idf or {}).get(token, 0)
        # Rare tokens (sqrt, d_k, RRF, HNSW, 选型…) carry more signal than
        # frequent ones (检索, 方案); plain token counts would let the frequent
        # ones dominate the sentence ranking.
        weights[token] = max(0.25, math.log((total_corpus + 1) / (df + 1)) + 1.0)
    total = sum(weights.values()) or 1.0
    return weights, total


def relevance(weights: dict[str, float], total: float, sentence: str) -> float:
    if not weights:
        return 0.0
    tokens = set(embedding.analyze(sentence))
    return sum(weight for token, weight in weights.items() if token in tokens) / total


def best_relevance(weights: dict[str, float], total: float, text: str) -> float:
    return max((relevance(weights, total, sentence) for sentence in split_sentences(text)), default=0.0)