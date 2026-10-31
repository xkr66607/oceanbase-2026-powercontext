import unittest
from pathlib import Path

from context_module.adapters.powercontext.in_memory import InMemoryTaskStateStore
from context_module.adapters.seekdb.in_memory import InMemorySourceIndex, InMemorySpecStore
from context_module.core.models import SourceRef, TaskState
from context_module.ingestion.service import SpecIngestionService
from context_module.ingestion.spec_parser import parse_spec_file
from context_module.retrieval.context_builder import ContextBuilder

ROOT = Path(__file__).resolve().parents[2]


class SpecUpdateFlowTest(unittest.TestCase):
    def test_reimported_v2_is_the_only_context_spec(self) -> None:
        specs = InMemorySpecStore()
        service = SpecIngestionService(specs)
        service.ingest(parse_spec_file(ROOT / "specs" / "v1" / "forecast-cost.md"))
        service.ingest(parse_spec_file(ROOT / "specs" / "v2" / "forecast-cost.md"))

        evidence = InMemorySourceIndex()
        evidence.add(
            SourceRef(
                source_id="code:metrics",
                source_type="code",
                path="examples/target_project/src/metrics.mjs",
                title="Agent evaluation metrics",
                line_start=1,
                line_end=173,
            ),
            "metrics estimateCost planned-call forecast target",
        )
        evidence.add(
            SourceRef(
                source_id="test:forecast-cost",
                source_type="test",
                path="examples/target_project/tests/forecast-cost.test.mjs",
                title="Forecast cost target tests",
                line_start=1,
                line_end=88,
            ),
            "forecastCost plannedCalls PARTIAL lowerBound",
        )
        tasks = InMemoryTaskStateStore()
        tasks.save(
            TaskState(
                task_id="task-integration-001",
                objective="Implement forecastCost",
                spec_source_id="spec:forecast-cost",
                spec_version=2,
                todo=("Implement forecastCost",),
            )
        )

        bundle = ContextBuilder(specs, evidence, tasks).build(
            "task-integration-001",
            "Implement forecastCost for planned calls",
            "spec:forecast-cost",
        )
        self.assertEqual(bundle.spec_version, 2)
        self.assertIn("value: null", bundle.specs[0].excerpt)
        self.assertNotIn("numeric estimate", bundle.specs[0].excerpt)
        self.assertEqual(bundle.trace["active_spec_version"], 2)
        self.assertEqual(len(bundle.code), 1)
        self.assertEqual(len(bundle.tests), 1)


if __name__ == "__main__":
    unittest.main()