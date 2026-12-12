"""Start the gazette server as a subprocess and check stdout carries only JSON-RPC."""

import json
import os
import subprocess
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {},
    "clientInfo": {"name": "test", "version": "0"},
}}  # fmt: skip
TOOLS_LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}


def test_stdout_carries_only_protocol_messages():
    env = {**os.environ, "TELEMETRY_ENABLED": "false"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "sentinela.mcp_servers.gazette"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, cwd=APP, env=env,
    )  # fmt: skip
    messages = []
    try:
        # One request at a time, and stdin stays open until the tool list has arrived:
        # closing it earlier lets the server exit before it answers.
        for request in (INITIALIZE, TOOLS_LIST):
            proc.stdin.write(json.dumps(request) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            assert line, proc.stderr.read()
            messages.append(json.loads(line))  # every stdout line must be JSON
        proc.stdin.close()
        rest = proc.stdout.read()
        assert all(line.strip() == "" or json.loads(line) for line in rest.splitlines())
    finally:
        proc.stdin.close()
        proc.wait(timeout=30)

    assert all(m.get("jsonrpc") == "2.0" for m in messages)
    tools = messages[1]["result"]["tools"]
    assert {t["name"] for t in tools} == {"search_acts", "get_act", "list_acts", "query_awards"}
