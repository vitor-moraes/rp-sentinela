"""Catalog, routing, outcomes and tracing for the MCP gateway."""

from __future__ import annotations

import time
import hashlib
import json
import secrets
from collections.abc import Callable, Mapping
from typing import Any, Literal

import anyio
from pydantic import BaseModel, Field

from sentinela import telemetry
from sentinela.config import get_settings
from sentinela.gateway.checks import check_arguments
from sentinela.gateway.config import project_servers
from sentinela.gateway.guard import Redactor, guard
from sentinela.gateway.sessions import Reply, ServerSession, TargetSource

Status = Literal["ok", "error", "invalid", "unavailable"]


class ToolSpec(BaseModel):
    name: str  # "<server>.<tool>"
    server: str
    tool: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool = False  # a tool without annotations is not read-only: it needs an approval
    destructive: bool = False


class Catalog(BaseModel):
    tools: dict[str, ToolSpec]
    unavailable: dict[str, str]  # server -> reason
    coverage: dict[str, str] = Field(default_factory=dict)  # server -> its Coverage: line

    def read_only(self) -> Catalog:
        return Catalog(
            tools={k: v for k, v in self.tools.items() if v.read_only},
            unavailable=self.unavailable,
            coverage=self.coverage,
        )


class Outcome(BaseModel):
    status: Status
    tool: str
    server: str | None = None
    result: Any = None
    message: str | None = None
    flags: list[dict[str, str]] = Field(default_factory=list)
    redactions: int = 0
    retried: bool = False
    untrusted: bool = True


class Gateway:
    def __init__(
        self,
        targets: Mapping[str, TargetSource],
        *,
        timeout: float | None = None,
        cooldown: float | None = None,
        redactor: Redactor | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        settings = get_settings()
        self.sessions = {
            name: ServerSession(
                name, target,
                timeout=timeout or settings.gateway_call_timeout_seconds,
                cooldown=settings.gateway_cooldown_seconds if cooldown is None else cooldown,
                clock=clock,
            )
            for name, target in targets.items()
        }  # fmt: skip
        self.redactor = redactor or Redactor.from_settings(settings)
        self._tools: dict[str, ToolSpec] = {}
        self._coverage: dict[str, str] = {}  # server -> its Coverage: line, from its instructions
        self._approvals: dict[str, str] = {}  # token -> fingerprint of (tool, arguments)
        self._task_group: anyio.abc.TaskGroup | None = None

    @classmethod
    def from_project(cls, **kwargs: Any) -> Gateway:
        """The servers of ``.mcp.json``, started over stdio from the repo root."""
        return cls(project_servers(), **kwargs)

    # --- lifecycle ----------------------------------------------------------

    async def __aenter__(self) -> Gateway:
        self._task_group = anyio.create_task_group()
        await self._task_group.__aenter__()
        for session in self.sessions.values():
            await self._task_group.start(session.run)
        replies: dict[str, Reply] = {}

        async def start(name: str, session: ServerSession) -> None:
            replies[name] = await session.start()

        async with anyio.create_task_group() as starting:
            for name, session in self.sessions.items():
                starting.start_soon(start, name, session)
        for name, reply in replies.items():
            if reply.tools is not None:
                self._register(name, reply.tools)
                self._set_coverage(name, reply.coverage)
        return self

    async def __aexit__(self, *exc_info: Any) -> None:
        for session in self.sessions.values():
            await session.close()
        group, self._task_group = self._task_group, None
        if group is not None:
            await group.__aexit__(*exc_info)

    # --- catalog ------------------------------------------------------------

    def _register(self, server: str, tools: list) -> None:
        self._tools = {k: v for k, v in self._tools.items() if v.server != server}
        for tool in tools:
            name = f"{server}.{tool.name}"
            hints = getattr(tool, "annotations", None)
            self._tools[name] = ToolSpec(
                name=name, server=server, tool=tool.name,
                description=(tool.description or "").strip(), input_schema=tool.input_schema,
                read_only=bool(hints and hints.read_only_hint), destructive=bool(hints and hints.destructive_hint),
            )  # fmt: skip

    def _set_coverage(self, server: str, line: str | None) -> None:
        if line is None:
            self._coverage.pop(server, None)
        else:
            self._coverage[server] = line

    @property
    def coverage(self) -> dict[str, str]:
        return dict(self._coverage)

    def catalog(self) -> Catalog:
        unavailable = {
            name: self.redactor.redact(s.last_error or "not started")[0]
            for name, s in self.sessions.items()
            if s.is_down or not any(t.server == name for t in self._tools.values())
        }
        tools = {k: v for k, v in self._tools.items() if v.server not in unavailable}
        coverage = {k: v for k, v in self._coverage.items() if k not in unavailable}
        return Catalog(tools=tools, unavailable=unavailable, coverage=coverage)

    # --- calls --------------------------------------------------------------

    def issue_approval(self, name: str, args: Mapping[str, Any]) -> str:
        """Issued only by the review step after a person decides. One use, for this tool and these exact arguments."""
        token = secrets.token_urlsafe(16)
        self._approvals[token] = _fingerprint(name, dict(args))
        return token

    def _consume_approval(self, token: str | None, name: str, args: dict[str, Any]) -> bool:
        if token is None:
            return False
        expected = self._approvals.pop(token, None)  # a token is spent even when it does not match
        return expected is not None and expected == _fingerprint(name, args)

    async def call(self, name: str, args: Mapping[str, Any] | None = None, approval: str | None = None) -> Outcome:
        args = dict(args or {})
        server, dot, tool = name.partition(".")
        attributes: dict[str, Any] = {"gateway.tool": name, "gateway.server": server or None}
        if telemetry.capture_content():
            attributes.update({f"gateway.arg.{k}": v for k, v in args.items() if isinstance(v, (str, int, float, bool))})
        with telemetry.span("gateway.call", **attributes) as span:
            outcome = await self._call(name, server if dot else "", tool, args, approval)
            telemetry.set_attributes(span, {
                "gateway.outcome": outcome.status, "gateway.retried": outcome.retried,
                "gateway.flags": len(outcome.flags), "gateway.redactions": outcome.redactions,
            })  # fmt: skip
        labels = {"gateway.server": outcome.server or "unknown", "gateway.outcome": outcome.status}
        telemetry.gateway_calls.add(1, labels)
        if outcome.flags:
            telemetry.gateway_flags.add(len(outcome.flags), {"gateway.server": outcome.server or "unknown"})
        return outcome

    async def _call(self, name: str, server: str, tool: str, args: dict[str, Any], approval: str | None = None) -> Outcome:
        session = self.sessions.get(server)
        if session is None:
            known = ", ".join(sorted(self.sessions))
            return Outcome(status="invalid", tool=name, message=f"unknown tool {name!r}: name it as <server>.<tool>, with server one of {known}")
        spec = self._tools.get(name)
        if spec is None and (session.is_down or not self._has_tools(server)):
            reply = await session.start()  # a server down at open, or back after its cool-down
            if reply.status != "ok":
                return self._unavailable(name, server, reply)
            self._register(server, reply.tools or [])
            self._set_coverage(server, reply.coverage)
            spec = self._tools.get(name)
        if spec is None:
            return Outcome(status="invalid", tool=name, server=server, message=f"server {server!r} has no tool {tool!r}")
        problems = check_arguments(spec.input_schema, args)
        if problems:
            return Outcome(status="invalid", tool=name, server=server, message="; ".join(problems))
        if not spec.read_only and not self._consume_approval(approval, name, args):
            return Outcome(
                status="invalid", tool=name, server=server,
                message=f"{name} changes data and needs an approval from a reviewer before it runs",
            )  # refused here: the server never receives the call
        reply = await session.call(tool, args)
        if reply.status != "ok":
            return self._unavailable(name, server, reply)
        if reply.tools is not None:
            self._register(server, reply.tools)  # the server restarted: refresh its tools
            self._set_coverage(server, reply.coverage)
        result = reply.result
        if result.is_error:
            text, redactions = self.redactor.redact(_text(result))
            return Outcome(status="error", tool=name, server=server, message=text, redactions=redactions, retried=reply.retried)
        value = result.structured_content if result.structured_content is not None else _text(result)
        guarded = guard(value, self.redactor)
        return Outcome(
            status="ok", tool=name, server=server, result=guarded.value, flags=guarded.flags,
            redactions=guarded.redactions, retried=reply.retried,
        )  # fmt: skip

    def _has_tools(self, server: str) -> bool:
        return any(t.server == server for t in self._tools.values())

    def _unavailable(self, name: str, server: str, reply: Reply) -> Outcome:
        message, redactions = self.redactor.redact(reply.message or f"server {server} is unavailable")
        return Outcome(status="unavailable", tool=name, server=server, message=message, redactions=redactions, retried=reply.retried)


def _fingerprint(name: str, args: dict[str, Any]) -> str:
    canonical = json.dumps([name, args], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text(result) -> str:
    return "\n".join(getattr(block, "text", "") for block in result.content).strip()
