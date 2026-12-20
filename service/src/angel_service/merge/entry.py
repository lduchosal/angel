"""The merge asked by an agent, checked field by field (§7.1)."""

import dataclasses
import re

from angel_service.config import Config
from angel_service.config.model import Repository
from angel_service.refusal import Refusal

FIELDS = frozenset({"message", "merges"})
ITEM_FIELDS = frozenset({"repo", "revision"})
MAX_MESSAGE = 500
MAX_MERGES = 10
MAX_REVISION = 2**31 - 1
# Control characters but the line feed: a message may have several lines,
# none of which can pass for a line written by the service.
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
SERVICE_LINE = re.compile(r"^Angel-", re.MULTILINE)


@dataclasses.dataclass(frozen=True)
class Merge:
    """One repository of a merge: its configuration and the branch revision."""

    repository: Repository
    revision: int


@dataclasses.dataclass(frozen=True)
class MergeEntry:
    """A merge asked by an agent, once checked."""

    message: str
    merges: tuple[Merge, ...]

    def normalised(self) -> dict[str, object]:
        """The entry as recorded in the submission.

        Returns:
            ``{"message", "merges": [{"repo", "revision"}]}``.
        """
        merges = [
            {"repo": merge.repository.name, "revision": merge.revision}
            for merge in self.merges
        ]
        return {"message": self.message, "merges": merges}


def _message(value: object) -> str:
    """The commit message (§7.1).

    Args:
        value: the field ``message``.

    Returns:
        The message.

    Raises:
        Refusal: not 1 to 500 characters, a control character, or a line
            starting with ``Angel-``.
    """
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_MESSAGE:
        message = f"message : texte de 1 à {MAX_MESSAGE} caractères"
        raise Refusal(code="invalid_request", message=message)
    if CONTROL.search(value):
        message = "message : caractère de contrôle refusé"
        raise Refusal(code="invalid_request", message=message)
    if SERVICE_LINE.search(value):
        message = "message : aucune ligne ne peut commencer par Angel-"
        raise Refusal(code="invalid_request", message=message)
    return value


def _merge(value: object, config: Config) -> Merge:
    """One element of ``merges``.

    Args:
        value: ``{"repo", "revision"}``.
        config: the configuration, for [[repositories]].

    Returns:
        The repository and the revision.

    Raises:
        Refusal: malformed (invalid_request), or a repository that is not
            configured (repository_not_found).
    """
    if not isinstance(value, dict) or set(value) != ITEM_FIELDS:
        message = "merges : éléments {repo, revision} attendus"
        raise Refusal(code="invalid_request", message=message)
    revision = value["revision"]
    if isinstance(revision, bool) or not isinstance(revision, int):
        message = "merges : revision entière attendue"
        raise Refusal(code="invalid_request", message=message)
    if not 1 <= revision <= MAX_REVISION:
        message = "merges : revision hors bornes"
        raise Refusal(code="invalid_request", message=message)
    for repository in config.repositories:
        if repository.name == value["repo"]:
            return Merge(repository, revision)
    message = "merges : dépôt inconnu"
    raise Refusal(code="repository_not_found", message=message)


def read_merge(value: object, config: Config) -> MergeEntry:
    """Check the merge asked (§7.1).

    Args:
        value: the field ``merge`` of the deposit.
        config: the configuration.

    Returns:
        The entry.

    Raises:
        Refusal: a field unknown, missing or invalid; a repository twice.
    """
    if not isinstance(value, dict) or set(value) != FIELDS:
        message = "merge : objet {message, merges} attendu"
        raise Refusal(code="invalid_request", message=message)
    text = _message(value["message"])
    items = value["merges"]
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_MERGES:
        message = f"merges : 1 à {MAX_MERGES} éléments attendus"
        raise Refusal(code="invalid_request", message=message)
    merges = tuple(_merge(item, config) for item in items)
    names = [merge.repository.name for merge in merges]
    if len(set(names)) != len(names):
        message = "merges : un dépôt au plus une fois"
        raise Refusal(code="invalid_request", message=message)
    return MergeEntry(text, merges)
