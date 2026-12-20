"""A deposit on agent.sock, field by field (§5.1, §10.1)."""

import dataclasses
import re

from angel_service.config import Config
from angel_service.refusal import Refusal
from angel_service.run.entry import RunEntry, read_entry
from angel_service.storage.records import NewRequest

FIELDS = frozenset({"kind", "agent", "task", "reason", "run", "merge"})
TASK = re.compile(r"\d{1,10}", re.ASCII)  # ASCII: \d is then [0-9] only
MAX_REASON = 2000


def read_agent(value: object, config: Config) -> str:
    """The name of a configured agent, as given by the MCP (R-MCP-10).

    Args:
        value: the field ``agent`` of a body or a query.
        config: the configuration.

    Returns:
        The name.

    Raises:
        Refusal: missing, or not a configured agent.
    """
    if not isinstance(value, str) or not value:
        raise Refusal(code="invalid_request", message="agent : nom attendu")
    if value not in {agent.name for agent in config.agents}:
        raise Refusal(code="unknown_agent", message="agent inconnu")
    return value


def read_deposit(
    body: dict[str, object], config: Config
) -> tuple[NewRequest, RunEntry]:
    """Check a deposit and give the request to record and the run asked.

    Args:
        body: the JSON object received.
        config: the configuration.

    Returns:
        The new request, whose submission holds every field but ``reason``,
        the run normalised; and the run itself.

    Raises:
        Refusal: a field is unknown, missing or out of bounds.
    """
    unknown = sorted(set(body) - FIELDS)
    if unknown:
        raise Refusal(code="invalid_request", message=f"champ inconnu {unknown[0]!r}")
    agent = read_agent(body.get("agent"), config)
    task = body.get("task")
    if not isinstance(task, str) or TASK.fullmatch(task) is None:
        raise Refusal(code="invalid_request", message="task : 1 à 10 chiffres")
    reason = body.get("reason")
    if not isinstance(reason, str) or not 1 <= len(reason) <= MAX_REASON:
        message = f"reason : texte de 1 à {MAX_REASON} caractères"
        raise Refusal(code="invalid_request", message=message)
    kind = body.get("kind")
    if kind == "merge":
        raise Refusal(
            code="invalid_request", message="merge : pas encore pris en charge"
        )
    if kind != "run" or "merge" in body:
        raise Refusal(code="invalid_request", message="kind : run attendu, avec run")
    entry = read_entry(body.get("run"))
    run = dataclasses.asdict(entry)
    submission: dict[str, object] = {
        "kind": kind,
        "agent": agent,
        "task": task,
        "run": run,
    }
    return NewRequest(kind, agent, task, reason, submission), entry
