"""Shared helpers for the M3 self-contained demo.

This module is deliberately a thin orchestration layer over the frozen M2
implementations.  It does not reimplement SeekDB retrieval, spec replacement,
or PowerContext state persistence; it calls the existing adapters.

The local demo owns only its own isolated SeekDB directory and never writes
into the M2 evidence data directory.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context_module.adapters.powercontext.in_memory import InMemoryTaskStateStore  # noqa: E402
from context_module.adapters.seekdb.adapter import (  # noqa: E402
    DEFAULT_DATABASE,
    SeekDBAdapter,
)
from context_module.api.contract import ContextResponse  # noqa: E402
from context_module.core.models import SourceRef, TaskState, Verification  # noqa: E402
from context_module.ingestion.service import SpecIngestionService  # noqa: E402
from context_module.ingestion.spec_parser import parse_spec_file  # noqa: E402
from context_module.retrieval.context_builder import ContextBuilder  # noqa: E402

SPEC_SOURCE_ID = "spec:forecast-cost"
DEMO_DATABASE = "minimax_m3"
DEFAULT_DB = ROOT / ".data" / "seekdb_m3"
DEFAULT_DEMO_TASK = "m3-demo-task-001"
TARGET_PROJECT = ROOT / "examples" / "target_project"
V1_PATH = ROOT / "specs" / "v1" / "forecast-cost.md"
V2_PATH = ROOT / "specs" / "v2" / "forecast-cost.md"
CODE_PATH = TARGET_PROJECT / "src" / "metrics.mjs"
TARGET_TEST_PATH = TARGET_PROJECT / "tests" / "forecast-cost.test.mjs"
REGRESSION_TEST_PATH = TARGET_PROJECT / "tests" / "metrics.test.mjs"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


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


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable(payload), ensure_ascii=False, indent=2), encoding="utf-8")


def assert_safe_demo_path(path: Path, reset: bool = False) -> Path:
    """Refuse to recursively delete a path outside this worktree's .data/."""

    resolved = path.resolve()
    data_root = (ROOT / ".data").resolve()
    if reset and (data_root not in resolved.parents or resolved == data_root):
        raise SystemExit(f"refusing to reset outside or at {data_root}: {resolved}")
    return resolved


def open_store(db_path: str | Path, database: str = DEMO_DATABASE) -> SeekDBAdapter:
    store = SeekDBAdapter(str(Path(db_path)), database=database)
    store.connect()
    store.initialize_schema()
    return store


def seed_engineering_evidence(store: SeekDBAdapter) -> list[dict[str, Any]]:
    """Index the current code and both test files; ON DUPLICATE is idempotent."""

    for required in (V1_PATH, V2_PATH, CODE_PATH, TARGET_TEST_PATH, REGRESSION_TEST_PATH):
        if not required.is_file():
            raise SystemExit(f"missing required source: {required}")

    head = git_head()
    code_text = CODE_PATH.read_text(encoding="utf-8")
    target_test_text = TARGET_TEST_PATH.read_text(encoding="utf-8")
    regression_test_text = REGRESSION_TEST_PATH.read_text(encoding="utf-8")
    rows = [
        (
            SourceRef(
                source_id="code:metrics",
                source_type="code",
                path="minimax/examples/target_project/src/metrics.mjs",
                title="metrics.mjs (current implementation, including forecastCost)",
                line_start=1,
                line_end=max(1, len(code_text.splitlines())),
                version=sha256_bytes(code_text.encode("utf-8"))[:12],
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
                line_start=1,
                line_end=max(1, len(target_test_text.splitlines())),
                version=sha256_bytes(target_test_text.encode("utf-8"))[:12],
                commit=head,
            ),
            target_test_text,
        ),
        (
            SourceRef(
                source_id="test:metrics-existing",
                source_type="test",
                path="minimax/examples/target_project/tests/metrics.test.mjs",
                title="metrics.test.mjs (four regression tests; unchanged)",
                line_start=1,
                line_end=max(1, len(regression_test_text.splitlines())),
                version=sha256_bytes(regression_test_text.encode("utf-8"))[:12],
                commit=head,
            ),
            regression_test_text,
        ),
    ]
    for reference, excerpt in rows:
        store.add(reference, excerpt)
    return [
        {
            "source_id": ref.source_id,
            "source_type": ref.source_type,
            "path": ref.path,
            "version": ref.version,
            "bytes": len(excerpt.encode("utf-8")),
        }
        for ref, excerpt in rows
    ]


def ensure_v1(store: SeekDBAdapter) -> dict[str, Any]:
    active = store.active_version_number(SPEC_SOURCE_ID)
    if active is None:
        result = SpecIngestionService(store).ingest(parse_spec_file(V1_PATH))
        return {"action": "ingested", "active_version": result.version, "result": jsonable(result)}
    if active == 1:
        return {"action": "kept_existing", "active_version": 1}
    return {
        "action": "skipped_higher_active_version",
        "active_version": active,
        "note": "setup preserves an already-upgraded v2+ database",
    }


def ensure_v2(store: SeekDBAdapter) -> dict[str, Any]:
    active = store.active_version_number(SPEC_SOURCE_ID)
    if active is None:
        first = ensure_v1(store)
        active = store.active_version_number(SPEC_SOURCE_ID)
    else:
        first = {"action": "not_needed"}
    if active == 1:
        result = SpecIngestionService(store).ingest(parse_spec_file(V2_PATH))
        return {"action": "ingested", "active_version": result.version, "result": jsonable(result), "v1_step": first}
    if active is not None and active >= 2:
        return {"action": "kept_existing", "active_version": active, "v1_step": first}
    raise RuntimeError(f"unexpected active version: {active!r}")


def retrieval_rows(store: SeekDBAdapter, version: int, query: str, limit: int = 3) -> list[dict[str, Any]]:
    rows = store.retrieve_spec_chunks(SPEC_SOURCE_ID, query, limit=limit, version=version)
    return [
        {
            "chunk_id": row["chunk_id"],
            "source_id": row["source_id"],
            "version": row["version"],
            "heading": row["heading"],
            "is_current": row["is_current"],
            "distance": row["distance"],
        }
        for row in rows
    ]


def status(store: SeekDBAdapter) -> dict[str, Any]:
    versions = store.list_versions(SPEC_SOURCE_ID)
    return {
        "database_version": store._fetchall("SELECT VERSION()")[0][0],
        "active_version": store.active_version_number(SPEC_SOURCE_ID),
        "versions": jsonable(versions),
        "evidence_count": store._fetchall("SELECT COUNT(*) FROM mm_evidence")[0][0],
        "spec_chunk_count": store._fetchall("SELECT COUNT(*) FROM mm_spec_chunks")[0][0],
        "trace_count": store._fetchall("SELECT COUNT(*) FROM mm_retrieval_trace")[0][0],
    }





def build_context(
    store: SeekDBAdapter,
    tasks: InMemoryTaskStateStore,
    *,
    task_id: str,
    task: str,
    spec_version: int | None = None,
) -> ContextResponse:
    builder = ContextBuilder(store, store, tasks)
    bundle = builder.build(
        task_id=task_id,
        task=task,
        spec_source_id=SPEC_SOURCE_ID,
        spec_version=spec_version,
    )
    return ContextResponse.from_bundle(bundle)


def local_context(
    store: SeekDBAdapter,
    *,
    task_id: str,
    spec_version: int,
) -> dict[str, Any]:
    tasks = InMemoryTaskStateStore()
    tasks.save(
        TaskState(
            task_id=task_id,
            objective="Implement forecastCost from the selected specification version",
            spec_source_id=SPEC_SOURCE_ID,
            spec_version=spec_version,
            completed=("Engineering evidence indexed in SeekDB",),
            todo=("Inspect the active spec", "Implement forecastCost", "Run tests"),
            verification=(
                Verification(
                    name="selected spec version",
                    status="PASS",
                    command="scripts/demo_cli.py context",
                    output_excerpt=f"selected_version={spec_version}",
                    recorded_at=utc_now(),
                ),
            ),
        )
    )
    response = build_context(
        store,
        tasks,
        task_id=task_id,
        task="Implement forecastCost for planned calls",
        spec_version=spec_version,
    )
    return jsonable(response)


def demo_sequence(store: SeekDBAdapter) -> dict[str, Any]:
    init = ensure_v1(store)
    evidence = seed_engineering_evidence(store)
    v1_status = status(store)
    v1_rows = retrieval_rows(store, 1, "PARTIAL incomplete coverage numeric value observed rows forecast")
    store.record_trace(
        "m3-v1-retrieval",
        "spec_retrieval",
        "PARTIAL incomplete coverage numeric value observed rows forecast",
        "",
        v1_rows,
    )
    v1_context = local_context(store, task_id="m3-demo-v1", spec_version=1)
    up = ensure_v2(store)
    v2_rows = retrieval_rows(store, 2, "PARTIAL incomplete coverage value null lowerBound planned calls")
    store.record_trace(
        "m3-v2-retrieval",
        "spec_retrieval",
        "PARTIAL incomplete coverage value null lowerBound planned calls",
        "",
        v2_rows,
    )
    v2_context = local_context(store, task_id="m3-demo-v2", spec_version=2)
    final = status(store)
    return {
        "schema": "minimax.m3.demo.v1",
        "started_at": utc_now(),
        "finished_at": utc_now(),
        "db_path": store.path,
        "database": store.database,
        "init": init,
        "evidence": evidence,
        "v1_status": v1_status,
        "v1_retrieval": v1_rows,
        "v1_context": v1_context,
        "upgrade": up,
        "v2_retrieval": v2_rows,
        "v2_context": v2_context,
        "final_status": final,
        "assertions": {
            "v1_available": any(v["version"] == 1 for v in v1_status["versions"]),
            "v1_context_uses_v1": v1_context["spec_version"] == 1,
            "v2_imported": final["active_version"] == 2,
            "v2_only_retrieval": sorted({row["version"] for row in v2_rows}) == [2],
            "v2_context_uses_v2": v2_context["spec_version"] == 2,
            "v1_superseded": any(v["version"] == 1 and v["status"] == "superseded" for v in final["versions"]),
            "code_evidence_present": bool(v2_context["code"]),
            "test_evidence_present": bool(v2_context["tests"]),
        },
    }


def preview_response(response: dict[str, Any]) -> dict[str, Any]:
    return {
        "contract_version": response.get("contract_version"),
        "task_id": response.get("task_id"),
        "spec_source_id": response.get("spec_source_id"),
        "spec_version": response.get("spec_version"),
        "spec_count": len(response.get("specs") or []),
        "code_count": len(response.get("code") or []),
        "test_count": len(response.get("tests") or []),
        "completed_count": len(response.get("completed") or []),
        "todo_count": len(response.get("todo") or []),
        "verification_count": len(response.get("verification") or []),
        "trace": response.get("trace"),
    }


def path_from_cli(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = (ROOT / path).resolve()
    return path