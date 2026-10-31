import unittest

from context_module.api import (
    API_PREFIX,
    CONTEXT_CONTRACT_VERSION,
    ENDPOINTS,
    HealthResponse,
    IngestResponse,
    TaskSaveRequest,
)


class ApiContractTest(unittest.TestCase):
    def test_endpoint_table_covers_the_m1_contract(self) -> None:
        self.assertEqual(API_PREFIX, "/api")
        self.assertEqual(ENDPOINTS["health"], "GET /api/health")
        self.assertEqual(ENDPOINTS["context"], "POST /api/context")
        self.assertEqual(ENDPOINTS["ingest"], "POST /api/ingest")
        self.assertEqual(ENDPOINTS["task"], "GET /api/tasks/{task_id}")
        self.assertEqual(ENDPOINTS["task_save"], "PUT /api/tasks/{task_id}")

    def test_health_and_ingest_shapes_are_serializable(self) -> None:
        health = HealthResponse(status="ok")
        self.assertEqual(health.contract_version, CONTEXT_CONTRACT_VERSION)
        self.assertEqual(health.storage["spec_evidence"], "seekdb")

        ingested = IngestResponse(
            source_id="spec:forecast-cost",
            version=2,
            status="active",
            content_hash="0" * 64,
            active_version=2,
        )
        self.assertEqual(ingested.active_version, 2)

    def test_task_save_request_carries_state_without_a_db_dependency(self) -> None:
        request = TaskSaveRequest(
            objective="Implement forecastCost",
            spec_source_id="spec:forecast-cost",
            spec_version=2,
            completed=("baseline",),
            todo=("implement",),
        )
        self.assertEqual(request.spec_version, 2)
        self.assertEqual(request.todo, ("implement",))


if __name__ == "__main__":
    unittest.main()