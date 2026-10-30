"""Mock Amap MCP server over stdio (JSON-RPC 2.0, newline delimited).

Purpose: exercise the *documented* tool contract without any network or API key.
The tool schemas are loaded from ``official_contract.json``, which was captured from
the real ``@amap/amap-maps-mcp-server@0.0.8`` process; the payload *values* come from
``scenarios`` and are synthetic.

Environment:
    MOCK_SCENARIO_PATH  path to a scenario JSON file (see fixtures.py)
    MOCK_CALL_LOG       optional path; every tools/call is appended as JSONL

This is NOT the real Amap server and never returns real POI data.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTRACT = json.loads((HERE / "official_contract.json").read_text(encoding="utf-8"))
TOOLS = {tool["name"]: tool for tool in CONTRACT["tools"]}

SCENARIO_PATH = os.environ.get("MOCK_SCENARIO_PATH", "")
CALL_LOG = os.environ.get("MOCK_CALL_LOG", "")

SCENARIO: dict = {}
if SCENARIO_PATH:
    SCENARIO = json.loads(Path(SCENARIO_PATH).read_text(encoding="utf-8"))

SCENARIO_KEYS = {
    "maps_geo": "geo",
    "maps_around_search": "around_search",
    "maps_text_search": "text_search",
    "maps_search_detail": "detail",
    "maps_direction_walking": "walking",
}

_counters: dict[str, int] = {}


def _out(message: dict) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _log(tool: str, arguments: dict, result: dict) -> None:
    if not CALL_LOG:
        return
    with open(CALL_LOG, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "tool": tool,
            "arguments": arguments,
            "isError": result.get("isError", False),
        }, ensure_ascii=False) + "\n")


def _envelope(step: dict) -> dict:
    if "error" in step:
        return {"content": [{"type": "text", "text": str(step["error"])}], "isError": True}
    body = step.get("body", {})
    return {"content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}], "isError": False}


def _next(stage_key: str, key: str | None = None) -> dict:
    steps = SCENARIO.get(stage_key)
    if isinstance(steps, dict):
        steps = steps.get(key or "", [])
    if not steps:
        return {"error": f"Mock scenario has no response for stage {stage_key}"
                         + (f" key {key}" if key else "")}
    index = _counters.get(stage_key + "|" + str(key), 0)
    _counters[stage_key + "|" + str(key)] = index + 1
    return _envelope(steps[min(index, len(steps) - 1)])


def handle_call(params: dict) -> dict:
    name = params.get("name", "")
    arguments = params.get("arguments") or {}
    if name not in TOOLS:
        result = {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
        _log(name, arguments, result)
        return result

    stage_key = SCENARIO_KEYS.get(name)
    if stage_key is None:
        # tools/list advertises all 12 real tools; this harness only implements
        # the five used by the Skill, so the rest fail explicitly instead of
        # silently returning a fabricated payload.
        result = {"content": [{"type": "text",
                               "text": f"Mock does not implement tool: {name}"}],
                  "isError": True}
        _log(name, arguments, result)
        return result

    if name == "maps_search_detail":
        step = _next(stage_key, str(arguments.get("id", "")))
    elif name == "maps_direction_walking":
        step = _next(stage_key, str(arguments.get("destination", "")))
    elif name == "maps_geo":
        step = _next(stage_key, str(arguments.get("address", "")))
    else:
        step = _next(stage_key)
    if "content" in step:
        result = step
    else:
        result = {"content": [{"type": "text", "text": step.get("error", "mock failure")}], "isError": True}
    _log(name, arguments, result)
    return result


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        method = message.get("method", "")
        msg_id = message.get("id")

        if method == "initialize":
            _out({"jsonrpc": "2.0", "id": msg_id, "result": {
                "protocolVersion": CONTRACT["protocolVersion"],
                "capabilities": {"tools": {}},
                "serverInfo": CONTRACT["serverInfo"],
            }})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _out({"jsonrpc": "2.0", "id": msg_id, "result": {"tools": list(TOOLS.values())}})
        elif method == "tools/call":
            _out({"jsonrpc": "2.0", "id": msg_id, "result": handle_call(message.get("params") or {})})
        elif method == "ping":
            _out({"jsonrpc": "2.0", "id": msg_id, "result": {}})
        else:
            _out({"jsonrpc": "2.0", "id": msg_id,
                  "error": {"code": -32601, "message": f"Method not found: {method}"}})


if __name__ == "__main__":
    main()