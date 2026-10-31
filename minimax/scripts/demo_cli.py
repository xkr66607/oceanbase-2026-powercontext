"""M3 demo CLI over the frozen M2 SeekDB and PowerContext adapters.

Examples::

    python scripts/demo_cli.py init --db .data/seekdb_m3
    python scripts/demo_cli.py context --db .data/seekdb_m3 --spec-version 1
    python scripts/demo_cli.py upgrade --db .data/seekdb_m3
    python scripts/demo_cli.py context --db .data/seekdb_m3 --spec-version 2

The ``demo`` command performs the whole local sequence and writes a JSON
transcript.  PowerContext is never started from this script; the
``--state powercontext`` context mode requires an already-running server.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import demo_lib as lib  # noqa: E402


def _open(args: argparse.Namespace):
    db_path = lib.path_from_cli(args.db)
    if args.reset:
        lib.assert_safe_demo_path(db_path, reset=True)
        if db_path.exists():
            shutil.rmtree(db_path)
    return lib.open_store(db_path, database=args.database)


def _write(args: argparse.Namespace, payload: Any) -> None:
    if args.json_out:
        lib.write_json(lib.path_from_cli(args.json_out), payload)


def _print(payload: Any) -> None:
    print(json.dumps(lib.jsonable(payload), ensure_ascii=False, indent=2))


def cmd_init(args: argparse.Namespace) -> int:
    store = _open(args)
    try:
        init = lib.ensure_v1(store)
        evidence = lib.seed_engineering_evidence(store)
        current = lib.status(store)
        payload = {
            "command": "init",
            "db_path": store.path,
            "database": store.database,
            "init": init,
            "evidence": evidence,
            "status": current,
            "assertions": {
                "active_version_present": current["active_version"] in (1, 2),
                "v1_available": any(version["version"] == 1 for version in current["versions"]),
                "code_evidence_present": current["evidence_count"] >= 3,
            },
        }
        _write(args, payload)
        _print(payload)
        return 0 if all(payload["assertions"].values()) else 1
    finally:
        store.close()


def cmd_upgrade(args: argparse.Namespace) -> int:
    store = _open(args)
    try:
        lib.seed_engineering_evidence(store)
        up = lib.ensure_v2(store)
        rows = lib.retrieval_rows(store, 2, "PARTIAL incomplete coverage value null lowerBound planned calls")
        store.record_trace(
            "m3-v2-retrieval",
            "spec_retrieval",
            "PARTIAL incomplete coverage value null lowerBound planned calls",
            "",
            rows,
        )
        current = lib.status(store)
        payload = {
            "command": "upgrade",
            "db_path": store.path,
            "upgrade": up,
            "retrieval": rows,
            "status": current,
            "assertions": {
                "active_is_v2": current["active_version"] == 2,
                "returned_versions_are_v2_only": bool(rows) and sorted({row["version"] for row in rows}) == [2],
                "v1_superseded": any(
                    version["version"] == 1 and version["status"] == "superseded"
                    for version in current["versions"]
                ),
            },
        }
        _write(args, payload)
        _print(payload)
        return 0 if all(payload["assertions"].values()) else 1
    finally:
        store.close()


def _powercontext_adapter(scope_id: str):
    from context_module.adapters.powercontext.adapter import PowerContextAdapter

    base = os.environ.get("POWERCONTEXT_BASE_URL", "http://127.0.0.1:18000")
    token = os.environ.get("POWERCONTEXT_ACCESS_TOKEN", "")
    if not token:
        raise SystemExit("POWERCONTEXT_ACCESS_TOKEN is required for --state powercontext")
    if not scope_id:
        raise SystemExit("--scope-id is required for --state powercontext")
    return PowerContextAdapter(base_url=base, access_token=token, scope_id=scope_id)


def cmd_context(args: argparse.Namespace) -> int:
    store = _open(args)
    try:
        lib.ensure_v1(store)
        lib.seed_engineering_evidence(store)
        if args.state == "powercontext":
            tasks = _powercontext_adapter(args.scope_id)
        else:
            from context_module.adapters.powercontext.in_memory import InMemoryTaskStateStore
            from context_module.core.models import TaskState, Verification

            tasks = InMemoryTaskStateStore()
            tasks.save(
                TaskState(
                    task_id=args.task_id,
                    objective="Implement forecastCost from the selected specification version",
                    spec_source_id=lib.SPEC_SOURCE_ID,
                    spec_version=args.spec_version,
                    completed=("Engineering evidence indexed in SeekDB",),
                    todo=("Inspect the active spec", "Implement forecastCost", "Run tests"),
                    verification=(
                        Verification(
                            name="selected spec version",
                            status="PASS",
                            command="scripts/demo_cli.py context",
                            output_excerpt=f"selected_version={args.spec_version}",
                            recorded_at=lib.utc_now(),
                        ),
                    ),
                )
            )
        response = lib.build_context(
            store,
            tasks,
            task_id=args.task_id,
            task=args.task,
            spec_version=args.spec_version,
        ).__dict__
        preview = lib.preview_response(response)
        payload = {
            "command": "context",
            "state_backend": args.state,
            "scope_id": args.scope_id if args.state == "powercontext" else "",
            "db_path": store.path,
            "request": {
                "task_id": args.task_id,
                "task": args.task,
                "spec_source_id": lib.SPEC_SOURCE_ID,
                "spec_version": args.spec_version,
            },
            "response": preview,
            "assertions": {
                "selected_version_matches": response["spec_version"] == args.spec_version,
                "spec_present": bool(response["specs"]),
                "code_present": bool(response["code"]),
                "test_present": bool(response["tests"]),
                "state_loaded": bool(response["trace"].get("task_state_loaded")),
            },
        }
        _write(args, payload)
        if args.full_out:
            lib.write_json(lib.path_from_cli(args.full_out), response)
        _print(payload)
        return 0 if all(payload["assertions"].values()) else 1
    finally:
        store.close()


def cmd_demo(args: argparse.Namespace) -> int:
    store = _open(args)
    try:
        payload = lib.demo_sequence(store)
        payload["command"] = "demo"
        _write(args, payload)
        _print(
            {
                "command": "demo",
                "db_path": payload["db_path"],
                "assertions": payload["assertions"],
                "final_status": payload["final_status"],
                "v1_context": lib.preview_response(payload["v1_context"]),
                "v2_context": lib.preview_response(payload["v2_context"]),
            }
        )
        ok = all(payload["assertions"].values())
        print(f"DEMO {'PASS' if ok else 'FAIL'}")
        return 0 if ok else 1
    finally:
        store.close()


def cmd_status(args: argparse.Namespace) -> int:
    store = _open(args)
    try:
        payload = {"command": "status", "status": lib.status(store)}
        _write(args, payload)
        _print(payload)
        return 0
    finally:
        store.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MiniMax M3 local demo CLI")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=str(lib.DEFAULT_DB), help="isolated SeekDB data directory")
    common.add_argument("--database", default=lib.DEMO_DATABASE)
    common.add_argument("--json-out", default="", help="optional JSON transcript path")
    common.add_argument("--reset", action="store_true", help="remove this demo DB before opening it")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", parents=[common], help="create/ensure SeekDB + v1 + evidence")
    sub.add_parser("upgrade", parents=[common], help="activate v2 and query it")
    sub.add_parser("demo", parents=[common], help="run the complete local v1->v2 sequence")
    sub.add_parser("status", parents=[common], help="print current SeekDB status")

    ctx = sub.add_parser("context", parents=[common], help="assemble one context bundle")
    ctx.add_argument("--state", choices=("local", "powercontext"), default="local")
    ctx.add_argument("--scope-id", default="")
    ctx.add_argument("--task-id", default=lib.DEFAULT_DEMO_TASK)
    ctx.add_argument("--task", default="Implement forecastCost for planned calls")
    ctx.add_argument("--spec-version", type=int, required=True)
    ctx.add_argument("--full-out", default="", help="write the full context JSON here")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    commands = {
        "init": cmd_init,
        "upgrade": cmd_upgrade,
        "context": cmd_context,
        "demo": cmd_demo,
        "status": cmd_status,
    }
    return commands[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())