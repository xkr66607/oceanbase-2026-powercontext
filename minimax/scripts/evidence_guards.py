"""Evidence guards for the MiniMax delivery.

The M4 review found three evidence checks that could pass without proving the
underlying behaviour:

* the M3 PowerContext round trip only checked that the saved artifact id was
  non-empty;
* the task-state assertions used substring/name presence tests;
* the "real diff" check searched for two substrings.

This module keeps the strict, independently testable versions of those checks
in one place.  The scripts use them, and ``tests/unit/test_m5_evidence_guards``
exercise both the positive and the negative paths without a live PowerContext
server.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

TARGET_REL = "examples/target_project/src/metrics.mjs"
STATE_FIELDS = (
    "task_id",
    "objective",
    "status",
    "spec_source_id",
    "spec_version",
    "completed",
    "todo",
    "verification",
    "changed_files",
    "context_snapshot",
)
VERIFICATION_FIELDS = ("name", "status", "command", "output_excerpt", "recorded_at")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return list(value)


def _normalise_verification(value: Any) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in _as_list(value):
        if is_dataclass(item):
            item = asdict(item)
        if isinstance(item, dict):
            rows.append({field: str(item.get(field, "")) for field in VERIFICATION_FIELDS})
        else:
            rows.append({field: "" for field in VERIFICATION_FIELDS})
    return rows


def normalise_task_state(value: Any) -> dict[str, Any]:
    """Return the task-state fields in one stable, comparable shape."""

    if is_dataclass(value):
        value = asdict(value)
    if not isinstance(value, dict):
        raise TypeError(f"task state must be a mapping or dataclass, got {type(value).__name__}")

    todo = value.get("todo", value.get("todos"))
    return {
        "task_id": str(value.get("task_id", "")),
        "objective": str(value.get("objective", "")),
        "status": str(value.get("status", "")),
        "spec_source_id": str(value.get("spec_source_id", "")),
        "spec_version": int(value.get("spec_version") or 0),
        "completed": [str(item) for item in _as_list(value.get("completed"))],
        "todo": [str(item) for item in _as_list(todo)],
        "verification": _normalise_verification(value.get("verification")),
        "changed_files": [str(item) for item in _as_list(value.get("changed_files"))],
        "context_snapshot": dict(value.get("context_snapshot") or {}),
    }


def compare_task_state(expected: Any, actual: Any) -> dict[str, Any]:
    """Compare *all* persisted task-state fields, not just selected substrings."""

    try:
        left = normalise_task_state(expected)
        right = normalise_task_state(actual)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "checks": {"shape": False}, "error": str(exc)}

    checks = {field: left.get(field) == right.get(field) for field in STATE_FIELDS}
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "expected": left,
        "actual": right,
    }


def canonical_content_digest(content: Any) -> str:
    """Return PowerContext's content digest for an Atomic Memory content object.

    PowerContext 1.4.0 computes this value in
    ``powercontext.builtin.persistence.artifact_readers._content_digest`` as
    ``"sha256:" + sha256(rfc8785.dumps(content))``.  For the JSON value used by
    the task-state artifact (sorted string keys, no whitespace), this is the
    standard canonical JSON encoding.  The M3 fixture independently confirms it:
    the real ``artifact_get.content`` hashes to the recorded
    ``sha256:8c9041d5...`` value.
    """

    canonical = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def context_uses_prior_state(
    snapshot: Any, prior_task_id: str, prior_artifact_id: str
) -> bool:
    """The second task must explicitly point at its predecessor."""

    if not isinstance(snapshot, dict):
        return False
    return (
        snapshot.get("prior_task_id") == prior_task_id
        and snapshot.get("prior_artifact_id") == prior_artifact_id
        and snapshot.get("context_used") is True
    )


def validate_artifact_readback(record: dict[str, Any], fetched: Any) -> dict[str, Any]:
    """Compare a saved artifact record with the real GET response.

    ``record`` is written by the round-trip script after the POST.  It contains
    the save response identity, the exact request content text, and the digest
    observed on the immediate read-back.  ``fetched`` must be the later GET
    response from a new process.
    """

    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}
    if not isinstance(fetched, dict):
        return {"ok": False, "checks": {"fetched_object": False}, "details": {"fetched_type": type(fetched).__name__}}
    checks["fetched_object"] = True

    for field in ("artifact_id", "scope_id", "family"):
        expected = str(record.get(field) or "")
        actual = str(fetched.get(field) or "")
        if expected:
            checks[field] = bool(actual) and actual == expected
            details[field] = {"expected": expected, "actual": actual}
        else:
            checks[f"{field}_recorded"] = False

    expected_revision = record.get("revision")
    if expected_revision is None:
        checks["revision"] = False
    else:
        try:
            checks["revision"] = int(fetched.get("revision")) == int(expected_revision)
        except (TypeError, ValueError):
            checks["revision"] = False
        details["revision"] = {"expected": expected_revision, "actual": fetched.get("revision")}

    content = fetched.get("content")
    fetched_text = content.get("text") if isinstance(content, dict) else None
    expected_text = record.get("content_text")
    checks["content"] = isinstance(fetched_text, str) and fetched_text == expected_text
    details["content"] = {
        "expected_bytes": len(expected_text.encode("utf-8")) if isinstance(expected_text, str) else None,
        "actual_bytes": len(fetched_text.encode("utf-8")) if isinstance(fetched_text, str) else None,
    }

    expected_payload = record.get("content_payload")
    if expected_payload is not None:
        try:
            parsed = json.loads(fetched_text) if isinstance(fetched_text, str) else None
        except json.JSONDecodeError:
            parsed = None
        checks["content_payload"] = parsed == expected_payload
    else:
        checks["content_payload_recorded"] = False

    expected_digest = record.get("content_digest")
    actual_digest = fetched.get("content_digest")
    computed_digest = None
    digest_error = None
    if isinstance(content, dict):
        try:
            computed_digest = canonical_content_digest(content)
        except (TypeError, ValueError) as exc:
            digest_error = f"{type(exc).__name__}: {exc}"
    if actual_digest:
        # This is the independent check M8 required: even when record and
        # fetched carry the same wrong digest, the digest must hash the GET
        # content that is actually present.
        checks["content_digest_matches_content"] = bool(computed_digest) and (
            actual_digest == computed_digest
        )
    if expected_digest:
        checks["content_digest"] = bool(actual_digest) and actual_digest == expected_digest
        details["content_digest"] = {
            "expected": expected_digest,
            "actual": actual_digest,
            "computed_from_content": computed_digest,
            "digest_error": digest_error,
        }
    else:
        # The API may omit a digest on some deployments.  In that case the
        # exact content comparison above is the required evidence; do not use
        # a non-empty string as a substitute and do not fail merely because
        # the deployment does not expose a digest.
        details["content_digest"] = {
            "expected": None,
            "actual": actual_digest,
            "computed_from_content": computed_digest,
            "digest_error": digest_error,
            "available": False,
            "fallback": "exact content.text comparison",
        }

    return {"ok": all(checks.values()), "checks": checks, "details": details}


def summarize_minimax_session(path: Path) -> dict[str, Any]:
    """Count raw MiniMax tool calls and classify edit targets from JSONL."""

    messages = 0
    assistant_tool_turns = 0
    by_name: Counter[str] = Counter()
    edit_targets: list[dict[str, Any]] = []
    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON on messages.jsonl line {line_number}: {exc}") from exc
        if not isinstance(row, dict) or not isinstance(row.get("message"), dict):
            raise ValueError(f"missing message object on messages.jsonl line {line_number}")
        messages += 1
        message = row["message"]
        if message.get("role") != "assistant":
            continue
        parts = [
            part
            for part in _as_list(message.get("content"))
            if isinstance(part, dict) and part.get("type") == "toolCall"
        ]
        if parts:
            assistant_tool_turns += 1
        for part in parts:
            name = str(part.get("name") or "unknown")
            by_name[name] += 1
            if name == "edit":
                arguments = part.get("arguments")
                target = ""
                if isinstance(arguments, dict):
                    target = str(arguments.get("file_path") or arguments.get("path") or "")
                normalised = target.replace("\\", "/")
                is_target = normalised.endswith(TARGET_REL)
                edit_targets.append({"path": target, "target": is_target})

    tool_call_parts = sum(by_name.values())
    target_edits = sum(1 for item in edit_targets if item["target"])
    temporary_edits = len(edit_targets) - target_edits
    return {
        "messages": messages,
        "assistant_tool_turns": assistant_tool_turns,
        "tool_call_parts": tool_call_parts,
        "by_name": dict(sorted(by_name.items())),
        "edit_targets": edit_targets,
        "target_edits": target_edits,
        "temporary_edits": temporary_edits,
    }


def _strip_diff_path(value: str) -> str:
    value = value.strip()
    if value.startswith('"') and value.endswith('"'):
        value = value[1:-1]
    return value.replace("\\\\", "\\").replace("\\", "/")


def _parse_hunks(lines: list[str]) -> tuple[list[dict[str, Any]], str | None]:
    hunks: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    hunk_re = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

    def finish() -> None:
        nonlocal current
        if current is None:
            return
        old_lines = [line[1:] for line in current["lines"] if line[:1] in (" ", "-")]
        new_lines = [line[1:] for line in current["lines"] if line[:1] in (" ", "+")]
        if len(old_lines) != current["old_count"]:
            raise ValueError(
                f"hunk old count mismatch at line {current['header_line']}: "
                f"header={current['old_count']} body={len(old_lines)}"
            )
        if len(new_lines) != current["new_count"]:
            raise ValueError(
                f"hunk new count mismatch at line {current['header_line']}: "
                f"header={current['new_count']} body={len(new_lines)}"
            )
        current["old_side"] = old_lines
        current["new_side"] = new_lines
        hunks.append(current)
        current = None

    for index, line in enumerate(lines, 1):
        if line.startswith("@@"):
            finish()
            match = hunk_re.match(line)
            if not match:
                raise ValueError(f"invalid hunk header at line {index}: {line!r}")
            current = {
                "header_line": index,
                "old_start": int(match.group(1)),
                "old_count": int(match.group(2) or 1),
                "new_start": int(match.group(3)),
                "new_count": int(match.group(4) or 1),
                "lines": [],
            }
            continue
        if current is None:
            continue
        if line.startswith("\\ No newline at end of file"):
            continue
        if line == "":
            continue
        if line[0] not in (" ", "+", "-"):
            raise ValueError(f"unexpected diff body line {index}: {line!r}")
        current["lines"].append(line)
    finish()
    return hunks, None


def validate_real_diff(
    diff_text: str,
    target_text: str,
    *,
    expected_before_sha256: str,
    expected_after_sha256: str,
    expected_before_bytes: int | None = None,
) -> dict[str, Any]:
    """Validate that a unified diff is the real before/after change of target.

    The new side of every hunk must exactly match the current target file.  The
    old side is reconstructed in memory and its SHA256/size is checked against
    the known MiniMax before-snapshot.  A header-only or string-only diff fails.
    """

    checks: dict[str, bool] = {}
    details: dict[str, Any] = {}
    if diff_text.startswith("\ufeff"):
        diff_text = diff_text[1:]
    lines = diff_text.splitlines()
    plus_paths = [_strip_diff_path(line[4:]) for line in lines if line.startswith("+++ ")]
    minus_paths = [_strip_diff_path(line[4:]) for line in lines if line.startswith("--- ")]
    git_headers = [line for line in lines if line.startswith("diff --git ")]
    checks["diff_non_empty"] = bool(diff_text.strip())
    checks["single_file"] = len(git_headers) == 1 and len(plus_paths) == 1
    checks["target_file"] = bool(plus_paths) and any(
        path.endswith(TARGET_REL) for path in plus_paths
    )

    try:
        hunks, error = _parse_hunks(lines)
    except ValueError as exc:
        hunks, error = [], str(exc)
    checks["hunks_parse"] = error is None and bool(hunks)
    details["parse_error"] = error
    details["hunks"] = len(hunks)
    details["plus_paths"] = plus_paths
    details["minus_paths"] = minus_paths

    added = [line[1:] for line in lines if line.startswith("+") and not line.startswith("+++")]
    removed = [line[1:] for line in lines if line.startswith("-") and not line.startswith("---")]
    checks["has_changes"] = bool(added or removed)
    checks["forecast_added"] = any("forecastCost" in line for line in added)
    checks["non_trivial_diff"] = len(added) >= 2 and len(removed) >= 1

    target_lines = target_text.split("\n")
    target_ok = True
    before: list[str] = []
    cursor = 0
    if checks["hunks_parse"]:
        for hunk in hunks:
            new_start = hunk["new_start"] - 1
            if new_start < cursor:
                target_ok = False
                details["hunk_error"] = f"overlapping hunk at line {hunk['header_line']}"
                break
            slice_start = new_start
            slice_end = slice_start + len(hunk["new_side"])
            if target_lines[slice_start:slice_end] != hunk["new_side"]:
                target_ok = False
                details["hunk_error"] = f"new side mismatch at hunk line {hunk['header_line']}"
                break
            before.extend(target_lines[cursor:slice_start])
            before.extend(hunk["old_side"])
            cursor = slice_end
        if target_ok:
            before.extend(target_lines[cursor:])
    checks["new_side_matches_target"] = target_ok and checks["hunks_parse"]

    before_text = "\n".join(before)
    after_text = target_text
    before_sha = sha256_text(before_text)
    after_sha = sha256_text(after_text)
    before_bytes = len(before_text.encode("utf-8"))
    after_bytes = len(after_text.encode("utf-8"))
    checks["after_hash"] = after_sha == expected_after_sha256.lower()
    checks["before_hash"] = before_sha == expected_before_sha256.lower()
    checks["after_bytes"] = after_bytes > 0
    if expected_before_bytes is not None:
        checks["before_bytes"] = before_bytes == expected_before_bytes
    details.update(
        {
            "diff_bytes": len(diff_text.encode("utf-8")),
            "added_lines": len(added),
            "removed_lines": len(removed),
            "before_sha256": before_sha,
            "after_sha256": after_sha,
            "before_bytes": before_bytes,
            "after_bytes": after_bytes,
            "hunk_target_matches": target_ok,
        }
    )
    return {"ok": all(checks.values()), "checks": checks, "details": details}


def validate_real_diff_file(
    diff_path: Path,
    target_path: Path,
    *,
    expected_before_sha256: str,
    expected_after_sha256: str,
    expected_before_bytes: int | None = None,
) -> dict[str, Any]:
    if not diff_path.is_file():
        return {
            "ok": False,
            "checks": {"diff_exists": False},
            "details": {"diff_path": str(diff_path), "diff_bytes": 0},
        }
    diff_bytes = diff_path.read_bytes()
    try:
        diff_text = diff_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return {
            "ok": False,
            "checks": {"diff_utf8": False},
            "details": {"error": str(exc), "diff_bytes": len(diff_bytes)},
        }
    result = validate_real_diff(
        diff_text,
        target_path.read_text(encoding="utf-8"),
        expected_before_sha256=expected_before_sha256,
        expected_after_sha256=expected_after_sha256,
        expected_before_bytes=expected_before_bytes,
    )
    result["checks"] = {"diff_exists": True, "diff_utf8": True, **result["checks"]}
    result["details"]["diff_bytes"] = len(diff_bytes)
    result["details"]["diff_path"] = str(diff_path)
    result["ok"] = all(result["checks"].values())
    return result