"""M11 static scan: reuse M7/M9 markers and include M10/M11 docs.

The historical M9 scanner is intentionally left unchanged so its manifest
still describes the M9 delivery.  This M11 wrapper keeps the same weak-test
and secret patterns, scans the existing delivery docs, and additionally scans
the M10 and M11 reports that post-date the M9 scanner.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from m7_static_scan import (  # noqa: E402
    SECRET_PATTERNS,
    TEST_PATTERNS,
    is_placeholder,
    scan_docs,
    scan_tests,
)

EVIDENCE = ROOT / "evidence"


def scan_doc_file(path: Path) -> tuple[dict[str, int], int, int]:
    text = path.read_text(encoding="utf-8")
    counts = {
        "bearer_token": 0,
        "access_token_assignment": 0,
        "access_token_placeholder": 0,
        "sk_like": 0,
    }
    real_hits = 0
    placeholders = 0
    for name in ("bearer_token", "access_token_assignment", "sk_like"):
        for match in SECRET_PATTERNS[name].finditer(text):
            value = match.group(1) if match.lastindex else match.group(0)
            if is_placeholder(value):
                placeholders += 1
                counts["access_token_placeholder"] += 1
            else:
                real_hits += 1
                counts[name] += 1
    return counts, real_hits, placeholders


def additional_docs() -> list[Path]:
    paths = sorted(EVIDENCE.glob("M10_*.md"))
    paths += sorted(EVIDENCE.glob("M11_*.md"))
    return [path for path in paths if path.is_file()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M11 static scan")
    parser.add_argument("--output", default=str(EVIDENCE / "m11_static_scan.json"))
    args = parser.parse_args(argv)

    tests = scan_tests()
    docs, historical_hits, historical_placeholders = scan_docs()
    extra_hits = 0
    extra_placeholders = 0
    extra_paths = additional_docs()
    for path in extra_paths:
        counts, real_hits, placeholders = scan_doc_file(path)
        docs[str(path.relative_to(ROOT))] = counts
        extra_hits += real_hits
        extra_placeholders += placeholders

    weak_total = sum(
        int(counts.get(name, 0))
        for counts in tests.values()
        for name in TEST_PATTERNS
    )
    without_assertions = sorted(
        name for name, counts in tests.items() if int(counts.get("assert_calls", 0)) == 0
    )
    result: dict[str, Any] = {
        "schema": "minimax.m11.static_scan.v1",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "test_files": len(tests),
        "weak_total": weak_total,
        "files_without_assertions": without_assertions,
        "doc_files": len(docs),
        "doc_secret_hits": historical_hits + extra_hits,
        "doc_placeholder_assignments": historical_placeholders + extra_placeholders,
        "additional_doc_files": [str(path.relative_to(ROOT)) for path in extra_paths],
        "per_file": tests,
        "docs": docs,
        "ok": weak_total == 0 and historical_hits + extra_hits == 0,
    }
    raw = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(raw, encoding="utf-8")
    print(
        json.dumps(
            {
                "test_files": result["test_files"],
                "weak_total": result["weak_total"],
                "doc_files": result["doc_files"],
                "doc_secret_hits": result["doc_secret_hits"],
                "doc_placeholder_assignments": result["doc_placeholder_assignments"],
                "additional_doc_files": result["additional_doc_files"],
                "ok": result["ok"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())