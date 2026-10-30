"""seekdb access layer.

seekdb speaks the MySQL protocol, so a plain PyMySQL connection is enough.
The schema deliberately uses three different seekdb capabilities:

* ``FULLTEXT ... WITH PARSER ngram`` for Chinese keyword recall;
* ``VECTOR(1024)`` + HNSW ``VECTOR INDEX`` for vector recall;
* ordinary B-tree indexes for structured filters (collection / tags / doc id).
"""

from __future__ import annotations

import atexit
import contextlib
import threading
import time
from typing import Any, Iterator

import pymysql
from pymysql.cursors import DictCursor

from .config import settings

VECTOR_INDEX = "vidx_chunks_embedding"


def vector_literal(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


class _EmbeddedRuntime:
    """Keeps one in-process seekdb instance alive for the whole app process."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._runtime = None
        self._options: dict | None = None

    def options(self) -> dict:
        with self._lock:
            if self._options is None:
                import pylibseekdb  # imported lazily so server mode has no hard cost

                path = settings.seekdb_embedded_path
                path.mkdir(parents=True, exist_ok=True)
                self._runtime = pylibseekdb.open(str(path))
                self._options = dict(self._runtime.connection_options())
                atexit.register(self.close)
            return self._options

    def close(self) -> None:
        if self._runtime is not None:
            try:
                self._runtime.close()
            except Exception:
                pass
            self._runtime = None
            self._options = None


embedded = _EmbeddedRuntime()


class DB:
    def __init__(self) -> None:
        self._vector_index_ready = False

    # -- connections -----------------------------------------------------
    def connect(self, with_database: bool = True) -> pymysql.connections.Connection:
        kwargs: dict[str, Any] = dict(
            charset="utf8mb4",
            autocommit=True,
            connect_timeout=8,
            read_timeout=60,
            write_timeout=60,
            cursorclass=DictCursor,
        )
        database = settings.seekdb_database if with_database else "test"
        if settings.seekdb_mode == "embedded":
            options = embedded.options()
            kwargs.update({k: v for k, v in options.items() if k != "database"})
            kwargs["database"] = database
        else:
            kwargs.update(
                host=settings.seekdb_host,
                port=settings.seekdb_port,
                user=settings.seekdb_user,
                password=settings.seekdb_password,
            )
            if with_database:
                kwargs["database"] = database
        return pymysql.connect(**kwargs)

    @contextlib.contextmanager
    def cursor(self, with_database: bool = True) -> Iterator[DictCursor]:
        conn = self.connect(with_database=with_database)
        try:
            with conn.cursor() as cur:
                yield cur
        finally:
            conn.close()

    # -- schema ----------------------------------------------------------
    def embedded_port(self) -> int | None:
        if settings.seekdb_mode != "embedded":
            return None
        try:
            return int(embedded.options().get("port") or 0) or None
        except Exception:
            return None

    def wait_ready(self, timeout: float = 60.0) -> str:
        deadline = time.time() + timeout
        last_error: Exception | None = None
        while time.time() < deadline:
            try:
                with self.cursor(with_database=False) as cur:
                    cur.execute("SELECT VERSION() AS version")
                    row = cur.fetchone()
                    return str(row["version"])
            except Exception as exc:  # pragma: no cover - startup retry
                last_error = exc
                time.sleep(1.5)
        raise RuntimeError(f"seekdb 未就绪：{last_error}")

    def ensure_schema(self) -> None:
        database = settings.seekdb_database
        if not database.replace("_", "").isalnum():
            raise ValueError("SEEKDB_DATABASE 只能包含字母、数字和下划线")
        self._vector_index_ready = False

        with self.cursor(with_database=False) as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{database}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci"
            )

        with self.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                  id VARCHAR(40) NOT NULL,
                  title VARCHAR(255) NOT NULL,
                  source_type VARCHAR(16) NOT NULL,
                  collection VARCHAR(64) NOT NULL DEFAULT '未分类',
                  tags VARCHAR(255) NOT NULL DEFAULT '',
                  summary TEXT,
                  file_name VARCHAR(255) DEFAULT NULL,
                  char_count INT NOT NULL DEFAULT 0,
                  chunk_count INT NOT NULL DEFAULT 0,
                  content_hash CHAR(64) NOT NULL,
                  created_at DATETIME NOT NULL,
                  PRIMARY KEY (id),
                  UNIQUE KEY uk_documents_hash (content_hash),
                  KEY idx_documents_collection (collection)
                ) DEFAULT CHARSET = utf8mb4
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                  id BIGINT NOT NULL AUTO_INCREMENT,
                  doc_id VARCHAR(40) NOT NULL,
                  seq INT NOT NULL,
                  heading VARCHAR(255) DEFAULT NULL,
                  content TEXT NOT NULL,
                  collection VARCHAR(64) NOT NULL,
                  tags VARCHAR(255) NOT NULL DEFAULT '',
                  char_count INT NOT NULL DEFAULT 0,
                  embedding VECTOR(%s) NOT NULL,
                  PRIMARY KEY (id),
                  KEY idx_chunks_doc (doc_id),
                  KEY idx_chunks_collection (collection),
                  FULLTEXT KEY ft_chunks_content (content) WITH PARSER ngram
                ) DEFAULT CHARSET = utf8mb4
                """
                % settings.embedding_dim
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS queries (
                  id BIGINT NOT NULL AUTO_INCREMENT,
                  question TEXT NOT NULL,
                  answer_md LONGTEXT,
                  citations LONGTEXT,
                  trace LONGTEXT,
                  collection VARCHAR(64) DEFAULT NULL,
                  created_at DATETIME NOT NULL,
                  PRIMARY KEY (id),
                  KEY idx_queries_created (created_at)
                ) DEFAULT CHARSET = utf8mb4
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS term_df (
                  token VARCHAR(96) NOT NULL,
                  df INT NOT NULL,
                  PRIMARY KEY (token)
                ) DEFAULT CHARSET = utf8mb4
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS app_state (
                  k VARCHAR(64) NOT NULL,
                  v TEXT,
                  updated_at DATETIME NOT NULL,
                  PRIMARY KEY (k)
                ) DEFAULT CHARSET = utf8mb4
                """
            )

        self._ensure_vector_index()

    def _ensure_vector_index(self) -> None:
        if self._vector_index_ready:
            return
        with self.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS n FROM information_schema.statistics
                WHERE table_schema = %s AND table_name = 'chunks' AND index_name = %s
                """,
                (settings.seekdb_database, VECTOR_INDEX),
            )
            if cur.fetchone()["n"] == 0:
                cur.execute(
                    f"CREATE VECTOR INDEX {VECTOR_INDEX} ON chunks(embedding) "
                    "WITH (distance=cosine, type=hnsw)"
                )
        self._vector_index_ready = True

    # -- app state -------------------------------------------------------
    def get_state(self, key: str) -> str | None:
        with self.cursor() as cur:
            cur.execute("SELECT v FROM app_state WHERE k = %s", (key,))
            row = cur.fetchone()
            return row["v"] if row else None

    def set_state(self, key: str, value: str) -> None:
        with self.cursor() as cur:
            cur.execute(
                """
                INSERT INTO app_state(k, v, updated_at) VALUES(%s, %s, NOW())
                ON DUPLICATE KEY UPDATE v = VALUES(v), updated_at = NOW()
                """,
                (key, value),
            )

    # -- stats -----------------------------------------------------------
    def stats(self) -> dict[str, int]:
        with self.cursor() as cur:
            result: dict[str, int] = {}
            for label, sql in (
                ("documents", "SELECT COUNT(*) AS n FROM documents"),
                ("chunks", "SELECT COUNT(*) AS n FROM chunks"),
                ("queries", "SELECT COUNT(*) AS n FROM queries"),
            ):
                cur.execute(sql)
                result[label] = int(cur.fetchone()["n"])
            return result


db = DB()