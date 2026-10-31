"""Ports (interfaces) between the context module and its adapters.

The context module depends only on these protocols. SeekDB and PowerContext are
separate adapters with separate responsibilities; neither is a generic blob
store for the other's data.
"""

from __future__ import annotations

from typing import Protocol

from .models import SourceRef, SpecDocument, SpecVersion, TaskState


class SpecStore(Protocol):
    """Versioned specification storage (production: SeekDB)."""

    def replace_active(self, document: SpecDocument) -> SpecVersion:
        """Atomically make ``document`` the active version.

        The previous active version must remain queryable for audit, but must
        not be returned as active.
        """

    def get_active(self, source_id: str) -> SpecDocument | None:
        """Return the active version or ``None``."""

    def get_version(self, source_id: str, version: int) -> SpecDocument | None:
        """Return a specific historical version or ``None``."""

    def list_versions(self, source_id: str) -> list[SpecVersion]:
        """Return all versions, newest first, including inactive versions."""


class EvidenceIndex(Protocol):
    """Code and test evidence storage (production: SeekDB)."""

    def add(self, reference: SourceRef, excerpt: str) -> None:
        """Index one evidence item."""

    def find(self, source_type: str, query: str, limit: int = 8) -> list[tuple[SourceRef, str]]:
        """Return ``(reference, excerpt)`` pairs relevant to the query."""


class TaskStateStore(Protocol):
    """Live task-state storage (production: PowerContext adapter)."""

    def save(self, state: TaskState) -> None:
        """Create or replace the task state."""

    def load(self, task_id: str) -> TaskState | None:
        """Load the last saved state for a task."""


class ContextAssembler(Protocol):
    """Build a task context from specification, evidence, and task state."""

    def build(
        self,
        task_id: str,
        task: str,
        spec_source_id: str,
        spec_version: int | None = None,
    ) -> object:
        """Return a ContextBundle-like object."""