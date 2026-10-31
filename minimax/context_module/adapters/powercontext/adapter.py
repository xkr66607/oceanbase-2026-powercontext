"""PowerContext-backed live task-state adapter.

PowerContext is the owner of live task state, completion history, remaining
work, and verification results.  SeekDB is deliberately not used for this
state.

The adapter talks to the real PowerContext HTTP API described by the official
OpenAPI document at ``/docs`` and ``/openapi.json``.  It uses Atomic Memory for
the task-state record because the legacy Memory collection write contract is
disabled in PowerContext 1.4.0.  Every save creates a new, independently
addressable Atomic Memory artifact; the artifact id and sequence are preserved
in the adapter's request log and returned in ``last_artifact_id``.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any

from ...core.errors import ContextModuleError
from ...core.models import TaskState, Verification

TASK_STATE_KIND = "minimax.task-state.v1"
TASK_STATE_SCHEMA = "minimax.task-state.v1"


class PowerContextError(ContextModuleError):
    """A non-success response from PowerContext."""

    def __init__(self, message: str, status: int = 0, payload: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.payload = payload


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class PowerContextAdapter:
    """HTTP adapter for PowerContext live task state."""

    def __init__(
        self,
        base_url: str,
        access_token: str,
        scope_id: str = "",
        timeout: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._access_token = access_token
        self.scope_id = scope_id
        self.timeout = timeout
        self.request_log: list[dict[str, Any]] = []
        self.last_artifact_id: str | None = None
        self.last_revision: int | None = None
        self.last_sequence: int | None = None
        self.last_context_response: dict[str, Any] | None = None

    def __repr__(self) -> str:
        return (
            f"PowerContextAdapter(base_url={self.base_url!r}, "
            f"scope_id={self.scope_id!r}, token=<redacted>)"
        )

    # ------------------------------------------------------------------
    # transport
    # ------------------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        body: Any = None,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], Any]:
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if extra_headers:
            headers.update(extra_headers)
        request = urllib.request.Request(
            self.base_url + path, data=data, method=method, headers=headers
        )
        started = _utc_now()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                parsed = json.loads(raw) if raw else None
                entry = {
                    "started_at": started,
                    "finished_at": _utc_now(),
                    "method": method,
                    "path": path,
                    "status": response.status,
                    "request_id": response.headers.get("X-PowerContext-Request-ID"),
                    "etag": response.headers.get("ETag"),
                    "request_body": body,
                    "response": parsed,
                    "response_bytes": len(raw.encode("utf-8")),
                }
                self.request_log.append(entry)
                return response.status, dict(response.headers), parsed
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                parsed = raw
            entry = {
                "started_at": started,
                "finished_at": _utc_now(),
                "method": method,
                "path": path,
                "status": exc.code,
                "request_id": exc.headers.get("X-PowerContext-Request-ID") if exc.headers else None,
                "request_body": body,
                "response": parsed,
            }
            self.request_log.append(entry)
            raise PowerContextError(
                f"{method} {path} returned HTTP {exc.code}", exc.code, parsed
            ) from exc
        except urllib.error.URLError as exc:
            self.request_log.append(
                {
                    "started_at": started,
                    "finished_at": _utc_now(),
                    "method": method,
                    "path": path,
                    "status": 0,
                    "error": str(exc.reason),
                    "request_body": body,
                }
            )
            raise PowerContextError(f"{method} {path} unavailable: {exc.reason}") from exc

    # ------------------------------------------------------------------
    # scopes
    # ------------------------------------------------------------------
    def create_scope(
        self,
        title: str,
        summary: str,
        idempotency_key: str,
        parent_scope_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "idempotency_key": idempotency_key,
            "title": title,
            "summary": summary,
        }
        if parent_scope_id:
            body["parent_scope_id"] = parent_scope_id
        _, _, response = self._request("POST", "/v1/scopes", body)
        if not isinstance(response, dict) or not response.get("scope_id"):
            raise PowerContextError("scope creation returned no scope_id", payload=response)
        self.scope_id = str(response["scope_id"])
        return response

    def get_scope(self) -> dict[str, Any]:
        self._require_scope()
        _, _, response = self._request("GET", f"/v1/scopes/{self.scope_id}")
        return response

    # ------------------------------------------------------------------
    # atomic memory
    # ------------------------------------------------------------------
    def list_task_records(self, limit: int = 100) -> list[dict[str, Any]]:
        self._require_scope()
        _, _, response = self._request(
            "POST",
            "/v1/atomic-memory/list",
            {
                "scope_id": self.scope_id,
                "kind": TASK_STATE_KIND,
                "limit": limit,
            },
        )
        if not isinstance(response, dict):
            raise PowerContextError("atomic-memory/list returned no object", payload=response)
        return list(response.get("items") or [])

    def create_task_artifact(self, state: dict[str, Any]) -> dict[str, Any]:
        self._require_scope()
        text = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        if len(text.encode("utf-8")) > 8192:
            raise PowerContextError("task state exceeds Atomic Memory 8192-byte limit")
        _, _, response = self._request(
            "POST",
            f"/v1/scopes/{self.scope_id}/artifacts",
            {
                "family": "atomic-memory",
                "content": {
                    "schema": "powercontext.atomic-memory.v1",
                    "kind": TASK_STATE_KIND,
                    "text": text,
                },
            },
        )
        if not isinstance(response, dict) or not response.get("artifact_id"):
            raise PowerContextError("artifact creation returned no artifact_id", payload=response)
        self.last_artifact_id = str(response["artifact_id"])
        self.last_revision = int(response.get("revision") or 1)
        self.last_sequence = int(state.get("sequence") or 1)
        return response

    def get_artifact(self, artifact_id: str) -> dict[str, Any]:
        self._require_scope()
        _, _, response = self._request(
            "GET", f"/v1/scopes/{self.scope_id}/artifacts/atomic-memory/{artifact_id}"
        )
        if not isinstance(response, dict):
            raise PowerContextError("artifact GET returned no object", payload=response)
        return response

    def _next_sequence(self, task_id: str) -> tuple[int, dict[str, Any] | None]:
        records = self.list_task_records()
        best_seq = 0
        best_state = None
        for record in records:
            try:
                parsed = json.loads(record.get("text") or "{}")
            except json.JSONDecodeError:
                continue
            if parsed.get("task_id") != task_id:
                continue
            seq = int(parsed.get("sequence") or 0)
            if seq >= best_seq:
                best_seq = seq
                best_state = parsed
        return best_seq + 1, best_state

    def save(self, state: TaskState) -> None:
        sequence, previous = self._next_sequence(state.task_id)
        payload = _serialize_state(state, sequence, previous)
        self.create_task_artifact(payload)

    def load(self, task_id: str) -> TaskState | None:
        records = self.list_task_records()
        best: dict[str, Any] | None = None
        best_key = -1
        best_artifact_id: str | None = None
        for record in records:
            try:
                parsed = json.loads(record.get("text") or "{}")
            except json.JSONDecodeError:
                continue
            if parsed.get("task_id") != task_id:
                continue
            key = int(parsed.get("sequence") or 0)
            if key > best_key:
                best = parsed
                best_key = key
                artifact = record.get("artifact") or {}
                best_artifact_id = str(artifact.get("artifact_id") or "") or None
        if best is None:
            return None
        self.last_artifact_id = best_artifact_id or self.last_artifact_id
        self.last_sequence = int(best.get("sequence") or 1)
        return _deserialize_state(best)

    # ------------------------------------------------------------------
    # context preparation
    # ------------------------------------------------------------------
    def prepare_context(self, query: str, max_bytes: int = 16000) -> dict[str, Any]:
        self._require_scope()
        _, _, response = self._request(
            "POST",
            "/v1/context/prepare",
            {"scope_id": self.scope_id, "query": query, "max_bytes": max_bytes},
        )
        if not isinstance(response, dict):
            raise PowerContextError("context/prepare returned no object", payload=response)
        self.last_context_response = response
        return response

    def _require_scope(self) -> None:
        if not self.scope_id:
            raise PowerContextError(
                "scope_id is not configured; create or select a PowerContext scope first"
            )


def _serialize_state(
    state: TaskState, sequence: int, previous: dict[str, Any] | None
) -> dict[str, Any]:
    return {
        "schema": TASK_STATE_SCHEMA,
        "task_id": state.task_id,
        "objective": state.objective,
        "status": state.status,
        "spec_source_id": state.spec_source_id,
        "spec_version": state.spec_version,
        "completed": list(state.completed),
        "todos": list(state.todo),
        "verification": [asdict(item) for item in state.verification],
        "changed_files": list(state.changed_files),
        "context_snapshot": state.context_snapshot,
        "sequence": sequence,
        "previous_artifact_id": (previous or {}).get("artifact_id"),
        "updated_at": _utc_now(),
    }


def _deserialize_state(payload: dict[str, Any]) -> TaskState:
    verification = tuple(
        Verification(
            name=str(item.get("name", "")),
            status=str(item.get("status", "")),
            command=str(item.get("command", "")),
            output_excerpt=str(item.get("output_excerpt", "")),
            recorded_at=str(item.get("recorded_at", "")),
        )
        for item in payload.get("verification") or []
        if isinstance(item, dict)
    )
    return TaskState(
        task_id=str(payload.get("task_id", "")),
        objective=str(payload.get("objective", "")),
        status=str(payload.get("status", "active")),
        spec_source_id=str(payload.get("spec_source_id", "")),
        spec_version=int(payload.get("spec_version") or 0),
        completed=tuple(str(x) for x in payload.get("completed") or []),
        todo=tuple(str(x) for x in payload.get("todos") or []),
        verification=verification,
        changed_files=tuple(str(x) for x in payload.get("changed_files") or []),
        context_snapshot=dict(payload.get("context_snapshot") or {}),
    )