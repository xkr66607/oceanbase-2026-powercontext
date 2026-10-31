#!/usr/bin/env python3
"""Tiny file-backed mock of the PowerContext 1.4.0 endpoints used by M3.

This server is intentionally *not* a PowerContext implementation.  It exists
only for M7 layer E1: a protocol/CLI integration test with three separate OS
processes.  Its state lives in a JSON file so no in-memory object is shared
between the client processes.  A pass here proves the HTTP wire shape and the
process/file boundaries, **not** that the real PowerContext service works.
Layer E2 remains a real-service test and stays NOT VERIFIED without a token.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MOCK_TOKEN = "m7-e1-test-token"
ROOT = Path(__file__).resolve().parents[1]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class FileStore:
    """Persistent JSON store; each client process only sees it over HTTP."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data: dict[str, Any] = {
            "scopes": {},
            "idempotency": {},
            "artifacts": {},
            "next_scope": 1,
            "next_artifact": 1,
        }
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        self._persist()

    def _persist(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)

    def create_scope(self, body: dict[str, Any]) -> dict[str, Any]:
        key = str(body.get("idempotency_key") or "")
        existing = self.data["idempotency"].get(key)
        if existing:
            return dict(self.data["scopes"][existing])
        scope_id = f"scp_m7_e1_{self.data['next_scope']:03d}"
        self.data["next_scope"] += 1
        scope = {
            "scope_id": scope_id,
            "title": str(body.get("title") or ""),
            "summary": str(body.get("summary") or ""),
            "created_at": utc_now(),
        }
        self.data["scopes"][scope_id] = scope
        if key:
            self.data["idempotency"][key] = scope_id
        self._persist()
        return dict(scope)

    def get_scope(self, scope_id: str) -> dict[str, Any] | None:
        return self.data["scopes"].get(scope_id)

    def create_artifact(self, scope_id: str, body: dict[str, Any]) -> dict[str, Any]:
        family = str(body.get("family") or "atomic-memory")
        content = body.get("content") or {}
        if not isinstance(content, dict):
            content = {}
        text = str(content.get("text") or "")
        artifact_id = f"art_m7_e1_{self.data['next_artifact']:04d}"
        self.data["next_artifact"] += 1
        revision = 1
        stored_content = {
            "schema": str(content.get("schema") or ""),
            "kind": str(content.get("kind") or ""),
            "text": text,
        }
        # Match PowerContext's real Atomic Memory digest: SHA-256 over the
        # RFC8785 canonical JSON of the content object, not over text alone.
        digest = "sha256:" + hashlib.sha256(
            json.dumps(stored_content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        artifact = {
            "scope_id": scope_id,
            "family": family,
            "artifact_id": artifact_id,
            "revision": revision,
            "content": stored_content,
            "content_digest": digest,
            "created_at": utc_now(),
            "sources": [],
            "artifacts": [],
        }
        self.data["artifacts"][artifact_id] = artifact
        self._persist()
        return {
            "scope_id": scope_id,
            "family": family,
            "artifact_id": artifact_id,
            "revision": revision,
            "sources": [],
            "artifacts": [],
        }

    def list_artifacts(self, scope_id: str, kind: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for artifact in self.data["artifacts"].values():
            if artifact.get("scope_id") != scope_id:
                continue
            content = artifact.get("content") or {}
            if kind and content.get("kind") != kind:
                continue
            items.append(
                {
                    "artifact": {
                        "family": artifact.get("family"),
                        "artifact_id": artifact.get("artifact_id"),
                        "revision": artifact.get("revision"),
                    },
                    "text": content.get("text", ""),
                    "content": content,
                }
            )
        return items

    def get_artifact(self, scope_id: str, artifact_id: str) -> dict[str, Any] | None:
        artifact = self.data["artifacts"].get(artifact_id)
        if not artifact or artifact.get("scope_id") != scope_id:
            return None
        return dict(artifact)

    def prepare_context(self, scope_id: str) -> dict[str, Any]:
        lines: list[str] = []
        for artifact in self.data["artifacts"].values():
            if artifact.get("scope_id") != scope_id:
                continue
            text = (artifact.get("content") or {}).get("text") or ""
            try:
                state = json.loads(text)
            except json.JSONDecodeError:
                continue
            lines.append(
                "task_id={} artifact_id={} objective={}".format(
                    state.get("task_id", ""),
                    artifact.get("artifact_id", ""),
                    state.get("objective", ""),
                )
            )
        content = "\n".join(lines)
        return {
            "schema": "powercontext.prepared-context.v1",
            "status": "ready" if content else "empty",
            "content": content,
            "content_bytes": len(content.encode("utf-8")),
        }


ARTIFACT_PATH = re.compile(r"^/v1/scopes/([^/]+)/artifacts/atomic-memory/([^/]+)$")
SCOPE_PATH = re.compile(r"^/v1/scopes/([^/]+)$")
SCOPE_ARTIFACTS_PATH = re.compile(r"^/v1/scopes/([^/]+)/artifacts$")


class Handler(BaseHTTPRequestHandler):
    server: "MockServer"

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        sys.stderr.write("MOCK " + (fmt % args) + "\n")

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def _json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-PowerContext-Request-ID", f"mock-{id(self):x}")
        self.end_headers()
        self.wfile.write(raw)

    def _authorised(self) -> bool:
        return self.headers.get("Authorization") == f"Bearer {self.server.token}"

    def _require_auth(self) -> bool:
        if not self._authorised():
            self._json(401, {"error": "unauthorized", "detail": "mock bearer token required"})
            return False
        return True

    def do_POST(self) -> None:  # noqa: N802
        if not self._require_auth():
            return
        path = urlsplit(self.path).path
        body = self._read_json()
        if path == "/v1/scopes":
            self._json(201, self.server.store.create_scope(body))
            return
        if path == "/v1/atomic-memory/list":
            scope_id = str(body.get("scope_id") or "")
            kind = str(body.get("kind") or "")
            self._json(
                200,
                {"items": self.server.store.list_artifacts(scope_id, kind), "next_cursor": None},
            )
            return
        match = SCOPE_ARTIFACTS_PATH.match(path)
        if match:
            scope_id = match.group(1)
            if self.server.store.get_scope(scope_id) is None:
                self._json(404, {"error": "not_found", "detail": "scope"})
                return
            self._json(201, self.server.store.create_artifact(scope_id, body))
            return
        if path == "/v1/context/prepare":
            scope_id = str(body.get("scope_id") or "")
            if self.server.store.get_scope(scope_id) is None:
                self._json(404, {"error": "not_found", "detail": "scope"})
                return
            self._json(200, self.server.store.prepare_context(scope_id))
            return
        self._json(404, {"error": "not_found", "detail": path})

    def do_GET(self) -> None:  # noqa: N802
        if not self._require_auth():
            return
        path = urlsplit(self.path).path
        match = ARTIFACT_PATH.match(path)
        if match:
            scope_id, artifact_id = match.groups()
            artifact = self.server.store.get_artifact(scope_id, artifact_id)
            if artifact is None:
                self._json(404, {"error": "not_found", "detail": "artifact"})
            else:
                self._json(200, artifact)
            return
        match = SCOPE_PATH.match(path)
        if match:
            scope = self.server.store.get_scope(match.group(1))
            if scope is None:
                self._json(404, {"error": "not_found", "detail": "scope"})
            else:
                self._json(200, scope)
            return
        self._json(404, {"error": "not_found", "detail": path})


class MockServer(HTTPServer):
    def __init__(self, address: tuple[str, int], store: FileStore, token: str) -> None:
        super().__init__(address, Handler)
        self.store = store
        self.token = token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M7 E1 file-backed PowerContext mock")
    parser.add_argument("--store", required=True)
    parser.add_argument("--port-file", required=True)
    parser.add_argument("--token", default=MOCK_TOKEN)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args(argv)

    store = FileStore(Path(args.store))
    server = MockServer(("127.0.0.1", args.port), store, args.token)
    port = int(server.server_address[1])
    port_path = Path(args.port_file)
    port_path.parent.mkdir(parents=True, exist_ok=True)
    port_path.write_text(str(port), encoding="utf-8")
    print(f"MOCK_READY port={port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())