"""Plumbing shared by the MCP servers: one traced tool wrapper and one reconnecting connection."""

from __future__ import annotations

import functools
import inspect
import logging
from collections.abc import Callable
from datetime import date
from typing import Any, TypeVar

import psycopg
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from sentinela import telemetry
from sentinela.errors import QueryError

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])

# Every tool on the current servers only reads. Tools that change data declare destructive or non-read-only annotations.
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False)
# Changes data; a person approves each call first (the gateway checks it).
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False)
# Changes data in a way that removes it from readers' view; also approved per call.
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True)


class ConnectionHolder:
    """One shared read-only connection, reopened once if the server loses it."""

    def __init__(self, connect: Callable[[], psycopg.Connection]) -> None:
        self._connect = connect
        self._conn: psycopg.Connection | None = None

    def run(self, fn: Callable[[psycopg.Connection], Any]) -> Any:
        """Run ``fn`` on the shared connection, reconnecting once if it was lost."""
        for attempt in (1, 2):
            if self._conn is None or self._conn.closed:
                self._conn = self._connect()
            try:
                return fn(self._conn)
            except psycopg.OperationalError:
                self._conn = None
                if attempt == 2:
                    raise
                logger.warning("database connection lost; reconnecting")
        raise AssertionError("unreachable")


def make_traced(
    server: str,
    content_args: frozenset[str],
    count: Callable[[Any], int],
) -> Callable[[str], Callable[[F], F]]:
    """Return a decorator factory: ``traced(name)`` gives one root span ``mcp.tool <name>`` per call.

    Errors become tool errors: a QueryError keeps its message, anything else is generic
    and names the trace id. Arguments in ``content_args`` are left out when content
    capture is off.
    """

    def traced(name: str) -> Callable[[F], F]:
        def decorator(fn: F) -> F:
            signature = inspect.signature(fn)

            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                bound = signature.bind(*args, **kwargs)
                attributes: dict[str, Any] = {"mcp.server": server, "mcp.tool.name": name}
                for arg, value in bound.arguments.items():
                    if arg in content_args and not telemetry.capture_content():
                        continue
                    attributes[f"mcp.arg.{arg}"] = value.isoformat() if isinstance(value, date) else value
                with telemetry.root_span(f"mcp.tool {name}", **attributes) as root:
                    try:
                        result = fn(*args, **kwargs)
                    except QueryError as error:
                        telemetry.mark_error(root.span, error)
                        raise ToolError(str(error)) from None
                    except Exception as error:
                        telemetry.mark_error(root.span, error)
                        logger.exception("tool %s failed (trace %s)", name, root.trace_id)
                        raise ToolError(
                            f"internal error in {name}; see trace {root.trace_id}"
                        ) from None
                    root.span.set_attribute("mcp.results", count(result))
                    return result

            return wrapper  # type: ignore[return-value]

        return decorator

    return traced
