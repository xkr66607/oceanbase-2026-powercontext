"""M7 state-recovery tests: independent expected state, real deserialization.

The former M5 positive test compared ``expected`` with ``deepcopy(expected)``.
This module builds the expected side from an explicit ``TaskState`` literal and
obtains the fetched side only through JSON serialization plus the adapter's
actual ``_deserialize_state``.  The two sides are therefore separate objects
and separate serialized payloads.  Each negative test mutates exactly one
field and proves the guard reports that field as mismatched.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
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
    normalise_task_state,
    validate_artifact_readback,
)
from m3_powercontext_roundtrip import state_assertions  # noqa: E402

EVIDENCE = ROOT / "evidence"
FIXTURE = EVIDENCE / "m3_powercontext" / "m3_pc_verify.json"
RESUME = EVIDENCE / "m3_powercontext" / "m3_pc_resume.json"
PRIOR_TASK_ID = "m3-task-001"
PRIOR_ARTIFACT_ID = "art_87e618efa5bc45a39fdf516a62bf133f"

# Independent save-side identity literal.  It is intentionally not read from
# the GET fixture; the GET fixture is only the fetched response under test.
SAVE_RESPONSE = {
    "scope_id": "scp_245h3ynqgtc8cv5przp3pt7rnm",
    "family": "atomic-memory",
    "artifact_id": "art_aede4750425f4b088c2ebe817cbf9438",
    "revision": 1,
}


def independent_digest(content: dict[str, Any]) -> str:
    """Test-local canonical digest; does not call the guard's implementation."""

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
                # The server adds this field before hashing/storing content.
                result.setdefault("creation", None)
                return result
    raise AssertionError("M3 resume evidence has no POST /artifacts content")


def save_record() -> dict[str, Any]:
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


def expected_task_state() -> TaskState:
    """A literal expected state, not copied from the fetched payload."""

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
            "prior_task_id": PRIOR_TASK_ID,
            "prior_artifact_id": PRIOR_ARTIFACT_ID,
            "context_used": True,
        },
    )


def fetched_task_state(fixture: dict[str, Any]) -> TaskState:
    """Serialize then deserialize the real GET payload into a new object."""

    payload = json.loads(fixture["artifact_get"]["content"]["text"])
    wire_text = json.dumps(payload, ensure_ascii=False)
    return _deserialize_state(json.loads(wire_text))


class StateRecoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.expected = expected_task_state()
        self.fetched = fetched_task_state(self.fixture)
        # Built from the POST body and a literal save identity, not from
        # self.fixture["artifact_get"].
        self.artifact_record = save_record()

    def test_expected_and_fetched_are_independent_and_equal(self) -> None:
        self.assertIsNot(self.expected, self.fetched)
        self.assertIsNot(self.expected.context_snapshot, self.fetched.context_snapshot)
        result = compare_task_state(self.expected, self.fetched)
        self.assertTrue(result["ok"], result)
        self.assertTrue(all(result["checks"].values()), result["checks"])
        self.assertEqual(set(result["checks"]), {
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
        })

    def _assert_single_field_fails(self, field: str, fetched: TaskState) -> None:
        result = compare_task_state(self.expected, fetched)
        self.assertFalse(result["ok"], result)
        self.assertFalse(result["checks"][field], result["checks"])
        self.assertTrue(
            all(value for key, value in result["checks"].items() if key != field),
            result["checks"],
        )

    def test_task_id_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "task_id", dataclasses.replace(self.fetched, task_id="m3-task-999")
        )

    def test_objective_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "objective", dataclasses.replace(self.fetched, objective="different objective")
        )

    def test_status_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "status", dataclasses.replace(self.fetched, status="done")
        )

    def test_completed_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "completed", dataclasses.replace(self.fetched, completed=self.fetched.completed[:-1])
        )

    def test_todo_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "todo", dataclasses.replace(self.fetched, todo=self.fetched.todo[:-1])
        )

    def test_changed_files_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "changed_files",
            dataclasses.replace(self.fetched, changed_files=("changed.mjs",)),
        )

    def test_verification_mismatch_fails(self) -> None:
        self._assert_single_field_fails(
            "verification",
            dataclasses.replace(self.fetched, verification=self.fetched.verification[:-1]),
        )

    def test_context_snapshot_mismatch_fails(self) -> None:
        changed = dict(self.fetched.context_snapshot)
        changed["prior_task_id"] = "m3-task-999"
        self._assert_single_field_fails(
            "context_snapshot", dataclasses.replace(self.fetched, context_snapshot=changed)
        )

    def test_artifact_id_mismatch_fails_recovery(self) -> None:
        # artifact_id is an artifact-identity assertion, not a TaskState field.
        # The record is built from the POST body + literal save identity; the
        # fetched response is a separately deserialized GET fixture.
        good = json.loads(json.dumps(self.fixture["artifact_get"], ensure_ascii=False))
        good_check = validate_artifact_readback(self.artifact_record, good)
        self.assertTrue(good_check["ok"], good_check)
        bad = json.loads(json.dumps(self.fixture["artifact_get"], ensure_ascii=False))
        bad["artifact_id"] = "art_wrong_artifact_id"
        bad_check = validate_artifact_readback(self.artifact_record, bad)
        self.assertFalse(bad_check["ok"])
        self.assertFalse(bad_check["checks"]["artifact_id"])

        assertions = state_assertions(
            normalise_task_state(self.expected),
            self.fetched,
            bad_check,
            dict(self.expected.context_snapshot),
            PRIOR_TASK_ID,
            PRIOR_ARTIFACT_ID,
        )
        self.assertFalse(assertions["artifact_get_matches"])
        self.assertTrue(assertions["state_structurally_preserved"], assertions)
        self.assertTrue(assertions["task_id_preserved"], assertions)

    def test_same_source_corruption_is_rejected_by_independent_record(self) -> None:
        # Construct a consistently wrong pair from the same GET payload.  This
        # is exactly the old self-comparison risk: both sides agree with each
        # other but not with the independent save baseline.
        wrong = json.loads(json.dumps(self.fixture["artifact_get"], ensure_ascii=False))
        wrong_payload = json.loads(wrong["content"]["text"])
        wrong_payload["task_id"] = "m3-task-999"
        wrong["content"]["text"] = json.dumps(wrong_payload, ensure_ascii=False)
        wrong["content_digest"] = independent_digest(wrong["content"])
        same_source_record = {
            "artifact_id": wrong["artifact_id"],
            "scope_id": wrong["scope_id"],
            "family": wrong["family"],
            "revision": wrong["revision"],
            "content_text": wrong["content"]["text"],
            "content_payload": wrong_payload,
            "content_digest": wrong["content_digest"],
        }

        self.assertNotEqual(
            same_source_record["content_digest"], self.artifact_record["content_digest"]
        )
        result = validate_artifact_readback(self.artifact_record, wrong)
        self.assertFalse(result["ok"], result)
        self.assertFalse(result["checks"]["content"], result["checks"])
        self.assertFalse(result["checks"]["content_payload"], result["checks"])
        self.assertFalse(result["checks"]["content_digest"], result["checks"])
        # The wrong pair is internally consistent; only the independent save
        # baseline catches the corruption.
        self.assertTrue(result["checks"]["content_digest_matches_content"], result["checks"])


if __name__ == "__main__":
    unittest.main()