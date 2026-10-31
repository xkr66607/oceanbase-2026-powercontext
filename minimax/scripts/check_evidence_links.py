"""Check relative Markdown links and image targets in the delivery docs.

The historical reports contain many cross-links.  This guard only checks local
targets; external URLs are intentionally not fetched.  Missing local targets
are reported with the source file and line so a reviewer can fix the document
rather than silently trusting it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP_PARTS = {".venv", ".venv-seekdb", ".data", "__pycache__", ".git"}
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def markdown_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*.md"):
        if any(part in SKIP_PARTS for part in path.parts):
            continue
        files.append(path)
    return sorted(files)


def strip_target(value: str) -> str:
    value = value.strip()
    if value.startswith("<") and ">" in value:
        value = value[1 : value.index(">")]
    else:
        value = value.split()[0] if value.split() else value
    return value.strip().strip("'\"")


def check_file(path: Path) -> list[str]:
    errors: list[str] = []
    in_fence = False
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in LINK_RE.finditer(line):
            target = strip_target(match.group(1))
            if not target or target.startswith(("#", "http://", "https://", "mailto:", "file://")):
                continue
            if target.startswith(("data:", "javascript:")):
                errors.append(f"{path}:{line_number}: unsupported link scheme {target!r}")
                continue
            clean = unquote(target.split("#", 1)[0])
            resolved = (path.parent / clean).resolve()
            if not resolved.exists():
                errors.append(f"{path}:{line_number}: missing local target {target!r} -> {resolved}")
    return errors


def main() -> int:
    files = markdown_files()
    errors: list[str] = []
    for path in files:
        errors.extend(check_file(path))
    print(f"CHECKED_MARKDOWN={len(files)}")
    for error in errors:
        print(f"[FAIL] {error}")
    if errors:
        print(f"BROKEN_LINKS={len(errors)}")
        return 1
    print("BROKEN_LINKS=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())