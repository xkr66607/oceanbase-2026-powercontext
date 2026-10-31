"""M3 PowerContext round trip: save -> new process -> reload -> use -> verify.

Each mode is a separate OS process.  The script creates a fresh PowerContext
scope and never touches the M2-B artifacts.  The bearer token is read from
``POWERCONTEXT_ACCESS_TOKEN`` and is never written to disk.
"""

from __future__ import annotations

import argparse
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
from evidence_guards import (  # noqa: E402
    compare_task_state,
    context_uses_prior_state,
    normalise_task_state,
    validate_artifact_readback,
)

DEFAULT_STATE = ROOT / ".data" / "m3_powercontext.json"
DEFAULT_OUT = ROOT / "evidence" / "m3_powercontext"
TASK_ONE = "m3-task-001"
TASK_TWO = "m3-task-002"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SystemExit(f"missing state file {path}; run init first")
    return json.loads(path.read_text(encoding="utf-8"))


def make_adapter(scope_id: str = "") -> PowerContextAdapter:
    base = os.environ.get("POWERCONTEXT_BASE_URL", "http://127.0.0.1:18000")
    token = os.environ.get("POWERCONTEXT_ACCESS_TOKEN", "")
    if not token:
        raise SystemExit("POWERCONTEXT_ACCESS_TOKEN is required")
    return PowerContextAdapter(base_url=base, access_token=token, scope_id=scope_id)


def process_meta(mode: str, state_file: Path, out_dir: Path) -> dict[str, Any]:
    return {
        "mode": mode,
        "pid": os.getpid(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "started_at": utc_now(),
        "state_file": str(state_file),
        "out_dir": str(out_dir),
    }


def verification(name: str, command: str, excerpt: str) -> Verification:
    return Verification(
        name=name,
        status="PASS",
        command=command,
        output_excerpt=excerpt[:500],
        recorded_at=utc_now(),
    )


def capture_artifact(adapter: PowerContextAdapter, state: TaskState) -> dict[str, Any]:
    """Capture the immutable save response and immediately read it back.

    PowerContext's POST response contains identity fields only; the GET response
    contains the persisted content and digest.  Both are retained so a later
    process can compare the actual read-back, not merely an id's presence.
    """

    if not adapter.request_log:
        raise SystemExit("save did not produce a request log")
    request = adapter.request_log[-1]
    if request.get("method") != "POST" or not str(request.get("path", "")).endswith("/artifacts"):
        raise SystemExit("last PowerContext request is not an artifact save")
    body = request.get("request_body") or {}
    content = body.get("content") or {}
    content_text = content.get("text")
    response = request.get("response") or {}
    if not isinstance(content_text, str) or not content_text:
        raise SystemExit("artifact save request has no content.text")
    artifact_id = str(response.get("artifact_id") or adapter.last_artifact_id or "")
    if not artifact_id:
        raise SystemExit("artifact save response has no artifact_id")
    fetched = adapter.get_artifact(artifact_id)
    record = {
        "artifact_id": artifact_id,
        "scope_id": str(response.get("scope_id") or adapter.scope_id),
        "family": str(response.get("family") or "atomic-memory"),
        "revision": response.get("revision", adapter.last_revision),
        "content_text": content_text,
        "content_payload": json.loads(content_text),
        "content_digest": fetched.get("content_digest"),
        "save_response": response,
    }
    check = validate_artifact_readback(record, fetched)
    return {"record": record, "fetched": fetched, "check": check}


def state_assertions(
    expected: Any,
    actual: TaskState,
    artifact_check: dict[str, Any],
    expected_context: dict[str, Any],
    prior_task_id: str,
    prior_artifact_id: str,
) -> dict[str, Any]:
    """Build the strict state-recovery assertions used by ``verify``.

    Every preserved field comes from a real structural comparison.  The stored
    context snapshot is also checked to prove task two used task one's state.
    """

    comparison = compare_task_state(expected, actual)
    checks = comparison.get("checks", {})
    return {
        "second_task_loaded": actual.task_id == expected.get("task_id", TASK_TWO)
        if isinstance(expected, dict)
        else False,
        "artifact_get_matches": bool(artifact_check.get("ok")),
        "state_structurally_preserved": bool(comparison.get("ok")),
        "completed_preserved": bool(checks.get("completed")),
        "todo_preserved": bool(checks.get("todo")),
        "verification_preserved": bool(checks.get("verification")),
        "task_id_preserved": bool(checks.get("task_id")),
        "context_snapshot_preserved": bool(checks.get("context_snapshot")),
        "context_uses_prior_state": context_uses_prior_state(
            expected_context, prior_task_id, prior_artifact_id
        ),
        "context_ready": False,
        "context_contains_task_one": False,
        "context_contains_task_two": False,
    }


def apply_context_assertions(assertions: dict[str, Any], prepared: dict[str, Any]) -> None:
    content = str(prepared.get("content") or "")
    assertions["context_ready"] = prepared.get("status") == "ready"
    assertions["context_contains_task_one"] = TASK_ONE in content
    assertions["context_contains_task_two"] = TASK_TWO in content


def cmd_init(args: argparse.Namespace) -> int:
    state_file = Path(args.state_file)
    out_dir = Path(args.out_dir)
    if state_file.exists():
        payload = {
            "mode": "init",
            "action": "kept_existing_scope",
            "state": read_json(state_file),
            "process": process_meta("init", state_file, out_dir),
        }
        write_json(out_dir / f"{args.prefix}_init.json", payload)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    adapter = make_adapter()
    scope = adapter.create_scope(
        title="MiniMax M3 live task state",
        summary="M3 fresh-scope round trip: SeekDB owns specs; PowerContext owns task state.",
        idempotency_key=f"minimax-m3-scope-{utc_now()}",
    )
    adapter.scope_id = str(scope["scope_id"])
    state = TaskState(
        task_id=TASK_ONE,
        objective="Prove M3 task state survives a context-module restart and is reused",
        status="in_progress",
        spec_source_id="spec:forecast-cost",
        spec_version=2,
        completed=("environment checked: isolated Python and SeekDB", "SeekDB v1/v2 evidence imported"),
        todo=("restart the context module process", "reload task state through PowerContext", "use it in the next task"),
        verification=(verification("seekdb-v2-active", "scripts/demo_cli.py upgrade", "active_version=2"),),
        changed_files=(),
        context_snapshot={"seekdb": "m3-demo", "active_spec_version": 2},
    )
    expected_one = normalise_task_state(state)
    adapter.save(state)
    captured = capture_artifact(adapter, state)
    record = captured["record"]
    payload = {
        "mode": "init",
        "action": "created_scope",
        "scope": scope,
        "artifact_id": record["artifact_id"],
        "revision": adapter.last_revision,
        "sequence": adapter.last_sequence,
        "task_id": TASK_ONE,
        "artifact_readback": {"checks": captured["check"]["checks"], "ok": captured["check"]["ok"]},
        "process": process_meta("init", state_file, out_dir),
        "requests": adapter.request_log,
        "assertions": {
            "scope_created": bool(scope.get("scope_id")),
            "artifact_created": bool(record["artifact_id"]),
            "artifact_readback_matches": bool(captured["check"]["ok"]),
        },
    }
    write_json(state_file, {
        "scope_id": scope["scope_id"],
        "task_one": TASK_ONE,
        "task_two": TASK_TWO,
        "artifact_one": record["artifact_id"],
        "artifact_one_record": record,
        "expected_state_one": expected_one,
        "state_file": str(state_file),
        "created_at": utc_now(),
    })
    write_json(out_dir / f"{args.prefix}_init.json", payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if all(payload["assertions"].values()) else 1


def cmd_resume(args: argparse.Namespace) -> int:
    state_file = Path(args.state_file)
    out_dir = Path(args.out_dir)
    saved = read_json(state_file)
    adapter = make_adapter(saved["scope_id"])
    prior = adapter.load(saved["task_one"])
    if prior is None:
        raise SystemExit("PowerContext did not return the first task state")
    prior_artifact = adapter.last_artifact_id
    prior_comparison = compare_task_state(saved.get("expected_state_one"), prior)
    next_state = TaskState(
        task_id=TASK_TWO,
        objective="Use the reloaded M3 state to produce the next task context",
        status="in_progress",
        spec_source_id="spec:forecast-cost",
        spec_version=2,
        completed=prior.completed + ("Reloaded prior state in a new Python process",),
        todo=("Use the reloaded state in the next task context", "Record the next artifact id"),
        verification=prior.verification
        + (verification("prior-state-reloaded", "m3_powercontext_roundtrip.py resume", f"prior_task={prior.task_id}"),),
        changed_files=(),
        context_snapshot={
            "prior_task_id": prior.task_id,
            "prior_artifact_id": prior_artifact,
            "context_used": True,
        },
    )
    prepared = adapter.prepare_context("Continue m3-task-002 with the reloaded task state")
    prepare_request_id = adapter.request_log[-1].get("request_id") if adapter.request_log else None
    expected_two = normalise_task_state(next_state)
    adapter.save(next_state)
    captured = capture_artifact(adapter, next_state)
    record = captured["record"]
    payload = {
        "mode": "resume",
        "action": "reloaded_and_saved_next",
        "prior_task": prior.task_id,
        "prior_artifact_id": prior_artifact,
        "prior_state_comparison": prior_comparison,
        "next_task": next_state.task_id,
        "next_artifact_id": record["artifact_id"],
        "next_sequence": adapter.last_sequence,
        "next_task_input": {
            "task_id": next_state.task_id,
            "objective": next_state.objective,
            "context_used": True,
            "prior_task_id": prior.task_id,
            "prior_artifact_id": prior_artifact,
            "completed": list(next_state.completed),
            "todo": list(next_state.todo),
            "verification": [v.name for v in next_state.verification],
        },
        "artifact_readback": {"checks": captured["check"]["checks"], "ok": captured["check"]["ok"]},
        "prepare": {
            "status": prepared.get("status"),
            "request_id": prepare_request_id,
            "content_contains_prior_artifact": bool(
                prior_artifact and prior_artifact in (prepared.get("content") or "")
            ),
            "content_contains_task_one": TASK_ONE in (prepared.get("content") or ""),
        },
        "process": process_meta("resume", state_file, out_dir),
        "requests": adapter.request_log,
        "assertions": {
            "prior_loaded": prior.task_id == saved["task_one"],
            "prior_state_matches_expected": bool(prior_comparison.get("ok")),
            "prior_artifact_known": bool(prior_artifact),
            "context_ready": prepared.get("status") == "ready",
            "context_contains_prior_artifact": bool(prior_artifact in (prepared.get("content") or "")),
            "next_artifact_created": bool(record["artifact_id"]),
            "artifact_readback_matches": bool(captured["check"]["ok"]),
        },
    }
    saved.update({
        "artifact_two": record["artifact_id"],
        "artifact_two_record": record,
        "expected_state_two": expected_two,
        "prior_artifact_checked": prior_artifact,
        "resumed_at": utc_now(),
    })
    write_json(state_file, saved)
    write_json(out_dir / f"{args.prefix}_resume.json", payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if all(payload["assertions"].values()) else 1


def cmd_verify(args: argparse.Namespace) -> int:
    state_file = Path(args.state_file)
    out_dir = Path(args.out_dir)
    saved = read_json(state_file)
    adapter = make_adapter(saved["scope_id"])
    second = adapter.load(saved["task_two"])
    if second is None:
        raise SystemExit("PowerContext did not return the second task state")
    artifact = adapter.get_artifact(saved["artifact_two"]) if saved.get("artifact_two") else {}
    expected_two = saved.get("expected_state_two")
    record_two = saved.get("artifact_two_record") or {}
    artifact_check = validate_artifact_readback(record_two, artifact)
    state_comparison = compare_task_state(expected_two, second)
    prepared = adapter.prepare_context("Verify reloaded M3 task state and next task context")
    assertions = state_assertions(
        expected_two,
        second,
        artifact_check,
        (expected_two or {}).get("context_snapshot") or {},
        saved.get("task_one", TASK_ONE),
        saved.get("prior_artifact_checked") or saved.get("artifact_one") or "",
    )
    apply_context_assertions(assertions, prepared)
    payload = {
        "mode": "verify",
        "scope_id": saved["scope_id"],
        "second_task": second.task_id,
        "second_artifact": saved.get("artifact_two"),
        "artifact_get": artifact,
        "artifact_checks": artifact_check.get("checks", {}),
        "artifact_check_details": artifact_check.get("details", {}),
        "expected_state": expected_two,
        "state_checks": state_comparison.get("checks", {}),
        "state_comparison": state_comparison,
        "prepare": {
            "status": prepared.get("status"),
            "request_id": adapter.request_log[-1].get("request_id") if adapter.request_log else None,
            "contains_task_one": TASK_ONE in (prepared.get("content") or ""),
            "contains_task_two": TASK_TWO in (prepared.get("content") or ""),
        },
        "loaded_state": normalise_task_state(second),
        "process": process_meta("verify", state_file, out_dir),
        "requests": adapter.request_log,
        "assertions": assertions,
    }
    write_json(out_dir / f"{args.prefix}_verify.json", payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if all(payload["assertions"].values()) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="M3 PowerContext state round trip")
    parser.add_argument("mode", choices=("init", "resume", "verify"))
    parser.add_argument("--state-file", default=str(DEFAULT_STATE))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--prefix", default="m3_pc")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.mode == "init":
        return cmd_init(args)
    if args.mode == "resume":
        return cmd_resume(args)
    return cmd_verify(args)


if __name__ == "__main__":
    raise SystemExit(main())