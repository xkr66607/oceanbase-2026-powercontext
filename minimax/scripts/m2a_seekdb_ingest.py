"""M2-A evidence run: real SeekDB, versioned specs, v1 -> v2 replacement.

Run with the isolated interpreter::

    minimax/.venv-seekdb/Scripts/python.exe -B minimax/scripts/m2a_seekdb_ingest.py

The script intentionally resets only its own isolated data directory and its own
database.  It prints the actual SQL and the actual query result rows; no value in
the evidence file is synthesized.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context_module.adapters.seekdb.adapter import (  # noqa: E402
    DEFAULT_DATABASE,
    SeekDBAdapter,
    deterministic_embedding,
)
from context_module.ingestion.service import SpecIngestionService  # noqa: E402
from context_module.ingestion.spec_parser import parse_spec_file  # noqa: E402
from context_module.core.models import SourceRef  # noqa: E402


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def git_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
    except Exception:
        return ""


def jsonable(value: Any) -> Any:
    if isinstance(value, tuple):
        return [jsonable(item) for item in value]
    if isinstance(value, list):
        return [jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if hasattr(value, "__dataclass_fields__"):
        return jsonable(asdict(value))
    return value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--db",
        default=str(ROOT / ".data" / "seekdb_m2"),
        help="isolated SeekDB data directory",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="remove the isolated database directory before the run",
    )
    args = parser.parse_args()

    db_path = Path(args.db)
    expected_parent = (ROOT / ".data").resolve()
    if expected_parent not in db_path.resolve().parents:
        raise SystemExit(f"refusing to reset outside {expected_parent}: {db_path}")
    if args.reset and db_path.exists():
        shutil.rmtree(db_path)
    db_path.mkdir(parents=True, exist_ok=True)

    v1_path = ROOT / "specs" / "v1" / "forecast-cost.md"
    v2_path = ROOT / "specs" / "v2" / "forecast-cost.md"
    code_path = ROOT / "examples" / "target_project" / "src" / "metrics.mjs"
    test_path = ROOT / "examples" / "target_project" / "tests" / "forecast-cost.test.mjs"
    existing_test_path = ROOT / "examples" / "target_project" / "tests" / "metrics.test.mjs"

    for required in (v1_path, v2_path, code_path, test_path, existing_test_path):
        if not required.is_file():
            raise SystemExit(f"missing required source: {required}")

    code_text = code_path.read_text(encoding="utf-8")
    test_text = test_path.read_text(encoding="utf-8")
    existing_test_text = existing_test_path.read_text(encoding="utf-8")
    head = git_head()

    adapter = SeekDBAdapter(str(db_path), database=DEFAULT_DATABASE)
    adapter.connect()
    adapter.initialize_schema()

    # The service enforces monotonic versions; the adapter performs the actual
    # transaction that clears the old active pointer and inserts the new rows.
    ingestion = SpecIngestionService(adapter)
    v1 = parse_spec_file(v1_path)
    v2 = parse_spec_file(v2_path)

    evidence_added = []

    steps: list[dict[str, Any]] = []
    trace: dict[str, Any] = {
        "schema": "minimax.m2a.seekdb-trace.v1",
        "started_at": utc_now(),
        "seekdb_path": str(db_path),
        "database": DEFAULT_DATABASE,
        "git_head": head,
        "sources": {
            "v1": {"path": str(v1_path.relative_to(ROOT)), "content_hash": v1.content_hash},
            "v2": {"path": str(v2_path.relative_to(ROOT)), "content_hash": v2.content_hash},
            "code": {
                "path": "minimax/examples/target_project/src/metrics.mjs",
                "bytes": len(code_text.encode("utf-8")),
                "content_hash": sha256_text(code_text),
            },
            "test": {
                "path": "minimax/examples/target_project/tests/forecast-cost.test.mjs",
                "bytes": len(test_text.encode("utf-8")),
                "content_hash": sha256_text(test_text),
            },
        },
    }

    # ------------------------------------------------------------------
    # 1. Empty database before the first spec.
    # ------------------------------------------------------------------
    empty_specs = adapter._fetchall("SELECT COUNT(*) FROM mm_spec_versions")
    empty_evidence = adapter._fetchall("SELECT COUNT(*) FROM mm_evidence")
    steps.append(
        {
            "step": "empty_state",
            "sql": [
                "SELECT COUNT(*) FROM mm_spec_versions",
                "SELECT COUNT(*) FROM mm_evidence",
            ],
            "rows": {"spec_versions": empty_specs, "evidence": empty_evidence},
            "empty": empty_specs[0][0] == 0 and empty_evidence[0][0] == 0,
        }
    )

    evidence_added = []
    for reference, excerpt in (
        (
            SourceRef(
                source_id="code:metrics",
                source_type="code",
                path="minimax/examples/target_project/src/metrics.mjs",
                title="metrics.mjs (estimateCost exists; forecastCost absent)",
                line_start=15,
                line_end=58,
                version=sha256_text(code_text)[:12],
                commit=head,
            ),
            code_text,
        ),
        (
            SourceRef(
                source_id="test:forecast-cost",
                source_type="test",
                path="minimax/examples/target_project/tests/forecast-cost.test.mjs",
                title="forecast-cost.test.mjs (six target tests; unchanged)",
                line_start=26,
                line_end=81,
                version=sha256_text(test_text)[:12],
                commit=head,
            ),
            test_text,
        ),
        (
            SourceRef(
                source_id="test:metrics-existing",
                source_type="test",
                path="minimax/examples/target_project/tests/metrics.test.mjs",
                title="metrics.test.mjs (four preserved regression tests)",
                line_start=1,
                line_end=max(1, len(existing_test_text.splitlines())),
                version=sha256_text(existing_test_text)[:12],
                commit=head,
            ),
            existing_test_text,
        ),
    ):
        adapter.add(reference, excerpt)
        evidence_added.append(reference)

    # ------------------------------------------------------------------
    # 2. Ingest v1, then retrieve it.
    # ------------------------------------------------------------------
    v1_result = ingestion.ingest(v1)
    v1_query = "PARTIAL incomplete coverage numeric value observed rows forecast"
    v1_rows = adapter.retrieve_spec_chunks("spec:forecast-cost", v1_query, limit=3)
    adapter.record_trace("m2a-v1-retrieval", "spec_retrieval", v1_query, v1_rows[0]["sql"] if v1_rows else "", v1_rows)
    v1_snapshot = adapter.snapshot_spec_rows("spec:forecast-cost")
    steps.append(
        {
            "step": "ingest_v1",
            "version_record": jsonable(v1_result),
            "query": v1_query,
            "sql": v1_rows[0]["sql"] if v1_rows else "",
            "rows": [
                {key: row[key] for key in ("chunk_id", "source_id", "version", "heading", "is_current", "distance")}
                for row in v1_rows
            ],
            "returned_versions": sorted({row["version"] for row in v1_rows}),
            "active_version": adapter.active_version_number("spec:forecast-cost"),
            "snapshot": jsonable(v1_snapshot),
        }
    )

    # ------------------------------------------------------------------
    # 3. Ingest v2.  This is the transactional replacement under test.
    # ------------------------------------------------------------------
    v2_result = ingestion.ingest(v2)
    v2_query = "PARTIAL incomplete coverage value null lowerBound planned calls"
    v2_rows = adapter.retrieve_spec_chunks("spec:forecast-cost", v2_query, limit=3)
    adapter.record_trace("m2a-v2-retrieval", "spec_retrieval", v2_query, v2_rows[0]["sql"] if v2_rows else "", v2_rows)
    v2_snapshot = adapter.snapshot_spec_rows("spec:forecast-cost")
    versions = adapter.list_versions("spec:forecast-cost")
    active_version = adapter.active_version_number("spec:forecast-cost")
    old_version = adapter.get_version("spec:forecast-cost", 1)
    current_version = adapter.get_version("spec:forecast-cost", 2)
    all_v1_chunks = adapter._fetchall(
        "SELECT chunk_id, version, is_current FROM mm_spec_chunks "
        "WHERE source_id = 'spec:forecast-cost' AND version = 1 ORDER BY seq"
    )
    all_v2_chunks = adapter._fetchall(
        "SELECT chunk_id, version, is_current FROM mm_spec_chunks "
        "WHERE source_id = 'spec:forecast-cost' AND version = 2 ORDER BY seq"
    )
    returned_versions = sorted({row["version"] for row in v2_rows})
    assert active_version == 2, f"expected active version 2, got {active_version}"
    assert returned_versions == [2], f"expected only v2 chunks, got {returned_versions}"
    assert all(row[2] == 0 for row in all_v1_chunks), "v1 chunks still current"
    assert all(row[2] == 1 for row in all_v2_chunks), "v2 chunks not current"
    assert old_version is not None and old_version.status == "superseded"
    assert current_version is not None and current_version.status == "active"
    assert "value: null" in (current_version.content or "") or "`value` must be `null`" in (current_version.content or "")
    steps.append(
        {
            "step": "ingest_v2_and_replace_active",
            "version_record": jsonable(v2_result),
            "query": v2_query,
            "sql": v2_rows[0]["sql"] if v2_rows else "",
            "rows": [
                {key: row[key] for key in ("chunk_id", "source_id", "version", "heading", "is_current", "distance")}
                for row in v2_rows
            ],
            "returned_versions": returned_versions,
            "active_version": active_version,
            "versions": jsonable(versions),
            "v1_chunks": jsonable(all_v1_chunks),
            "v2_chunks": jsonable(all_v2_chunks),
            "snapshot": jsonable(v2_snapshot),
        }
    )

    # ------------------------------------------------------------------
    # 4. Evidence retrieval from the same SeekDB instance.
    # ------------------------------------------------------------------
    code_query = "forecastCost planned calls partial lowerBound metrics"
    test_query = "forecastCost complete coverage partial missing usage target tests"
    code_rows = adapter.find("code", code_query, limit=3)
    test_rows = adapter.find("test", test_query, limit=3)
    steps.append(
        {
            "step": "code_test_evidence_retrieval",
            "code_query": code_query,
            "code_rows": [
                {
                    "source_id": ref.source_id,
                    "source_type": ref.source_type,
                    "path": ref.path,
                    "version": ref.version,
                    "commit": ref.commit,
                    "distance": ref.score,
                    "excerpt_bytes": len(excerpt.encode("utf-8")),
                    "excerpt_sha256": sha256_text(excerpt),
                }
                for ref, excerpt in code_rows
            ],
            "test_query": test_query,
            "test_rows": [
                {
                    "source_id": ref.source_id,
                    "source_type": ref.source_type,
                    "path": ref.path,
                    "version": ref.version,
                    "commit": ref.commit,
                    "distance": ref.score,
                    "excerpt_bytes": len(excerpt.encode("utf-8")),
                    "excerpt_sha256": sha256_text(excerpt),
                }
                for ref, excerpt in test_rows
            ],
        }
    )

    # ------------------------------------------------------------------
    # 5. Schema and trace audit.
    # ------------------------------------------------------------------
    indexes = {
        "mm_spec_chunks": adapter._fetchall("SHOW INDEX FROM mm_spec_chunks"),
        "mm_evidence": adapter._fetchall("SHOW INDEX FROM mm_evidence"),
    }
    trace_rows = adapter._fetchall(
        "SELECT trace_id, trace_type, query_text, created_at FROM mm_retrieval_trace ORDER BY created_at"
    )
    steps.append(
        {
            "step": "schema_and_trace_audit",
            "indexes": jsonable(indexes),
            "trace_rows": jsonable(trace_rows),
        }
    )

    trace.update(
        {
            "finished_at": utc_now(),
            "steps": steps,
            "assertions": {
                "empty_before_import": steps[0]["empty"],
                "v1_active_after_v1": steps[1]["active_version"] == 1,
                "v2_active_after_v2": active_version == 2,
                "v2_only_returned": returned_versions == [2],
                "v1_chunks_superseded": all(row[2] == 0 for row in all_v1_chunks),
                "v2_chunks_current": all(row[2] == 1 for row in all_v2_chunks),
                "v1_status_superseded": old_version.status == "superseded",
                "v2_status_active": current_version.status == "active",
                "code_evidence_found": bool(code_rows),
                "test_evidence_found": bool(test_rows),
            },
            "sql_log": adapter.sql_log,
        }
    )

    out_dir = ROOT / "evidence"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "m2a_seekdb_run.json"
    out_path.write_text(json.dumps(jsonable(trace), ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(jsonable(trace["assertions"]), ensure_ascii=False, indent=2))
    print("evidence_rows", len(evidence_added))
    print("db_path", db_path)
    print("output", out_path)
    print("active_version", active_version)
    print("returned_versions", returned_versions)
    print("versions", [(v.version, v.status) for v in versions])
    adapter.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())