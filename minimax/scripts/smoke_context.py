"""Offline smoke check: build one context bundle from v2 and local refs.

Run from the ``minimax/`` directory:

    python scripts/smoke_context.py

No database, network, or model API is used.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context_module.adapters.powercontext.in_memory import InMemoryTaskStateStore
from context_module.adapters.seekdb.in_memory import InMemorySourceIndex, InMemorySpecStore
from context_module.api.contract import ContextResponse
from context_module.core.models import SourceRef, TaskState, Verification
from context_module.ingestion.service import SpecIngestionService
from context_module.ingestion.spec_parser import parse_spec_file
from context_module.retrieval.context_builder import ContextBuilder


def main() -> int:
    specs = InMemorySpecStore()
    evidence = InMemorySourceIndex()
    tasks = InMemoryTaskStateStore()

    SpecIngestionService(specs).ingest(parse_spec_file(ROOT / "specs" / "v2" / "forecast-cost.md"))
    evidence.add(
        SourceRef(
            source_id="code:metrics",
            source_type="code",
            path="examples/target_project/src/metrics.mjs",
            title="Agent evaluation metrics",
            line_start=1,
            line_end=173,
            commit="fixture",
        ),
        "agent evaluation metrics: estimateCost, summarize, planned-call forecast target",
    )
    evidence.add(
        SourceRef(
            source_id="test:forecast-cost",
            source_type="test",
            path="examples/target_project/tests/forecast-cost.test.mjs",
            title="Forecast cost target tests",
            line_start=1,
            line_end=88,
            commit="fixture",
        ),
        "forecastCost plannedCalls PARTIAL lowerBound MISSING_USAGE",
    )
    tasks.save(
        TaskState(
            task_id="task-smoke-001",
            objective="Implement forecastCost without fabricating missing usage",
            spec_source_id="spec:forecast-cost",
            spec_version=2,
            completed=("Preserve existing metrics tests",),
            todo=("Implement forecastCost", "Run target and regression tests"),
            verification=(
                Verification(
                    name="preserved metrics baseline",
                    status="PASS",
                    command="node --test tests/metrics.test.mjs",
                    output_excerpt="4 passed",
                    recorded_at="2026-10-31T00:00:00+08:00",
                ),
            ),
        )
    )

    bundle = ContextBuilder(specs, evidence, tasks).build(
        "task-smoke-001",
        "Implement forecastCost for planned calls",
        "spec:forecast-cost",
    )
    payload = ContextResponse.from_bundle(bundle).__dict__
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)

    output: Path | None = None
    if len(sys.argv) == 3 and sys.argv[1] == "--output":
        output = Path(sys.argv[2])
    elif len(sys.argv) != 1:
        print("usage: python scripts/smoke_context.py [--output PATH]", file=sys.stderr)
        return 2

    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())