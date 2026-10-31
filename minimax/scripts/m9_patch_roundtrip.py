#!/usr/bin/env python3
"""M9: generate and verify the repository-path-correct real diff.

M8 found that the M7 patch used ``a/examples/...`` while the actual Git
worktree path is ``minimax/examples/...``.  Applying the M7 patch from the
``minimax/`` directory therefore still produced ``Skipped patch`` / zero files.
This script fixes the path root and verifies the result against a full copy of
the actual repository layout, not a synthetic one-file repository.

The historical ``evidence/m2c_metrics.diff`` is read-only.  The M7 patch and
result are also left untouched; this script writes a new
``evidence/m9_metrics_roundtrip.diff`` and
``evidence/m9_patch_roundtrip_result.json``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
ORIGINAL_DIFF = EVIDENCE / "m2c_metrics.diff"
M7_PATCH = EVIDENCE / "m7_metrics_roundtrip.diff"
PATCH = EVIDENCE / "m9_metrics_roundtrip.diff"
RESULT = EVIDENCE / "m9_patch_roundtrip_result.json"
TARGET_REL = "minimax/examples/target_project/src/metrics.mjs"
BEFORE_SHA = "23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9"
AFTER_SHA = "cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d"
BEFORE_BYTES = 7303
AFTER_BYTES = 10873
M7_PATCH_SHA = "417084b4f1a990ade73adf0a1bea350372bd5777e85a32747a1223a26369e079"

sys.path.insert(0, str(ROOT / "scripts"))
from evidence_guards import (  # noqa: E402
    _parse_hunks,
    sha256_text,
    validate_real_diff_file,
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.autocrlf=false", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _repo_root() -> Path:
    proc = _git(["rev-parse", "--show-toplevel"], ROOT)
    if proc.returncode != 0:
        raise SystemExit(f"git rev-parse --show-toplevel failed: {proc.stderr}")
    return Path(proc.stdout.strip()).resolve()


def _real_target_path(repo_root: Path) -> str:
    # The target is untracked in this delivery branch, so --others is the
    # authoritative path listing; tracked files are also accepted.
    for args in (
        ["ls-files", "--others", "--exclude-standard", "--", TARGET_REL],
        ["ls-files", "--", TARGET_REL],
    ):
        proc = _git(args, repo_root)
        lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        if proc.returncode == 0 and TARGET_REL in lines:
            return TARGET_REL
    raise SystemExit(f"git does not expose target path {TARGET_REL!r}")


def _rewrite_headers(diff_text: str) -> str:
    lines = diff_text.splitlines()
    out: list[str] = []
    for line in lines:
        if line.startswith("diff --git "):
            out.append(f"diff --git a/{TARGET_REL} b/{TARGET_REL}")
        elif line.startswith("--- "):
            out.append(f"--- a/{TARGET_REL}")
        elif line.startswith("+++ "):
            out.append(f"+++ b/{TARGET_REL}")
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def _reconstruct_before(target_text: str, diff_text: str) -> str:
    hunks, error = _parse_hunks(diff_text.splitlines())
    if error:
        raise SystemExit(f"cannot parse original diff hunks: {error}")
    target_lines = target_text.split("\n")
    before: list[str] = []
    cursor = 0
    for hunk in hunks:
        slice_start = int(hunk["new_start"]) - 1
        slice_end = slice_start + len(hunk["new_side"])
        if target_lines[slice_start:slice_end] != hunk["new_side"]:
            raise SystemExit(f"new side does not match target at {hunk['header_line']}")
        before.extend(target_lines[cursor:slice_start])
        before.extend(hunk["old_side"])
        cursor = slice_end
    before.extend(target_lines[cursor:])
    return "\n".join(before)


def _copy_repo(repo_root: Path) -> Path:
    """Copy the actual repository layout, excluding only non-source artifacts."""

    temp = Path(tempfile.mkdtemp(prefix="m9-real-layout-"))
    shutil.copytree(
        repo_root,
        temp,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(".git", ".venv-seekdb", ".data", "__pycache__", ".pytest_cache"),
    )
    return temp


def _apply_in_actual_layout(copy_root: Path, patch_rel: str, reverse: bool) -> dict[str, Any]:
    target = copy_root / TARGET_REL
    patch_file = copy_root / patch_rel
    init = _git(["init", "-q"], copy_root)
    if init.returncode != 0:
        return {"ok": False, "stage": "git init", "stderr": init.stderr}

    mode = ["--reverse"] if reverse else []
    check = _git(["apply", *mode, "--check", "--verbose", patch_rel], copy_root)
    stat = _git(["apply", *mode, "--stat", patch_rel], copy_root)
    numstat = _git(["apply", *mode, "--numstat", patch_rel], copy_root)
    combined = "\n".join(
        [check.stdout, check.stderr, stat.stdout, stat.stderr, numstat.stdout, numstat.stderr]
    )
    numstat_lines = [line for line in numstat.stdout.splitlines() if line.strip()]
    no_skip = "skipped patch" not in combined.lower()
    one_file = len(numstat_lines) == 1
    stat_lines = [line for line in stat.stdout.splitlines() if line.strip()]
    stat_one_file = any("1 file changed" in line for line in stat_lines)
    check_ok = check.returncode == 0 and no_skip and one_file and stat_one_file
    if not check_ok:
        return {
            "ok": False,
            "stage": "git apply check",
            "check_exit": check.returncode,
            "stat_exit": stat.returncode,
            "numstat_exit": numstat.returncode,
            "numstat": numstat.stdout,
            "stat": stat.stdout,
            "stdout": check.stdout,
            "stderr": check.stderr + stat.stderr + numstat.stderr,
            "no_skipped_patch": no_skip,
            "changed_files": len(numstat_lines),
            "stat_one_file": stat_one_file,
        }

    applied = _git(["apply", *mode, patch_rel], copy_root)
    if applied.returncode != 0:
        return {
            "ok": False,
            "stage": "git apply",
            "exit": applied.returncode,
            "stdout": applied.stdout,
            "stderr": applied.stderr,
        }

    actual = target.read_bytes()
    return {
        "ok": True,
        "stage": "applied",
        "mode": "reverse" if reverse else "forward",
        "check_exit": check.returncode,
        "stat_exit": stat.returncode,
        "numstat_exit": numstat.returncode,
        "numstat": numstat.stdout.strip(),
        "stat": stat.stdout.strip(),
        "changed_files": len(numstat_lines),
        "stat_one_file": stat_one_file,
        "no_skipped_patch": no_skip,
        "actual_bytes": len(actual),
        "actual_sha256": _sha256_bytes(actual),
        "actual_bytes_value": actual,
    }


def main() -> int:
    repo_root = _repo_root()
    real_target_rel = _real_target_path(repo_root)
    target = repo_root / real_target_rel
    if real_target_rel != TARGET_REL:
        raise SystemExit(f"unexpected real target path: {real_target_rel!r}")
    if not target.is_file():
        raise SystemExit(f"target file missing: {target}")

    original_bytes = ORIGINAL_DIFF.read_bytes()
    original_text = original_bytes.decode("utf-8-sig")
    target_bytes = target.read_bytes()
    target_text = target_bytes.decode("utf-8")
    before_text = _reconstruct_before(target_text, original_text)
    before_bytes = before_text.encode("utf-8")
    patch_text = _rewrite_headers(original_text)
    PATCH.write_text(patch_text, encoding="utf-8", newline="")

    original_guard = validate_real_diff_file(
        ORIGINAL_DIFF,
        target,
        expected_before_sha256=BEFORE_SHA,
        expected_after_sha256=AFTER_SHA,
        expected_before_bytes=BEFORE_BYTES,
    )
    patch_guard = validate_real_diff_file(
        PATCH,
        target,
        expected_before_sha256=BEFORE_SHA,
        expected_after_sha256=AFTER_SHA,
        expected_before_bytes=BEFORE_BYTES,
    )

    original_m7_bytes = M7_PATCH.read_bytes()
    m7_guard = _sha256_bytes(original_m7_bytes) == M7_PATCH_SHA

    copy_root = _copy_repo(repo_root)
    try:
        patch_rel = PATCH.relative_to(repo_root).as_posix()
        target_copy = copy_root / TARGET_REL
        copy_layout_ok = target_copy.is_file()
        if not copy_layout_ok:
            raise SystemExit(f"copied layout missing target: {target_copy}")
        # Seed the copy with the reconstructed before source, then apply the
        # repository-path patch inside the full copied repository layout.
        target_copy.write_bytes(before_bytes)
        copy_before = target_copy.read_bytes()
        forward = _apply_in_actual_layout(copy_root, patch_rel, reverse=False)
        forward_bytes = forward.pop("actual_bytes_value", b"")
        after_copy = target_copy.read_bytes() if forward.get("ok") else b""
        reverse = _apply_in_actual_layout(copy_root, patch_rel, reverse=True)
        restored_bytes = target_copy.read_bytes() if reverse.get("ok") else b""
    finally:
        shutil.rmtree(copy_root, ignore_errors=True)

    checks = {
        "original_diff_unchanged": _sha256_bytes(original_bytes)
        == "daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724",
        "original_guard_ok": bool(original_guard.get("ok")),
        "m7_patch_preserved": m7_guard,
        "real_repo_root_has_target": target.is_file(),
        "real_target_path_from_git": real_target_rel == TARGET_REL,
        "temp_copy_matches_real_layout": copy_layout_ok,
        "before_bytes": len(before_bytes) == BEFORE_BYTES,
        "before_sha256": _sha256_bytes(before_bytes) == BEFORE_SHA,
        "after_bytes": len(target_bytes) == AFTER_BYTES,
        "after_sha256": _sha256_bytes(target_bytes) == AFTER_SHA,
        "new_patch_written": PATCH.is_file(),
        "new_patch_guard_ok": bool(patch_guard.get("ok")),
        "new_patch_uses_repo_path": f"a/{TARGET_REL}" in patch_text
        and f"b/{TARGET_REL}" in patch_text,
        "forward_ok": bool(forward.get("ok")),
        "forward_check_exit_zero": forward.get("check_exit") == 0,
        "forward_changed_files_one": forward.get("changed_files") == 1,
        "forward_stat_one_file": bool(forward.get("stat_one_file")),
        "forward_no_skipped_patch": bool(forward.get("no_skipped_patch")),
        "forward_actual_matches_target": forward.get("actual_sha256") == AFTER_SHA,
        "forward_after_bytes": forward.get("actual_bytes") == AFTER_BYTES,
        "reverse_ok": bool(reverse.get("ok")),
        "reverse_check_exit_zero": reverse.get("check_exit") == 0,
        "reverse_changed_files_one": reverse.get("changed_files") == 1,
        "reverse_stat_one_file": bool(reverse.get("stat_one_file")),
        "reverse_no_skipped_patch": bool(reverse.get("no_skipped_patch")),
        "reverse_restored_source": reverse.get("actual_sha256") == BEFORE_SHA,
        "reverse_restored_bytes": reverse.get("actual_bytes") == BEFORE_BYTES,
        "copy_seeded_before": _sha256_bytes(copy_before) == BEFORE_SHA,
        "forward_wrote_copy": _sha256_bytes(after_copy) == AFTER_SHA,
        "reverse_restored_copy": _sha256_bytes(restored_bytes) == BEFORE_SHA,
    }
    result = {
        "ok": all(checks.values()),
        "checks": checks,
        "repo_root": str(repo_root),
        "target_rel": real_target_rel,
        "target_real_path": str(target),
        "original_diff": {
            "bytes": len(original_bytes),
            "sha256": _sha256_bytes(original_bytes),
            "guard_ok": bool(original_guard.get("ok")),
        },
        "new_patch": {
            "bytes": len(PATCH.read_bytes()),
            "sha256": _sha256_bytes(PATCH.read_bytes()),
            "guard_ok": bool(patch_guard.get("ok")),
        },
        "m7_patch": {"bytes": len(original_m7_bytes), "sha256": _sha256_bytes(original_m7_bytes)},
        "forward": {k: v for k, v in forward.items() if k != "actual_bytes_value"},
        "reverse": {k: v for k, v in reverse.items() if k != "actual_bytes_value"},
    }
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())