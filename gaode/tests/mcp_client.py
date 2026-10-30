"""Minimal MCP stdio client used to drive the mock server.

It speaks the same newline-delimited JSON-RPC 2.0 framing as a real MCP host,
so the tests exercise the same envelope shape the Skill documents.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent


class MockMCPClient:
    def __init__(self, scenario: dict, timeout: float = 20.0) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._scenario_path = Path(self._tmp.name) / "scenario.json"
        self._scenario_path.write_text(json.dumps(scenario, ensure_ascii=False), encoding="utf-8")
        self.call_log = Path(self._tmp.name) / "calls.jsonl"
        self.timeout = timeout

        env = dict(os.environ)
        env.update({
            "MOCK_SCENARIO_PATH": str(self._scenario_path),
            "MOCK_CALL_LOG": str(self.call_log),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        })
        self._proc = subprocess.Popen(
            [sys.executable, "-u", str(HERE / "mock_amap_server.py")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1, cwd=str(HERE), env=env,
        )
        self._ids = 0
        self._queue: queue.Queue = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self) -> None:
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                self._queue.put(json.loads(line))
            except json.JSONDecodeError:
                continue

    def request(self, method: str, params: dict | None = None) -> dict:
        assert self._proc.stdin is not None
        self._ids += 1
        message = {"jsonrpc": "2.0", "id": self._ids, "method": method}
        if params is not None:
            message["params"] = params
        self._proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()
        while True:
            try:
                reply = self._queue.get(timeout=self.timeout)
            except queue.Empty:
                raise TimeoutError(f"mock server did not answer {method}") from None
            if reply.get("id") != self._ids:
                continue
            if "error" in reply:
                raise RuntimeError(reply["error"])
            return reply["result"]

    def initialize(self) -> dict:
        result = self.request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "gaode-tests", "version": "1.0.0"},
        })
        assert self._proc.stdin is not None
        self._proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self._proc.stdin.flush()
        return result

    def tools_list(self) -> list[dict]:
        return self.request("tools/list", {})["tools"]

    def call(self, tool: str, arguments: dict) -> dict:
        """Return the raw MCP result envelope (content + isError)."""
        return self.request("tools/call", {"name": tool, "arguments": arguments})

    # policy.py expects client.call(tool, args) -> envelope
    def calls(self) -> list[dict]:
        if not self.call_log.exists():
            return []
        out = []
        for line in self.call_log.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                out.append(json.loads(line))
        return out

    def tools_called(self) -> list[str]:
        return [item["tool"] for item in self.calls()]

    def close(self) -> None:
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.terminate()
            self._proc.wait(timeout=5)
        except Exception:
            self._proc.kill()
        self._tmp.cleanup()

    def __enter__(self) -> "MockMCPClient":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()