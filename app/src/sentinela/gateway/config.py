"""Server commands for the gateway, read from the project's ``.mcp.json`` (one list of servers)."""

from __future__ import annotations

import json
from pathlib import Path

from mcp import StdioServerParameters

from sentinela.config import REPO_ROOT

MCP_CONFIG = REPO_ROOT / ".mcp.json"


def project_servers(path: Path = MCP_CONFIG) -> dict[str, StdioServerParameters]:
    """Each stdio server of ``.mcp.json``, run from the repo root like Claude Code runs it."""
    servers = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
    return {
        name: StdioServerParameters(
            command=entry["command"], args=list(entry.get("args", [])), cwd=str(REPO_ROOT)
        )
        for name, entry in servers.items()
    }
