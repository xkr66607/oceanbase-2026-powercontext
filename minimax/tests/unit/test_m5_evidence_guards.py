"""M5 evidence-guard tests.

These tests use the frozen M3 raw evidence as fixtures, so the positive paths
are grounded in real PowerContext/MiniMax payloads.  The negative paths mutate
one field at a time and prove that the guard rejects the corruption.  No live
PowerContext server is required.

Historical compatibility note: ``ArtifactReadbackTests`` is the M5-era suite.
Its positive record now uses an independent POST /artifacts save body and a
literal save identity, while the GET side remains the frozen response.  It is
kept for coverage of the older guard surface and is **not** counted as the
canonical independent Artifact GET suite; that role belongs to
``test_m7_artifact_readback``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from context_module.adapters.powercontext.adapter import _deserialize_state  # noqa: E402
from context_module.core.models import TaskState, Verification  # noqa: E402
from evidence_guards import (  # noqa: E402
    compare_task_state,
    context_uses_prior_state,
    normalise_task_state,
    summarize_minimax_session,
    validate_artifact_readback,
    validate_real_diff,
    validate_real_diff_file,
)

EVIDENCE = ROOT / "evidence"
TARGET = ROOT / "examples" / "target_project"
EXPECTED_BEFORE_SHA = (
    "23fa4a7e007630a597a099827fcf51bed54c8c4395928fc9b4c228ad732584f9"
)
EXPECTED_AFTER_SHA = (
    "cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d"
)


def load_fixture() -> dict[str, Any]:
    return json.loads(
        (EVIDENCE / "m3_powercontext" / "m3_pc_verify.json").read_text(encoding="utf-8")
    )


RESUME = EVIDENCE / "m3_powercontext" / "m3_pc_resume.json"
SAVE_RESPONSE = {
    "scope_id": "scp_245h3ynqgtc8cv5przp3pt7rnm",
    "family": "atomic-memory",
    "artifact_id": "art_aede4750425f4b088c2ebe817cbf9438",
    "revision": 1,
}


def independent_digest(content: dict[str, Any]) -> str:
    """Test-local canonical digest for the independent save baseline."""

    canonical = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_save_content() -> dict[str, Any]:
    """Read the original M3 POST /artifacts request body, never the GET fixture."""

    resume = json.loads(RESUME.read_text(encoding="utf-8"))
    for request in resume.get("requests") or []:
        if request.get("method") == "POST" and str(request.get("path", "")).endswith(
            "/artifacts"
        ):
            content = (request.get("request_body") or {}).get("content") or {}
            if isinstance(content, dict) and isinstance(content.get("text"), str):
                result = json.loads(json.dumps(content, ensure_ascii=False))
                result.setdefault("creation", None)
                return result
    raise AssertionError("M3 resume evidence has no POST /artifacts content")


def canonical_expected_state() -> TaskState:
    """Build the expected state from the frozen M3 facts, not from a GET body.

    M5 originally compared ``expected`` with ``deepcopy(expected)``.  That was
    a tautology: any two copies of the same object compare equal even if the
    guard ignores a field.  This independent literal is the expected side; the
    fetched side is obtained only by JSON serialization/deserialization below.
    """

    return TaskState(
        task_id="m3-task-002",
        objective="Use the reloaded M3 state to produce the next task context",
        status="in_progress",
        spec_source_id="spec:forecast-cost",
        spec_version=2,
        completed=(
            "environment checked: isolated Python and SeekDB",
            "SeekDB v1/v2 evidence imported",
            "Reloaded prior state in a new Python process",
        ),
        todo=("Use the reloaded state in the next task context", "Record the next artifact id"),
        verification=(
            Verification(
                name="seekdb-v2-active",
                status="PASS",
                command="scripts/demo_cli.py upgrade",
                output_excerpt="active_version=2",
                recorded_at="2026-10-31T05:14:56+00:00",
            ),
            Verification(
                name="prior-state-reloaded",
                status="PASS",
                command="m3_powercontext_roundtrip.py resume",
                output_excerpt="prior_task=m3-task-001",
                recorded_at="2026-10-31T05:14:56+00:00",
            ),
        ),
        changed_files=(),
        context_snapshot={
            "prior_task_id": "m3-task-001",
            "prior_artifact_id": "art_87e618efa5bc45a39fdf516a62bf133f",
            "context_used": True,
        },
    )


def artifact_record() -> dict[str, Any]:
    """Build the save-side record from the POST body, not ``artifact_get``."""

    content = load_save_content()
    text = content["text"]
    return {
        "artifact_id": SAVE_RESPONSE["artifact_id"],
        "scope_id": SAVE_RESPONSE["scope_id"],
        "family": SAVE_RESPONSE["family"],
        "revision": SAVE_RESPONSE["revision"],
        "content_text": text,
        "content_payload": json.loads(text),
        "content_digest": independent_digest(content),
    }


class ArtifactReadbackTests(unittest.TestCase):
    """M5 historical compatibility suite, not the canonical M9 GET suite."""

    def setUp(self) -> None:
        self.fixture = load_fixture()
        self.fetched = copy.deepcopy(self.fixture["artifact_get"])
        self.save_content = load_save_content()
        self.record = artifact_record()

    def test_real_artifact_readback_passes(self) -> None:
        # Historical compatibility check with an independent save baseline.
        self.assertEqual(self.record["content_text"], self.save_content["text"])
        self.assertEqual(self.record["content_digest"], independent_digest(self.save_content))
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertTrue(result["ok"], result)
        self.assertTrue(all(result["checks"].values()), result["checks"])

    def test_wrong_artifact_id_fails(self) -> None:
        self.fetched["artifact_id"] = "art_wrong_artifact_id"
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["artifact_id"])

    def test_wrong_scope_fails(self) -> None:
        self.fetched["scope_id"] = "scp_wrong_scope"
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["scope_id"])

    def test_wrong_revision_fails(self) -> None:
        self.fetched["revision"] = int(self.record["revision"]) + 1
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["revision"])

    def test_wrong_content_digest_fails(self) -> None:
        self.fetched["content_digest"] = "sha256:" + "0" * 64
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_digest"])

    def test_missing_content_digest_when_expected_fails(self) -> None:
        self.fetched.pop("content_digest")
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_digest"])

    def test_missing_digest_falls_back_to_exact_content(self) -> None:
        # When the deployment does not expose a digest at all, the exact
        # content comparison is authoritative; do not fail just because an
        # optional field is absent.
        self.record.pop("content_digest")
        self.fetched.pop("content_digest")
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["checks"]["content"])
        self.assertFalse(result["details"]["content_digest"]["available"])

    def test_wrong_content_text_fails(self) -> None:
        self.fetched["content"]["text"] = self.fetched["content"]["text"].replace(
            "m3-task-002", "m3-task-002-tampered"
        )
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content"])
        self.assertFalse(result["checks"]["content_payload"])

    def test_wrong_content_payload_fails(self) -> None:
        self.record["content_payload"] = {"task_id": "different"}
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_payload"])

    def test_non_object_artifact_fails(self) -> None:
        result = validate_artifact_readback(self.record, None)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["fetched_object"])


class TaskStateTests(unittest.TestCase):
    def setUp(self) -> None:
        fixture = load_fixture()
        self.expected = normalise_task_state(json.loads(fixture["artifact_get"]["content"]["text"]))

    def test_real_state_compares_equal(self) -> None:
        # M7 replaces the old deepcopy(expected) tautology with two independent
        # objects: a literal expected task and a fetched task obtained through
        # the adapter's real JSON deserializer.
        fixture = load_fixture()
        expected = canonical_expected_state()
        payload = json.loads(fixture["artifact_get"]["content"]["text"])
        fetched = _deserialize_state(json.loads(json.dumps(payload, ensure_ascii=False)))
        self.assertIsNot(expected, fetched)
        result = compare_task_state(expected, fetched)
        self.assertTrue(result["ok"], result)
        self.assertTrue(all(result["checks"].values()), result["checks"])

    def test_completed_change_fails(self) -> None:
        actual = copy.deepcopy(self.expected)
        actual["completed"].append("unexpected extra completed item")
        result = compare_task_state(self.expected, actual)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["completed"])

    def test_todo_change_fails(self) -> None:
        actual = copy.deepcopy(self.expected)
        actual["todo"].pop()
        result = compare_task_state(self.expected, actual)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["todo"])

    def test_verification_change_fails(self) -> None:
        actual = copy.deepcopy(self.expected)
        actual["verification"][0]["status"] = "FAIL"
        result = compare_task_state(self.expected, actual)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["verification"])

    def test_task_id_change_fails(self) -> None:
        actual = copy.deepcopy(self.expected)
        actual["task_id"] = "m3-task-999"
        result = compare_task_state(self.expected, actual)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["task_id"])

    def test_context_prior_state_positive_and_negative(self) -> None:
        snapshot = self.expected["context_snapshot"]
        prior_artifact = snapshot["prior_artifact_id"]
        self.assertTrue(context_uses_prior_state(snapshot, "m3-task-001", prior_artifact))
        self.assertFalse(context_uses_prior_state(snapshot, "m3-task-999", prior_artifact))
        self.assertFalse(context_uses_prior_state(snapshot, "m3-task-001", "art_wrong"))


class ToolCallTests(unittest.TestCase):
    def test_real_messages_counts(self) -> None:
        summary = summarize_minimax_session(EVIDENCE / "minimax_session" / "messages.jsonl")
        self.assertEqual(summary["messages"], 45)
        self.assertEqual(summary["assistant_tool_turns"], 18)
        self.assertEqual(summary["tool_call_parts"], 25)
        self.assertEqual(
            summary["by_name"],
            {"bash": 15, "edit": 3, "glob": 1, "read": 5, "write": 1},
        )
        self.assertEqual(summary["target_edits"], 2)
        self.assertEqual(summary["temporary_edits"], 1)

    def test_malformed_jsonl_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "messages.jsonl"
            path.write_text("{not-json}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                summarize_minimax_session(path)


class RealDiffTests(unittest.TestCase):
    def setUp(self) -> None:
        self.diff = (EVIDENCE / "m2c_metrics.diff").read_text(encoding="utf-8")
        self.target = (TARGET / "src" / "metrics.mjs").read_text(encoding="utf-8")

    def validate(self, diff_text: str, *, before: str = EXPECTED_BEFORE_SHA, after: str = EXPECTED_AFTER_SHA) -> dict[str, Any]:
        return validate_real_diff(
            diff_text,
            self.target,
            expected_before_sha256=before,
            expected_after_sha256=after,
            expected_before_bytes=7303,
        )

    def test_real_diff_passes(self) -> None:
        result = self.validate(self.diff)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["details"]["before_bytes"], 7303)
        self.assertEqual(result["details"]["after_bytes"], 10873)
        file_result = validate_real_diff_file(
            EVIDENCE / "m2c_metrics.diff",
            TARGET / "src" / "metrics.mjs",
            expected_before_sha256=EXPECTED_BEFORE_SHA,
            expected_after_sha256=EXPECTED_AFTER_SHA,
            expected_before_bytes=7303,
        )
        self.assertTrue(file_result["ok"], file_result)
        self.assertEqual(file_result["details"]["diff_bytes"], 6755)

    def test_string_only_diff_fails(self) -> None:
        fake = "diff --git a/src/metrics.mjs b/src/metrics.mjs\nforecastCost\n"
        result = self.validate(fake)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["hunks_parse"])

    def test_wrong_target_fails(self) -> None:
        fake = "\n".join(
            line.replace("metrics.mjs", "other.mjs") if line.startswith("+++ ") else line
            for line in self.diff.splitlines()
        ) + "\n"
        result = self.validate(fake)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["target_file"])

    def test_truncated_diff_fails(self) -> None:
        fake = "\n".join(self.diff.splitlines()[:-3]) + "\n"
        result = self.validate(fake)
        self.assertFalse(result["ok"])

    def test_tampered_added_line_fails(self) -> None:
        fake = self.diff.replace(
            "+export function forecastCost(providers, tariff, model, plannedCalls) {",
            "+export function forecastCostFake(providers, tariff, model, plannedCalls) {",
            1,
        )
        result = self.validate(fake)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["new_side_matches_target"])

    def test_wrong_before_hash_fails(self) -> None:
        result = self.validate(self.diff, before="0" * 64)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["before_hash"])

    def test_wrong_after_hash_fails(self) -> None:
        result = self.validate(self.diff, after="0" * 64)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["after_hash"])

    def test_empty_diff_fails(self) -> None:
        result = self.validate("")
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["diff_non_empty"])


if __name__ == "__main__":
    unittest.main()