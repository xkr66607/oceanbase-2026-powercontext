#!/usr/bin/env python3
"""M7 layer E1: three independent OS processes against a mock HTTP service.

The three clients are real ``python.exe`` child processes (init, resume, verify)
using the existing M3 round-trip script.  They communicate only through HTTP
and a state file.  The mock service is another process and stores its data in a
file as well; no Python object is shared between the three clients.

This is deliberately named E1.  It is a CLI/protocol integration test.  It is
not a real PowerContext API test; E2 stays NOT VERIFIED unless a real token and
service are supplied.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
TOKEN = "m7-e1-test-token"
TASK_ONE = "m3-task-001"
TASK_TWO = "m3-task-002"


def _wait_for_port(port_file: Path, process: subprocess.Popen[Any], timeout: float = 15.0) -> int:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_file.is_file():
            try:
                return int(port_file.read_text(encoding="utf-8").strip())
            except (OSError, ValueError):
                pass
        if process.poll() is not None:
            raise RuntimeError(f"mock server exited early with code {process.returncode}")
        time.sleep(0.05)
    raise RuntimeError("mock server did not write its port file")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _run_client(
    mode: str,
    base_url: str,
    state_file: Path,
    out_dir: Path,
    prefix: str,
    env: dict[str, str],
) -> dict[str, Any]:
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(SCRIPTS / "m3_powercontext_roundtrip.py"),
            mode,
            "--state-file",
            str(state_file),
            "--out-dir",
            str(out_dir),
            "--prefix",
            prefix,
        ],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    out_path = out_dir / f"{prefix}_{mode}.json"
    payload: dict[str, Any] | None = None
    if out_path.is_file():
        try:
            payload = _read_json(out_path)
        except (OSError, json.JSONDecodeError):
            payload = None
    return {
        "mode": mode,
        "exit_code": proc.returncode,
        "stdout_tail": proc.stdout[-4000:],
        "stderr_tail": proc.stderr[-4000:],
        "payload": payload,
    }


def run() -> dict[str, Any]:
    checks: dict[str, bool] = {}
    clients: list[dict[str, Any]] = []
    server: subprocess.Popen[Any] | None = None
    log_handle = None
    temp_dir: Path | None = None
    try:
        temp_dir = Path(tempfile.mkdtemp(prefix="m7-e1-"))
        state_file = temp_dir / "state.json"
        out_dir = temp_dir / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        store_file = temp_dir / "mock_store.json"
        port_file = temp_dir / "port.txt"
        log_path = temp_dir / "mock_server.log"
        log_handle = log_path.open("w", encoding="utf-8")
        server = subprocess.Popen(
            [
                sys.executable,
                "-B",
                str(SCRIPTS / "m7_mock_powercontext.py"),
                "--store",
                str(store_file),
                "--port-file",
                str(port_file),
                "--token",
                TOKEN,
            ],
            cwd=str(ROOT),
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            env=os.environ.copy(),
        )
        port = _wait_for_port(port_file, server)
        base_url = f"http://127.0.0.1:{port}"
        env = os.environ.copy()
        env.update(
            {
                "POWERCONTEXT_BASE_URL": base_url,
                "POWERCONTEXT_ACCESS_TOKEN": TOKEN,
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONIOENCODING": "utf-8",
            }
        )
        for mode in ("init", "resume", "verify"):
            clients.append(_run_client(mode, base_url, state_file, out_dir, "m7_e1", env))

        init = clients[0].get("payload") or {}
        resume = clients[1].get("payload") or {}
        verify = clients[2].get("payload") or {}
        pids = [
            int((client.get("payload") or {}).get("process", {}).get("pid") or 0)
            for client in clients
        ]
        state = _read_json(state_file) if state_file.is_file() else {}
        store = _read_json(store_file) if store_file.is_file() else {}

        checks.update(
            {
                "server_started": bool(port),
                "init_exit_zero": clients[0]["exit_code"] == 0,
                "resume_exit_zero": clients[1]["exit_code"] == 0,
                "verify_exit_zero": clients[2]["exit_code"] == 0,
                "all_init_assertions": bool(init.get("assertions"))
                and all(init["assertions"].values()),
                "all_resume_assertions": bool(resume.get("assertions"))
                and all(resume["assertions"].values()),
                "all_verify_assertions": bool(verify.get("assertions"))
                and all(verify["assertions"].values()),
                "three_separate_os_processes": len(set(pids)) == 3 and 0 not in pids,
                "three_modes": [c["mode"] for c in clients] == ["init", "resume", "verify"],
                "state_file_exists": state_file.is_file(),
                "state_has_two_artifacts": bool(state.get("artifact_one"))
                and bool(state.get("artifact_two")),
                "artifact_ids_persisted": bool(state.get("artifact_one_record"))
                and bool(state.get("artifact_two_record")),
                "init_scope_and_artifact": bool(init.get("scope"))
                and bool(init.get("artifact_id")),
                "resume_loaded_prior_task": resume.get("prior_task") == TASK_ONE,
                "resume_loaded_prior_artifact": resume.get("prior_artifact_id")
                == init.get("artifact_id"),
                "resume_prior_state_matches": bool(
                    (resume.get("prior_state_comparison") or {}).get("ok")
                ),
                "resume_context_used_prior_state": bool(
                    (resume.get("prepare") or {}).get("content_contains_prior_artifact")
                ),
                "verify_loaded_second_task": verify.get("second_task") == TASK_TWO,
                "verify_state_checks_all_true": bool(verify.get("state_checks"))
                and all(verify["state_checks"].values()),
                "verify_artifact_checks_all_true": bool(verify.get("artifact_checks"))
                and all(verify["artifact_checks"].values()),
                "second_state_context_points_to_first": (
                    (verify.get("loaded_state") or {}).get("context_snapshot", {}).get(
                        "prior_task_id"
                    )
                    == TASK_ONE
                    and (verify.get("loaded_state") or {}).get("context_snapshot", {}).get(
                        "prior_artifact_id"
                    )
                    == init.get("artifact_id")
                ),
                "second_state_completed_prior_work": "Reloaded prior state in a new Python process"
                in ((verify.get("loaded_state") or {}).get("completed") or []),
                "verify_references_second_artifact": verify.get("second_artifact")
                == state.get("artifact_two"),
                "verify_context_contains_both_tasks": bool(
                    (verify.get("prepare") or {}).get("contains_task_one")
                )
                and bool((verify.get("prepare") or {}).get("contains_task_two")),
                "mock_store_has_two_artifacts": len(store.get("artifacts") or {}) >= 2,
            }
        )
        # A compact record of each process's stdout/stderr tail is useful when
        # a failure is caused by a protocol mismatch.
        return {
            "ok": all(checks.values()),
            "layer": "E1",
            "label": "CLI/protocol integration test with mock HTTP service",
            "mock_http_service": True,
            "real_powercontext_api": False,
            "e2_verified": False,
            "checks": checks,
            "metadata": {
                "service_kind": "mock",
                "mock_service_not_real_powercontext": True,
                "e2_required_for_real_service": True,
            },
            "pids": pids,
            "scope_id": init.get("scope", {}).get("scope_id"),
            "artifact_one": init.get("artifact_id"),
            "artifact_two": state.get("artifact_two"),
            "state": {
                "task_one": state.get("task_one"),
                "task_two": state.get("task_two"),
                "artifact_one": state.get("artifact_one"),
                "artifact_two": state.get("artifact_two"),
            },
            "clients": [
                {
                    "mode": c["mode"],
                    "exit_code": c["exit_code"],
                    "process": (c.get("payload") or {}).get("process", {}),
                    "assertions": (c.get("payload") or {}).get("assertions", {}),
                    "stdout_tail": c["stdout_tail"],
                    "stderr_tail": c["stderr_tail"],
                }
                for c in clients
            ],
            "server_log_tail": log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
            if log_path.is_file()
            else "",
        }
    except Exception as exc:  # noqa: BLE001 - returned as evidence, never hidden
        return {
            "ok": False,
            "layer": "E1",
            "label": "CLI/protocol integration test with mock HTTP service",
            "mock_http_service": True,
            "real_powercontext_api": False,
            "e2_verified": False,
            "checks": checks,
            "metadata": {
                "service_kind": "mock",
                "mock_service_not_real_powercontext": True,
                "e2_required_for_real_service": True,
            },
            "error": f"{type(exc).__name__}: {exc}",
            "pids": [
                int((client.get("payload") or {}).get("process", {}).get("pid") or 0)
                for client in clients
            ],
            "clients": [
                {
                    "mode": c["mode"],
                    "exit_code": c["exit_code"],
                    "stdout_tail": c["stdout_tail"],
                    "stderr_tail": c["stderr_tail"],
                }
                for c in clients
            ],
        }
    finally:
        if server is not None:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
        if log_handle is not None:
            log_handle.close()
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run M7 E1 three-process mock test")
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    result = run()
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())