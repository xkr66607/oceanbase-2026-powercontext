"""Stable HTTP endpoint shapes for M2.

M1 does not start an HTTP server. These dataclasses and the endpoint table are
the contract that the M2 transport must implement without changing the domain
module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .contract import CONTEXT_CONTRACT_VERSION

API_PREFIX = "/api"

ENDPOINTS: dict[str, str] = {
    "health": "GET /api/health",
    "context": "POST /api/context",
    "ingest": "POST /api/ingest",
    "task": "GET /api/tasks/{task_id}",
    "task_save": "PUT /api/tasks/{task_id}",
}


@dataclass(frozen=True)
class HealthResponse:
    status: str
    contract_version: str = CONTEXT_CONTRACT_VERSION
    storage: dict[str, str] = field(
        default_factory=lambda: {"spec_evidence": "seekdb", "task_state": "powercontext"}
    )


@dataclass(frozen=True)
class IngestRequest:
    """Import one Markdown spec file.

    ``expected_source_id`` is optional; when set, the importer rejects a file
    whose stable source_id does not match the caller's expectation.
    """

    spec_path: str
    expected_source_id: str | None = None


@dataclass(frozen=True)
class IngestResponse:
    source_id: str
    version: int
    status: str
    content_hash: str
    active_version: int


@dataclass(frozen=True)
class TaskSaveRequest:
    """Transport DTO for saving a live task snapshot."""

    objective: str
    spec_source_id: str
    spec_version: int
    completed: tuple[str, ...] = ()
    todo: tuple[str, ...] = ()
    verification: tuple[dict[str, Any], ...] = ()
    changed_files: tuple[str, ...] = ()
    context_snapshot: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskResponse:
    task_id: str
    objective: str
    spec_source_id: str
    spec_version: int
    completed: tuple[str, ...] = ()
    todo: tuple[str, ...] = ()
    verification: tuple[dict[str, Any], ...] = ()
    changed_files: tuple[str, ...] = ()
    status: str = "active"


@dataclass(frozen=True)
class ErrorResponse:
    error: str
    message: str
    detail: dict[str, Any] = field(default_factory=dict)