#!/usr/bin/env python3
"""M9 file-hash evidence: protected baseline plus M9 source/evidence files."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
OUT = EVIDENCE / "m9_evidence_hashes.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def file_record(path: Path) -> dict[str, Any]:
    return {
        "path": str(path.relative_to(ROOT)).replace("\\", "/"),
        "bytes": path.stat().st_size,
        "sha256": sha256(path),
    }


def git(*args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.stdout.strip()


def main() -> int:
    protected = {
        "examples/target_project/src/metrics.mjs": "cfe12e3a4745165a191bca54c5dd98da6f711956a92ac721fb5a3fe8adab8c8d",
        "examples/target_project/tests/forecast-cost.test.mjs": "094cc34ac86d191f54f25796b2b9e2057754244b1d79d7716ae614ff707eeb45",
        "examples/target_project/tests/metrics.test.mjs": "910f6ed7eeecfe380ad171c4decd59c81be9ff9cf93149dca6e7701cdaa68b43",
        "specs/v1/forecast-cost.md": "1f9e2fe2d8019b655f2e696619b09a61ba2af8a50a422c644171295ec639fa0a",
        "specs/v2/forecast-cost.md": "25aed103375a1664d0f811906537681cb1f556a096009c33b27fe8a1a85630b6",
        "evidence/m2c_metrics.diff": "daafaa9f8214ed65f4abacba1c6fe00d9554cc51117270b94b77cdca746fc724",
        "evidence/m7_metrics_roundtrip.diff": "417084b4f1a990ade73adf0a1bea350372bd5777e85a32747a1223a26369e079",
        "evidence/minimax_session/messages.jsonl": "2e9c3a9f35f3119ded9f8e948c7a9c96e19cb6fdf6519bc97d143b87623425cc",
        "evidence/M4_FINAL_INDEPENDENT_REVIEW.md": "ff08d22a7a05c93c5e6903c4d7d72af754a33be79ecc73d651c05850bbc66c38",
        "evidence/M6_FINAL_INDEPENDENT_REVIEW.md": "b7981ea1a6cddbd3c5331104cc03262ab5807aa93f73c9d2246d73498a3a9233",
        "evidence/M8_FINAL_INDEPENDENT_REVIEW.md": "aabd221d15f6c946f40697db8e2b1daeac5ce69231d7f59df88f14a73b07b902",
    }
    records = {}
    ok = True
    for rel, expected in protected.items():
        path = ROOT / rel
        actual = sha256(path) if path.is_file() else "MISSING"
        good = actual == expected
        ok = ok and good
        records[rel] = {"expected": expected, "actual": actual, "ok": good, "bytes": path.stat().st_size if path.is_file() else 0}

    new_paths: list[Path] = []
    new_paths += sorted((ROOT / "scripts").glob("m9_*.py"))
    new_paths += [ROOT / "scripts" / "evidence_guards.py", ROOT / "scripts" / "m7_mock_powercontext.py", ROOT / "scripts" / "m7_static_scan.py"]
    new_paths += [ROOT / "tests" / "unit" / "test_m7_artifact_readback.py", ROOT / "README.md"]
    new_paths += sorted(EVIDENCE.glob("M9_*.md"))
    new_paths += sorted(EVIDENCE.glob("m9_*"))
    new_paths += sorted((EVIDENCE / "m9_e2").glob("*.json"))
    new_records = {}
    for path in new_paths:
        if path.is_file() and path != OUT:
            new_records[str(path.relative_to(ROOT)).replace("\\", "/")] = file_record(path)

    payload = {
        "schema": "minimax.m9.hashes.v1",
        "git_head": git("rev-parse", "HEAD"),
        "git_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "tracked_diff": git("diff", "--name-status"),
        "staged_diff": git("diff", "--cached", "--name-status"),
        "protected_ok": ok,
        "protected": records,
        "m9_files": new_records,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": ok, "protected": len(records), "m9_files": len(new_records), "output": str(OUT)}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())