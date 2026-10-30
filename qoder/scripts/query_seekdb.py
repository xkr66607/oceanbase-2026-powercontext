"""Query the seekdb instance used by the running app.

This is the reviewer-friendly proof that the business data really lives in
seekdb: the script asks the app for the embedded seekdb port, connects with a
normal MySQL client, and prints whatever SQL you pass in.

Examples:
    python scripts/query_seekdb.py
    python scripts/query_seekdb.py "SHOW INDEX FROM chunks"
    python scripts/query_seekdb.py "SELECT id, title, collection FROM documents"
"""

from __future__ import annotations

import json
import sys

import httpx
import pymysql

BASE = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8080"

DEFAULT_SQL = """
SELECT 'documents' AS metric, COUNT(*) AS value FROM documents
UNION ALL SELECT 'chunks', COUNT(*) FROM chunks
UNION ALL SELECT 'queries', COUNT(*) FROM queries
"""


def main() -> None:
    health = httpx.get(f"{BASE}/api/health", timeout=10, trust_env=False).json()
    seekdb = health.get("seekdb", {})
    if not seekdb.get("ok"):
        raise SystemExit(f"seekdb 未就绪：{seekdb.get('error')}")

    port = seekdb.get("port") or 2881
    mode = seekdb.get("mode", "server")
    print(f"# seekdb {seekdb.get('version')} · mode={mode} · 127.0.0.1:{port} · db={seekdb.get('database')}")

    sql = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SQL
    conn = pymysql.connect(
        host="127.0.0.1",
        port=int(port),
        user="root",
        password="",
        database=seekdb.get("database") or "suyuan",
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, default=str))
        print(f"# {len(rows)} rows")
    finally:
        conn.close()


if __name__ == "__main__":
    main()