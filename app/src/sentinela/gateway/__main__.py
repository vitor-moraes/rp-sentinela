"""``python -m sentinela.gateway --check``: start the gateway and report each server (``make gateway-check``)."""

from __future__ import annotations

import argparse
import logging
import sys

import anyio

from sentinela import telemetry
from sentinela.gateway.gateway import Gateway


async def check() -> int:
    async with Gateway.from_project() as gw:
        catalog = gw.catalog()
        for name in gw.sessions:
            tools = sorted(t.tool for t in catalog.tools.values() if t.server == name)
            if name in catalog.unavailable:
                print(f"{name:<10} unavailable  {catalog.unavailable[name]}")
            else:
                print(f"{name:<10} available    {len(tools)} tools: {', '.join(tools)}")
        return 1 if catalog.unavailable else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The MCP gateway over the project's servers.")
    parser.add_argument("--check", action="store_true", help="start every server, print its status and tools")
    args = parser.parse_args(argv)
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if not args.check:
        parser.print_help()
        return 2
    telemetry.setup("gateway-check")
    return anyio.run(check)


if __name__ == "__main__":
    raise SystemExit(main())
