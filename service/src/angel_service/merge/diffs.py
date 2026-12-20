"""The diffs of a merge, frozen with its payload for the page (§11.3, P3)."""

import base64
import binascii
import dataclasses
import hashlib
import itertools

from angel_service.signature.canonical import (
    CanonicalError,
    canonical_bytes,
    load_canonical,
)


class DiffsError(Exception):
    """Diffs that do not match the payload they were frozen with."""


@dataclasses.dataclass(frozen=True)
class Shown:
    """What the page shows of one repository beside its payload."""

    diff: bytes
    sizes: list[int | None]


def pack(shown: list[Shown]) -> bytes:
    """The diffs to store, one per repository, in the order of the payload.

    A diff is kept as base64: svn writes the bytes of the files, which need
    not be UTF-8.

    Args:
        shown: each repository.

    Returns:
        The bytes to store.
    """
    return canonical_bytes(
        [
            {"diff": base64.b64encode(item.diff).decode("ascii"), "sizes": item.sizes}
            for item in shown
        ]
    )


def _one(value: object, merge: object) -> Shown:
    """One repository, checked against its part of the payload.

    Args:
        value: ``{"diff", "sizes"}``.
        merge: the same repository in the payload.

    Returns:
        The diff and the sizes.

    Raises:
        DiffsError: malformed, or another diff than the one signed.
    """
    if not isinstance(value, dict) or set(value) != {"diff", "sizes"}:
        message = "diffs : forme inattendue"
        raise DiffsError(message)
    part = merge if isinstance(merge, dict) else {}
    files = part.get("files")
    sizes = value["sizes"]
    if (
        not isinstance(sizes, list)
        or not isinstance(files, list)
        or len(sizes) != len(files)
        or not all(size is None or isinstance(size, int) for size in sizes)
    ):
        message = "diffs : une taille par fichier attendue"
        raise DiffsError(message)
    try:
        diff = base64.b64decode(str(value["diff"]), validate=True)
    except binascii.Error:
        message = "diffs : base64 illisible"
        raise DiffsError(message) from None
    if hashlib.sha256(diff).hexdigest() != part.get("diff_sha256"):
        message = "diffs : empreinte différente de celle du payload"
        raise DiffsError(message)
    return Shown(diff, sizes)


def unpack(stored: bytes, payload: dict[str, object]) -> list[Shown]:
    """The diffs stored, each matching its ``diff_sha256`` (P3).

    Args:
        stored: what :func:`pack` gave.
        payload: the payload of the merge.

    Returns:
        Each repository, in the order of the payload.

    Raises:
        DiffsError: malformed, or not the diffs of this payload.
    """
    try:
        values = load_canonical(stored)
    except CanonicalError:
        message = "diffs : JSON illisible"
        raise DiffsError(message) from None
    merges = payload.get("merges")
    if not isinstance(values, list) or not isinstance(merges, list):
        message = "diffs : liste attendue"
        raise DiffsError(message)
    if len(values) != len(merges):
        message = "diffs : un diff par dépôt attendu"
        raise DiffsError(message)
    return list(itertools.starmap(_one, zip(values, merges, strict=True)))
