#!/usr/bin/env python3
"""Generate and independently verify the M7 real-diff round-trip.

The historical ``evidence/m2c_metrics.diff`` is intentionally kept unchanged.
It uses absolute, quoted Windows paths (``a/D:\\...`` / ``b/D:\\...``), so
``git apply`` with the default ``-p1`` treats the result as a path outside the
worktree and silently skips it.  This script generates a new patch with
repository-relative paths from the same hunk body, then proves:

* the reconstructed before source has the historical SHA256 and byte count;
* the current target has the expected after SHA256 and byte count;
* ``git apply`` changes exactly one file, with no "Skipped patch" output;
* a copy of the forward-modified file can reverse-apply the patch back to the
  before source with the same before SHA256.

The script does not touch the project's working tree.  It only writes the new
patch and a result JSON under ``evidence/``; all git operations happen in
throw-away directories under the system temp directory.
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
PATCH = EVIDENCE / "m7_metrics_roundtrip.diff"
RESULT = EVIDENCE / "m7_patch_roundtrip_result.json"
TARGET = ROOT / "examples" / "target_project" / "src" / "metrics.mjs"
TARGET_REL = "examples/target_project/src/metrics.mjs"
BEFORE_SHA = "23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9"
AFTER_SHA = "cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d"
BEFORE_BYTES = 7303

sys.path.insert(0, str(ROOT / "scripts"))
from evidence_guards import (  # noqa: E402
    _parse_hunks,
    sha256_text,
    validate_real_diff_file,
)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _rewrite_headers(diff_text: str) -> str:
    """Replace only the path-bearing diff headers with relative paths."""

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
    # Keep the conventional final newline for git apply.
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


def _run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        # Keep byte-level SHA checks independent of the developer machine's
        # core.autocrlf setting.  The target file itself is LF-only.
        ["git", "-c", "core.autocrlf=false", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _apply_in_temp(
    source_bytes: bytes,
    patch_text: str,
    reverse: bool,
    *,
    return_bytes: bool = False,
) -> dict[str, Any]:
    """Apply or reverse-apply the patch in an isolated one-file copy.

    ``return_bytes`` is internal-only: it lets the caller feed the exact
    forward-applied bytes into the reverse copy instead of using the project
    file as a stand-in.
    """

    with tempfile.TemporaryDirectory(prefix="m7-diff-") as raw:
        temp = Path(raw)
        target = temp / TARGET_REL
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source_bytes)
        patch_file = temp / "m7.diff"
        patch_file.write_text(patch_text, encoding="utf-8", newline="")

        init = _run_git(["init", "-q"], temp)
        if init.returncode != 0:
            return {"ok": False, "stage": "git init", "stderr": init.stderr, "stdout": init.stdout}

        mode = ["--reverse"] if reverse else []
        check = _run_git(["apply", *mode, "--check", "--verbose", str(patch_file.name)], temp)
        stat = _run_git(["apply", *mode, "--stat", str(patch_file.name)], temp)
        numstat = _run_git(["apply", *mode, "--numstat", str(patch_file.name)], temp)

        combined = "\n".join([check.stdout, check.stderr, stat.stdout, stat.stderr, numstat.stdout, numstat.stderr])
        numstat_lines = [line for line in numstat.stdout.splitlines() if line.strip()]
        no_skip = "skipped patch" not in combined.lower()
        one_file = len(numstat_lines) == 1
        check_ok = check.returncode == 0 and no_skip and one_file
        if not check_ok:
            return {
                "ok": False,
                "stage": "git apply check",
                "check_exit": check.returncode,
                "stat_exit": stat.returncode,
                "numstat_exit": numstat.returncode,
                "numstat": numstat.stdout,
                "stdout": check.stdout,
                "stderr": check.stderr + stat.stderr + numstat.stderr,
                "no_skipped_patch": no_skip,
                "changed_files": len(numstat_lines),
            }

        applied = _run_git(["apply", *mode, str(patch_file.name)], temp)
        if applied.returncode != 0:
            return {
                "ok": False,
                "stage": "git apply",
                "exit": applied.returncode,
                "stdout": applied.stdout,
                "stderr": applied.stderr,
            }

        actual_bytes = target.read_bytes()
        actual_sha = _sha256_bytes(actual_bytes)
        expected_sha = AFTER_SHA if not reverse else BEFORE_SHA
        expected_bytes = 10873 if not reverse else BEFORE_BYTES
        result: dict[str, Any] = {
            "ok": actual_sha == expected_sha and len(actual_bytes) == expected_bytes,
            "stage": "applied",
            "mode": "reverse" if reverse else "forward",
            "source_bytes": len(source_bytes),
            "source_sha256": _sha256_bytes(source_bytes),
            "check_exit": check.returncode,
            "stat_exit": stat.returncode,
            "numstat_exit": numstat.returncode,
            "numstat": numstat.stdout.strip(),
            "changed_files": len(numstat_lines),
            "no_skipped_patch": no_skip,
            "stat_output": stat.stdout.strip(),
            "check_output": check.stdout.strip(),
            "actual_bytes": len(actual_bytes),
            "actual_sha256": actual_sha,
            "expected_sha256": expected_sha,
        }
        if return_bytes:
            result["_actual_bytes"] = actual_bytes
        return result


def main() -> int:
    original_bytes = ORIGINAL_DIFF.read_bytes()
    # The historical file has a UTF-8 BOM; strip it only in the generated
    # patch.  The original file itself remains byte-for-byte untouched.
    original_text = original_bytes.decode("utf-8-sig")
    target_bytes = TARGET.read_bytes()
    target_text = target_bytes.decode("utf-8")

    # The original diff must be historical and must still describe the real
    # before/after source, even though git apply cannot consume its absolute
    # paths directly.
    original_guard = validate_real_diff_file(
        ORIGINAL_DIFF,
        TARGET,
        expected_before_sha256=BEFORE_SHA,
        expected_after_sha256=AFTER_SHA,
        expected_before_bytes=BEFORE_BYTES,
    )
    before_text = _reconstruct_before(target_text, original_text)
    before_bytes = before_text.encode("utf-8")
    patch_text = _rewrite_headers(original_text)
    PATCH.write_text(patch_text, encoding="utf-8", newline="")

    patch_guard = validate_real_diff_file(
        PATCH,
        TARGET,
        expected_before_sha256=BEFORE_SHA,
        expected_after_sha256=AFTER_SHA,
        expected_before_bytes=BEFORE_BYTES,
    )

    forward = _apply_in_temp(before_bytes, patch_text, reverse=False, return_bytes=True)
    forward_bytes = forward.pop("_actual_bytes", b"")
    reverse = _apply_in_temp(forward_bytes, patch_text, reverse=True)

    checks = {
        "original_diff_unchanged": _sha256_bytes(original_bytes)
        == "daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724",
        "original_guard_ok": bool(original_guard.get("ok")),
        "before_bytes": len(before_bytes) == BEFORE_BYTES,
        "before_sha256": _sha256_bytes(before_bytes) == BEFORE_SHA,
        "after_bytes": len(target_bytes) == 10873,
        "after_sha256": _sha256_bytes(target_bytes) == AFTER_SHA,
        "new_patch_written": PATCH.is_file(),
        "new_patch_guard_ok": bool(patch_guard.get("ok")),
        "forward_ok": bool(forward.get("ok")),
        "forward_actual_matches_target": forward.get("actual_sha256") == AFTER_SHA,
        "reverse_ok": bool(reverse.get("ok")),
        "reverse_source_is_forward_result": bool(forward_bytes)
        and reverse.get("source_sha256") == forward.get("actual_sha256"),
        "forward_changed_files_one": forward.get("changed_files") == 1,
        "reverse_changed_files_one": reverse.get("changed_files") == 1,
        "forward_no_skipped_patch": bool(forward.get("no_skipped_patch")),
        "reverse_no_skipped_patch": bool(reverse.get("no_skipped_patch")),
    }
    result = {
        "ok": all(checks.values()),
        "checks": checks,
        "target": TARGET_REL,
        "original_diff": {
            "bytes": len(original_bytes),
            "sha256": _sha256_bytes(original_bytes),
            "guard_ok": bool(original_guard.get("ok")),
            "guard_details": original_guard.get("details", {}),
        },
        "new_patch": {
            "bytes": len(PATCH.read_bytes()),
            "sha256": _sha256_bytes(PATCH.read_bytes()),
            "guard_ok": bool(patch_guard.get("ok")),
            "guard_details": patch_guard.get("details", {}),
        },
        "forward": forward,
        "reverse": reverse,
    }
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())