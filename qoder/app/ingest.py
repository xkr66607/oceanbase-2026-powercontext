"""Document parsing, chunking and index maintenance."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader

from . import embedding
from .db import db, vector_literal

SUPPORTED = {".md", ".markdown", ".txt", ".pdf"}
TARGET_CHARS = 720
MIN_CHARS = 90
MAX_CHARS = 1200


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n", text)
    return [p.strip() for p in parts if p.strip()]


def parse_markdown(text: str) -> list[dict]:
    blocks: list[dict] = []
    heading = ""
    buffer: list[str] = []

    def flush() -> None:
        nonlocal buffer
        body = "\n".join(buffer).strip()
        if body:
            for para in _paragraphs(body):
                blocks.append({"heading": heading, "text": para})
        buffer = []

    for line in _clean(text).split("\n"):
        match = re.match(r"^(#{1,4})\s+(.*)$", line.strip())
        if match:
            flush()
            heading = match.group(2).strip()[:120]
            continue
        buffer.append(line)
    flush()
    return blocks


def parse_pdf(path: Path) -> list[dict]:
    reader = PdfReader(str(path))
    blocks: list[dict] = []
    for page_no, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        for para in _paragraphs(_clean(text)):
            blocks.append({"heading": f"第 {page_no} 页", "text": para})
    return blocks


def parse_plain(text: str) -> list[dict]:
    return [{"heading": "正文", "text": para} for para in _paragraphs(_clean(text))]


def parse_document(path: Path) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return parse_pdf(path)
    text = path.read_text(encoding="utf-8", errors="ignore")
    if suffix in {".md", ".markdown"}:
        return parse_markdown(text)
    return parse_plain(text)


def chunk_blocks(blocks: list[dict]) -> list[dict]:
    chunks: list[dict] = []
    buffer: list[str] = []
    size = 0
    heading = ""

    def flush() -> None:
        nonlocal buffer, size
        body = "\n".join(buffer).strip()
        if body:
            chunks.append({"heading": heading or "正文", "content": body[:MAX_CHARS]})
        buffer = []
        size = 0

    for block in blocks:
        text = block["text"].strip()
        if not text:
            continue
        block_heading = block.get("heading") or "正文"
        if heading and block_heading != heading and buffer:
            flush()
        heading = block_heading
        if size + len(text) > TARGET_CHARS and buffer:
            tail = buffer[-1][-110:]
            flush()
            if tail and len(tail) > 30:
                buffer.append(tail)
                size = len(tail)
        buffer.append(text)
        size += len(text)
    flush()

    merged: list[dict] = []
    for chunk in chunks:
        if merged and len(chunk["content"]) < MIN_CHARS:
            merged[-1]["content"] = (merged[-1]["content"] + "\n" + chunk["content"])[:MAX_CHARS]
        else:
            merged.append(chunk)
    return [c for c in merged if len(c["content"]) >= 20]


def _doc_id(title: str, content_hash: str) -> str:
    return "doc_" + hashlib.sha1(f"{title}:{content_hash}".encode()).hexdigest()[:16]


def _summary(text: str, limit: int = 140) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    return flat[:limit] + ("…" if len(flat) > limit else "")


def ingest_text(
    title: str,
    text: str,
    source_type: str = "txt",
    collection: str = "未分类",
    tags: str = "",
    file_name: str | None = None,
    blocks: list[dict] | None = None,
) -> dict:
    clean = _clean(text)
    if len(clean) < 20:
        raise ValueError("文档内容太少，无法建立索引")
    content_hash = hashlib.sha256(clean.encode("utf-8")).hexdigest()
    with db.cursor() as cur:
        cur.execute("SELECT * FROM documents WHERE content_hash = %s", (content_hash,))
        existing = cur.fetchone()
        if existing:
            return {**existing, "duplicate": True}

    doc_id = _doc_id(title, content_hash)
    if blocks is None:
        blocks = parse_markdown(clean) if source_type in {"md", "markdown"} else parse_plain(clean)
    chunks = chunk_blocks(blocks)
    if not chunks:
        raise ValueError("没有可索引的段落")

    now = datetime.now().replace(microsecond=0)
    with db.cursor() as cur:
        cur.execute(
            """
            INSERT INTO documents
              (id, title, source_type, collection, tags, summary, file_name,
               char_count, chunk_count, content_hash, created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                doc_id,
                title[:255],
                source_type[:16],
                collection or "未分类",
                tags or "",
                _summary(clean),
                file_name,
                len(clean),
                len(chunks),
                content_hash,
                now,
            ),
        )
        rows = [
            (
                doc_id,
                index,
                chunk["heading"][:255],
                chunk["content"],
                collection or "未分类",
                tags or "",
                len(chunk["content"]),
                vector_literal([0.0] * embedding.settings.embedding_dim),
            )
            for index, chunk in enumerate(chunks)
        ]
        cur.executemany(
            """
            INSERT INTO chunks (doc_id, seq, heading, content, collection, tags, char_count, embedding)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            rows,
        )

    rebuild_index()
    with db.cursor() as cur:
        cur.execute("SELECT * FROM documents WHERE id = %s", (doc_id,))
        doc = cur.fetchone()
    return {**(doc or {}), "duplicate": False}


def ingest_file(path: Path, title: str | None = None, collection: str = "未分类", tags: str = "") -> dict:
    if not path.is_file():
        raise FileNotFoundError(path)
    blocks = parse_document(path)
    joined = "\n\n".join(block["text"] for block in blocks)
    if not joined.strip():
        raise ValueError(f"{path.name} 没有可提取的文字（可能是扫描件）")
    suffix = path.suffix.lower().lstrip(".")
    return ingest_text(
        title=title or path.stem,
        text=joined,
        source_type=suffix or "txt",
        collection=collection,
        tags=tags,
        file_name=path.name,
        blocks=blocks,
    )


def rebuild_index() -> dict:
    """Recompute term document frequencies and every chunk vector.

    The corpus for a personal notebook is small, so a full rebuild keeps the
    TF-IDF space consistent after each import instead of drifting.
    """
    with db.cursor() as cur:
        cur.execute("SELECT id, heading, content FROM chunks ORDER BY id")
        rows = cur.fetchall()
        if not rows:
            cur.execute("DELETE FROM term_df")
            return {"chunks": 0, "terms": 0}

        df: dict[str, int] = {}
        counts_by_id: dict[int, dict[str, int]] = {}
        for row in rows:
            counts = embedding.term_counts(f"{row['heading'] or ''}\n{row['content']}")
            counts_by_id[row["id"]] = counts
            for token in counts:
                df[token] = df.get(token, 0) + 1

        cur.execute("DELETE FROM term_df")
        items = list(df.items())
        for start in range(0, len(items), 500):
            cur.executemany(
                "INSERT INTO term_df(token, df) VALUES(%s, %s)",
                items[start : start + 500],
            )

        idf = df
        n_chunks = len(rows)
        ids = [row["id"] for row in rows]
        texts = [f"{row['heading'] or ''}\n{row['content']}" for row in rows]
        if embedding.settings.semantic_embedding_enabled:
            vectors: list[list[float]] = []
            for start in range(0, len(texts), 10):
                vectors.extend(embedding.embed_texts(texts[start : start + 10], idf, n_chunks))
        else:
            vectors = [embedding.local_vector(text, idf, n_chunks) for text in texts]

        for start in range(0, len(ids), 100):
            payload = [
                (vector_literal(vectors[i]), ids[i])
                for i in range(start, min(start + 100, len(ids)))
            ]
            cur.executemany("UPDATE chunks SET embedding = %s WHERE id = %s", payload)

    return {"chunks": n_chunks, "terms": len(df)}


def delete_document(doc_id: str) -> bool:
    with db.cursor() as cur:
        cur.execute("DELETE FROM chunks WHERE doc_id = %s", (doc_id,))
        cur.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
        deleted = cur.rowcount > 0
    if deleted:
        rebuild_index()
    return deleted


def seed_samples(sample_dir: Path | None = None) -> dict:
    sample_dir = sample_dir or embedding.settings.sample_dir
    manifest_path = sample_dir / "manifest.json"
    entries: list[dict]
    if manifest_path.is_file():
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        entries = [
            {"file": path.name, "title": path.stem, "collection": "示例", "tags": ""}
            for path in sorted(sample_dir.glob("*"))
            if path.suffix.lower() in SUPPORTED
        ]

    imported, skipped, failed = [], [], []
    for entry in entries:
        path = sample_dir / entry["file"]
        try:
            result = ingest_file(
                path,
                title=entry.get("title") or path.stem,
                collection=entry.get("collection") or "示例",
                tags=entry.get("tags") or "",
            )
            (skipped if result.get("duplicate") else imported).append(entry["file"])
        except Exception as exc:  # pragma: no cover - reported to the UI
            failed.append({"file": entry["file"], "error": str(exc)})
    return {"imported": imported, "skipped": skipped, "failed": failed}