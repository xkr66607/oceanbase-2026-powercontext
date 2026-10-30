"""PowerContext client: durable memory, bounded recall and scope management."""

from __future__ import annotations

import json
import re
import socket
from typing import Any

import httpx

from .config import settings
from .db import db

BEGIN = "BEGIN_POWERCONTEXT_PREPARED_CONTEXT_V1"
END = "END_POWERCONTEXT_PREPARED_CONTEXT_V1"

KIND_LABELS = {
    "topic": "研究主题",
    "preference": "偏好",
    "weakness": "薄弱点",
    "progress": "学习进度",
    "open_question": "待解决问题",
    "note": "随手记",
}
KINDS = list(KIND_LABELS)


class PowerContextError(RuntimeError):
    pass


class PowerContext:
    def __init__(self) -> None:
        self.base_url = settings.powercontext_url

    @property
    def enabled(self) -> bool:
        return bool(self.base_url)

    def _client(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            timeout=timeout or settings.powercontext_timeout,
            trust_env=False,
        )

    # -- health ----------------------------------------------------------
    def info(self) -> dict:
        with self._client(3) as client:
            ready = client.get("/health/ready")
            info = client.get("/v1/server-info")
        ready.raise_for_status()
        info.raise_for_status()
        return {"ready": ready.json(), "server": info.json()}

    def scope_id(self) -> str | None:
        return db.get_state("pc_scope_id")

    def ensure_scope(self) -> str:
        existing = self.scope_id()
        if existing:
            try:
                with self._client(4) as client:
                    resp = client.get(f"/v1/scopes/{existing}")
                if resp.status_code == 200:
                    return existing
            except Exception:
                pass

        key = f"suyuan-{socket.gethostname()}-{settings.seekdb_database}"
        payload = {
            "title": settings.powercontext_scope_title,
            "summary": "溯源 SourceTrail 的个人学习与研究上下文：偏好、薄弱点、进度与待办。",
            "idempotency_key": key,
        }
        with self._client(10) as client:
            resp = client.post("/v1/scopes", json=payload)
            if resp.status_code == 409:
                scopes = client.get("/v1/scopes", params={"limit": 50}).json()
                for item in scopes.get("items", scopes if isinstance(scopes, list) else []):
                    if item.get("title") == settings.powercontext_scope_title:
                        db.set_state("pc_scope_id", item["scope_id"])
                        return item["scope_id"]
                raise PowerContextError("scope 已存在但无法定位")
            resp.raise_for_status()
            scope_id = resp.json()["scope_id"]
        db.set_state("pc_scope_id", scope_id)
        return scope_id

    # -- memory ----------------------------------------------------------
    def remember(self, kind: str, text: str) -> dict:
        if kind not in KIND_LABELS:
            kind = "note"
        scope_id = self.ensure_scope()
        payload = {"scope_id": scope_id, "kind": kind, "text": text.strip()}
        with self._client(10) as client:
            resp = client.post("/v1/memory/remember", json=payload)
        if resp.status_code >= 400:
            raise PowerContextError(f"记忆写入失败：{resp.text[:300]}")
        data = resp.json()
        records = data.get("records", [])
        return {"changed": data.get("changed", False), "records": records}

    def list_memories(self, limit: int = 100) -> list[dict]:
        scope_id = self.ensure_scope()
        payload = {"scope_id": scope_id, "states": ["active"], "limit": limit}
        with self._client(8) as client:
            resp = client.post("/v1/atomic-memory/list", json=payload)
        if resp.status_code >= 400:
            raise PowerContextError(f"记忆读取失败：{resp.text[:300]}")
        items = resp.json().get("items", [])
        for item in items:
            item["kind_label"] = KIND_LABELS.get(item.get("kind", ""), item.get("kind", ""))
            artifact = item.get("artifact", {})
            item["ref"] = f"{artifact.get('family')}/{artifact.get('artifact_id')}@{artifact.get('revision')}"
        return items

    def search(self, query: str, limit: int = 10, kind: str | None = None) -> list[dict]:
        scope_id = self.ensure_scope()
        payload: dict[str, Any] = {"scope_id": scope_id, "query": query, "limit": limit}
        if kind:
            payload["kind"] = kind
        with self._client(8) as client:
            resp = client.post("/v1/atomic-memory/search", json=payload)
        if resp.status_code >= 400:
            raise PowerContextError(f"记忆检索失败：{resp.text[:300]}")
        hits = []
        for hit in resp.json().get("hits", []):
            memory = hit.get("memory", {})
            memory["kind_label"] = KIND_LABELS.get(memory.get("kind", ""), memory.get("kind", ""))
            memory["score"] = hit.get("score")
            memory["matched_by"] = hit.get("matched_by", [])
            hits.append(memory)
        return hits

    def prepare(self, query: str, max_bytes: int = 4000) -> dict:
        scope_id = self.ensure_scope()
        payload = {
            "scope_id": scope_id,
            "query": query,
            "max_bytes": max_bytes,
            "explain": True,
        }
        with self._client(12) as client:
            resp = client.post("/v1/context/prepare", json=payload)
        if resp.status_code >= 400:
            raise PowerContextError(f"上下文准备失败：{resp.text[:300]}")
        data = resp.json()
        items = self._parse_items(data.get("content") or "")
        return {
            "status": data.get("status"),
            "content_bytes": data.get("content_bytes", 0),
            "items": items,
            "reason": data.get("reason"),
        }

    @staticmethod
    def _parse_items(content: str) -> list[dict]:
        if not content:
            return []
        match = re.search(re.escape(BEGIN) + r"\s*(\{.*?\})\s*" + re.escape(END), content, re.S)
        if not match:
            return []
        try:
            payload = json.loads(match.group(1))
        except json.JSONDecodeError:
            return []
        items = []
        for item in payload.get("items", []):
            ref = (item.get("citation") or {}).get("artifact_ref") or {}
            items.append(
                {
                    "content": item.get("content", ""),
                    "kind": item.get("kind", "atomic-memory"),
                    "artifact_id": ref.get("artifact_id", ""),
                    "revision": ref.get("revision"),
                    "ref": f"{ref.get('family')}/{ref.get('artifact_id')}@{ref.get('revision')}",
                }
            )
        return items


powercontext = PowerContext()