"""M3 acceptance verification.

Runs the complete local verification matrix, optional live PowerContext
round-trip, static/format/dependency checks, and writes a machine-readable
result.  Exit codes:
  0 = PASS
  1 = FAIL
  2 = PARTIAL / external dependency not verified
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import demo_lib as lib  # noqa: E402
from evidence_guards import summarize_minimax_session, validate_real_diff_file  # noqa: E402

EVIDENCE = ROOT / "evidence"
TARGET = ROOT / "examples" / "target_project"
EXPECTED = {
    "target": "cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d",
    "target_test": "094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45",
    "regression_test": "910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43",
    "v1": "1f9e2fe2d8019b655f2e696619b09a61ba2af8a50a422c644171295ec639fa0a",
    "v2": "25aed103375a1664d0f811906537681cb1f556a096009c33b27fe8a1a85630b6",
}
SESSION_ID = "mvs_2dca9aea83b6443cb0c3a8d72f2253ab"
EXPECTED_BEFORE_BYTES = 7303


@dataclass
class Check:
    name: str
    status: str
    detail: str
    data: dict[str, Any] = field(default_factory=dict)


class Recorder:
    def __init__(self) -> None:
        self.checks: list[Check] = []

    def add(self, name: str, status: str, detail: str, data: dict[str, Any] | None = None) -> None:
        self.checks.append(Check(name=name, status=status, detail=detail, data=data or {}))
        print(f"[{status}] {name}: {detail}", flush=True)

    def ok(self, name: str, condition: bool, detail: str, data: dict[str, Any] | None = None) -> bool:
        self.add(name, "PASS" if condition else "FAIL", detail, data)
        return condition

    def has_fail(self) -> bool:
        return any(c.status == "FAIL" for c in self.checks)

    def has_not_verified(self) -> bool:
        return any(c.status == "NOT VERIFIED" for c in self.checks)


def run(cmd: list[str], cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
    )


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def remove_tree(path: Path) -> None:
    """Best-effort cleanup; Windows can keep embedded SeekDB handles briefly."""

    for _ in range(5):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.2)


def test_environment(rec: Recorder) -> dict[str, Any]:
    def package_version(name: str) -> str:
        try:
            return importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            return "MISSING"

    data = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "node": "",
        "pylibseekdb": package_version("pylibseekdb"),
        "pymysql": package_version("PyMySQL"),
    }
    rec.ok("environment/python-3.12", sys.version_info[:2] == (3, 12), f"Python {data['python']}", data)
    node = run(["node", "--version"], ROOT)
    data["node"] = node.stdout.strip()
    try:
        node_major = int(data["node"].lstrip("v").split(".", 1)[0])
    except (ValueError, IndexError):
        node_major = 0
    rec.ok(
        "environment/node-version",
        node.returncode == 0 and data["node"].startswith("v") and node_major >= 20,
        f"{data['node']} (major {node_major}; require >= 20)",
        data,
    )
    expected_versions = {"pylibseekdb": "1.4.0.post2", "PyMySQL": "1.2.3"}
    try:
        import pylibseekdb  # noqa: F401
        import pymysql  # noqa: F401

        rec.ok(
            "dependency/imports",
            data["pylibseekdb"] == expected_versions["pylibseekdb"]
            and data["pymysql"] == expected_versions["PyMySQL"],
            f"pylibseekdb={data['pylibseekdb']}; PyMySQL={data['pymysql']}; imports ok",
            data,
        )
    except Exception as exc:
        rec.ok("dependency/imports", False, str(exc), data)
    pip = run([sys.executable, "-m", "pip", "check"], ROOT)
    rec.ok("dependency/pip-check", pip.returncode == 0, (pip.stdout or pip.stderr).strip()[:400])
    return data


def test_evidence(rec: Recorder) -> dict[str, Any]:
    required = [
        "M1_COMPLETION_REPORT.md",
        "M1_EXECUTION_LOG.md",
        "M2_SEEKDB_EVIDENCE.md",
        "M2_POWERCONTEXT_EVIDENCE.md",
        "M2_MINIMAX_CODE_SESSION.md",
        "M2_TEST_RESULTS.md",
        "M2_EXECUTION_LOG.md",
        "M2_COMPLETION_REPORT.md",
        "OFFICIAL_ACCEPTANCE_MATRIX.md",
        "m0/MINIMAX_M0_AUDIT_REPORT.md",
        "m0/MINIMAX_M0_INDEPENDENT_REVIEW.md",
        "minimax_session/messages.jsonl",
        "minimax_session/manifest.json",
        "minimax_session/m2c_session_summary.json",
        "minimax_session/m2c_prompt.txt",
        "m2c_metrics.diff",
        "m2c_red_baseline_session.txt",
        "m2c_minimax_test_output.txt",
        "m2c_test_integrity.json",
        "M3_OFFICIAL_EVIDENCE_AUDIT.md",
        "M3_EXECUTION_LOG.md",
        "M3_COMPLETION_REPORT.md",
        "FINAL_EVIDENCE_INDEX.md",
        "m3_repro/01-setup-console.txt",
        "m3_repro/02-run-demo-console.txt",
        "m3_repro/03-verify-all-console.txt",
        "m3_repro/04-clean-tree-partial.json",
        "m3_repro/m3_acceptance_result.json",
        "m3_repro/powercontext/m3_pc_verify.json",
    ]
    missing = [name for name in required if not (EVIDENCE / name).is_file()]
    rec.ok("evidence/required-files", not missing, "all required files present" if not missing else f"missing: {missing}")

    manifest = json.loads((EVIDENCE / "minimax_session/manifest.json").read_text(encoding="utf-8"))
    summary = json.loads((EVIDENCE / "minimax_session/m2c_session_summary.json").read_text(encoding="utf-8"))
    messages = (EVIDENCE / "minimax_session/messages.jsonl").read_text(encoding="utf-8").splitlines()
    rec.ok("evidence/minimax-session-id", manifest.get("sessionId") == SESSION_ID, str(manifest.get("sessionId")))
    rec.ok(
        "evidence/minimax-model",
        "MiniMax-M3.1-Flash" in (summary.get("models") or []) and "minimax" in (summary.get("providers") or []),
        f"models={summary.get('models')} providers={summary.get('providers')}",
    )
    rec.ok("evidence/minimax-messages", len(messages) == 45 and "MiniMax-M3.1-Flash" in "\n".join(messages), f"{len(messages)} messages")
    try:
        tool_summary = summarize_minimax_session(EVIDENCE / "minimax_session/messages.jsonl")
        tool_ok = (
            tool_summary["messages"] == 45
            and tool_summary["assistant_tool_turns"] == 18
            and tool_summary["tool_call_parts"] == 25
            and tool_summary["by_name"] == {"bash": 15, "edit": 3, "glob": 1, "read": 5, "write": 1}
            and tool_summary["target_edits"] == 2
            and tool_summary["temporary_edits"] == 1
        )
        rec.ok(
            "evidence/minimax-tool-calls",
            tool_ok,
            f"{tool_summary['messages']} messages; {tool_summary['assistant_tool_turns']} tool turns; "
            f"{tool_summary['tool_call_parts']} parts; {tool_summary['by_name']}; "
            f"edits target={tool_summary['target_edits']} temporary={tool_summary['temporary_edits']}",
            tool_summary,
        )
    except (OSError, ValueError) as exc:
        rec.add("evidence/minimax-tool-calls", "FAIL", f"raw session parse failed: {exc}")
    prompt = (EVIDENCE / "minimax_session/m2c_prompt.txt").read_text(encoding="utf-8")
    rec.ok("evidence/minimax-task-input", "src/metrics.mjs" in prompt and "m3-task" not in prompt, f"{len(prompt)} chars")

    hashes = {
        "metrics.mjs": sha256_file(TARGET / "src/metrics.mjs"),
        "forecast-cost.test.mjs": sha256_file(TARGET / "tests/forecast-cost.test.mjs"),
        "metrics.test.mjs": sha256_file(TARGET / "tests/metrics.test.mjs"),
        "spec-v1": sha256_file(ROOT / "specs/v1/forecast-cost.md"),
        "spec-v2": sha256_file(ROOT / "specs/v2/forecast-cost.md"),
    }
    rec.ok("evidence/target-hash", hashes["metrics.mjs"] == EXPECTED["target"], hashes["metrics.mjs"])
    rec.ok("evidence/target-test-hash", hashes["forecast-cost.test.mjs"] == EXPECTED["target_test"], hashes["forecast-cost.test.mjs"])
    rec.ok("evidence/regression-test-hash", hashes["metrics.test.mjs"] == EXPECTED["regression_test"], hashes["metrics.test.mjs"])
    rec.ok("evidence/spec-hashes", hashes["spec-v1"] == EXPECTED["v1"] and hashes["spec-v2"] == EXPECTED["v2"], "v1/v2 hashes match")

    integrity = json.loads((EVIDENCE / "m2c_test_integrity.json").read_text(encoding="utf-8"))
    scan = integrity.get("scan") or {}
    weak = {
        section: sum(
            int(entry.get(key, 0))
            for entry in scan.values()
            for key in (
                "test_or_describe_skip",
                "test_or_describe_only",
                "todo",
                "assert_ok_true",
                "assert_equal_true_true",
            )
        )
        for section in ("all",)
    }
    rec.ok(
        "evidence/no-test-weakening",
        weak["all"] == 0 and all(int(entry.get("assert_calls", 0)) > 0 for entry in scan.values()),
        f"weak markers={weak['all']}; files={list(scan)}",
    )

    red = (EVIDENCE / "m2c_red_baseline_session.txt").read_text(encoding="utf-8")
    green = (EVIDENCE / "m2c_minimax_test_output.txt").read_text(encoding="utf-8")
    rec.ok("evidence/red-baseline", "fail 6" in red and "EXITCODE=1" in red, "6 failed / exit 1")
    rec.ok("evidence/green-result", "pass 10" in green and "EXITCODE=0" in green, "10 passed / exit 0")
    diff_path = EVIDENCE / "m2c_metrics.diff"
    diff_result = validate_real_diff_file(
        diff_path,
        TARGET / "src/metrics.mjs",
        expected_before_sha256=str(summary.get("code_before_sha256") or ""),
        expected_after_sha256=str(summary.get("code_after_sha256") or ""),
        expected_before_bytes=EXPECTED_BEFORE_BYTES,
    )
    rec.ok(
        "evidence/real-diff",
        bool(diff_result.get("ok")),
        f"{diff_result.get('details', {}).get('diff_bytes', 0)} bytes; "
        f"checks={diff_result.get('checks', {})}",
        diff_result.get("details", {}),
    )

    completion = (EVIDENCE / "M2_COMPLETION_REPORT.md").read_text(encoding="utf-8")
    matrix = (EVIDENCE / "OFFICIAL_ACCEPTANCE_MATRIX.md").read_text(encoding="utf-8")
    rec.ok(
        "evidence/m2-pass-verdict",
        "6 PASS / 0 PARTIAL / 0 FAIL / 0 NOT VERIFIED" in completion
        and "Final M2 verdict" in matrix
        and "**PASS**" in matrix,
        "M2 report and six-item matrix present",
    )
    repro = json.loads((EVIDENCE / "m3_repro/m3_acceptance_result.json").read_text(encoding="utf-8"))
    repro_checks = repro.get("checks") or []
    rec.ok(
        "evidence/m3-repro-verdict",
        repro.get("overall") == "PASS"
        and repro.get("exit_code") == 0
        and bool(repro_checks)
        and all(check.get("status") == "PASS" for check in repro_checks),
        f"isolated repro overall={repro.get('overall')} checks={len(repro_checks)}",
    )
    return {"hashes": hashes, "session_id": manifest.get("sessionId"), "messages": len(messages)}


def test_demo(rec: Recorder) -> dict[str, Any]:
    data_dir = ROOT / ".data"
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="m3-verify-", dir=str(data_dir)))
    store = None
    try:
        store = lib.open_store(tmp / "seekdb", lib.DEMO_DATABASE)
        payload = lib.demo_sequence(store)
        assertions = payload["assertions"]
        rec.ok("seekdb/v1-v2-demo", all(assertions.values()), json.dumps(assertions, ensure_ascii=False))
        rec.ok(
            "seekdb/v2-only-retrieval",
            bool(payload["v2_retrieval"]) and sorted({r["version"] for r in payload["v2_retrieval"]}) == [2],
            f"{len(payload['v2_retrieval'])} rows",
        )
        rec.ok(
            "context/v2-bundle",
            payload["v2_context"]["spec_version"] == 2
            and bool(payload["v2_context"]["code"])
            and bool(payload["v2_context"]["tests"]),
            "v2 + code + tests",
        )
        rec.ok(
            "seekdb/actual-query",
            all("distance" in row and row["distance"] is not None for row in payload["v2_retrieval"]),
            f"distances={[round(r['distance'], 6) for r in payload['v2_retrieval']]}",
        )
        data = {
            "db_version": payload["final_status"]["database_version"],
            "active_version": payload["final_status"]["active_version"],
            "chunk_count": payload["final_status"]["spec_chunk_count"],
            "trace_count": payload["final_status"]["trace_count"],
            "v1_rows": len(payload["v1_retrieval"]),
            "v2_rows": len(payload["v2_retrieval"]),
        }
        return data
    finally:
        if store is not None:
            store.close()
        remove_tree(tmp)


def run_python_tests(rec: Recorder) -> dict[str, Any]:
    proc = run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-v"], ROOT, 120)
    output = (proc.stdout or "") + (proc.stderr or "")
    rec.ok("tests/python-unit", proc.returncode == 0 and "OK" in output, f"exit {proc.returncode}; {output.strip().splitlines()[-1] if output.strip() else 'no output'}")
    return {"exit": proc.returncode, "tail": output.strip().splitlines()[-8:]}


def run_node_tests(rec: Recorder) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for name, args, expected_pass in (
        ("full", ["--test"], 10),
        ("target", ["--test", "tests/forecast-cost.test.mjs"], 6),
        ("regression", ["--test", "tests/metrics.test.mjs"], 4),
    ):
        proc = run(["node", *args], TARGET, 120)
        output = (proc.stdout or "") + (proc.stderr or "")
        match = re.search(r"ℹ pass (\d+)", output)
        fail = re.search(r"ℹ fail (\d+)", output)
        passed = int(match.group(1)) if match else -1
        failed = int(fail.group(1)) if fail else -1
        ok = proc.returncode == 0 and passed == expected_pass and failed == 0
        rec.ok(f"tests/node-{name}", ok, f"exit {proc.returncode}; pass {passed}; fail {failed}")
        results[name] = {"exit": proc.returncode, "pass": passed, "fail": failed}
    return results


def static_and_format(rec: Recorder) -> dict[str, Any]:
    target_files = [TARGET / "src/metrics.mjs", TARGET / "tests/forecast-cost.test.mjs", TARGET / "tests/metrics.test.mjs"]
    text = "\n".join(path.read_text(encoding="utf-8") for path in target_files)
    patterns = {
        "skip": r"\b(?:test|it|describe)\.skip\s*\(",
        "only": r"\b(?:test|it|describe)\.only\s*\(",
        "todo": r"\b(?:test|it|describe)\.todo\s*\(",
        "assert_ok_true": r"assert\.ok\s*\(\s*true\b",
        "assert_true_true": r"assert\.(?:equal|strictEqual)\s*\(\s*true\s*,\s*true\b",
    }
    counts = {name: len(re.findall(pattern, text)) for name, pattern in patterns.items()}
    rec.ok("static/no-weakened-tests", all(v == 0 for v in counts.values()), json.dumps(counts))
    node_checks = []
    for path in target_files:
        proc = run(["node", "--check", str(path)], TARGET)
        node_checks.append((path.name, proc.returncode == 0, (proc.stderr or "").strip()[:200]))
    rec.ok("format/node-syntax", all(ok for _, ok, _ in node_checks), "; ".join(f"{n}:{'ok' if ok else err}" for n, ok, err in node_checks))
    py = run([sys.executable, "-B", "-m", "compileall", "-q", "context_module", "scripts", "tests"], ROOT, 120)
    rec.ok("format/python-compile", py.returncode == 0, (py.stdout or py.stderr).strip()[:400] or "compileall ok")
    utf8 = []
    for path in [ROOT / "README.md", ROOT / "requirements.lock", *sorted((ROOT / "scripts").glob("*.py"))]:
        if path.is_file():
            try:
                path.read_text(encoding="utf-8")
                utf8.append(True)
            except UnicodeDecodeError:
                utf8.append(False)
    rec.ok("format/utf8", all(utf8), f"{sum(utf8)}/{len(utf8)} UTF-8 files")
    return {"static_counts": counts, "node_checks": node_checks, "python_compile": py.returncode}


def powercontext_check(rec: Recorder, require: bool) -> dict[str, Any]:
    token = os.environ.get("POWERCONTEXT_ACCESS_TOKEN", "")
    base = os.environ.get("POWERCONTEXT_BASE_URL", "")
    if not token or not base:
        detail = "POWERCONTEXT_BASE_URL/ACCESS_TOKEN not configured; live state reuse NOT VERIFIED"
        rec.add("powercontext/live-roundtrip", "FAIL" if require else "NOT VERIFIED", detail)
        return {"configured": False, "status": "FAIL" if require else "NOT VERIFIED"}
    data_dir = ROOT / ".data"
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="m3-pc-verify-", dir=str(data_dir)))
    state = tmp / "state.json"
    out = tmp / "out"
    results = {}
    try:
        for mode in ("init", "resume", "verify"):
            proc = run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "scripts/m3_powercontext_roundtrip.py"),
                    mode,
                    "--state-file",
                    str(state),
                    "--out-dir",
                    str(out),
                ],
                ROOT,
                120,
            )
            results[mode] = proc.returncode
            rec.ok(
                f"powercontext/{mode}",
                proc.returncode == 0,
                f"exit {proc.returncode}",
                {"tail": ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()[-4:]},
            )
        verify = json.loads((out / "m3_pc_verify.json").read_text(encoding="utf-8"))
        assertions = verify.get("assertions", {})
        rec.ok("powercontext/state-reused", all(assertions.values()), json.dumps(assertions, ensure_ascii=False))
        return {"configured": True, "state_file": str(state), "assertions": assertions, "exits": results}
    finally:
        remove_tree(tmp)


def build_matrix(rec: Recorder, *, pc_status: str, demo: dict[str, Any], tests: dict[str, Any]) -> list[dict[str, Any]]:
    def status(name: str) -> str:
        for check in rec.checks:
            if check.name == name:
                return check.status
        return "NOT VERIFIED"

    run_pass = all(
        status(name) == "PASS"
        for name in ("environment/python-3.12", "environment/node-version", "seekdb/v1-v2-demo", "tests/python-unit")
    )
    minimax_ok = all(
        status(name) == "PASS"
        for name in (
            "evidence/minimax-session-id",
            "evidence/minimax-model",
            "evidence/minimax-messages",
            "evidence/minimax-tool-calls",
            "evidence/real-diff",
            "evidence/red-baseline",
            "evidence/green-result",
        )
    )
    code_ok = all(
        status(name) == "PASS"
        for name in ("tests/node-full", "tests/node-target", "tests/node-regression")
    )
    return [
        {"id": 1, "name": "能够运行", "status": "PASS" if run_pass and demo else "FAIL", "evidence": "scripts/setup.ps1 + demo_cli.py + tests"},
        {"id": 2, "name": "MiniMax 实际参与", "status": "PASS" if minimax_ok else "FAIL", "evidence": "evidence/minimax_session + M2_MINIMAX_CODE_SESSION.md"},
        {"id": 3, "name": "上下文正确", "status": status("context/v2-bundle"), "evidence": "context/v2-bundle + m2c_context_bundle.json"},
        {"id": 4, "name": "数据库实际参与", "status": status("seekdb/actual-query"), "evidence": "real SeekDB distance query + traces"},
        {"id": 5, "name": "状态能够复用", "status": pc_status, "evidence": "M3 PowerContext 3-process round trip"},
        {"id": 6, "name": "代码修改有效", "status": "PASS" if code_ok and tests.get("full", {}).get("pass") == 10 and tests.get("target", {}).get("pass") == 6 and tests.get("regression", {}).get("pass") == 4 else "FAIL", "evidence": "target + regression tests and M2 red baseline"},
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M3 complete acceptance verification")
    parser.add_argument("--output", default=str(EVIDENCE / "m3_acceptance_result.json"))
    parser.add_argument("--require-powercontext", action="store_true")
    args = parser.parse_args(argv)

    rec = Recorder()
    print("=== M3 verification ===", flush=True)
    env = test_environment(rec)
    evidence = test_evidence(rec)
    demo = test_demo(rec)
    python_tests = run_python_tests(rec)
    node_tests = run_node_tests(rec)
    static = static_and_format(rec)
    pc = powercontext_check(rec, args.require_powercontext)
    pc_status = "PASS" if pc.get("assertions") and all(pc["assertions"].values()) else ("FAIL" if args.require_powercontext else "NOT VERIFIED")
    matrix = build_matrix(rec, pc_status=pc_status, demo=demo, tests=node_tests)

    statuses = [item["status"] for item in matrix]
    if any(item == "FAIL" for item in statuses) or rec.has_fail():
        overall = "FAIL"
        exit_code = 1
    elif any(item in {"PARTIAL", "NOT VERIFIED"} for item in statuses) or rec.has_not_verified():
        overall = "PARTIAL"
        exit_code = 2
    else:
        overall = "PASS"
        exit_code = 0

    payload = {
        "schema": "minimax.m3.acceptance.v1",
        "generated_at": lib.utc_now(),
        "git_head": lib.git_head(),
        "python": env,
        "evidence": evidence,
        "demo": demo,
        "tests": {"python": python_tests, "node": node_tests},
        "static": static,
        "powercontext": pc,
        "matrix": matrix,
        "checks": [c.__dict__ for c in rec.checks],
        "overall": overall,
        "exit_code": exit_code,
        "notes": [
            "M2 evidence is historical; this run re-executes the current tree.",
            "PowerContext is an external service; it is never started by this script.",
            "PASS requires all six matrix items PASS; unconfigured PowerContext yields PARTIAL.",
        ],
    }
    lib.write_json(Path(args.output), payload)
    print(f"OVERALL={overall} EXIT={exit_code}")
    print(f"RESULT={args.output}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())