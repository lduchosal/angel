"""The payload of a run, built from what Semaphore answers (§6.2, R-RUN-14)."""

import hashlib

from angel_service.run.entry import RunEntry
from angel_service.signature.canonical import CanonicalError, canonical_bytes
from angel_service.sources.semaphore import JsonObject, SemaphoreError

TEMPLATE_FIELDS = (
    "id",
    "name",
    "type",
    "app",
    "playbook",
    "working_directory",
    "git_branch",
    "arguments",
    "inventory_id",
    "repository_id",
    "environment_ids",
    "runner_tag",
    "allow_override_args_in_task",
    "task_params",
)
ENVIRONMENT_FIELDS = (
    "id",
    "name",
    "json",
    "env",
    "secrets",
    "secret_storage_id",
    "secret_storage_key_prefix",
    "sync_paths",
)
INVENTORY_FIELDS = (
    "id",
    "name",
    "type",
    "inventory",
    "variables",
    "repository_id",
    "ssh_key_id",
    "become_key_id",
    "runner_tag",
)
REPOSITORY_FIELDS = ("id", "name", "git_url", "git_branch", "ssh_key_id")
LIST_FIELDS = ("secrets", "sync_paths")
SELECTIONS = ("limit", "tags", "skip_tags")


def canonical(value: object) -> bytes:
    """The canonical bytes of what Semaphore answered.

    Args:
        value: a value built from its answers.

    Returns:
        The bytes.

    Raises:
        SemaphoreError: a decimal number, or a value the canonical form refuses.
    """
    try:
        return canonical_bytes(value)
    except CanonicalError as exc:
        message = f"réponse de Semaphore inutilisable : {exc}"
        raise SemaphoreError(message) from None


def template_part(template: JsonObject) -> JsonObject:
    """The fields of the template the payload holds; an absent one is null.

    Args:
        template: the template, as Semaphore gives it.

    Returns:
        Exactly the fields of §6.2; task_params copied whole.
    """
    return {name: template.get(name) for name in TEMPLATE_FIELDS}


def _secrets(value: object) -> list[dict[str, object]]:
    """The secrets of an environment, reduced to name and type, sorted.

    Args:
        value: the ``secrets`` field.

    Returns:
        Sorted by type, then by name.

    Raises:
        SemaphoreError: not a list of objects.
    """
    if not isinstance(value, list) or not all(isinstance(s, dict) for s in value):
        message = "réponse de Semaphore inattendue : secrets"
        raise SemaphoreError(message)
    reduced = [{"name": s.get("name"), "type": s.get("type")} for s in value]
    return sorted(reduced, key=lambda s: (str(s["type"]), str(s["name"])))


def source_digest(source: JsonObject, fields: tuple[str, ...]) -> str:
    """The SHA-256 of the canonical form of some fields of a source (R-RUN-14).

    Args:
        source: an environment, an inventory or a repository.
        fields: the fields that change what runs.

    Returns:
        The hexadecimal digest.
    """
    selected: JsonObject = {}
    for name in fields:
        default: object = [] if name in LIST_FIELDS else None
        selected[name] = source.get(name, default)
    if "secrets" in selected:
        selected["secrets"] = _secrets(selected["secrets"])
    return hashlib.sha256(canonical(selected)).hexdigest()


def described(source: JsonObject, fields: tuple[str, ...]) -> JsonObject:
    """A source in the payload: its number, its name, its digest.

    Args:
        source: an environment, an inventory or a repository.
        fields: the fields its digest covers.

    Returns:
        ``{"id", "name", "sha256"}``.
    """
    return {
        "id": source.get("id"),
        "name": source.get("name"),
        "sha256": source_digest(source, fields),
    }


def effective(entry: RunEntry, task_params: object) -> JsonObject:
    """What really applies: the request if not empty, else the template (R-RUN-12).

    Args:
        entry: the run asked.
        task_params: the task_params of the template.

    Returns:
        limit, tags and skip_tags.
    """
    params = task_params if isinstance(task_params, dict) else {}
    result: JsonObject = {}
    for name in SELECTIONS:
        asked = getattr(entry, name)
        fallback = params.get(name)
        result[name] = asked or (list(fallback) if isinstance(fallback, list) else [])
    return result
