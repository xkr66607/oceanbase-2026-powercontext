"""Post-hoc SHA256 snapshot of the Python sources used by the M9 E2 run.

This is deliberately an *after-the-fact* snapshot.  The M9 E2 result JSON was
not modified and did not embed these hashes at runtime.  The snapshot makes
the current source tree auditable and associates it with the frozen E2 raw
evidence without claiming that the snapshot existed when E2 ran.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
DEFAULT_OUTPUT = EVIDENCE / "m11_e2_source_hashes.json"

E2_SOURCE_PATHS = (
    "scripts/m3_powercontext_roundtrip.py",
    "scripts/evidence_guards.py",
)
E2_EVIDENCE_PATHS = (
    "evidence/m9_e2_three_process.json",
    "evidence/m9_e2/m3_pc_init.json",
    "evidence/m9_e2/m3_pc_resume.json",
    "evidence/m9_e2/m3_pc_verify.json",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rel(path: Path) -> str:
    return path.resolve().relative_to(ROOT.resolve()).as_posix()


def source_files() -> list[Path]:
    paths = [ROOT / item for item in E2_SOURCE_PATHS]
    paths.extend(sorted((ROOT / "context_module").rglob("*.py")))
    seen: set[Path] = set()
    result: list[Path] = []
    for path in paths:
        if "__pycache__" in path.parts:
            continue
        resolved = path.resolve()
        if resolved in seen:
            continue
        if not resolved.is_file():
            raise FileNotFoundError(f"missing E2 source file: {resolved}")
        seen.add(resolved)
        result.append(resolved)
    return result


def git_head() -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def build_manifest() -> dict[str, Any]:
    sources = []
    for path in source_files():
        sources.append(
            {
                "path": rel(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "role": "e2_entry"
                if rel(path) == "scripts/m3_powercontext_roundtrip.py"
                else (
                    "e2_guard_dependency"
                    if rel(path) == "scripts/evidence_guards.py"
                    else "e2_context_module"
                ),
            }
        )

    evidence = []
    for item in E2_EVIDENCE_PATHS:
        path = ROOT / item
        if not path.is_file():
            raise FileNotFoundError(f"missing E2 evidence: {path}")
        evidence.append(
            {
                "path": item,
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
                "role": "m9_e2_raw_evidence",
            }
        )

    return {
        "schema": "minimax.m11.e2_source_hashes.v1",
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "git_head": git_head(),
        "disclaimer": (
            "Post-hoc source snapshot generated after the M9 E2 run; these hashes "
            "were not embedded in or recorded by the original E2 execution and "
            "must not be described as runtime attestation."
        ),
        "runtime_evidence_is_historical": True,
        "source_files": sources,
        "source_file_count": len(sources),
        "e2_evidence": evidence,
        "e2_evidence_count": len(evidence),
        "checks": {
            "all_source_files_hashed": all(
                len(item["sha256"]) == 64 for item in sources
            ),
            "e2_evidence_present": all(item["bytes"] > 0 for item in evidence),
        },
        "ok": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write post-hoc E2 source hashes")
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    manifest = build_manifest()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if manifest["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())