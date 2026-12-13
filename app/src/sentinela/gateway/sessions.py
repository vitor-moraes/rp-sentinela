"""One MCP session per server, served by its own task, with restart, retry and cool-down.

Each session lives in a worker task owned by the gateway's task group. Calls reach it through
a memory stream, so the MCP client is always opened and closed in the same task, whichever
task (a LangGraph node, a test) makes the call.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any, Literal

import anyio
from mcp import Client, StdioServerParameters
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, Tool

from sentinela import coverage, telemetry

logger = logging.getLogger(__name__)

Target = StdioServerParameters | MCPServer
TargetSource = Target | Callable[[], Target]


@dataclass
class Reply:
    status: Literal["ok", "unavailable"]
    result: CallToolResult | None = None
    message: str | None = None
    retried: bool = False
    tools: list[Tool] | None = None  # set when the server (re)started during this request
    coverage: str | None = None  # the server's Coverage: line, with the tools


@dataclass
class _Request:
    kind: Literal["start", "call"]
    tool: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    reply: anyio.abc.ObjectSendStream | None = None


def describe(error: BaseException) -> str:
    """The innermost error, so a crash inside the SDK's task groups reads as its real cause."""
    while isinstance(error, BaseExceptionGroup) and len(error.exceptions) == 1:
        error = error.exceptions[0]
    if isinstance(error, BaseExceptionGroup):
        return "; ".join(describe(e) for e in error.exceptions)
    return f"{type(error).__name__}: {error}" if str(error) else type(error).__name__


class ServerSession:
    def __init__(
        self,
        name: str,
        target: TargetSource,
        *,
        timeout: float,
        cooldown: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self._target = target
        self.timeout = timeout
        self.cooldown = cooldown
        self._clock = clock
        self._send: anyio.abc.ObjectSendStream | None = None
        self._stack: AsyncExitStack | None = None
        self._client: Client | None = None
        self.tools: list[Tool] = []
        self.coverage: str | None = None
        self.down_until = 0.0
        self.last_error: str | None = None

    # --- public API (any task) ----------------------------------------------

    @property
    def is_down(self) -> bool:
        return self._clock() < self.down_until

    async def start(self) -> Reply:
        return await self._ask(_Request("start"))

    async def call(self, tool: str, args: dict[str, Any]) -> Reply:
        return await self._ask(_Request("call", tool, args))

    async def close(self) -> None:
        if self._send is not None:
            await self._send.aclose()
            self._send = None

    async def _ask(self, request: _Request) -> Reply:
        if self._send is None:
            raise RuntimeError(f"session {self.name} is not running; open the gateway first")
        reply_send, reply_recv = anyio.create_memory_object_stream[Reply](1)
        request.reply = reply_send
        await self._send.send(request)
        async with reply_recv:
            return await reply_recv.receive()

    # --- worker task --------------------------------------------------------

    async def run(self, *, task_status=anyio.TASK_STATUS_IGNORED) -> None:
        send, recv = anyio.create_memory_object_stream[_Request](16)
        self._send = send
        task_status.started()
        try:
            async with recv:
                async for request in recv:
                    reply = await self._handle(request)
                    async with request.reply:
                        await request.reply.send(reply)
        finally:
            await self._disconnect()

    async def _handle(self, request: _Request) -> Reply:
        if self.is_down:
            return Reply("unavailable", message=f"server {self.name} is unavailable: {self.last_error}")
        started: list[Tool] | None = None
        error: BaseException | None = None
        for attempt in range(2):  # the call, then one restart and retry
            try:
                if self._client is None:
                    started = await self._connect()
                if request.kind == "start":
                    return Reply("ok", tools=started or self.tools, coverage=self.coverage)
                with anyio.fail_after(self.timeout):
                    result = await self._client.call_tool(request.tool, request.args)
                return Reply("ok", result=result, retried=attempt > 0, tools=started, coverage=self.coverage if started else None)
            except Exception as exc:  # a dead process, a closed session or a timeout
                error = exc
                logger.warning("server %s failed (attempt %d): %s", self.name, attempt + 1, exc)
                await self._disconnect()
        self.last_error = describe(error)
        self.down_until = self._clock() + self.cooldown
        return Reply("unavailable", message=f"server {self.name} is unavailable: {self.last_error}", retried=True)

    async def _connect(self) -> list[Tool]:
        target = self._target() if callable(self._target) else self._target
        with telemetry.span("gateway.start", **{"gateway.server": self.name}) as span:
            stack = AsyncExitStack()
            try:
                client = await stack.enter_async_context(Client(target, read_timeout_seconds=self.timeout))
                with anyio.fail_after(self.timeout):
                    tools = (await client.list_tools()).tools
            except BaseException as exc:
                await stack.aclose()
                telemetry.mark_error(span, exc)
                raise
            span.set_attribute("gateway.tools", len(tools))
        self._stack, self._client, self.tools = stack, client, tools
        self.coverage = coverage.find(client.instructions)
        self.down_until, self.last_error = 0.0, None
        return tools

    async def _disconnect(self) -> None:
        stack, self._stack, self._client = self._stack, None, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception as exc:  # closing a broken session can fail; it is gone either way
                logger.debug("closing %s: %s", self.name, exc)
