"""Transport-neutral request/response contract for the context API."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

CONTEXT_CONTRACT_VERSION = "minimax-context-v1"


@dataclass(frozen=True)
class ContextRequest:
    """Input required to assemble a task context."""

    task_id: str
    task: str
    spec_source_id: str
    spec_version: int | None = None


@dataclass(frozen=True)
class ContextResponse:
    """Output returned to a development agent."""

    contract_version: str
    task_id: str
    spec_source_id: str
    spec_version: int
    specs: list[dict[str, Any]] = field(default_factory=list)
    code: list[dict[str, Any]] = field(default_factory=list)
    tests: list[dict[str, Any]] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    todo: list[str] = field(default_factory=list)
    verification: list[dict[str, Any]] = field(default_factory=list)
    trace: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_bundle(cls, bundle: Any) -> "ContextResponse":
        data = bundle.to_dict()
        return cls(
            contract_version=CONTEXT_CONTRACT_VERSION,
            task_id=data["task_id"],
            spec_source_id=data["spec_source_id"],
            spec_version=data["spec_version"],
            specs=list(data["specs"]),
            code=list(data["code"]),
            tests=list(data["tests"]),
            completed=list(data["completed"]),
            todo=list(data["todo"]),
            verification=list(data["verification"]),
            trace=dict(data["trace"]),
        )