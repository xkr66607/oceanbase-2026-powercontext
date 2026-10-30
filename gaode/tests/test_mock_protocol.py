"""Protocol-fidelity tests for the mock MCP server.

The tool list is compared to ``official_contract.json``, which was captured from the
real ``@amap/amap-maps-mcp-server@0.0.8`` process on 2026-10-30.  The payload values
below are synthetic.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from fixtures import ORIGIN_COORD, err, ok, scenario, stub
from mcp_client import MockMCPClient

HERE = Path(__file__).resolve().parent
CONTRACT = json.loads((HERE / "official_contract.json").read_text(encoding="utf-8"))
TOOL_NAMES = ["maps_geo", "maps_around_search", "maps_text_search",
              "maps_search_detail", "maps_direction_walking"]


class TestMockProtocol(unittest.TestCase):
    def test_initialize_returns_published_protocol_and_server_info(self):
        with MockMCPClient(scenario()) as client:
            result = client.initialize()
        self.assertEqual(result["protocolVersion"], CONTRACT["protocolVersion"])
        self.assertEqual(result["serverInfo"], CONTRACT["serverInfo"])
        self.assertEqual(result["capabilities"], {"tools": {}})

    def test_tools_list_matches_captured_official_schemas(self):
        with MockMCPClient(scenario()) as client:
            client.initialize()
            tools = client.tools_list()
        self.assertEqual([tool["name"] for tool in tools], TOOL_NAMES)
        for actual, expected in zip(tools, CONTRACT["tools"]):
            with self.subTest(tool=expected["name"]):
                self.assertEqual(actual, expected)
                self.assertEqual(actual["inputSchema"]["type"], "object")
                for prop in actual["inputSchema"]["properties"].values():
                    self.assertEqual(prop["type"], "string")

    def test_success_envelope_is_json_text_without_coordinates(self):
        data = scenario(around=[ok({"pois": [stub("P1", "测试POI", "测试地址")]})])
        with MockMCPClient(data) as client:
            client.initialize()
            response = client.call("maps_around_search",
                                   {"location": ORIGIN_COORD, "keywords": "咖啡", "radius": "1000"})
        self.assertIs(response["isError"], False)
        self.assertEqual(response["content"][0]["type"], "text")
        body = json.loads(response["content"][0]["text"])
        self.assertEqual(body["pois"][0]["id"], "P1")
        self.assertNotIn("location", body["pois"][0])

    def test_error_envelope_is_non_json_text_with_iserror(self):
        data = scenario(around=[err("Around Search failed: INVALID_USER_KEY")])
        with MockMCPClient(data) as client:
            client.initialize()
            response = client.call("maps_around_search",
                                   {"location": ORIGIN_COORD, "keywords": "咖啡", "radius": "1000"})
        self.assertIs(response["isError"], True)
        text = response["content"][0]["text"]
        self.assertRegex(text, r"^[A-Z][A-Za-z ]+ failed: INVALID_USER_KEY$")
        with self.assertRaises(json.JSONDecodeError):
            json.loads(text)

    def test_unknown_tool_is_an_error(self):
        with MockMCPClient(scenario()) as client:
            client.initialize()
            response = client.call("maps_walking", {"origin": ORIGIN_COORD, "destination": ORIGIN_COORD})
        self.assertIs(response["isError"], True)
        self.assertIn("Unknown tool", response["content"][0]["text"])

    def test_contract_fixture_is_traceable(self):
        self.assertIn("@amap/amap-maps-mcp-server", CONTRACT["source"])
        self.assertIn("0.0.8", CONTRACT["source"])
        self.assertEqual(CONTRACT["captured_at"], "2026-10-30")
        self.assertEqual(CONTRACT["protocolVersion"], "2024-11-05")
        self.assertEqual(len(CONTRACT["tools"]), 5)
        self.assertEqual([tool["name"] for tool in CONTRACT["tools"]], TOOL_NAMES)


class TestClientFidelity(unittest.TestCase):
    def test_call_log_records_arguments_for_assertions(self):
        data = scenario(around=[ok({"pois": []})])
        with MockMCPClient(data) as client:
            client.initialize()
            client.call("maps_around_search", {"location": ORIGIN_COORD, "radius": "1200"})
            calls = client.calls()
        self.assertEqual(calls[0]["tool"], "maps_around_search")
        self.assertEqual(calls[0]["arguments"]["radius"], "1200")


if __name__ == "__main__":
    unittest.main(verbosity=2)