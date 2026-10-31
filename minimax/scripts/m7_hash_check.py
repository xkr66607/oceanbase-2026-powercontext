#!/usr/bin/env python3
"""M7 protected-file and deliverable hash check.

Fails if any protected M0-M5 artifact changed.  M7 deliverables are hashed for
the execution log but are allowed to be written by M7 itself.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROTECTED = {
    "evidence/M4_FINAL_INDEPENDENT_REVIEW.md": (
        31956,
        "ff08d22a7a05c93c5e6903c4d7d72af754a33be79ecc73d651c05850bbc66c38",
    ),
    "evidence/M6_FINAL_INDEPENDENT_REVIEW.md": (
        24250,
        "b7981ea1a6cddbd3c5331104cc03262ab5807aa93f73c9d2246d73498a3a9233",
    ),
    "evidence/minimax_session/messages.jsonl": (
        261186,
        "2e9c3a9f35f3119ded9f8e948c7a9c96e19cb6fdf6519bc97d143b87623425cc",
    ),
    "examples/target_project/src/metrics.mjs": (
        10873,
        "cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d",
    ),
    "examples/target_project/tests/forecast-cost.test.mjs": (
        2834,
        "094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45",
    ),
    "examples/target_project/tests/metrics.test.mjs": (
        2853,
        "910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43",
    ),
    "specs/v1/forecast-cost.md": (
        1716,
        "1f9e2fe2d8019b655f2e696619b09a61ba2af8a50a422c644171295ec639fa0a",
    ),
    "specs/v2/forecast-cost.md": (
        3834,
        "25aed103375a1664d0f811906537681cb1f556a096009c33b27fe8a1a85630b6",
    ),
    "evidence/m2c_metrics.diff": (
        6755,
        "daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724",
    ),
}
M7_FILES = [
    "evidence/m7_metrics_roundtrip.diff",
    "evidence/m7_patch_roundtrip_result.json",
    "evidence/m7_patch_roundtrip_console.txt",
    "evidence/m7_original_git_apply_diagnostic.json",
    "evidence/m7_e1_three_process.json",
    "evidence/m7_e1_three_process_console.txt",
    "evidence/m7_python_tests.txt",
    "evidence/m7_node_full.txt",
    "evidence/m7_node_target.txt",
    "evidence/m7_node_regression.txt",
    "evidence/m7_verify_console.txt",
    "evidence/m7_acceptance_result.json",
    "evidence/m7_link_check_console.txt",
    "evidence/m7_python_compile.txt",
    "evidence/m7_powershell_parse.txt",
    "evidence/m7_static_scan.txt",
    "evidence/m7_e2_no_token.txt",
    "evidence/m7_m5_correction_hashes.json",
    "evidence/M7_EXECUTION_LOG.md",
    "evidence/M7_COMPLETION_REPORT.md",
    "evidence/M7_TEST_MATRIX.md",
    "evidence/M7_REVIEW_START_HERE.md",
    "scripts/m7_patch_roundtrip.py",
    "scripts/m7_e1_three_process.py",
    "scripts/m7_mock_powercontext.py",
    "scripts/m7_static_scan.py",
    "scripts/m7_hash_check.py",
    "tests/unit/test_m7_state_recovery.py",
    "tests/unit/test_m7_artifact_readback.py",
    "tests/integration/test_m7_three_process.py",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(paths: list[str]) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    for rel in paths:
        path = ROOT / rel
        if not path.is_file():
            result[rel] = {"missing": True}
        else:
            result[rel] = {"bytes": path.stat().st_size, "sha256": sha256(path)}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M7 hash check")
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    protected = snapshot(list(PROTECTED))
    checks: dict[str, bool] = {}
    for rel, (expected_bytes, expected_sha) in PROTECTED.items():
        got = protected[rel]
        checks[rel] = (
            not got.get("missing")
            and got.get("bytes") == expected_bytes
            and got.get("sha256") == expected_sha
        )
    m7 = snapshot(M7_FILES)
    result = {
        "ok": all(checks.values()),
        "protected_checks": checks,
        "protected": protected,
        "m7_files": m7,
        "head": "52f5f60f08cf7eeda54abcb63cd60d0ca14a2816",
    }
    raw = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(raw, encoding="utf-8")
    print(raw, end="")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())