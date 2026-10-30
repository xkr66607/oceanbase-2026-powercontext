"""FastAPI application for 溯源 SourceTrail."""

from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

import pymysql
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import answer as answer_mod
from . import embedding, ingest
from .config import APP_DIR, QODER_DIR, settings
from .db import db
from .digest import build_digest
from .memory import KIND_LABELS, PowerContextError, powercontext
from .retrieval import hybrid_search

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("suyuan")

VERSION = "1.0.0"
STATIC_DIR = APP_DIR / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    version = db.wait_ready(timeout=90)
    db.ensure_schema()
    log.info("seekdb ready: %s", version)
    try:
        scope = powercontext.ensure_scope()
        log.info("PowerContext scope: %s", scope)
    except Exception as exc:
        log.warning("PowerContext not ready at startup: %s", exc)
    if settings.auto_seed:
        try:
            if db.stats()["documents"] == 0 and settings.sample_dir.is_dir():
                result = ingest.seed_samples(settings.sample_dir)
                log.info("auto seed: %s", result)
        except Exception as exc:
            log.warning("auto seed failed: %s", exc)
    yield


app = FastAPI(title="溯源 SourceTrail", version=VERSION, lifespan=lifespan)
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------- helpers
def _json_error(message: str, status: int = 400) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message})


def _pc_status() -> dict:
    try:
        info = powercontext.info()
        return {
            "ok": True,
            "version": info["server"].get("package_version"),
            "scope_id": powercontext.scope_id(),
            "url": settings.powercontext_url,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "url": settings.powercontext_url, "scope_id": powercontext.scope_id()}


def _seekdb_status() -> dict:
    try:
        with db.cursor(with_database=False) as cur:
            cur.execute("SELECT VERSION() AS version")
            version = cur.fetchone()["version"]
        location = (
            str(settings.seekdb_embedded_path)
            if settings.seekdb_mode == "embedded"
            else f"{settings.seekdb_host}:{settings.seekdb_port}"
        )
        return {
            "ok": True,
            "version": version,
            "mode": settings.seekdb_mode,
            "host": location,
            "port": db.embedded_port(),
            "database": settings.seekdb_database,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "mode": settings.seekdb_mode,
                "host": f"{settings.seekdb_host}:{settings.seekdb_port}"}


def _doc_rows(limit: int = 200) -> list[dict]:
    with db.cursor() as cur:
        cur.execute(
            "SELECT id, title, source_type, collection, tags, summary, file_name, "
            "char_count, chunk_count, created_at FROM documents ORDER BY created_at DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
    for row in rows:
        row["created_at"] = row["created_at"].strftime("%Y-%m-%d %H:%M")
    return rows


# ---------------------------------------------------------------- pages
@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health():
    counts = {"documents": 0, "chunks": 0, "queries": 0}
    try:
        counts = db.stats()
    except Exception:
        pass
    seekdb = _seekdb_status()
    pc = _pc_status()
    return {
        "app": {"name": settings.app_name, "version": VERSION},
        "seekdb": seekdb,
        "powercontext": pc,
        "counts": counts,
        "embedding": {
            "mode": "semantic-api" if settings.semantic_embedding_enabled else "local-tfidf-ngram",
            "dim": settings.embedding_dim,
        },
        "llm": {"enabled": settings.llm_enabled, "model": settings.llm_model or ""},
    }


@app.get("/api/overview")
def overview():
    counts = db.stats()
    recent = []
    with db.cursor() as cur:
        cur.execute(
            "SELECT id, question, created_at FROM queries ORDER BY created_at DESC LIMIT 5"
        )
        for row in cur.fetchall():
            recent.append(
                {
                    "id": row["id"],
                    "question": row["question"],
                    "created_at": row["created_at"].strftime("%m-%d %H:%M"),
                }
            )
        cur.execute("SELECT collection, COUNT(*) AS n FROM documents GROUP BY collection ORDER BY n DESC")
        collections = [{"name": row["collection"], "count": int(row["n"])} for row in cur.fetchall()]

    briefing = {"status": "unavailable", "items": []}
    memory_count = 0
    try:
        memory_items = powercontext.list_memories(limit=100)
        memory_count = len(memory_items)
        briefing = powercontext.prepare(
            "研究方向 薄弱点 学习进度 待解决问题",
            max_bytes=3500,
        )
        if not briefing.get("items") and memory_items:
            briefing = {
                "status": "recent",
                "fallback": True,
                "items": [
                    {"content": item.get("text", ""), "ref": item.get("ref", ""), "kind": item.get("kind")}
                    for item in memory_items[:6]
                ],
            }
    except Exception as exc:
        briefing = {"status": "unavailable", "items": [], "error": str(exc)}

    return {
        "counts": {**counts, "memories": memory_count},
        "collections": collections,
        "recent": recent,
        "briefing": briefing,
        "health": health(),
    }


# ---------------------------------------------------------------- library
@app.get("/api/docs")
def list_docs():
    return {"items": _doc_rows(), "stats": db.stats()}


@app.post("/api/docs/upload")
async def upload_doc(
    file: UploadFile = File(...),
    collection: str = Form("未分类"),
    tags: str = Form(""),
    title: str = Form(""),
):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ingest.SUPPORTED:
        raise HTTPException(status_code=400, detail=f"仅支持 {', '.join(sorted(ingest.SUPPORTED))}")
    payload = await file.read()
    if len(payload) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="文件超过 20MB")
    with NamedTemporaryFile(delete=False, suffix=suffix) as handle:
        handle.write(payload)
        temp_path = Path(handle.name)
    try:
        doc = ingest.ingest_file(
            temp_path,
            title=title.strip() or Path(file.filename or "未命名").stem,
            collection=collection.strip() or "未分类",
            tags=tags.strip(),
        )
    finally:
        temp_path.unlink(missing_ok=True)
    return {"document": doc, "duplicate": bool(doc.get("duplicate"))}


@app.delete("/api/docs/{doc_id}")
def delete_doc(doc_id: str):
    if not ingest.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="资料不存在")
    return {"deleted": doc_id}


@app.post("/api/seed")
def seed():
    if not settings.sample_dir.is_dir():
        raise HTTPException(status_code=404, detail="示例资料目录不存在")
    return ingest.seed_samples(settings.sample_dir)


@app.post("/api/reindex")
def reindex():
    return ingest.rebuild_index()


@app.get("/api/chunks/{chunk_id}")
def chunk_detail(chunk_id: int):
    with db.cursor() as cur:
        cur.execute(
            "SELECT c.id, c.doc_id, c.seq, c.heading, c.content, c.collection, c.tags, "
            "d.title, d.source_type FROM chunks c JOIN documents d ON d.id = c.doc_id WHERE c.id = %s",
            (chunk_id,),
        )
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="证据块不存在")
        cur.execute(
            "SELECT id, seq, heading, content FROM chunks WHERE doc_id = %s AND seq IN (%s, %s) ORDER BY seq",
            (row["doc_id"], max(0, row["seq"] - 1), row["seq"] + 1),
        )
        context = cur.fetchall()
    return {"chunk": row, "context": context}


# ---------------------------------------------------------------- ask
@app.post("/api/ask")
def ask(payload: dict):
    question = (payload.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="请输入问题")
    if len(question) > 300:
        raise HTTPException(status_code=400, detail="问题太长（最多 300 字）")
    collection = (payload.get("collection") or "").strip() or None
    tags = (payload.get("tags") or "").strip() or None
    top_k = int(payload.get("top_k") or 8)

    started = time.perf_counter()
    memories: list[dict] = []
    memory_error = None
    memory_ms = 0.0
    try:
        memory_started = time.perf_counter()
        prepared = powercontext.prepare(question, max_bytes=3500)
        memory_ms = round((time.perf_counter() - memory_started) * 1000, 1)
        memories = [
            {"kind": "memory", "kind_label": "相关记忆", "text": item["content"], "ref": item["ref"]}
            for item in prepared.get("items", [])
        ]
    except Exception as exc:
        memory_error = str(exc)

    search = hybrid_search(question, collection=collection, tags=tags, top_k=top_k)
    search["trace"]["memory_ms"] = memory_ms
    composed = answer_mod.compose_answer(
        question,
        search["results"],
        memories,
        idf=search.get("idf"),
        n_chunks=search.get("n_chunks", 0),
    )

    method = composed["method"]
    answer_text = composed["answer"]
    llm_text = answer_mod.llm_answer(question, search["results"])
    if llm_text:
        answer_text = llm_text
        method = "llm-with-citations"

    latency = round((time.perf_counter() - started) * 1000, 1)
    search["trace"]["request_ms"] = latency
    with db.cursor() as cur:
        cur.execute(
            "INSERT INTO queries (question, answer_md, citations, trace, collection, created_at) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (
                question,
                answer_text,
                json.dumps(composed["citations"], ensure_ascii=False),
                json.dumps(search["trace"], ensure_ascii=False),
                collection,
                datetime.now().replace(microsecond=0),
            ),
        )
        query_id = cur.lastrowid

    return {
        "query_id": query_id,
        "question": question,
        "answer": answer_text,
        "citations": composed["citations"],
        "trace": search["trace"],
        "memories": memories,
        "memory_hints": composed.get("memory_hints", []),
        "memory_error": memory_error,
        "method": method,
        "latency_ms": latency,
    }


@app.get("/api/queries")
def list_queries(limit: int = 20):
    limit = max(1, min(limit, 100))
    with db.cursor() as cur:
        cur.execute(
            "SELECT id, question, answer_md, citations, collection, created_at "
            "FROM queries ORDER BY created_at DESC LIMIT %s",
            (limit,),
        )
        rows = cur.fetchall()
    for row in rows:
        row["created_at"] = row["created_at"].strftime("%Y-%m-%d %H:%M")
        try:
            row["citations"] = json.loads(row["citations"] or "[]")
        except json.JSONDecodeError:
            row["citations"] = []
    return {"items": rows}


# ---------------------------------------------------------------- memory
@app.get("/api/memories")
def memories():
    try:
        items = powercontext.list_memories()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"PowerContext 不可用：{exc}")
    for item in items:
        item["kind_label"] = KIND_LABELS.get(item.get("kind", ""), item.get("kind", ""))
    return {
        "items": items,
        "scope_id": powercontext.scope_id(),
        "kinds": KIND_LABELS,
        "url": settings.powercontext_url,
    }


@app.post("/api/memories")
def add_memory(payload: dict):
    kind = (payload.get("kind") or "note").strip()
    text = (payload.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="记忆内容不能为空")
    if len(text.encode("utf-8")) > 8192:
        raise HTTPException(status_code=400, detail="记忆内容超过 8192 字节")
    result = powercontext.remember(kind, text)
    return result


@app.get("/api/memories/search")
def search_memories(q: str, limit: int = 10):
    if not q.strip():
        return {"items": []}
    return {"items": powercontext.search(q, limit=min(limit, 50))}


@app.post("/api/memories/from-answer")
def remember_from_answer(payload: dict):
    question = (payload.get("question") or "").strip()
    kind = (payload.get("kind") or "progress").strip()
    citations = payload.get("citations") or []
    if not question:
        raise HTTPException(status_code=400, detail="缺少问题")
    first = citations[0] if citations else None
    if kind == "weakness":
        text = f"薄弱点：{question}"
        if first:
            text += f"（问答中暴露，建议复习《{first.get('title')}》{first.get('heading', '')}）"
    elif kind == "open_question":
        text = f"待解决问题：{question}"
    elif kind == "note":
        text = f"学习笔记：{question}"
    else:
        text = f"学习进度：已完成「{question}」的检索与核对"
        if first:
            text += f"，关键出处《{first.get('title')}》{first.get('heading', '')}"
        text += f"（共 {len(citations)} 条证据）。"
    return powercontext.remember(kind, text)


@app.get("/api/context")
def context(q: str = "继续上次的学习"):
    try:
        return powercontext.prepare(q, max_bytes=4000)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"PowerContext 不可用：{exc}")


# ---------------------------------------------------------------- digest
@app.post("/api/digest")
def digest(payload: dict | None = None):
    days = int((payload or {}).get("days") or 7)
    return build_digest(days)


# ---------------------------------------------------------------- errors
@app.exception_handler(PowerContextError)
async def pc_error_handler(_request, exc: PowerContextError):
    return _json_error(str(exc), 502)


@app.exception_handler(pymysql.err.OperationalError)
async def db_error_handler(_request, exc: pymysql.err.OperationalError):
    return _json_error(f"seekdb 连接失败：{exc}", 503)


@app.exception_handler(Exception)
async def generic_error_handler(_request, exc: Exception):
    log.exception("unhandled error")
    return _json_error(f"服务内部错误：{exc}", 500)