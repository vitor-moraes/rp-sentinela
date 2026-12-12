"""Start the gazette server as a subprocess and check stdout carries only JSON-RPC."""

import json
import os
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]


def test_stdout_carries_only_protocol_messages():
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        }},  # fmt: skip
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    stdin = "".join(json.dumps(r) + "\n" for r in requests)
    env = {**os.environ, "TELEMETRY_ENABLED": "false"}
    proc = subprocess.run(
        [sys.executable, "-m", "sentinela.mcp_servers.gazette"],
        input=stdin, capture_output=True, text=True, cwd=APP, env=env, timeout=60,
    )  # fmt: skip
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    assert lines, proc.stderr
    messages = [json.loads(line) for line in lines]  # every line must be JSON
    assert all(m.get("jsonrpc") == "2.0" for m in messages)
    tools = next(m for m in messages if m.get("id") == 2)["result"]["tools"]
    assert {t["name"] for t in tools} == {"search_acts", "get_act", "list_acts", "query_awards"}
