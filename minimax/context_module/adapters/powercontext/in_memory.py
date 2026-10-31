"""In-memory task-state adapter for unit tests and local smoke checks."""

from __future__ import annotations

from dataclasses import replace

from ...core.models import TaskState


class InMemoryTaskStateStore:
    """Simple durable-state test double.

    The production adapter will use PowerContext; this class only proves the
    save/load contract and keeps the context module testable offline.
    """

    def __init__(self) -> None:
        self._states: dict[str, TaskState] = {}

    def save(self, state: TaskState) -> None:
        self._states[state.task_id] = replace(state)

    def load(self, task_id: str) -> TaskState | None:
        return self._states.get(task_id)