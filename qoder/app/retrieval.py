"""Hybrid retrieval over seekdb: vector + ngram full-text + structured filters."""

from __future__ import annotations

import re
import time
from typing import Any

from . import embedding
from .db import db, vector_literal
from .text import best_relevance, token_weights

RRF_K = 60
VECTOR_CANDIDATES = 24
FULLTEXT_CANDIDATES = 24


def _snippet(text: str, limit: int = 220) -> str:
    flat = " ".join((text or "").split())
    return flat[:limit] + ("…" if len(flat) > limit else "")


def _filter_sql(collection: str | None, tags: str | None, doc_ids: list[str] | None) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if collection:
        clauses.append("c.collection = %s")
        params.append(collection)
    if tags:
        for tag in [t.strip() for t in tags.split(",") if t.strip()][:4]:
            clauses.append("c.tags LIKE %s")
            params.append(f"%{tag}%")
    if doc_ids:
        placeholders = ",".join(["%s"] * len(doc_ids))
        clauses.append(f"c.doc_id IN ({placeholders})")
        params.extend(doc_ids)
    sql = (" AND ".join(clauses)) if clauses else "1=1"
    return sql, params


def _vector_leg(
    cur,
    query: str,
    where: str,
    filter_params: list[Any],
    vector: list[float],
    idf_terms: int,
) -> list[dict]:
    literal = vector_literal(vector)
    cur.execute(
        f"""
        SELECT c.id, c.doc_id, c.seq, c.heading, c.content, c.collection, c.tags,
               d.title, d.source_type,
               1 - COSINE_DISTANCE(c.embedding, %s) AS score
        FROM chunks c JOIN documents d ON d.id = c.doc_id
        WHERE {where}
        ORDER BY COSINE_DISTANCE(c.embedding, %s) ASC
        LIMIT %s
        """,
        [literal, *filter_params, literal, VECTOR_CANDIDATES],
    )
    rows = cur.fetchall()
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
        row["snippet"] = _snippet(row["content"])
        row["score"] = round(float(row["score"] or 0), 4)
        row["idf_terms"] = idf_terms
    return rows


def _fulltext_leg(cur, query: str, where: str, filter_params: list[Any]) -> tuple[list[dict], str]:
    try:
        cur.execute(
            f"""
            SELECT c.id, c.doc_id, c.seq, c.heading, c.content, c.collection, c.tags,
                   d.title, d.source_type,
                   MATCH(c.content) AGAINST(%s) AS score
            FROM chunks c JOIN documents d ON d.id = c.doc_id
            WHERE MATCH(c.content) AGAINST(%s) AND {where}
            ORDER BY score DESC
            LIMIT %s
            """,
            [query, query, *filter_params, FULLTEXT_CANDIDATES],
        )
        rows = cur.fetchall()
        mode = "fulltext-ngram"
    except Exception:
        rows, mode = [], "fulltext-error"

    if not rows:
        keywords = [t for t in dict.fromkeys(embedding.analyze(query)) if len(t) >= 2][:4]
        if keywords:
            like_sql = " OR ".join(["c.content LIKE %s"] * len(keywords))
            params = [f"%{kw}%" for kw in keywords]
            cur.execute(
                f"""
                SELECT c.id, c.doc_id, c.seq, c.heading, c.content, c.collection, c.tags,
                       d.title, d.source_type
                FROM chunks c JOIN documents d ON d.id = c.doc_id
                WHERE ({like_sql}) AND {where}
                LIMIT 80
                """,
                [*params, *filter_params],
            )
            candidates = cur.fetchall()
            scored = []
            for row in candidates:
                text = row["content"]
                hits = sum(text.count(kw) for kw in keywords)
                row["score"] = float(hits)
                scored.append(row)
            scored.sort(key=lambda item: item["score"], reverse=True)
            rows = scored[:FULLTEXT_CANDIDATES]
            mode = "keyword-fallback"

    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
        row["snippet"] = _snippet(row["content"])
        row["score"] = round(float(row["score"] or 0), 4)
    return rows, mode


def hybrid_search(
    query: str,
    collection: str | None = None,
    tags: str | None = None,
    doc_ids: list[str] | None = None,
    top_k: int = 8,
) -> dict:
    query = (query or "").strip()
    if not query:
        raise ValueError("问题不能为空")

    where, filter_params = _filter_sql(collection, tags, doc_ids)
    trace: dict[str, Any] = {
        "query": query,
        "filters": {"collection": collection or "", "tags": tags or "", "doc_ids": doc_ids or []},
        "rrf_k": RRF_K,
        "vector": [],
        "fulltext": [],
        "fused": [],
        "timings_ms": {},
    }

    with db.cursor() as cur:
        started = time.perf_counter()
        idf = embedding.load_idf(cur, embedding.analyze(query))
        n_chunks = embedding.chunk_count(cur)
        query_vector = embedding.local_vector(query, idf, n_chunks)
        vector_rows = _vector_leg(cur, query, where, filter_params, query_vector, len(idf))
        trace["timings_ms"]["vector"] = round((time.perf_counter() - started) * 1000, 1)
        trace["vector"] = [
            {
                "id": row["id"],
                "title": row["title"],
                "heading": row["heading"],
                "snippet": row["snippet"],
                "score": row["score"],
                "rank": row["rank"],
            }
            for row in vector_rows
        ]

        started = time.perf_counter()
        fulltext_rows, mode = _fulltext_leg(cur, query, where, filter_params)
        trace["timings_ms"]["fulltext"] = round((time.perf_counter() - started) * 1000, 1)
        trace["fulltext_mode"] = mode
        trace["fulltext"] = [
            {
                "id": row["id"],
                "title": row["title"],
                "heading": row["heading"],
                "snippet": row["snippet"],
                "score": row["score"],
                "rank": row["rank"],
            }
            for row in fulltext_rows
        ]

    started = time.perf_counter()
    fused: dict[int, dict] = {}
    for source, rows in (("vector", vector_rows), ("fulltext", fulltext_rows)):
        for rank, row in enumerate(rows, start=1):
            item = fused.setdefault(
                int(row["id"]),
                {
                    "id": int(row["id"]),
                    "doc_id": row["doc_id"],
                    "title": row["title"],
                    "heading": row["heading"],
                    "content": row["content"],
                    "snippet": row["snippet"],
                    "collection": row["collection"],
                    "tags": row["tags"],
                    "source_type": row["source_type"],
                    "rrf": 0.0,
                    "sources": [],
                    "ranks": {},
                },
            )
            item["rrf"] += 1.0 / (RRF_K + rank)
            item["sources"].append(source)
            item["ranks"][source] = rank

    ranked = sorted(fused.values(), key=lambda item: item["rrf"], reverse=True)
    query_tokens = {token for token in embedding.analyze(query) if len(token) >= 2}
    weights, weight_total = token_weights(query, idf, n_chunks)
    weak_sections = ("实验目的", "参会与目标", "我的疑问", "常见误区", "风险与备选", "待确认", "复习题")
    strong_sections = ("结论", "结果", "融合方式", "召回通道", "公式", "证据粒度", "要点")
    for item in ranked:
        heading_tokens = set(embedding.analyze(f"{item['title']} {item['heading'] or ''}"))
        heading_hits = sorted(query_tokens & heading_tokens)
        heading_bonus = min(0.02, 0.005 * len(heading_hits))
        heading_text = item["heading"] or ""
        section_prior = 0.0
        if any(word in heading_text for word in strong_sections):
            section_prior += 0.010
        if any(word in heading_text for word in weak_sections):
            section_prior -= 0.008
        exercises = item["content"].count("？") + item["content"].count("?")
        exercise_like = bool(re.search(r"(写出|解释|简述|试述|列举|计算)", item["content"][:90]))
        penalty = 0.006 if (exercises >= 2 or exercise_like) else 0.0
        best_rel = best_relevance(weights, weight_total, item["content"])
        item["heading_hits"] = heading_hits[:6]
        item["best_rel"] = round(best_rel, 3)
        item["final"] = round(
            item["rrf"] + heading_bonus + section_prior - penalty + 0.024 * best_rel, 5
        )
    ranked.sort(key=lambda item: item["final"], reverse=True)
    ranked = ranked[: max(top_k, 1)]
    for index, item in enumerate(ranked, start=1):
        item["rrf"] = round(item["rrf"], 5)
        item["rank"] = index
        item["citation"] = f"[{index}]"

    trace["fused"] = [
        {
            "id": item["id"],
            "title": item["title"],
            "heading": item["heading"],
            "rrf": item["rrf"],
            "final": item["final"],
            "best_rel": item.get("best_rel"),
            "heading_hits": item.get("heading_hits", []),
            "ranks": item["ranks"],
            "sources": item["sources"],
        }
        for item in ranked
    ]
    trace["timings_ms"]["fusion"] = round((time.perf_counter() - started) * 1000, 1)
    trace["timings_ms"]["total"] = round(sum(trace["timings_ms"].values()), 1)
    trace["candidate_counts"] = {"vector": len(vector_rows), "fulltext": len(fulltext_rows), "fused": len(ranked)}
    return {"query": query, "results": ranked, "trace": trace, "idf": idf, "n_chunks": n_chunks}