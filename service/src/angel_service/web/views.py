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


@dataclasses.dataclass(frozen=True)
class FileView:
    """One path of a merge."""

    path: str
    action: str
    binary: bool
    sha256: str
    properties_changed: bool


@dataclasses.dataclass(frozen=True)
class MergeView:
    """Detail of a merge, in the order of §11.3."""

    branches: int
    repos: str
    counts: str
    attention: list[str]
    merges: list[tuple[list[Row], list[FileView]]]
    message: str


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


def merge_view(payload: dict[str, object], show: Visible) -> MergeView:
    """Build the detail of a merge.

    Args:
        payload: the stored merge payload.
        show: makes every text visible, and remembers alerts.

    Returns:
        The view.
    """
    merges = [as_dict(item) for item in as_list(payload.get("merges"))]
    files = [_file(as_dict(f), show) for m in merges for f in as_list(m.get("files"))]
    actions = [f.action for f in files]
    counts = ", ".join(
        f"{actions.count(action)} {label}"
        for action, label in (
            ("modified", "modifié(s)"),
            ("added", "ajouté(s)"),
            ("deleted", "supprimé(s)"),
            ("replaced", "remplacé(s)"),
            ("property", "propriétés seules"),
        )
        if action in actions
    )
    attention = [
        f"Binaire : {f.path} (SHA-256 {f.sha256})" for f in files if f.binary
    ] + [f"Suppression : {f.path}" for f in files if f.action == "deleted"]
    attention += [
        f"Propriétés modifiées : {f.path}" for f in files if f.properties_changed
    ]
    return MergeView(
        branches=len(merges),
        repos=show(", ".join(str(m.get("repo")) for m in merges)),
        counts=counts or "aucun fichier",
        attention=attention,
        merges=[(_merge_rows(m, show), _files(m, show)) for m in merges],
        message=show(payload.get("message")),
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


def _merge_rows(merge: dict[str, object], show: Visible) -> list[Row]:
    """Revisions of one repository of a merge.

    Args:
        merge: one element of ``merges``.
        show: makes the text visible.

    Returns:
        The rows.
    """
    return [
        Row("Dépôt", show(merge.get("repo"))),
        Row("Branche", show(f"{merge.get('branch')} r{merge.get('branch_revision')}")),
        Row("trunk", show(f"r{merge.get('trunk_revision')}")),
        Row("Empreinte du diff", show(merge.get("diff_sha256"))),
    ]


def _files(merge: dict[str, object], show: Visible) -> list[FileView]:
    """Files of one repository of a merge.

    Args:
        merge: one element of ``merges``.
        show: makes the text visible.

    Returns:
        The files.
    """
    return [_file(as_dict(item), show) for item in as_list(merge.get("files"))]


def _file(item: dict[str, object], show: Visible) -> FileView:
    """One path of a merge.

    Args:
        item: one element of ``files``.
        show: makes the text visible.

    Returns:
        The file.
    """
    return FileView(
        path=show(item.get("path")),
        action=show(item.get("action")),
        binary=item.get("binary") is True,
        sha256=show(item.get("sha256")),
        properties_changed=item.get("properties_changed") is True,
    )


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
