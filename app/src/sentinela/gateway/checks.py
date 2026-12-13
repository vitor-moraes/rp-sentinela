"""Check a call's arguments against the tool's input schema before it leaves the gateway.

Only the JSON Schema constructs the project's servers use are supported: an object with
``properties`` and ``required``, and property schemas made of ``type`` (string, integer,
number, boolean, null), optionally with an ``enum`` of allowed values, ``anyOf`` of those, or an
``array`` of those with ``items`` and a bounded length. Anything else is refused, so an unsupported schema can never let bad input through.
"""

from __future__ import annotations

from typing import Any

MAX_STRING = 2000
MAX_ITEMS = 50
_ANNOTATIONS = {"title", "description", "default", "format", "examples"}
_ARRAY_KEYWORDS = {"items", "maxItems", "minItems"}
_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}


class UnsupportedSchema(ValueError):
    pass


def _matches(schema: dict[str, Any], value: Any) -> bool:
    unknown = set(schema) - _ANNOTATIONS - _ARRAY_KEYWORDS - {"type", "anyOf", "enum"}
    if unknown:
        raise UnsupportedSchema(f"unsupported schema keyword(s): {', '.join(sorted(unknown))}")
    if "anyOf" in schema:
        return any(_matches(option, value) for option in schema["anyOf"])
    if "enum" in schema and value not in schema["enum"]:
        return False
    kinds = schema.get("type")
    if kinds is None:
        raise UnsupportedSchema("a property schema without type or anyOf")
    for kind in [kinds] if isinstance(kinds, str) else kinds:
        if kind == "array":
            if _array_matches(schema, value):
                return True
            continue
        if kind not in _TYPES:
            raise UnsupportedSchema(f"unsupported type {kind!r}")
        if kind in ("integer", "number") and isinstance(value, bool):
            continue  # True is an int in Python, not in JSON
        if isinstance(value, _TYPES[kind]):
            return True
    return False


def _array_matches(schema: dict[str, Any], value: Any) -> bool:
    if not isinstance(value, list):
        return False
    if "items" not in schema or not isinstance(schema["items"], dict):
        raise UnsupportedSchema("an array without an items schema")
    if len(value) > int(schema.get("maxItems", MAX_ITEMS)) or len(value) < int(schema.get("minItems", 0)):
        return False
    if len(value) > MAX_ITEMS:
        return False
    return all(_matches(schema["items"], item) and not (isinstance(item, str) and len(item) > MAX_STRING) for item in value)


def _allowed_values(schema: dict[str, Any]) -> list[str]:
    """The enum values of a property schema, directly or inside anyOf, to name them in an error."""
    options = schema.get("anyOf", [schema])
    return [str(v) for option in options for v in option.get("enum", [])]


def check_arguments(schema: dict[str, Any], args: dict[str, Any]) -> list[str]:
    """The problems with ``args`` for this input schema; an empty list means they are fine."""
    if not isinstance(args, dict):
        return ["arguments must be an object"]
    properties: dict[str, Any] = schema.get("properties") or {}
    problems = [f"missing required argument {name!r}" for name in schema.get("required", []) if name not in args]
    problems += [f"unexpected argument {name!r}" for name in args if name not in properties]
    for name, value in args.items():
        if name not in properties:
            continue
        if isinstance(value, str) and len(value) > MAX_STRING:
            problems.append(f"argument {name!r} is longer than {MAX_STRING} characters")
            continue
        try:
            if not _matches(properties[name], value):
                allowed = _allowed_values(properties[name])
                if allowed and isinstance(value, str):
                    problems.append(f"argument {name!r} must be one of {', '.join(allowed)}, got {value!r}")
                else:
                    problems.append(f"argument {name!r} has the wrong type ({type(value).__name__})")
        except UnsupportedSchema as error:
            problems.append(f"argument {name!r}: {error}")
    return problems
