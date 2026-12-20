"""The paths a merge touched, as the payload lists them (R-MRG-9, R-MRG-10)."""

import hashlib
import os
import stat
from pathlib import Path, PurePosixPath

from angel_service.merge.status import ACTIONS, Change, DiffFacts
from angel_service.sources.svn import SvnError


def content_digest(folder: Path, path: str) -> tuple[str | None, int | None]:
    """The SHA-256 and size of a path after the merge, following no link.

    A symbolic link is hashed as svn stores it: ``link`` and its target.

    Args:
        folder: the working copy.
        path: a path of the copy, relative to it, as svn status gives it.

    Returns:
        The hexadecimal digest and the size; None for a folder or a removed
        path.

    Raises:
        SvnError: a path out of the copy, a parent that is not a folder, or
            a path that is neither a file, a link nor a folder.
    """
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts:
        message = "svn status : chemin hors de la copie"
        raise SvnError(message)
    for parent in reversed(relative.parents[:-1]):
        if not stat.S_ISDIR(os.lstat(folder / parent).st_mode):
            message = "copie de travail : dossier attendu"
            raise SvnError(message)
    target = folder / relative
    try:
        mode = os.lstat(target).st_mode
    except FileNotFoundError:
        return None, None
    if stat.S_ISDIR(mode):
        return None, None
    if stat.S_ISLNK(mode):
        content = b"link " + os.fsencode(target.readlink())
        return hashlib.sha256(content).hexdigest(), len(content)
    if not stat.S_ISREG(mode):
        message = "copie de travail : fichier spécial"
        raise SvnError(message)
    descriptor = os.open(target, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as file:
        digest = hashlib.file_digest(file, "sha256")
        return digest.hexdigest(), os.fstat(file.fileno()).st_size


def copied_from(path: str, copies: dict[str, str]) -> str | None:
    """Where a path comes from: itself copied, or inside a copied folder.

    Args:
        path: a path of the copy.
        copies: the source of each path copied, as ``path@revision``.

    Returns:
        Its source, as ``path@revision``, or None.
    """
    relative = PurePosixPath(path)
    for folder in (relative, *relative.parents):
        source = copies.get(str(folder))
        if source is not None:
            origin, revision = source.rsplit("@", 1)
            inside = relative.relative_to(folder).as_posix()
            if inside != ".":
                origin = f"{origin}/{inside}"
            return f"{origin}@{revision}"
    return None


def list_files(
    folder: Path, changes: list[Change], facts: DiffFacts, copies: dict[str, str]
) -> tuple[list[dict[str, object]], list[int | None]]:
    """Every path touched, sorted by its UTF-8 bytes (R-MRG-9).

    Args:
        folder: the working copy.
        changes: the paths touched.
        facts: binary files and changed properties.
        copies: where copied paths come from.

    Returns:
        The entries of ``files``, and the size of each, None for a folder or
        a removal, for the page.
    """
    files = []
    sizes: list[int | None] = []
    for change in sorted(changes, key=lambda item: item.path.encode("utf-8")):
        digest, size = (
            (None, None)
            if change.item == "deleted"
            else content_digest(folder, change.path)
        )
        files.append(
            {
                "path": change.path,
                "action": ACTIONS[change.item],
                "properties_changed": bool(facts.properties.get(change.path))
                or change.props == "modified",
                "binary": change.path in facts.binary,
                "copied_from": copied_from(change.path, copies),
                "sha256": digest,
            }
        )
        sizes.append(size)
    return files, sizes
