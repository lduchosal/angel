"""Text shown to humans: visible characters (R-UI-3) and summaries (R-API-3)."""

import re

# Controls except tab and newline, bidirectional and invisible characters.
_HIDDEN = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]"
)
SUMMARY_LENGTH = 200


class Visible:
    """Replaces hidden characters by their code, and remembers that it did."""

    def __init__(self) -> None:
        """Start without alert."""
        self.alert = False

    def __call__(self, value: object) -> str:
        """Show a value as text, hidden characters replaced (R-UI-2, R-UI-3).

        Args:
            value: any value; None shows as an empty text.

        Returns:
            The text, for example ``a⟨U+202E⟩b``.
        """
        text = "" if value is None else str(value)
        shown, count = _HIDDEN.subn(lambda m: f"⟨U+{ord(m.group()):04X}⟩", text)
        if count:
            self.alert = True
        return shown


def summary(kind: str, payload: object) -> str:
    """One line describing the action, built from the payload only (R-API-3).

    Args:
        kind: run or merge.
        payload: the decoded payload, or None before preparation.

    Returns:
        200 characters at most, without newline, hidden characters replaced.
    """
    if not isinstance(payload, dict):
        text = f"{kind} en préparation"
    elif kind == "run":
        text = _run_summary(payload)
    else:
        text = _merge_summary(payload)
    text = Visible()(text.replace("\n", " ").replace("\t", " "))
    return text if len(text) <= SUMMARY_LENGTH else text[: SUMMARY_LENGTH - 1] + "…"


def run_targets(payload: dict[str, object]) -> tuple[list[str], bool]:
    """Targets of a run, from ``effective``.

    Args:
        payload: a run payload.

    Returns:
        The limit, and whether the whole inventory is targeted.
    """
    effective = as_dict(payload.get("effective"))
    limit = [str(item) for item in as_list(effective.get("limit"))]
    return limit, not limit or "all" in limit or "*" in limit


def _run_summary(payload: dict[str, object]) -> str:
    """Summary of a run: template, targets, mode.

    Args:
        payload: a run payload.

    Returns:
        For example ``deploy-web, web1.example.org, simulation``.
    """
    template = as_dict(payload.get("template")).get("name")
    limit, everything = run_targets(payload)
    targets = "tout l'inventaire" if everything else ", ".join(limit)
    check = as_dict(payload.get("params")).get("check") is True
    mode = "simulation" if check else "modification réelle"
    return f"{template}, {targets}, {mode}"


def _merge_summary(payload: dict[str, object]) -> str:
    """Summary of a merge: files and repositories.

    Args:
        payload: a merge payload.

    Returns:
        For example ``3 fichiers dans playbooks``.
    """
    merges = [as_dict(item) for item in as_list(payload.get("merges"))]
    files = sum(len(as_list(item.get("files"))) for item in merges)
    repos = ", ".join(str(item.get("repo")) for item in merges)
    noun = "fichier" if files == 1 else "fichiers"
    return f"{files} {noun} dans {repos}"


def as_dict(value: object) -> dict[str, object]:
    """Read a JSON object, or an empty one.

    Args:
        value: a decoded JSON value.

    Returns:
        The object, or {}.
    """
    return value if isinstance(value, dict) else {}


def as_list(value: object) -> list[object]:
    """Read a JSON array, or an empty one.

    Args:
        value: a decoded JSON value.

    Returns:
        The array, or [].
    """
    return value if isinstance(value, list) else []
