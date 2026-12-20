"""Checks of the arguments against the schemas of §5 (R-MCP-3, R-MCP-13).

Only the keywords used by these schemas are known; an unknown keyword is an error of the
program, not of the agent.
"""

import re
from collections.abc import Mapping

KNOWN = frozenset(
    {
        "type",
        "additionalProperties",
        "required",
        "properties",
        "items",
        "pattern",
        "minLength",
        "maxLength",
        "minItems",
        "maxItems",
        "minimum",
        "maximum",
        "default",
    }
)


class Invalid(Exception):
    """An argument does not match its schema."""

    def __init__(self, *, path: str, problem: str) -> None:
        """Name the argument and the problem.

        Args:
            path: the argument, for example ``merges[0].revision``.
            problem: what is wrong, in French.
        """
        super().__init__(f"{path} : {problem}")


def _type_ok(value: object, kind: object) -> bool:
    """Whether a value has the JSON type of the schema.

    Args:
        value: the value.
        kind: string, integer, boolean, array or object.

    Returns:
        True when it has; a boolean is not an integer.
    """
    expected = {
        "string": str,
        "integer": int,
        "boolean": bool,
        "array": list,
        "object": dict,
    }[str(kind)]
    if kind == "integer" and isinstance(value, bool):
        return False
    return isinstance(value, expected)


def _limit(schema: Mapping[str, object], key: str) -> int | None:
    """A bound of the schema.

    Args:
        schema: the schema.
        key: minLength, maxLength, minItems, maxItems, minimum or maximum.

    Returns:
        The bound, or None.
    """
    value = schema.get(key)
    return value if isinstance(value, int) else None


def _within(size: int, low: int | None, high: int | None, path: str) -> None:
    """A size or a number between two bounds.

    Args:
        size: the length, or the integer.
        low: the smallest accepted, if any.
        high: the largest accepted, if any.
        path: the name of the argument.

    Raises:
        Invalid: out of bounds.
    """
    if low is not None and size < low:
        raise Invalid(path=path, problem=f"au moins {low}")
    if high is not None and size > high:
        raise Invalid(path=path, problem=f"au plus {high}")


def _bounds(value: object, schema: Mapping[str, object], path: str) -> None:
    """Lengths, sizes, limits and pattern.

    Args:
        value: a value of the right type.
        schema: its schema.
        path: its name.

    Raises:
        Invalid: out of bounds, or not matching the pattern.
    """
    if isinstance(value, str):
        _within(
            len(value), _limit(schema, "minLength"), _limit(schema, "maxLength"), path
        )
        pattern = schema.get("pattern")
        # Les motifs du §5 sont ancrés par ^ et $ ; fullmatch, sans eux, évite
        # que $ accepte un saut de ligne final comme il le fait en Python.
        if isinstance(pattern, str) and (
            re.fullmatch(pattern.removeprefix("^").removesuffix("$"), value, re.ASCII)
            is None
        ):
            raise Invalid(path=path, problem="format invalide")
    elif isinstance(value, list):
        _within(
            len(value), _limit(schema, "minItems"), _limit(schema, "maxItems"), path
        )
    elif isinstance(value, int) and not isinstance(value, bool):
        _within(value, _limit(schema, "minimum"), _limit(schema, "maximum"), path)


def _object(value: dict[str, object], schema: Mapping[str, object], path: str) -> None:
    """The properties of an object.

    Args:
        value: the object.
        schema: its schema, without other properties allowed.
        path: its name, empty for the arguments themselves.

    Raises:
        Invalid: a property unknown or missing, or invalid.
        TypeError: the properties of the schema are not an object.
    """
    properties = schema.get("properties", {})
    if not isinstance(properties, dict):
        raise TypeError(path)
    for name in sorted(value):
        if schema.get("additionalProperties") is False and name not in properties:
            raise Invalid(path=_join(path, name), problem="champ inconnu")
    required = schema.get("required", [])
    for name in required if isinstance(required, list) else []:
        if name not in value:
            raise Invalid(path=_join(path, name), problem="champ obligatoire")
    for name, item in value.items():
        if name in properties:
            check(item, properties[name], _join(path, name))


def _join(path: str, name: str) -> str:
    """The name of a property.

    Args:
        path: the name of the object, empty at the top.
        name: the property.

    Returns:
        ``path.name``, or ``name`` at the top.
    """
    return f"{path}.{name}" if path else name


def check(value: object, schema: object, path: str = "") -> None:
    """Check a value against a schema of §5.

    Args:
        value: the value received.
        schema: its schema.
        path: its name, empty for the arguments themselves.

    Raises:
        Invalid: the value does not match.
        TypeError: the schema uses a keyword this module does not know.
    """
    if not isinstance(schema, dict) or set(schema) - KNOWN:
        raise TypeError(path)
    if not _type_ok(value, schema["type"]):
        raise Invalid(path=path or "arguments", problem=f"{schema['type']} attendu")
    _bounds(value, schema, path)
    if isinstance(value, dict):
        _object(value, schema, path)
    items = schema.get("items")
    if isinstance(value, list) and items is not None:
        for index, item in enumerate(value):
            check(item, items, f"{path}[{index}]")
