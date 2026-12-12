"""Telemetry names use the sentinela prefix (see openspec observability spec)."""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "sentinela"
DASHBOARD = ROOT.parent / "infra" / "grafana" / "dashboards" / "overview.json"


def string_literals():
    for path in sorted(PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield path, node.lineno, node.value


def test_no_string_in_the_package_uses_the_old_prefix():
    offenders = [
        f"{path.relative_to(ROOT)}:{line} {value!r}"
        for path, line, value in string_literals()
        if value == "rag" or value.startswith("rag.")
    ]
    assert offenders == []


def test_tracer_and_meter_are_named_for_the_project():
    source = (PACKAGE / "telemetry.py").read_text(encoding="utf-8")
    assert 'get_tracer("sentinela")' in source
    assert 'get_meter("sentinela")' in source


def test_dashboard_queries_only_use_current_names():
    text = DASHBOARD.read_text(encoding="utf-8")
    old = sorted(set(re.findall(r"\brag[._](?!root)[a-z_.]*", text)))
    assert old == [], old
    json.loads(text)  # still valid JSON


def test_mcp_tool_spans_keep_their_convention():
    values = {value for _, _, value in string_literals()}
    assert "mcp.tool " in values
    assert "mcp.server" in values
