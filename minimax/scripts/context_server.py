"""Small HTTP transport for the frozen context module (stdlib only).

This is a demo / integration surface, not a new storage implementation.  It
exposes the existing ``ContextBuilder`` and ``SpecIngestionService`` over HTTP so
a reviewer can start the Context Module and call it with ordinary HTTP requests.

State backends:
  * ``memory``       -- local demo only; task state is process-local
  * ``powercontext`` -- real PowerContext adapter; requires POWERCONTEXT_* env

SeekDB is always the real embedded adapter.  PowerContext is never started here.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import demo_lib as lib  # noqa: E402
from context_module.api.contract import ContextResponse  # noqa: E402
from context_module.core.models import TaskState, Verification  # noqa: E402
from context_module.ingestion.service import SpecIngestionService  # noqa: E402
from context_module.ingestion.spec_parser import parse_spec_file  # noqa: E402
from context_module.retrieval.context_builder import ContextBuilder  # noqa: E402


class ContextService:
    def __init__(self, db_path: str, database: str, backend: str, scope_id: str) -> None:
        self.store = lib.open_store(db_path, database)
        self.lock = threading.Lock()
        self.backend = backend
        if backend == "powercontext":
            from context_module.adapters.powercontext.adapter import PowerContextAdapter

            token = os.environ.get("POWERCONTEXT_ACCESS_TOKEN", "")
            base = os.environ.get("POWERCONTEXT_BASE_URL", "http://127.0.0.1:18000")
            if not token or not scope_id:
                raise SystemExit("powercontext backend requires POWERCONTEXT_ACCESS_TOKEN and --scope-id")
            self.tasks = PowerContextAdapter(base_url=base, access_token=token, scope_id=scope_id)
        else:
            from context_module.adapters.powercontext.in_memory import InMemoryTaskStateStore

            self.tasks = InMemoryTaskStateStore()
            self.tasks.save(
                TaskState(
                    task_id=lib.DEFAULT_DEMO_TASK,
                    objective="Implement forecastCost from the active spec",
                    spec_source_id=lib.SPEC_SOURCE_ID,
                    spec_version=2,
                    completed=("v1 and v2 imported into SeekDB", "Target and regression tests are runnable"),
                    todo=("Inspect the active v2 spec", "Implement forecastCost", "Run node --test"),
                    verification=(
                        Verification(
                            name="local demo state",
                            status="PASS",
                            command="scripts/context_server.py",
                            output_excerpt="memory backend ready",
                            recorded_at=lib.utc_now(),
                        ),
                    ),
                )
            )

    def health(self) -> dict[str, Any]:
        with self.lock:
            current = lib.status(self.store)
        return {
            "status": "ok",
            "contract_version": "minimax-context-v1",
            "storage": {"spec_evidence": "seekdb", "task_state": self.backend},
            "seekdb_path": self.store.path,
            "database": self.store.database,
            "active_spec_version": current["active_version"],
            "powercontext_configured": self.backend == "powercontext",
        }

    def context(self, body: dict[str, Any]) -> dict[str, Any]:
        task_id = str(body.get("task_id") or lib.DEFAULT_DEMO_TASK)
        task = str(body.get("task") or "Implement forecastCost for planned calls")
        spec_source_id = str(body.get("spec_source_id") or lib.SPEC_SOURCE_ID)
        spec_version = body.get("spec_version")
        if spec_version is not None:
            spec_version = int(spec_version)
        with self.lock:
            bundle = ContextBuilder(self.store, self.store, self.tasks).build(
                task_id=task_id,
                task=task,
                spec_source_id=spec_source_id,
                spec_version=spec_version,
            )
        return asdict(ContextResponse.from_bundle(bundle))

    def ingest(self, body: dict[str, Any]) -> dict[str, Any]:
        raw_path = str(body.get("spec_path") or "")
        if not raw_path:
            raise ValueError("spec_path is required")
        path = (ROOT / raw_path).resolve()
        if path != ROOT and ROOT not in path.parents:
            raise ValueError("spec_path must stay inside the minimax worktree")
        if path.suffix.lower() != ".md" or not path.is_file():
            raise ValueError(f"not a Markdown spec file: {path}")
        expected = body.get("expected_source_id")
        document = parse_spec_file(path)
        if expected and document.source_id != expected:
            raise ValueError(f"expected source_id {expected!r}, got {document.source_id!r}")
        with self.lock:
            version = SpecIngestionService(self.store).ingest(document)
        return {
            "source_id": version.source_id,
            "version": version.version,
            "status": version.status,
            "content_hash": version.content_hash,
            "active_version": self.store.active_version_number(version.source_id),
        }

    def close(self) -> None:
        self.store.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "MiniMaxContextDemo/1.0"
    service: ContextService

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}", flush=True)

    def _send(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("request body must be a JSON object")
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/health":
            self._send(200, self.service.health())
        elif self.path == "/api/status":
            with self.service.lock:
                self._send(200, lib.status(self.service.store))
        else:
            self._send(404, {"error": "not_found", "path": self.path})

    def do_POST(self) -> None:  # noqa: N802
        try:
            body = self._body()
            if self.path == "/api/context":
                self._send(200, self.service.context(body))
            elif self.path == "/api/ingest":
                self._send(200, self.service.ingest(body))
            else:
                self._send(404, {"error": "not_found", "path": self.path})
        except Exception as exc:  # keep the demo server alive on bad input
            self._send(400, {"error": type(exc).__name__, "message": str(exc)})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MiniMax Context Module HTTP demo")
    parser.add_argument("--db", default=str(lib.DEFAULT_DB))
    parser.add_argument("--database", default=lib.DEMO_DATABASE)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state", choices=("memory", "powercontext"), default="memory")
    parser.add_argument("--scope-id", default="")
    args = parser.parse_args(argv)

    service = ContextService(args.db, args.database, args.state, args.scope_id)
    handler = type("BoundHandler", (Handler,), {"service": service})
    server = ThreadingHTTPServer((args.host, args.port), handler)
    server.daemon_threads = True
    print(f"SERVER_READY http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())