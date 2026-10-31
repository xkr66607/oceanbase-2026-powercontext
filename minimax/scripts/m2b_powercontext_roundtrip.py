"""M2-B evidence run: PowerContext live task-state persistence and reuse.

The three modes are deliberately separate Python processes.  ``init`` creates a
new scope and an initial task-state Atomic Memory artifact.  ``resume`` is a new
process that reloads the state through the real PowerContext API, uses it to
build the next task input, calls PowerContext context/prepare, and records a
second state artifact.  ``verify`` is another new process that reloads the
second artifact and verifies the persisted completion/todo/verification fields.

Run from the worktree root with the system Python:

    python -B minimax/scripts/m2b_powercontext_roundtrip.py init
    python -B minimax/scripts/m2b_powercontext_roundtrip.py resume
    python -B minimax/scripts/m2b_powercontext_roundtrip.py verify

The token is read only from ``POWERCONTEXT_ACCESS_TOKEN`` and is never written
to the evidence files.
"""

from __future__ import annotations

import json
import os
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context_module.adapters.powercontext.adapter import (  # noqa: E402
    PowerContextAdapter,
    PowerContextError,
)
from context_module.core.models import TaskState, Verification  # noqa: E402

STATE_FILE = ROOT / ".data" / "m2b_powercontext.json"
EVIDENCE_DIR = ROOT / "evidence"
TASK_ONE = "m2-b-task-001"
TASK_TWO = "m2-b-task-002"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_state_file() -> dict[str, Any]:
    if not STATE_FILE.is_file():
        raise SystemExit(f"missing {STATE_FILE}; run init first")
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def write_state_file(payload: dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def make_adapter(scope_id: str = "") -> PowerContextAdapter:
    base = os.environ.get("POWERCONTEXT_BASE_URL", "http://127.0.0.1:18000")
    token = os.environ.get("POWERCONTEXT_ACCESS_TOKEN", "")
    if not token:
        raise SystemExit("POWERCONTEXT_ACCESS_TOKEN is required")
    return PowerContextAdapter(base_url=base, access_token=token, scope_id=scope_id)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def process_meta(mode: str) -> dict[str, Any]:
    return {
        "mode": mode,
        "pid": os.getpid(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "started_at": utc_now(),
        "state_file": str(STATE_FILE),
    }


def cmd_init() -> int:
    meta = process_meta("init")
    adapter = make_adapter()
    scope = adapter.create_scope(
        title="MiniMax M2-B live task state",
        summary=(
            "Independent PowerContext scope for the M2-B restart/reload/use "
            "acceptance test. SeekDB owns specs; PowerContext owns task state."
        ),
        idempotency_key=f"minimax-m2b-scope-{utc_now()}",
    )
    empty = adapter.list_task_records()
    state = TaskState(
        task_id=TASK_ONE,
        objective="Prove PowerContext task state survives a context-module restart and is used by the next task",
        status="in_progress",
        spec_source_id="spec:forecast-cost",
        spec_version=2,
        completed=(
            "environment checked: local Windows + isolated pylibseekdb",
            "SeekDB v1 imported and v2 transactionally activated",
        ),
        todo=(
            "restart the context module process",
            "reload task state through the PowerContext API",
            "inject the reloaded state into the next task context",
        ),
        verification=(
            Verification(
                name="seekdb-active-version",
                status="PASS",
                command="m2a_seekdb_ingest.py --reset",
                output_excerpt="active_version=2; returned_versions=[2]",
                recorded_at=utc_now(),
            ),
        ),
        changed_files=(),
        context_snapshot={
            "seekdb_run": "minimax/evidence/m2a_seekdb_run.json",
            "active_spec_version": 2,
        },
    )
    adapter.save(state)
    artifact_id = adapter.last_artifact_id
    if not artifact_id:
        raise SystemExit("PowerContext returned no artifact id")
    record = {
        **meta,
        "finished_at": utc_now(),
        "scope": scope,
        "scope_id": adapter.scope_id,
        "empty_before_write": empty,
        "task_one": {
            "task_id": state.task_id,
            "objective": state.objective,
            "status": state.status,
            "completed": list(state.completed),
            "todos": list(state.todo),
            "verification": [item.__dict__ for item in state.verification],
            "sequence": adapter.last_sequence,
            "artifact_id": artifact_id,
            "revision": adapter.last_revision,
        },
        "requests": adapter.request_log,
        "assertions": {
            "scope_created": bool(adapter.scope_id),
            "empty_before_write": empty == [],
            "artifact_created": bool(artifact_id),
            "sequence_is_one": adapter.last_sequence == 1,
        },
    }
    write_json(EVIDENCE_DIR / "m2b_init.json", record)
    write_state_file(
        {
            "scope_id": adapter.scope_id,
            "task_id": TASK_ONE,
            "artifact_id": artifact_id,
            "next_task_id": TASK_TWO,
        }
    )
    print(json.dumps(record["assertions"], ensure_ascii=False, indent=2))
    print("scope_id", adapter.scope_id)
    print("artifact_id", artifact_id)
    print("pid", os.getpid())
    return 0


def cmd_resume() -> int:
    meta = process_meta("resume")
    prior = read_state_file()
    adapter = make_adapter(scope_id=str(prior["scope_id"]))
    state = adapter.load(TASK_ONE)
    if state is None:
        raise SystemExit(f"PowerContext did not return {TASK_ONE} after restart")
    loaded_artifact_id = adapter.last_artifact_id

    next_task_input = (
        f"Next task: {TASK_TWO}. Continue from PowerContext task {TASK_ONE} "
        f"(artifact {loaded_artifact_id}). "
        f"Completed: {json.dumps(list(state.completed), ensure_ascii=False)}. "
        f"Remaining todos: {json.dumps(list(state.todo), ensure_ascii=False)}. "
        f"Verification: {json.dumps([item.__dict__ for item in state.verification], ensure_ascii=False)}. "
        "Use these persisted facts; do not repeat completed steps."
    )
    prepared = adapter.prepare_context(next_task_input, max_bytes=12000)
    prepared_content = str(prepared.get("content") or "")
    state_used = TASK_ONE in prepared_content and "artifact" in prepared_content
    if not state_used:
        raise SystemExit("PowerContext context/prepare did not include the persisted task state")

    next_state = TaskState(
        task_id=TASK_TWO,
        objective="Use the restored PowerContext state in the next task",
        status="ready",
        spec_source_id=state.spec_source_id,
        spec_version=state.spec_version,
        completed=state.completed + ("reloaded task state after a process restart",),
        todo=state.todo + ("record the resulting task or artifact id",),
        verification=state.verification
        + (
            Verification(
                name="powercontext-context-injected",
                status="PASS",
                command="POST /v1/context/prepare",
                output_excerpt=prepared_content[:400],
                recorded_at=utc_now(),
            ),
        ),
        changed_files=(),
        context_snapshot={
            "context_used": True,
            "prior_task_id": state.task_id,
            "prior_artifact_id": loaded_artifact_id,
            "prepared_context_status": prepared.get("status"),
            "prepared_context_schema": prepared.get("schema"),
            "next_task_input": next_task_input,
        },
    )
    adapter.save(next_state)
    next_artifact_id = adapter.last_artifact_id
    if not next_artifact_id:
        raise SystemExit("PowerContext returned no second artifact id")

    record = {
        **meta,
        "finished_at": utc_now(),
        "scope_id": adapter.scope_id,
        "loaded": {
            "task_id": state.task_id,
            "status": state.status,
            "completed": list(state.completed),
            "todos": list(state.todo),
            "verification": [item.__dict__ for item in state.verification],
            "artifact_id": loaded_artifact_id,
        },
        "next_task_input": next_task_input,
        "context_prepare": {
            "request": {"scope_id": adapter.scope_id, "query": next_task_input, "max_bytes": 12000},
            "status": prepared.get("status"),
            "schema": prepared.get("schema"),
            "content": prepared_content,
            "content_bytes": prepared.get("content_bytes"),
        },
        "next_state": {
            "task_id": next_state.task_id,
            "sequence": adapter.last_sequence,
            "artifact_id": next_artifact_id,
            "context_snapshot": next_state.context_snapshot,
        },
        "requests": adapter.request_log,
        "assertions": {
            "state_reloaded_after_restart": state is not None,
            "artifact_id_recovered": bool(loaded_artifact_id),
            "context_prepare_used_state": state_used,
            "second_artifact_created": bool(next_artifact_id),
            "second_sequence_is_one": adapter.last_sequence == 1,
        },
    }
    write_json(EVIDENCE_DIR / "m2b_resume.json", record)
    prior.update({"next_artifact_id": next_artifact_id})
    write_state_file(prior)
    print(json.dumps(record["assertions"], ensure_ascii=False, indent=2))
    print("pid", os.getpid())
    print("loaded_artifact_id", loaded_artifact_id)
    print("next_artifact_id", next_artifact_id)
    return 0


def cmd_verify() -> int:
    meta = process_meta("verify")
    prior = read_state_file()
    adapter = make_adapter(scope_id=str(prior["scope_id"]))
    state = adapter.load(TASK_TWO)
    if state is None:
        raise SystemExit(f"PowerContext did not return {TASK_TWO} after restart")
    artifact_id = str(prior.get("next_artifact_id") or adapter.last_artifact_id or "")
    if not artifact_id:
        raise SystemExit("no artifact id recorded for the second state")
    artifact = adapter.get_artifact(artifact_id)
    raw = json.loads(artifact["content"]["text"])
    prepared = adapter.prepare_context(
        "m2-b-task-002 context used prior artifact persisted state",
        max_bytes=12000,
    )
    prepared_content = str(prepared.get("content") or "")
    assertions = {
        "state_reloaded_after_second_restart": state is not None,
        "completed_preserved": "reloaded task state after a process restart" in state.completed,
        "todos_preserved": "record the resulting task or artifact id" in state.todo,
        "verification_preserved": any(
            item.name == "powercontext-context-injected" and item.status == "PASS"
            for item in state.verification
        ),
        "context_used_marker": bool(state.context_snapshot.get("context_used")),
        "prior_artifact_recorded": state.context_snapshot.get("prior_artifact_id") == prior.get("artifact_id"),
        "artifact_get_matches": raw.get("task_id") == TASK_TWO,
        "second_prepare_includes_task": TASK_TWO in prepared_content,
        "artifact_id": artifact_id,
    }
    if not all(value is True for key, value in assertions.items() if key != "artifact_id"):
        missing = [key for key, value in assertions.items() if key != "artifact_id" and value is not True]
        raise SystemExit(f"verification failed: {missing}")
    record = {
        **meta,
        "finished_at": utc_now(),
        "scope_id": adapter.scope_id,
        "artifact_id": artifact_id,
        "artifact": artifact,
        "loaded_state": {
            "task_id": state.task_id,
            "status": state.status,
            "completed": list(state.completed),
            "todos": list(state.todo),
            "verification": [item.__dict__ for item in state.verification],
            "context_snapshot": state.context_snapshot,
        },
        "context_prepare": {
            "request": {"scope_id": adapter.scope_id, "query": "m2-b-task-002 context used prior artifact persisted state", "max_bytes": 12000},
            "status": prepared.get("status"),
            "schema": prepared.get("schema"),
            "content": prepared_content,
        },
        "requests": adapter.request_log,
        "assertions": assertions,
    }
    write_json(EVIDENCE_DIR / "m2b_verify.json", record)
    print(json.dumps(assertions, ensure_ascii=False, indent=2))
    print("pid", os.getpid())
    print("artifact_id", artifact_id)
    return 0


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"init", "resume", "verify"}:
        raise SystemExit("usage: m2b_powercontext_roundtrip.py {init|resume|verify}")
    try:
        if sys.argv[1] == "init":
            return cmd_init()
        if sys.argv[1] == "resume":
            return cmd_resume()
        return cmd_verify()
    except PowerContextError as exc:
        print(f"PowerContextError: {exc}", file=sys.stderr)
        if exc.payload is not None:
            print(json.dumps(exc.payload, ensure_ascii=False)[:3000], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())