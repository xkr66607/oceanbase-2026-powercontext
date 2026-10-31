"""Assemble a task context from active spec, code/test evidence, and task state."""

from __future__ import annotations

from ..core.errors import ContextIncomplete, SpecNotFound
from ..core.models import (
    ContextBundle,
    ContextItem,
    SpecDocument,
    TaskState,
    Verification,
)
from ..core.ports import EvidenceIndex, SpecStore, TaskStateStore


class ContextBuilder:
    """Read-only context assembly.

    The builder never invents evidence. A missing spec, code source, or test
    source is a hard error so a development agent cannot receive a context that
    looks complete while omitting a required evidence class.
    """

    def __init__(
        self,
        specs: SpecStore,
        evidence: EvidenceIndex,
        tasks: TaskStateStore,
        max_code: int = 6,
        max_tests: int = 4,
    ) -> None:
        self._specs = specs
        self._evidence = evidence
        self._tasks = tasks
        self._max_code = max_code
        self._max_tests = max_tests

    def build(
        self,
        task_id: str,
        task: str,
        spec_source_id: str,
        spec_version: int | None = None,
    ) -> ContextBundle:
        if not task_id.strip():
            raise ValueError("task_id is required")
        if not task.strip():
            raise ValueError("task description is required")
        if not spec_source_id.strip():
            raise ValueError("spec_source_id is required")

        state = self._tasks.load(task_id)
        state_loaded = state is not None
        if state is None:
            state = TaskState(
                task_id=task_id,
                objective=task,
                spec_source_id=spec_source_id,
                spec_version=spec_version or 0,
            )
        elif state.spec_source_id and state.spec_source_id != spec_source_id:
            raise ValueError(
                f"task {task_id!r} is bound to {state.spec_source_id!r}, "
                f"not {spec_source_id!r}"
            )

        selected_version = spec_version
        if selected_version is None and state.spec_version > 0:
            selected_version = state.spec_version

        document = self._select_spec(spec_source_id, selected_version)
        code = self._evidence.find("code", task, self._max_code)
        tests = self._evidence.find("test", task, self._max_tests)
        if not code or not tests:
            missing = []
            if not code:
                missing.append("code")
            if not tests:
                missing.append("test")
            raise ContextIncomplete(
                "context requires at least one code and one test source; "
                f"missing: {', '.join(missing)}"
            )

        spec_item = ContextItem(
            source_id=document.source_id,
            source_type="spec",
            path=document.path,
            title=document.title,
            excerpt=_excerpt(document.content, 1600),
            version=str(document.version),
            commit=document.commit or None,
        )
        code_items = tuple(
            ContextItem(
                source_id=ref.source_id,
                source_type="code",
                path=ref.path,
                title=ref.title or ref.path,
                excerpt=_excerpt(excerpt, 1200),
                line_start=ref.line_start,
                line_end=ref.line_end,
                version=ref.version,
                commit=ref.commit,
                score=ref.score,
            )
            for ref, excerpt in code
        )
        test_items = tuple(
            ContextItem(
                source_id=ref.source_id,
                source_type="test",
                path=ref.path,
                title=ref.title or ref.path,
                excerpt=_excerpt(excerpt, 1200),
                line_start=ref.line_start,
                line_end=ref.line_end,
                version=ref.version,
                commit=ref.commit,
                score=ref.score,
            )
            for ref, excerpt in tests
        )

        active = self._specs.get_active(spec_source_id)
        trace = {
            "task_state_loaded": state_loaded,
            "requested_spec_version": spec_version,
            "state_spec_version": state.spec_version,
            "selected_spec_version": document.version,
            "active_spec_version": active.version if active else None,
            "spec_status": document.status,
            "code_candidates": len(code_items),
            "test_candidates": len(test_items),
            "verification_count": len(state.verification),
            "boundary": "SeekDB=spec/code/test evidence; PowerContext=task state",
        }

        return ContextBundle(
            task_id=task_id,
            objective=task,
            spec_source_id=document.source_id,
            spec_version=document.version,
            specs=(spec_item,),
            code=code_items,
            tests=test_items,
            completed=state.completed,
            todo=state.todo,
            verification=state.verification,
            changed_files=state.changed_files,
            trace=trace,
        )

    def _select_spec(self, source_id: str, version: int | None) -> SpecDocument:
        if version is None:
            document = self._specs.get_active(source_id)
        else:
            document = self._specs.get_version(source_id, version)
        if document is None:
            wanted = "active" if version is None else f"version {version}"
            raise SpecNotFound(f"no {wanted} specification for {source_id!r}")
        return document


def _excerpt(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"