"""Domain models for the MiniMax SDD context module.

The models deliberately separate three concerns:

* specification provenance and active version;
* code/test evidence references;
* task state and verification history.

They are transport-agnostic and have no database or HTTP dependency.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

SourceType = Literal["spec", "code", "test"]


@dataclass(frozen=True)
class SpecDocument:
    """A versioned engineering specification.

    ``source_id`` is the stable natural key. A new version must reuse the same
    source_id and must not create a new document identity based only on a
    content hash.
    """

    source_id: str
    version: int
    title: str
    content: str
    status: str = "active"
    path: str = ""
    commit: str = ""

    @property
    def content_hash(self) -> str:
        # Imported lazily so the model remains importable without ingestion.
        import hashlib

        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SpecVersion:
    """A compact version record suitable for an audit log."""

    source_id: str
    version: int
    status: str
    content_hash: str
    path: str
    commit: str


@dataclass(frozen=True)
class SourceRef:
    """A code, test, or specification reference with traceable location."""

    source_id: str
    source_type: SourceType
    path: str
    title: str = ""
    line_start: int | None = None
    line_end: int | None = None
    version: str | None = None
    commit: str | None = None
    score: float | None = None


@dataclass(frozen=True)
class ContextItem:
    """An evidence item assembled into a task context."""

    source_id: str
    source_type: SourceType
    path: str
    title: str
    excerpt: str
    line_start: int | None = None
    line_end: int | None = None
    version: str | None = None
    commit: str | None = None
    score: float | None = None


@dataclass(frozen=True)
class Verification:
    """One recorded verification result."""

    name: str
    status: str
    command: str = ""
    output_excerpt: str = ""
    recorded_at: str = ""


@dataclass(frozen=True)
class TaskState:
    """Durable task state, owned by the task-state adapter.

    This is intentionally not a PowerContext TaskOutcome: it represents a live
    task that can be saved and loaded after a process restart.
    """

    task_id: str
    objective: str
    status: str = "active"
    spec_source_id: str = ""
    spec_version: int = 0
    completed: tuple[str, ...] = ()
    todo: tuple[str, ...] = ()
    verification: tuple[Verification, ...] = ()
    changed_files: tuple[str, ...] = ()
    context_snapshot: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ContextBundle:
    """The contract returned to MiniMax Code or another development client."""

    task_id: str
    objective: str
    spec_source_id: str
    spec_version: int
    specs: tuple[ContextItem, ...]
    code: tuple[ContextItem, ...]
    tests: tuple[ContextItem, ...]
    completed: tuple[str, ...]
    todo: tuple[str, ...]
    verification: tuple[Verification, ...]
    changed_files: tuple[str, ...]
    trace: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation."""

        return asdict(self)