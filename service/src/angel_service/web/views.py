"""What the detail page shows, read from the stored payload only (R-UI-1).

Every text goes through ``Visible`` before it reaches a template (R-UI-3).
"""

import dataclasses
import json

from angel_service.web.display import Visible, as_dict, as_list, run_targets

_TEMPLATE_DEFAULT = "défaut du template"
_FINGERPRINTED = "contenu non affiché, contrôlé par empreinte"


@dataclasses.dataclass(frozen=True)
class Row:
    """One line of the detail: label, value, optional note."""

    label: str
    value: str
    note: str = ""


@dataclasses.dataclass(frozen=True)
class RunView:
    """Detail of a run, in the order of §11.2."""

    template: str
    targets: str
    whole_inventory: bool
    real: bool
    rows: list[Row]
    arguments: str | None


def run_view(payload: dict[str, object], show: Visible) -> RunView:
    """Build the detail of a run.

    Args:
        payload: the stored run payload.
        show: makes every text visible, and remembers alerts.

    Returns:
        The view.
    """
    template = as_dict(payload.get("template"))
    params = as_dict(payload.get("params"))
    effective = as_dict(payload.get("effective"))
    limit, everything = run_targets(payload)
    rows = [
        _param("Cible (limit)", "limit", params, effective, show),
        _param("Tags", "tags", params, effective, show),
        _param("Tags exclus", "skip_tags", params, effective, show),
        Row("Diff", "oui" if params.get("diff") is True else "non"),
        *(
            Row(f"Variable {show(key)}", _json(value, show))
            for key, value in sorted(as_dict(payload.get("extra_vars")).items())
        ),
        Row("Playbook", show(template.get("playbook"))),
        Row("Révision du code", show(_revision(payload))),
        *_sources(payload, show),
    ]
    arguments = template.get("arguments")
    return RunView(
        template=show(template.get("name")),
        targets="Tout l'inventaire" if everything else show(", ".join(limit)),
        whole_inventory=everything,
        real=params.get("check") is not True,
        rows=rows,
        arguments=None if arguments in {"[]", None} else show(arguments),
    )


def _param(
    label: str,
    name: str,
    params: dict[str, object],
    effective: dict[str, object],
    show: Visible,
) -> Row:
    """A list parameter, marked when it comes from the template.

    Args:
        label: the label shown.
        name: limit, tags or skip_tags.
        params: what the agent asked.
        effective: what will run.
        show: makes the text visible.

    Returns:
        The row.
    """
    value = ", ".join(str(item) for item in as_list(effective.get(name)))
    from_template = not as_list(params.get(name)) and bool(value)
    return Row(
        label, show(value) or "aucun", _TEMPLATE_DEFAULT if from_template else ""
    )


def _sources(payload: dict[str, object], show: Visible) -> list[Row]:
    """Environments and inventory, by name only (§11.2, point 4).

    Args:
        payload: a run payload.
        show: makes the text visible.

    Returns:
        The rows.
    """
    sources = as_dict(payload.get("sources"))
    rows = [
        Row("Environnement", show(as_dict(env).get("name")), _FINGERPRINTED)
        for env in as_list(sources.get("environments"))
    ]
    inventory = as_dict(sources.get("inventory")).get("name")
    rows.append(Row("Inventaire", show(inventory), _FINGERPRINTED))
    return rows


def _revision(payload: dict[str, object]) -> str:
    """The code that will run: repository and revision.

    Args:
        payload: a run payload.

    Returns:
        For example ``playbooks r1200``.
    """
    code = as_dict(payload.get("code"))
    return f"{code.get('repo')} r{code.get('revision')}"


def _json(value: object, show: Visible) -> str:
    """A value of extra_vars as JSON, its strings made visible first.

    JSON would escape a control character as an escape sequence and hide it
    from R-UI-3: every string, keys included, goes through ``show`` before.

    Args:
        value: the value.
        show: makes the text visible.

    Returns:
        Its JSON form, non-ASCII characters kept.
    """
    return json.dumps(_visible_strings(value, show), ensure_ascii=False, sort_keys=True)


def _visible_strings(value: object, show: Visible) -> object:
    """Apply ``show`` to every string of a JSON value.

    Args:
        value: a decoded JSON value.
        show: makes the text visible.

    Returns:
        The same value, its strings made visible.
    """
    if isinstance(value, str):
        return show(value)
    if isinstance(value, list):
        return [_visible_strings(item, show) for item in value]
    if isinstance(value, dict):
        return {show(key): _visible_strings(item, show) for key, item in value.items()}
    return value
