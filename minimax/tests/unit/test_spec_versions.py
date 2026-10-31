import unittest
from pathlib import Path

from context_module.adapters.seekdb.in_memory import InMemorySpecStore
from context_module.core.errors import SpecVersionConflict
from context_module.ingestion.service import SpecIngestionService
from context_module.ingestion.spec_parser import parse_spec_file

ROOT = Path(__file__).resolve().parents[2]


class SpecVersionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.v1 = parse_spec_file(ROOT / "specs" / "v1" / "forecast-cost.md")
        self.v2 = parse_spec_file(ROOT / "specs" / "v2" / "forecast-cost.md")
        self.store = InMemorySpecStore()
        self.service = SpecIngestionService(self.store)

    def test_v1_and_v2_share_the_same_source_id(self) -> None:
        self.assertEqual(self.v1.source_id, "spec:forecast-cost")
        self.assertEqual(self.v1.source_id, self.v2.source_id)
        self.assertEqual(self.v1.version, 1)
        self.assertEqual(self.v2.version, 2)

    def test_v2_replaces_v1_as_active_and_keeps_v1_auditable(self) -> None:
        self.service.ingest(self.v1)
        self.assertEqual(self.store.get_active(self.v1.source_id).version, 1)

        self.service.ingest(self.v2)
        active = self.store.get_active(self.v1.source_id)
        self.assertIsNotNone(active)
        self.assertEqual(active.version, 2)
        self.assertEqual(active.status, "active")

        historical = self.store.get_version(self.v1.source_id, 1)
        self.assertIsNotNone(historical)
        self.assertEqual(historical.status, "superseded")

        versions = self.store.list_versions(self.v1.source_id)
        self.assertEqual([item.version for item in versions], [2, 1])
        self.assertEqual([item.status for item in versions], ["active", "superseded"])

    def test_updated_content_is_used_not_the_old_content(self) -> None:
        self.service.ingest(self.v1)
        self.service.ingest(self.v2)
        active = self.store.get_active(self.v1.source_id)
        self.assertIn("value: null", active.content)
        self.assertIn("PARTIAL", active.content)
        self.assertNotIn("still return the numeric estimate", active.content)

    def test_reimporting_an_old_version_is_rejected(self) -> None:
        self.service.ingest(self.v1)
        self.service.ingest(self.v2)
        with self.assertRaises(SpecVersionConflict):
            self.service.ingest(self.v1)

    def test_history_can_be_inspected_but_is_not_active(self) -> None:
        self.service.ingest(self.v1)
        self.service.ingest(self.v2)
        active = self.store.get_active(self.v1.source_id)
        old = self.store.get_version(self.v1.source_id, 1)
        self.assertNotEqual(active.content, old.content)
        self.assertEqual(old.status, "superseded")


if __name__ == "__main__":
    unittest.main()