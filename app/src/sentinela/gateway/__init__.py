"""The MCP gateway: one in-process entry point to the gazette, news and topics servers.

See docs/mcp/gateway.md. Use it as an async context manager::

    async with Gateway.from_project() as gw:
        outcome = await gw.call("news.search_news", {"query": "falta de água"})
"""

from sentinela.gateway.gateway import Catalog, Gateway, Outcome, ToolSpec

__all__ = ["Catalog", "Gateway", "Outcome", "ToolSpec"]
