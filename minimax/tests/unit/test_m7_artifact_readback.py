"""M9 artifact read-back tests with independent save/GET evidence.

M8 found that the M7 positive test copied ``content.text`` and
``content_digest`` from the GET fixture into the save record.  M9 fixes the
baseline:

* the save-side content comes from the real M3 ``POST /artifacts`` request
  body (a different HTTP response/request from the GET fixture);
* the expected digest is computed locally from that independent save content,
  using the API's RFC8785 canonical-JSON SHA-256 scheme;
* the GET response remains a separate fixture object;
* the guard additionally hashes the GET content and rejects two sides that
  carry the same wrong digest.

The digest scheme was confirmed against the real M3 GET response and the
PowerContext source: ``artifact_readers._content_digest`` is
``sha256:`` + SHA256(RFC8785 canonical JSON of the content object).  The M3
fixture's content hashes to its recorded ``sha256:8c9041d5...`` value.
"""

from __future__ import annotations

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

from evidence_guards import validate_artifact_readback  # noqa: E402

EVIDENCE = ROOT / "evidence"
FIXTURE = EVIDENCE / "m3_powercontext" / "m3_pc_verify.json"
RESUME = EVIDENCE / "m3_powercontext" / "m3_pc_resume.json"

# A POST /v1/scopes/{scope}/artifacts response shape.  This is deliberately a
# separate literal from the GET fixture and the M3 save request below.
SAVE_RESPONSE_JSON = """
{
  "scope_id": "scp_245h3ynqgtc8cv5przp3pt7rnm",
  "family": "atomic-memory",
  "artifact_id": "art_aede4750425f4b088c2ebe817cbf9438",
  "revision": 1,
  "sources": [],
  "artifacts": []
}
"""


def independent_digest(content: dict[str, Any]) -> str:
    """Test-local implementation, not the guard's canonicalizer."""

    canonical = json.dumps(
        content,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_get_response() -> dict[str, Any]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return json.loads(json.dumps(fixture["artifact_get"], ensure_ascii=False))


def load_save_content() -> dict[str, Any]:
    """Read the original save request body, never the GET fixture.

    The real API adds ``creation: null`` to the stored content object; the POST
    request itself has only schema/kind/text.  Add that server-side field
    explicitly so the digest hashes the same content value the GET returns.
    """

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


def save_response() -> dict[str, Any]:
    return json.loads(SAVE_RESPONSE_JSON)


def record_from_save(save: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    text = content["text"]
    return {
        "artifact_id": save["artifact_id"],
        "scope_id": save["scope_id"],
        "family": save["family"],
        "revision": save["revision"],
        "content_text": text,
        "content_payload": json.loads(text),
        "content_digest": independent_digest(content),
    }


class IndependentArtifactReadbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.save = save_response()
        self.fetched = load_get_response()
        self.save_content = load_save_content()
        self.record = record_from_save(self.save, self.save_content)
        self.expected_digest = independent_digest(self.save_content)

    def test_save_and_get_are_independent_objects(self) -> None:
        self.assertIsNot(self.save, self.fetched)
        self.assertIsNot(self.save_content, self.fetched["content"])
        self.assertNotEqual(self.save, self.fetched)
        self.assertEqual(self.record["artifact_id"], self.fetched["artifact_id"])
        self.assertEqual(self.record["scope_id"], self.fetched["scope_id"])
        self.assertEqual(self.record["family"], self.fetched["family"])
        self.assertEqual(self.record["content_text"], self.fetched["content"]["text"])
        self.assertNotIn("content_digest", self.save)

    def test_original_save_content_has_expected_digest(self) -> None:
        self.assertEqual(self.fetched["content"]["text"], self.save_content["text"])
        self.assertEqual(self.fetched["content_digest"], self.expected_digest)
        self.assertEqual(self.record["content_digest"], self.expected_digest)

    def test_positive_path_passes_with_independent_save_content(self) -> None:
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertTrue(result["ok"], result)
        self.assertTrue(all(result["checks"].values()), result["checks"])
        self.assertTrue(result["checks"]["content_digest_matches_content"])
        self.assertEqual(result["details"]["content_digest"]["computed_from_content"], self.expected_digest)

    def test_wrong_artifact_id_fails(self) -> None:
        self.fetched["artifact_id"] = "art_wrong_artifact_id"
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["artifact_id"])

    def test_wrong_scope_id_fails(self) -> None:
        self.fetched["scope_id"] = "scp_wrong_scope"
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["scope_id"])

    def test_wrong_family_fails(self) -> None:
        self.fetched["family"] = "not-atomic-memory"
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["family"])

    def test_wrong_revision_fails(self) -> None:
        self.fetched["revision"] = int(self.record["revision"]) + 1
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["revision"])

    def test_wrong_content_text_fails(self) -> None:
        self.fetched["content"]["text"] = self.fetched["content"]["text"].replace(
            "m3-task-002", "m3-task-002-tampered"
        )
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content"])
        self.assertFalse(result["checks"]["content_digest_matches_content"])

    def test_wrong_content_payload_fails(self) -> None:
        self.record["content_payload"] = {"task_id": "different"}
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_payload"])

    def test_wrong_content_digest_fails(self) -> None:
        self.fetched["content_digest"] = "sha256:" + "0" * 64
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_digest"])
        self.assertFalse(result["checks"]["content_digest_matches_content"])

    def test_same_wrong_digest_on_save_and_get_fails(self) -> None:
        wrong = "sha256:" + "0" * 64
        self.record["content_digest"] = wrong
        self.fetched["content_digest"] = wrong
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        # This is the exact M8 loophole: the old equality check passes, but
        # the independent content hash must still reject it.
        self.assertTrue(result["checks"]["content_digest"])
        self.assertFalse(result["checks"]["content_digest_matches_content"])

    def test_save_content_correct_get_content_wrong_fails(self) -> None:
        self.fetched["content"]["text"] = self.fetched["content"]["text"].replace(
            "Use the reloaded state", "Use tampered state"
        )
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content"])
        self.assertFalse(result["checks"]["content_digest_matches_content"])

    def test_save_content_wrong_get_content_correct_fails(self) -> None:
        self.record["content_text"] = self.record["content_text"].replace(
            "Use the reloaded state", "Use tampered state"
        )
        self.record["content_payload"] = json.loads(self.record["content_text"])
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content"])

    def test_save_digest_wrong_get_digest_correct_fails(self) -> None:
        self.record["content_digest"] = "sha256:" + "0" * 64
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_digest"])
        self.assertTrue(result["checks"]["content_digest_matches_content"])

    def test_save_correct_get_digest_wrong_fails(self) -> None:
        self.fetched["content_digest"] = "sha256:" + "0" * 64
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["content_digest"])
        self.assertFalse(result["checks"]["content_digest_matches_content"])

    def test_wrong_family_does_not_hide_other_identity_checks(self) -> None:
        self.fetched["family"] = "atomic-memory-wrong"
        result = validate_artifact_readback(self.record, self.fetched)
        self.assertFalse(result["checks"]["family"])
        self.assertTrue(result["checks"]["artifact_id"])
        self.assertTrue(result["checks"]["scope_id"])
        self.assertFalse(result["ok"])

    def test_non_object_fails(self) -> None:
        result = validate_artifact_readback(self.record, None)
        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["fetched_object"])


if __name__ == "__main__":
    unittest.main()