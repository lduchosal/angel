"""The detail of a merge, with its full diff (§11.3, R-UI-4).

Everything comes from the payload, and from the diffs frozen with it whose digests the
payload holds (P3).
"""

import dataclasses

from angel_service.merge.diffs import DiffsError, Shown, unpack
from angel_service.merge.status import parse_diff
from angel_service.web.display import Visible, as_dict, as_list

MERGEINFO = "svn:mergeinfo"
FLAGGED = ("svn:externals", "svn:executable", "svn:special")
# Lines that start a part of the diff; svn writes no other at column 0.
HEADERS = ("Index: ", "Property changes on: ")
PROPERTY_HEADERS = ("Added: ", "Modified: ", "Deleted: ")
COUNTS = (
    ("modified", "modifié(s)"),
    ("added", "ajouté(s)"),
    ("deleted", "supprimé(s)"),
    ("replaced", "remplacé(s)"),
    ("property", "propriétés seules"),
)


@dataclasses.dataclass(frozen=True)
class FileView:
    """One path of a merge."""

    path: str
    action: str
    binary: bool
    sha256: str
    size: int | None
    properties_changed: bool


@dataclasses.dataclass(frozen=True)
class Block:
    """A part of a diff: shown, or folded with its number of lines (R-UI-4)."""

    text: str
    lines: int
    folded: bool


@dataclasses.dataclass(frozen=True)
class RepoView:
    """One repository: revisions, files, the full diff."""

    rows: list[tuple[str, str]]
    files: list[FileView]
    blocks: list[Block]


@dataclasses.dataclass(frozen=True)
class MergeView:
    """Detail of a merge, in the order of §11.3."""

    branches: int
    repos: str
    counts: str
    attention: list[str]
    merges: list[RepoView]
    message: str
    diff_error: str


def _folds(line: str, *, folding: bool) -> bool:
    """Whether a line of the diff belongs to a block of svn:mergeinfo.

    Args:
        line: the line.
        folding: whether the line before did.

    Returns:
        True from the header of an svn:mergeinfo change to the next header.
    """
    if line.startswith(PROPERTY_HEADERS):
        return line.split(": ", 1)[1] == MERGEINFO
    if line.startswith(HEADERS):
        return False
    return folding


def blocks(diff: bytes, show: Visible) -> list[Block]:
    """The diff, its svn:mergeinfo parts folded, nothing left out.

    A byte that is not UTF-8 is shown as a backslash escape; a hidden
    character by its code (R-UI-3).

    Args:
        diff: the diff of one repository.
        show: makes the text visible.

    Returns:
        The blocks, in order; together, every line of the diff.
    """
    # The last line ends the diff: no empty line after it.
    text = diff.decode("utf-8", "backslashreplace").removesuffix("\n")
    parts: list[tuple[bool, list[str]]] = []
    folding = False
    for line in text.split("\n"):
        folding = _folds(line, folding=folding)
        if not parts or parts[-1][0] != folding:
            parts.append((folding, []))
        parts[-1][1].append(line)
    return [
        Block(show("\n".join(lines)), len(lines), folded) for folded, lines in parts
    ]


def _file(item: dict[str, object], size: int | None, show: Visible) -> FileView:
    """One path of a merge.

    Args:
        item: one element of ``files``.
        size: its size after the merge, if a file.
        show: makes the text visible.

    Returns:
        The file.
    """
    return FileView(
        path=show(item.get("path")),
        action=show(item.get("action")),
        binary=item.get("binary") is True,
        sha256=show(item.get("sha256")),
        size=size,
        properties_changed=item.get("properties_changed") is True,
    )


def _attention(files: list[FileView], diffs: list[Shown], show: Visible) -> list[str]:
    """Binaries, removals and properties that change what runs (§11.3).

    Args:
        files: every path of every repository.
        diffs: the diffs, for the properties changed.
        show: makes the text visible.

    Returns:
        One line per point.
    """
    lines = [
        f"Binaire : {item.path}, {item.size} octets, SHA-256 {item.sha256}"
        for item in files
        if item.binary
    ]
    lines += [
        f"Suppression : {item.path}" for item in files if item.action == "deleted"
    ]
    for shown in diffs:
        properties = parse_diff(shown.diff).properties
        lines += [
            f"Propriété {name} : {show(path)}"
            for path, names in sorted(properties.items())
            for name in FLAGGED
            if name in names
        ]
    return lines


def _repo(
    merge: dict[str, object], shown: Shown, show: Visible, *, diff_error: str
) -> RepoView:
    """One repository of a merge.

    Args:
        merge: its part of the payload.
        shown: its diff and the sizes of its files.
        show: makes every text visible.
        diff_error: why the diffs cannot be shown, if they cannot.

    Returns:
        Its revisions, files and diff.
    """
    items = [as_dict(item) for item in as_list(merge.get("files"))]
    rows = [
        ("Dépôt", show(merge.get("repo"))),
        ("Branche", show(f"{merge.get('branch')} r{merge.get('branch_revision')}")),
        ("trunk", show(f"r{merge.get('trunk_revision')}")),
        ("Empreinte du diff", show(merge.get("diff_sha256"))),
    ]
    files = [
        _file(item, size, show) for item, size in zip(items, shown.sizes, strict=True)
    ]
    parts = [] if diff_error else blocks(shown.diff, show)
    return RepoView(rows, files, parts)


def merge_view(
    payload: dict[str, object], stored: bytes | None, show: Visible
) -> MergeView:
    """Build the detail of a merge.

    Args:
        payload: the stored merge payload.
        stored: the diffs frozen with it.
        show: makes every text visible, and remembers alerts.

    Returns:
        The view; without diff, and with the reason, if the diffs stored are
        not those of the payload.
    """
    merges = [as_dict(item) for item in as_list(payload.get("merges"))]
    diff_error = ""
    try:
        diffs = unpack(stored or b"", payload)
    except DiffsError as error:
        diffs = [Shown(b"", [None] * len(as_list(m.get("files")))) for m in merges]
        diff_error = str(error)
    repos = [
        _repo(merge, shown, show, diff_error=diff_error)
        for merge, shown in zip(merges, diffs, strict=True)
    ]
    every = [item for repo in repos for item in repo.files]
    actions = [item.action for item in every]
    counts = ", ".join(
        f"{actions.count(action)} {label}"
        for action, label in COUNTS
        if action in actions
    )
    return MergeView(
        branches=len(merges),
        repos=show(", ".join(str(m.get("repo")) for m in merges)),
        counts=counts or "aucun fichier",
        attention=_attention(every, diffs, show),
        merges=repos,
        message=show(payload.get("message")),
        diff_error=diff_error,
    )
