"""SeekDB-backed specification and evidence storage.

This is the M2 production adapter.  It uses the embedded ``pylibseekdb`` client
(the SeekDB C client distributed as a Python wheel) and stores all data in an
explicit, isolated database inside an explicit, isolated data directory.

The adapter deliberately owns two kinds of records:

* versioned engineering specifications, with a stable ``source_id`` and a
  transactional active-version pointer;
* code/test evidence rows with source paths, line ranges, content hashes, and
  vector/full-text indexes.

It does not store task state.  PowerContext owns that boundary.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ...core.errors import SpecVersionConflict
from ...core.models import SourceRef, SpecDocument, SpecVersion

EMBEDDING_DIM = 1024
DEFAULT_DATABASE = "minimax_m2"
SCHEMA_VERSION = "minimax-seekdb-v1"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sql_string(value: str | None) -> str:
    if value is None:
        return "NULL"
    # MySQL-style escaping.  All values in this module go through here; we
    # never interpolate caller bytes without quoting.
    return "'" + str(value).replace("\\", "\\\\").replace("'", "''") + "'"


def _vector_literal(vector: Iterable[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in vector) + "]"


_TOKEN_RE = re.compile(r"[a-z0-9_]+", re.IGNORECASE)


def deterministic_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """A deterministic, dependency-free embedding for reproducible retrieval.

    This is intentionally not presented as a semantic model embedding.  It is a
    stable feature-hashing projection used to exercise SeekDB's real VECTOR
    column, HNSW index, and COSINE_DISTANCE query end to end.  A production
    embedding provider can replace this function without changing the schema.
    """

    vector = [0.0] * dim
    tokens = _TOKEN_RE.findall(text.lower())
    for token in tokens:
        # Token unigram and deterministic character trigrams give short code
        # identifiers (forecastCost, lowerBound) useful overlap.
        pieces = [token]
        if len(token) >= 4:
            pieces.extend(token[i : i + 3] for i in range(len(token) - 2))
        for piece in pieces:
            digest = hashlib.blake2b(piece.encode("utf-8"), digest_size=16).digest()
            index = int.from_bytes(digest[:4], "big") % dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[index] += sign
    norm = sum(v * v for v in vector) ** 0.5
    if norm:
        vector = [v / norm for v in vector]
    return vector


def _chunk_markdown(content: str, max_chars: int = 4200) -> list[tuple[str, str]]:
    """Split a spec body into heading-scoped chunks.

    The chunk boundaries are headings, not content hashes.  A v1 and v2 chunk
    with the same heading share a semantic location but have distinct rows
    because their version and content differ.
    """

    lines = content.splitlines()
    chunks: list[tuple[str, str]] = []
    heading = "Overview"
    body: list[str] = []

    def flush() -> None:
        text = "\n".join(body).strip()
        if text:
            chunks.append((heading, text))

    for line in lines:
        if line.startswith("## "):
            flush()
            heading = line[3:].strip() or "Section"
            body = [line]
        else:
            body.append(line)
    flush()

    if not chunks:
        return [("Overview", content.strip())]

    result: list[tuple[str, str]] = []
    for heading_text, text in chunks:
        if len(text) <= max_chars:
            result.append((heading_text, text))
            continue
        # Keep very long sections bounded without losing their heading.
        cursor = 0
        part = 1
        while cursor < len(text):
            piece = text[cursor : cursor + max_chars]
            result.append((f"{heading_text} (part {part})", piece))
            cursor += max_chars
            part += 1
    return result


class SeekDBAdapter:
    """SeekDB-backed specification and evidence storage."""

    def __init__(
        self,
        path: str,
        database: str = DEFAULT_DATABASE,
        embedding_dim: int = EMBEDDING_DIM,
    ) -> None:
        self.path = str(Path(path))
        self.database = database
        self.embedding_dim = embedding_dim
        self._instance: Any = None
        self._connection: Any = None
        self.sql_log: list[str] = []

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def connect(self) -> None:
        if self._connection is not None:
            return
        try:
            import pylibseekdb  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - depends on host
            raise RuntimeError(
                "pylibseekdb is not installed in this interpreter; "
                "use minimax/.venv-seekdb/Scripts/python.exe"
            ) from exc

        Path(self.path).mkdir(parents=True, exist_ok=True)
        self._instance = pylibseekdb.open(db_dir=self.path)
        self._connection = self._instance.connect()
        cursor = self._connection.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{self.database}`")
        cursor.execute(f"USE `{self.database}`")
        cursor.close()

    def close(self) -> None:
        if self._connection is not None:
            try:
                self._connection.close()
            finally:
                self._connection = None
        if self._instance is not None:
            try:
                self._instance.close()
            finally:
                self._instance = None

    @property
    def connection(self) -> Any:
        self._ensure_connected()
        return self._connection

    def _ensure_connected(self) -> None:
        if self._connection is None:
            self.connect()

    def _cursor(self) -> Any:
        return self.connection.cursor()

    def _execute(self, sql: str) -> Any:
        cursor = self._cursor()
        self.sql_log.append(sql)
        cursor.execute(sql)
        return cursor

    def _fetchall(self, sql: str) -> list[tuple]:
        cursor = self._execute(sql)
        try:
            return cursor.fetchall()
        finally:
            cursor.close()

    def _index_names(self, table: str) -> set[str]:
        rows = self._fetchall(f"SHOW INDEX FROM `{table}`")
        return {str(row[2]) for row in rows}

    def _ensure_vector_index(self, table: str, index: str) -> None:
        if index in self._index_names(table):
            return
        self._execute(
            f"CREATE VECTOR INDEX `{index}` ON `{table}` (`embedding`) "
            "WITH (type=hnsw, distance=cosine)"
        )

    # ------------------------------------------------------------------
    # schema
    # ------------------------------------------------------------------
    def initialize_schema(self) -> None:
        self._ensure_connected()
        ddl = [
            """
            CREATE TABLE IF NOT EXISTS mm_spec_sources (
              source_id VARCHAR(160) NOT NULL,
              active_version INT NOT NULL,
              title VARCHAR(512) NOT NULL,
              updated_at VARCHAR(40) NOT NULL,
              PRIMARY KEY (source_id)
            ) ENGINE=InnoDB
            """,
            """
            CREATE TABLE IF NOT EXISTS mm_spec_versions (
              source_id VARCHAR(160) NOT NULL,
              version INT NOT NULL,
              status VARCHAR(24) NOT NULL,
              title VARCHAR(512) NOT NULL,
              content MEDIUMTEXT NOT NULL,
              content_hash CHAR(64) NOT NULL,
              path VARCHAR(1024) NOT NULL,
              commit_sha VARCHAR(80) NOT NULL DEFAULT '',
              created_at VARCHAR(40) NOT NULL,
              PRIMARY KEY (source_id, version),
              KEY idx_spec_status (source_id, status)
            ) ENGINE=InnoDB
            """,
            """
            CREATE TABLE IF NOT EXISTS mm_spec_chunks (
              chunk_id VARCHAR(200) NOT NULL,
              source_id VARCHAR(160) NOT NULL,
              version INT NOT NULL,
              seq INT NOT NULL,
              heading VARCHAR(512) NOT NULL,
              content MEDIUMTEXT NOT NULL,
              content_hash CHAR(64) NOT NULL,
              is_current TINYINT NOT NULL DEFAULT 1,
              embedding VECTOR(1024) NOT NULL,
              created_at VARCHAR(40) NOT NULL,
              PRIMARY KEY (chunk_id),
              KEY idx_chunk_active (source_id, version, is_current),
              FULLTEXT KEY ft_chunk_content (content) WITH PARSER ngram
            ) ENGINE=InnoDB
            """,
            """
            CREATE TABLE IF NOT EXISTS mm_evidence (
              evidence_id VARCHAR(220) NOT NULL,
              source_type VARCHAR(16) NOT NULL,
              source_id VARCHAR(160) NOT NULL,
              path VARCHAR(1024) NOT NULL,
              title VARCHAR(512) NOT NULL DEFAULT '',
              line_start INT NULL,
              line_end INT NULL,
              source_version VARCHAR(80) NULL,
              commit_sha VARCHAR(80) NULL,
              content_hash CHAR(64) NOT NULL,
              excerpt MEDIUMTEXT NOT NULL,
              embedding VECTOR(1024) NOT NULL,
              indexed_at VARCHAR(40) NOT NULL,
              PRIMARY KEY (evidence_id),
              KEY idx_evidence_type (source_type, source_id),
              FULLTEXT KEY ft_evidence_excerpt (excerpt) WITH PARSER ngram
            ) ENGINE=InnoDB
            """,
            """
            CREATE TABLE IF NOT EXISTS mm_retrieval_trace (
              trace_id VARCHAR(160) NOT NULL,
              trace_type VARCHAR(32) NOT NULL,
              query_text MEDIUMTEXT NOT NULL,
              sql_text MEDIUMTEXT NOT NULL,
              result_json MEDIUMTEXT NOT NULL,
              created_at VARCHAR(40) NOT NULL,
              PRIMARY KEY (trace_id)
            ) ENGINE=InnoDB
            """,
        ]
        for statement in ddl:
            self._execute(statement)
        self._ensure_vector_index("mm_spec_chunks", "vec_chunk_embedding")
        self._ensure_vector_index("mm_evidence", "vec_evidence_embedding")

    # ------------------------------------------------------------------
    # specs
    # ------------------------------------------------------------------
    def replace_active(self, document: SpecDocument) -> SpecVersion:
        self._ensure_connected()
        self.initialize_schema()
        active = self.get_active(document.source_id)
        if active is not None and document.version <= active.version:
            raise SpecVersionConflict(
                f"{document.source_id}: new version {document.version} "
                f"must be greater than active version {active.version}"
            )

        content_hash = _sha256(document.content)
        now = _utc_now()
        chunks = _chunk_markdown(document.content)
        try:
            self.connection.begin()
            if active is not None:
                self._execute(
                    "UPDATE mm_spec_versions SET status = 'superseded' "
                    f"WHERE source_id = {_sql_string(document.source_id)} "
                    "AND status = 'active'"
                )
                self._execute(
                    "UPDATE mm_spec_chunks SET is_current = 0 "
                    f"WHERE source_id = {_sql_string(document.source_id)}"
                )

            self._execute(
                "INSERT INTO mm_spec_sources "
                "(source_id, active_version, title, updated_at) VALUES "
                f"({_sql_string(document.source_id)}, {document.version}, "
                f"{_sql_string(document.title)}, {_sql_string(now)}) "
                "ON DUPLICATE KEY UPDATE active_version=VALUES(active_version), "
                "title=VALUES(title), updated_at=VALUES(updated_at)"
            )
            self._execute(
                "INSERT INTO mm_spec_versions "
                "(source_id, version, status, title, content, content_hash, path, "
                "commit_sha, created_at) VALUES "
                f"({_sql_string(document.source_id)}, {document.version}, 'active', "
                f"{_sql_string(document.title)}, {_sql_string(document.content)}, "
                f"{_sql_string(content_hash)}, {_sql_string(document.path)}, "
                f"{_sql_string(document.commit)}, {_sql_string(now)})"
            )
            for seq, (heading, text) in enumerate(chunks):
                chunk_hash = _sha256(text)
                chunk_id = f"{document.source_id}:v{document.version}:c{seq:02d}"
                vector = _vector_literal(deterministic_embedding(text, self.embedding_dim))
                self._execute(
                    "INSERT INTO mm_spec_chunks "
                    "(chunk_id, source_id, version, seq, heading, content, "
                    "content_hash, is_current, embedding, created_at) VALUES "
                    f"({_sql_string(chunk_id)}, {_sql_string(document.source_id)}, "
                    f"{document.version}, {seq}, {_sql_string(heading)}, "
                    f"{_sql_string(text)}, {_sql_string(chunk_hash)}, 1, "
                    f"'{vector}', {_sql_string(now)})"
                )
            self.connection.commit()
        except Exception:
            try:
                self.connection.rollback()
            except Exception:
                pass
            raise

        return SpecVersion(
            source_id=document.source_id,
            version=document.version,
            status="active",
            content_hash=content_hash,
            path=document.path,
            commit=document.commit,
        )

    def get_active(self, source_id: str) -> SpecDocument | None:
        rows = self._fetchall(
            "SELECT s.active_version FROM mm_spec_sources s "
            f"WHERE s.source_id = {_sql_string(source_id)}"
        )
        if not rows:
            return None
        return self.get_version(source_id, int(rows[0][0]))

    def get_version(self, source_id: str, version: int) -> SpecDocument | None:
        rows = self._fetchall(
            "SELECT source_id, version, status, title, content, path, commit_sha "
            "FROM mm_spec_versions WHERE "
            f"source_id = {_sql_string(source_id)} AND version = {int(version)}"
        )
        if not rows:
            return None
        row = rows[0]
        return SpecDocument(
            source_id=str(row[0]),
            version=int(row[1]),
            status=str(row[2]),
            title=str(row[3]),
            content=str(row[4]),
            path=str(row[5]),
            commit=str(row[6] or ""),
        )

    def list_versions(self, source_id: str) -> list[SpecVersion]:
        rows = self._fetchall(
            "SELECT source_id, version, status, content_hash, path, commit_sha "
            "FROM mm_spec_versions WHERE "
            f"source_id = {_sql_string(source_id)} ORDER BY version DESC"
        )
        return [
            SpecVersion(
                source_id=str(row[0]),
                version=int(row[1]),
                status=str(row[2]),
                content_hash=str(row[3]),
                path=str(row[4]),
                commit=str(row[5] or ""),
            )
            for row in rows
        ]

    def active_version_number(self, source_id: str) -> int | None:
        rows = self._fetchall(
            "SELECT active_version FROM mm_spec_sources WHERE "
            f"source_id = {_sql_string(source_id)}"
        )
        return int(rows[0][0]) if rows else None

    # ------------------------------------------------------------------
    # evidence
    # ------------------------------------------------------------------
    def add(self, reference: SourceRef, excerpt: str) -> None:
        self._ensure_connected()
        self.initialize_schema()
        content_hash = _sha256(excerpt)
        evidence_id = f"{reference.source_type}:{reference.source_id}:{content_hash[:16]}"
        vector = _vector_literal(deterministic_embedding(excerpt, self.embedding_dim))
        self._execute(
            "INSERT INTO mm_evidence "
            "(evidence_id, source_type, source_id, path, title, line_start, "
            "line_end, source_version, commit_sha, content_hash, excerpt, "
            "embedding, indexed_at) VALUES "
            f"({_sql_string(evidence_id)}, {_sql_string(reference.source_type)}, "
            f"{_sql_string(reference.source_id)}, {_sql_string(reference.path)}, "
            f"{_sql_string(reference.title)}, "
            f"{'NULL' if reference.line_start is None else int(reference.line_start)}, "
            f"{'NULL' if reference.line_end is None else int(reference.line_end)}, "
            f"{_sql_string(reference.version)}, {_sql_string(reference.commit)}, "
            f"{_sql_string(content_hash)}, {_sql_string(excerpt)}, '{vector}', "
            f"{_sql_string(_utc_now())}) "
            "ON DUPLICATE KEY UPDATE title=VALUES(title), path=VALUES(path), "
            "line_start=VALUES(line_start), line_end=VALUES(line_end), "
            "source_version=VALUES(source_version), commit_sha=VALUES(commit_sha), "
            "excerpt=VALUES(excerpt), embedding=VALUES(embedding), "
            "indexed_at=VALUES(indexed_at)"
        )

    def find(
        self, source_type: str, query: str, limit: int = 8
    ) -> list[tuple[SourceRef, str]]:
        self._ensure_connected()
        vector = _vector_literal(deterministic_embedding(query, self.embedding_dim))
        sql = (
            "SELECT source_id, source_type, path, title, line_start, line_end, "
            "source_version, commit_sha, excerpt, "
            f"COSINE_DISTANCE(embedding, '{vector}') AS distance "
            "FROM mm_evidence "
            f"WHERE source_type = {_sql_string(source_type)} "
            "ORDER BY distance ASC LIMIT "
            f"{max(1, int(limit))}"
        )
        rows = self._fetchall(sql)
        return [
            (
                SourceRef(
                    source_id=str(row[0]),
                    source_type=str(row[1]),  # type: ignore[arg-type]
                    path=str(row[2]),
                    title=str(row[3]),
                    line_start=int(row[4]) if row[4] is not None else None,
                    line_end=int(row[5]) if row[5] is not None else None,
                    version=str(row[6]) if row[6] is not None else None,
                    commit=str(row[7]) if row[7] is not None else None,
                    score=float(row[9]) if row[9] is not None else None,
                ),
                str(row[8]),
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # retrieval / audit helpers used by the M2 evidence scripts
    # ------------------------------------------------------------------
    def retrieve_spec_chunks(
        self,
        source_id: str,
        query: str,
        limit: int = 3,
        version: int | None = None,
    ) -> list[dict[str, Any]]:
        self._ensure_connected()
        if version is None:
            active = self.active_version_number(source_id)
            if active is None:
                return []
            version = active
        vector = _vector_literal(deterministic_embedding(query, self.embedding_dim))
        sql = (
            "SELECT chunk_id, source_id, version, seq, heading, content, is_current, "
            f"COSINE_DISTANCE(embedding, '{vector}') AS distance "
            "FROM mm_spec_chunks "
            f"WHERE source_id = {_sql_string(source_id)} AND version = {int(version)} "
            "ORDER BY distance ASC LIMIT "
            f"{max(1, int(limit))}"
        )
        rows = self._fetchall(sql)
        return [
            {
                "chunk_id": row[0],
                "source_id": row[1],
                "version": int(row[2]),
                "seq": int(row[3]),
                "heading": row[4],
                "content": row[5],
                "is_current": int(row[6]),
                "distance": float(row[7]) if row[7] is not None else None,
                "sql": sql,
            }
            for row in rows
        ]

    def snapshot_spec_rows(self, source_id: str) -> dict[str, Any]:
        versions = self._fetchall(
            "SELECT source_id, version, status, content_hash, path, commit_sha "
            f"FROM mm_spec_versions WHERE source_id = {_sql_string(source_id)} "
            "ORDER BY version"
        )
        chunks = self._fetchall(
            "SELECT chunk_id, version, seq, heading, is_current, content_hash "
            f"FROM mm_spec_chunks WHERE source_id = {_sql_string(source_id)} "
            "ORDER BY version, seq"
        )
        evidence = self._fetchall(
            "SELECT evidence_id, source_type, source_id, path, content_hash, "
            "line_start, line_end FROM mm_evidence ORDER BY source_type, path"
        )
        return {
            "source_row": self._fetchall(
                "SELECT source_id, active_version, title, updated_at "
                f"FROM mm_spec_sources WHERE source_id = {_sql_string(source_id)}"
            ),
            "versions": versions,
            "chunks": chunks,
            "evidence": evidence,
            "indexes": {
                "mm_spec_chunks": sorted(self._index_names("mm_spec_chunks")),
                "mm_evidence": sorted(self._index_names("mm_evidence")),
            },
        }

    def record_trace(
        self,
        trace_id: str,
        trace_type: str,
        query_text: str,
        sql_text: str,
        result: Any,
    ) -> None:
        import json

        self._execute(
            "INSERT INTO mm_retrieval_trace "
            "(trace_id, trace_type, query_text, sql_text, result_json, created_at) "
            "VALUES ("
            f"{_sql_string(trace_id)}, {_sql_string(trace_type)}, "
            f"{_sql_string(query_text)}, {_sql_string(sql_text)}, "
            f"{_sql_string(json.dumps(result, ensure_ascii=False))}, "
            f"{_sql_string(_utc_now())}) "
            "ON DUPLICATE KEY UPDATE result_json=VALUES(result_json), "
            "created_at=VALUES(created_at)"
        )
        # A retrieval trace is evidence in its own right: do not leave it in an
        # implicit transaction that a later ``begin()`` or ``close()`` can drop.
        self.connection.commit()