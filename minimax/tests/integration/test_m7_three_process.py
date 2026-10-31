"""M7 E1 integration test: three independent OS processes, mock HTTP only."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from m7_e1_three_process import run  # noqa: E402


class ThreeProcessIntegrationTests(unittest.TestCase):
    def test_e1_three_real_os_processes(self) -> None:
        result = run()
        self.assertTrue(result["ok"], json.dumps(result, ensure_ascii=False)[:8000])
        self.assertEqual(result["layer"], "E1")
        self.assertTrue(result["mock_http_service"])
        self.assertFalse(result["real_powercontext_api"])
        self.assertFalse(result["e2_verified"])
        self.assertEqual(len(result["pids"]), 3)
        self.assertEqual(len(set(result["pids"])), 3)
        modes = [client["mode"] for client in result["clients"]]
        self.assertEqual(modes, ["init", "resume", "verify"])
        for client in result["clients"]:
            self.assertEqual(client["exit_code"], 0, client)
            self.assertTrue(client["assertions"], client)
            self.assertTrue(all(client["assertions"].values()), client)
        self.assertTrue(result["checks"]["three_separate_os_processes"])
        self.assertTrue(result["checks"]["state_has_two_artifacts"])
        self.assertTrue(result["checks"]["resume_loaded_prior_artifact"])
        self.assertTrue(result["checks"]["second_state_context_points_to_first"])
        self.assertTrue(result["checks"]["second_state_completed_prior_work"])
        self.assertTrue(result["checks"]["verify_context_contains_both_tasks"])


if __name__ == "__main__":
    unittest.main()