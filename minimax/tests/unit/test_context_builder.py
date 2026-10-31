import unittest
from pathlib import Path

from context_module.adapters.powercontext.in_memory import InMemoryTaskStateStore
from context_module.adapters.seekdb.in_memory import InMemorySourceIndex, InMemorySpecStore
from context_module.api.contract import CONTEXT_CONTRACT_VERSION, ContextResponse
from context_module.core.errors import ContextIncomplete
from context_module.core.models import SourceRef, TaskState, Verification
from context_module.ingestion.service import SpecIngestionService
from context_module.ingestion.spec_parser import parse_spec_file
from context_module.retrieval.context_builder import ContextBuilder

ROOT = Path(__file__).resolve().parents[2]


class ContextBuilderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.specs = InMemorySpecStore()
        self.evidence = InMemorySourceIndex()
        self.tasks = InMemoryTaskStateStore()
        SpecIngestionService(self.specs).ingest(
            parse_spec_file(ROOT / "specs" / "v2" / "forecast-cost.md")
        )
        self.evidence.add(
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
        self.evidence.add(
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
        self.tasks.save(
            TaskState(
                task_id="task-001",
                objective="Implement forecastCost for planned calls",
                spec_source_id="spec:forecast-cost",
                spec_version=2,
                completed=("Read existing estimateCost rules",),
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
                changed_files=("examples/target_project/src/metrics.mjs",),
            )
        )
        self.builder = ContextBuilder(self.specs, self.evidence, self.tasks)

    def test_bundle_contains_spec_code_test_and_task_state(self) -> None:
        bundle = self.builder.build(
            "task-001",
            "Implement forecastCost for planned calls",
            "spec:forecast-cost",
        )
        self.assertEqual(bundle.spec_version, 2)
        self.assertEqual(bundle.specs[0].source_id, "spec:forecast-cost")
        self.assertEqual(bundle.specs[0].version, "2")
        self.assertEqual(len(bundle.code), 1)
        self.assertEqual(len(bundle.tests), 1)
        self.assertEqual(bundle.completed, ("Read existing estimateCost rules",))
        self.assertEqual(len(bundle.todo), 2)
        self.assertEqual(len(bundle.verification), 1)
        self.assertTrue(bundle.trace["task_state_loaded"])
        self.assertEqual(bundle.trace["selected_spec_version"], 2)

    def test_response_contract_is_json_ready(self) -> None:
        bundle = self.builder.build(
            "task-001",
            "Implement forecastCost for planned calls",
            "spec:forecast-cost",
        )
        response = ContextResponse.from_bundle(bundle)
        self.assertEqual(response.contract_version, CONTEXT_CONTRACT_VERSION)
        self.assertEqual(response.spec_version, 2)
        self.assertEqual(len(response.code), 1)
        self.assertEqual(len(response.tests), 1)

    def test_missing_code_or_test_is_a_hard_error(self) -> None:
        empty = InMemorySourceIndex()
        builder = ContextBuilder(self.specs, empty, self.tasks)
        with self.assertRaises(ContextIncomplete):
            builder.build(
                "task-001",
                "Implement forecastCost for planned calls",
                "spec:forecast-cost",
            )

    def test_task_bound_to_another_spec_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.builder.build(
                "task-001",
                "Implement forecastCost for planned calls",
                "spec:other",
            )


if __name__ == "__main__":
    unittest.main()