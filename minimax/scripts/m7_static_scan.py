#!/usr/bin/env python3
"""M7/M9 static scan: weak test markers and accidental secrets.

This is a static scan, not a proof of test quality.  It complements the real
negative tests introduced in M7 and the existing ``verify_all.py`` checks.
Placeholder token assignments (``"<真实 token>"`` etc.) are counted separately
from real credential-looking assignments.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_PATTERNS = {
    "skip": r"\b(?:test|it|describe)\.skip\s*\(",
    "only": r"\b(?:test|it|describe)\.only\s*\(",
    "todo": r"\b(?:test|it|describe)\.todo\s*\(",
    "unittest_skip": r"@unittest\.skip",
    "assert_true_true": r"assert(?:True|Equal)\s*\(\s*True\s*(?:,\s*True\s*)?\)",
}
SECRET_PATTERNS = {
    "bearer_token": re.compile(r"Bearer\s+([A-Za-z0-9._~+/=-]{12,})"),
    "access_token_assignment": re.compile(
        r"POWERCONTEXT_ACCESS_TOKEN\s*=\s*[\"']([^\"']+)[\"']"
    ),
    "sk_like": re.compile(r"\bsk-[A-Za-z0-9]{16,}"),
}


def is_placeholder(value: str) -> bool:
    value = value.strip()
    if not value:
        return True
    if value.startswith(("<", "$", "...", "…")):
        return True
    lowered = value.lower()
    return any(marker in lowered for marker in ("token", "your", "replace", "placeholder", "env:"))


def scan_tests() -> dict[str, dict[str, int]]:
    per_file: dict[str, dict[str, int]] = {}
    for path in sorted((ROOT / "tests").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        counts = {name: len(re.findall(pattern, text)) for name, pattern in TEST_PATTERNS.items()}
        counts["assert_calls"] = len(re.findall(r"\bself\.assert[A-Za-z]+\(", text))
        per_file[str(path.relative_to(ROOT))] = counts
    return per_file


def scan_docs() -> tuple[dict[str, dict[str, int]], int, int]:
    paths = sorted((ROOT / "evidence").glob("M9_*.md"))
    paths += sorted((ROOT / "evidence").glob("M8_*.md"))
    paths += sorted((ROOT / "evidence").glob("M7_*.md"))
    paths += sorted((ROOT / "evidence").glob("M5_*.md"))
    paths += [ROOT / "README.md", ROOT / "evidence" / "FINAL_EVIDENCE_INDEX.md"]
    docs: dict[str, dict[str, int]] = {}
    real_hits = 0
    placeholders = 0
    for path in paths:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        counts = {
            "bearer_token": 0,
            "access_token_assignment": 0,
            "access_token_placeholder": 0,
            "sk_like": 0,
        }
        for match in SECRET_PATTERNS["bearer_token"].finditer(text):
            value = match.group(1)
            if is_placeholder(value):
                placeholders += 1
                counts["access_token_placeholder"] += 1
            else:
                real_hits += 1
                counts["bearer_token"] += 1
        for match in SECRET_PATTERNS["access_token_assignment"].finditer(text):
            value = match.group(1)
            if is_placeholder(value):
                placeholders += 1
                counts["access_token_placeholder"] += 1
            else:
                real_hits += 1
                counts["access_token_assignment"] += 1
        for match in SECRET_PATTERNS["sk_like"].finditer(text):
            value = match.group(0)
            if is_placeholder(value):
                placeholders += 1
                counts["access_token_placeholder"] += 1
            else:
                real_hits += 1
                counts["sk_like"] += 1
        docs[str(path.relative_to(ROOT))] = counts
    return docs, real_hits, placeholders


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="M7 static scan")
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    tests = scan_tests()
    docs, real_hits, placeholders = scan_docs()
    weak_total = sum(
        int(counts.get(name, 0))
        for counts in tests.values()
        for name in TEST_PATTERNS
    )
    without_assertions = sorted(
        name for name, counts in tests.items() if int(counts.get("assert_calls", 0)) == 0
    )
    result = {
        "test_files": len(tests),
        "weak_total": weak_total,
        "files_without_assertions": without_assertions,
        "doc_files": len(docs),
        "doc_secret_hits": real_hits,
        "doc_placeholder_assignments": placeholders,
        "per_file": tests,
        "docs": docs,
        "ok": weak_total == 0 and real_hits == 0,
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