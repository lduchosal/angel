"""Preparation of a run: from the agent's entry to the payload (§6.1, §6.2)."""

import dataclasses
import functools

from angel_service.config import Config
from angel_service.merge.workspace import Workspace
from angel_service.refusal import Refusal
from angel_service.run.entry import RunEntry
from angel_service.run.payload import (
    ENVIRONMENT_FIELDS,
    INVENTORY_FIELDS,
    REPOSITORY_FIELDS,
    canonical,
    described,
    effective,
    template_part,
)
from angel_service.sources.semaphore import JsonObject, Semaphore, SemaphoreError
from angel_service.sources.svn import Svn

# R-RUN-4: what the agent asks, and the setting of task_params that lets
# Semaphore apply it. "allow" settings must be true, "hide" ones must not be.
OVERRIDES = (
    ("limit", "allow_override_limit", True),
    ("tags", "allow_override_tags", True),
    ("skip_tags", "allow_override_skip_tags", True),
    ("check", "hide_dry_run", False),
    ("diff", "hide_diff", False),
)


@dataclasses.dataclass(frozen=True)
class Sources:
    """Where the payload comes from."""

    config: Config
    semaphore: Semaphore
    svn: Svn

    @functools.cached_property
    def workspace(self) -> Workspace:
        """The working copies of the merges, shared by every use of svn.

        Returns:
            The copies, with their locks.
        """
        return Workspace(self.svn)


def _number(value: object, what: str) -> int:
    """A number of Semaphore.

    Args:
        value: the field.
        what: its name, for the message.

    Returns:
        The number.

    Raises:
        SemaphoreError: not an integer.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        message = f"réponse de Semaphore inattendue : {what}"
        raise SemaphoreError(message)
    return value


async def _template(entry: RunEntry, sources: Sources) -> JsonObject:
    """The only template of that exact name, read in full.

    Args:
        entry: the run asked.
        sources: Semaphore and the configuration.

    Returns:
        The template.

    Raises:
        Refusal: denied, not found or ambiguous.
        SemaphoreError: the list is not a list.
    """
    if entry.template in sources.config.semaphore.denied_templates:
        raise Refusal(
            code="template_denied", message="template refusé par la configuration"
        )
    listed = await sources.semaphore.get("/templates")
    if not isinstance(listed, list):
        message = "réponse de Semaphore inattendue : liste attendue"
        raise SemaphoreError(message)
    found = [
        t for t in listed if isinstance(t, dict) and t.get("name") == entry.template
    ]
    if not found:
        raise Refusal(code="template_not_found", message="aucun template de ce nom")
    if len(found) > 1:
        raise Refusal(
            code="template_ambiguous", message=f"{len(found)} templates de ce nom"
        )
    number = _number(found[0].get("id"), "id du template")
    return await sources.semaphore.get_object(f"/templates/{number}")


def _check_template(
    entry: RunEntry, template: JsonObject, code_repository: int
) -> None:
    """R-RUN-13, R-RUN-15 for the template, and R-RUN-4.

    Args:
        entry: the run asked.
        template: the template.
        code_repository: code_repository_id of the configuration.

    Raises:
        Refusal: template_unsupported or override_not_allowed.
    """
    if template.get("app") != "ansible":
        raise Refusal(
            code="template_unsupported", message="seuls les templates ansible sont pris"
        )
    if template.get("repository_id") != code_repository:
        raise Refusal(code="template_unsupported", message="template d'un autre dépôt")
    params = template.get("task_params")
    settings = params if isinstance(params, dict) else {}
    for field, setting, needed in OVERRIDES:
        if getattr(entry, field) and (settings.get(setting) is True) != needed:
            message = f"{field} : le template ne le permet pas ({setting})"
            raise Refusal(
                code="override_not_allowed", message=message, details={"field": field}
            )


async def _sources(template: JsonObject, sources: Sources) -> JsonObject:
    """The environments, the inventory and the repository, with their digests.

    Args:
        template: the template.
        sources: Semaphore and the configuration.

    Returns:
        The ``sources`` of the payload.

    Raises:
        Refusal: an inventory of another repository (R-RUN-15).
        SemaphoreError: environment_ids is not a list.
    """
    semaphore = sources.semaphore
    inventory_id = _number(template.get("inventory_id"), "inventory_id")
    inventory = await semaphore.get_object(f"/inventory/{inventory_id}")
    if inventory.get("repository_id") not in {
        None,
        sources.config.semaphore.code_repository_id,
    }:
        raise Refusal(
            code="template_unsupported", message="inventaire d'un autre dépôt"
        )
    numbers = template.get("environment_ids") or []
    if not isinstance(numbers, list):
        message = "réponse de Semaphore inattendue : environment_ids"
        raise SemaphoreError(message)
    environments = []
    for number in numbers:
        path = f"/environment/{_number(number, 'environment_ids')}"
        environments.append(
            described(await semaphore.get_object(path), ENVIRONMENT_FIELDS)
        )
    repository_id = _number(template.get("repository_id"), "repository_id")
    repository = await semaphore.get_object(f"/repositories/{repository_id}")
    return {
        "environments": environments,
        "inventory": described(inventory, INVENTORY_FIELDS),
        "repository": described(repository, REPOSITORY_FIELDS),
    }


async def build_run(
    entry: RunEntry, agent: str, task: str, sources: Sources
) -> JsonObject:
    """Build the payload of a run from the sources, never from the agent's words.

    Args:
        entry: the run asked, checked.
        agent: the agent, as angel-mcp names it.
        task: the task of the agent.
        sources: Semaphore, svn and the configuration.

    Returns:
        The payload of §6.2; a Refusal says why there is none.
    """
    config = sources.config.semaphore
    template = await _template(entry, sources)
    _check_template(entry, template, config.code_repository_id)
    found = await _sources(template, sources)
    code = next(
        r for r in sources.config.repositories if r.name == config.code_repository
    )
    revision = await sources.svn.last_changed_revision(code)
    payload: JsonObject = {
        "version": 1,
        "kind": "run",
        "agent": agent,
        "task": task,
        "project_id": config.project_id,
        "template": template_part(template),
        "sources": found,
        "params": {
            "check": entry.check,
            "diff": entry.diff,
            "limit": entry.limit,
            "skip_tags": entry.skip_tags,
            "tags": entry.tags,
        },
        "effective": effective(entry, template.get("task_params")),
        "extra_vars": entry.extra_vars,
        "code": {"repo": config.code_repository, "revision": revision},
    }
    canonical(payload)
    return payload
