"""Text analysis and the default offline vectorizer.

The default embedding is a signed-hashing TF-IDF vector over Chinese word
tokens plus character bigrams.  It needs no model download and no API key,
which keeps the reviewer path fully offline.  When an OpenAI-compatible
embedding endpoint is configured, the same 1024-dimension column is filled
with semantic vectors instead; the schema and the retrieval code do not change.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter

import httpx
import jieba

from .config import settings

jieba.setLogLevel(logging.WARNING)

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"^[a-z0-9][a-z0-9\-_.+#/]*$")
SPLIT_RE = re.compile(r"[\s，。！？；：、,.!?;:（）()\[\]【】“”\"'《》<>/\\|]+")

STOPWORDS = {
    "的", "了", "和", "是", "在", "我", "有", "就", "不", "人", "都", "一", "一个",
    "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看", "好",
    "自己", "这", "那", "这个", "那个", "什么", "怎么", "如何", "可以", "我们", "他们",
    "因为", "所以", "但是", "如果", "还是", "已经", "以及", "对于", "通过", "进行",
    "the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "was", "were",
    "for", "on", "with", "as", "by", "at", "from", "that", "this", "it", "be",
}


def analyze(text: str) -> list[str]:
    """Return indexable tokens: words, latin terms and CJK character bigrams."""
    tokens: list[str] = []
    normalized = (text or "").lower()
    for word in jieba.cut(normalized, cut_all=False):
        word = word.strip()
        if not word or word in STOPWORDS:
            continue
        if CJK_RE.search(word):
            if len(word) == 1:
                tokens.append(word)
            else:
                tokens.append(word)
                for i in range(len(word) - 1):
                    bigram = word[i : i + 2]
                    if bigram not in STOPWORDS:
                        tokens.append(bigram)
        elif LATIN_RE.match(word) and len(word) > 1:
            tokens.append(word)
    if not tokens:
        tokens = [ch for ch in normalized if not ch.isspace()][:64]
    return tokens


def term_counts(text: str) -> Counter:
    return Counter(analyze(text))


def _hash(token: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    index = int.from_bytes(digest[:4], "little") % dim
    sign = 1.0 if digest[4] & 1 else -1.0
    return index, sign


def local_vector(text: str, idf: dict[str, int], n_chunks: int, dim: int | None = None) -> list[float]:
    dim = dim or settings.embedding_dim
    counts = term_counts(text)
    vector = [0.0] * dim
    total = max(n_chunks, 1)
    for token, count in counts.items():
        df = idf.get(token, 0)
        weight = (1.0 + math.log(count)) * (math.log((total + 1) / (df + 1)) + 1.0)
        index, sign = _hash(token, dim)
        vector[index] += sign * weight
    norm = math.sqrt(sum(v * v for v in vector))
    if norm < 1e-9:
        return vector
    return [v / norm for v in vector]


def load_idf(cursor, tokens: list[str] | None = None) -> dict[str, int]:
    if tokens is None:
        cursor.execute("SELECT token, df FROM term_df")
        return {row["token"]: int(row["df"]) for row in cursor.fetchall()}
    unique = list({t for t in tokens if t})[:4000]
    if not unique:
        return {}
    placeholders = ",".join(["%s"] * len(unique))
    cursor.execute(f"SELECT token, df FROM term_df WHERE token IN ({placeholders})", unique)
    return {row["token"]: int(row["df"]) for row in cursor.fetchall()}


def chunk_count(cursor) -> int:
    cursor.execute("SELECT COUNT(*) AS n FROM chunks")
    return int(cursor.fetchone()["n"])


def semantic_embed(texts: list[str]) -> list[list[float]]:
    """Call an OpenAI-compatible embedding endpoint (optional)."""
    if not settings.semantic_embedding_enabled:
        raise RuntimeError("语义 embedding 未配置")
    url = f"{settings.embedding_api_base}/embeddings"
    headers = {"Content-Type": "application/json"}
    if settings.embedding_api_key:
        headers["Authorization"] = f"Bearer {settings.embedding_api_key}"
    payload: dict = {"model": settings.embedding_model, "input": texts}
    if settings.embedding_dim:
        payload["dimensions"] = settings.embedding_dim
    with httpx.Client(timeout=60, trust_env=False) as client:
        resp = client.post(url, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()["data"]
    vectors = [item["embedding"] for item in sorted(data, key=lambda item: item["index"])]
    fixed: list[list[float]] = []
    for vector in vectors:
        if len(vector) >= settings.embedding_dim:
            fixed.append([float(v) for v in vector[: settings.embedding_dim]])
        else:
            fixed.append([float(v) for v in vector] + [0.0] * (settings.embedding_dim - len(vector)))
    return fixed


def embed_texts(texts: list[str], idf: dict[str, int], n_chunks: int) -> list[list[float]]:
    if settings.semantic_embedding_enabled:
        try:
            return semantic_embed(texts)
        except Exception:
            # A broken optional endpoint must never take the offline path down.
            pass
    return [local_vector(text, idf, n_chunks) for text in texts]