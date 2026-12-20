"""The run asked by an agent, checked field by field (§6.1, R-RUN-1, R-RUN-2)."""

import dataclasses
import re

from angel_service.refusal import Refusal
from angel_service.signature.canonical import CanonicalError, canonical_bytes

FIELDS = {"template", "limit", "tags", "skip_tags", "check", "diff", "extra_vars"}
# The patterns of §6.1. With re.ASCII, \w is exactly [A-Za-z0-9_]: without
# it, Python would also accept accented and other Unicode letters.
LIMIT = re.compile(r"[!&]?[A-Za-z0-9*][\w.*-]{0,127}", re.ASCII)
TAG = re.compile(r"\w[\w.-]{0,63}", re.ASCII)
TOP_KEY = re.compile(r"[A-Za-z_]\w{0,63}", re.ASCII)
MAX_ITEMS = 50
MAX_TEMPLATE = 255
MAX_KEYS = 50
MAX_DEPTH = 5
MAX_EXTRA_BYTES = 16 * 1024
# Jinja2 opens an expression, a statement or a comment with these: Ansible
# would evaluate them, and could run code or change the connection.
TEMPLATE_MARKS = ("{{", "{%", "{#")


@dataclasses.dataclass(frozen=True)
class RunEntry:
    """A run asked by an agent, once checked."""

    template: str
    limit: list[str]
    tags: list[str]
    skip_tags: list[str]
    check: bool
    diff: bool
    extra_vars: dict[str, object]


def _names(entry: dict[str, object], field: str, pattern: re.Pattern[str]) -> list[str]:
    """A list of 0 to 50 names, each matching ``pattern``.

    Args:
        entry: the run asked.
        field: limit, tags or skip_tags.
        pattern: the form of one name.

    Returns:
        The names; an absent field is an empty list.

    Raises:
        Refusal: not a list, too long, or a name of another form.
    """
    value = entry.get(field, [])
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        raise Refusal(
            code="invalid_request",
            message=f"{field} : liste de {MAX_ITEMS} noms au plus attendue",
        )
    for item in value:
        if not isinstance(item, str) or not pattern.fullmatch(item):
            raise Refusal(code="invalid_request", message=f"{field} : nom refusé")
    return list(value)


def _flag(entry: dict[str, object], field: str) -> bool:
    """A boolean, false when absent.

    Args:
        entry: the run asked.
        field: check or diff.

    Returns:
        Its value.

    Raises:
        Refusal: not a boolean.
    """
    value = entry.get(field, False)
    if not isinstance(value, bool):
        raise Refusal(code="invalid_request", message=f"{field} : booléen attendu")
    return value


def _walk(value: object, depth: int) -> None:
    """Refuse a value nested too deep, or a string Ansible would evaluate.

    Args:
        value: a value of extra_vars, keys included.
        depth: its level; the object itself is level 1.

    Raises:
        Refusal: more than 5 levels, or a Jinja2 mark in a string.
    """
    if isinstance(value, str):
        if any(mark in value for mark in TEMPLATE_MARKS):
            raise Refusal(
                code="invalid_extra_vars",
                message="extra_vars : expression Jinja2 refusée",
            )
        return
    if isinstance(value, dict | list) and depth > MAX_DEPTH:
        raise Refusal(
            code="invalid_extra_vars",
            message=f"extra_vars : {MAX_DEPTH} niveaux au plus",
        )
    if isinstance(value, dict):
        for key, item in value.items():
            _walk(key, depth)
            _walk(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _walk(item, depth + 1)


def _extra_vars(entry: dict[str, object]) -> dict[str, object]:
    """extra_vars, checked as R-RUN-2 asks.

    Args:
        entry: the run asked.

    Returns:
        The variables; an absent field is an empty object.

    Raises:
        Refusal: any rule of R-RUN-2 broken.
    """
    value = entry.get("extra_vars", {})
    if not isinstance(value, dict) or len(value) > MAX_KEYS:
        message = f"extra_vars : objet de {MAX_KEYS} clés au plus attendu"
        raise Refusal(code="invalid_extra_vars", message=message)
    for key in value:
        if not TOP_KEY.fullmatch(key) or key.lower().startswith("ansible_"):
            raise Refusal(
                code="invalid_extra_vars",
                message=f"extra_vars : clé {key[:64]!r} refusée",
            )
    _walk(value, 1)
    try:
        size = len(canonical_bytes(value))
    except CanonicalError as exc:
        raise Refusal(
            code="invalid_extra_vars", message=f"extra_vars : {exc}"
        ) from None
    if size > MAX_EXTRA_BYTES:
        raise Refusal(
            code="invalid_extra_vars",
            message="extra_vars : 16 Kio au plus en forme canonique",
        )
    return value


def read_entry(entry: object) -> RunEntry:
    """Check the run asked by an agent; nothing else than §6.1 is accepted.

    Args:
        entry: the ``run`` object of the deposit.

    Returns:
        The run, checked.

    Raises:
        Refusal: invalid_request or invalid_extra_vars.
    """
    if not isinstance(entry, dict):
        raise Refusal(code="invalid_request", message="run : objet attendu")
    unknown = sorted(set(entry) - FIELDS)
    if unknown:
        raise Refusal(
            code="invalid_request", message=f"run : champ inconnu {unknown[0][:64]!r}"
        )
    template = entry.get("template")
    if not isinstance(template, str) or not 0 < len(template) <= MAX_TEMPLATE:
        raise Refusal(code="invalid_request", message="template : nom attendu")
    return RunEntry(
        template=template,
        limit=_names(entry, "limit", LIMIT),
        tags=_names(entry, "tags", TAG),
        skip_tags=_names(entry, "skip_tags", TAG),
        check=_flag(entry, "check"),
        diff=_flag(entry, "diff"),
        extra_vars=_extra_vars(entry),
    )
