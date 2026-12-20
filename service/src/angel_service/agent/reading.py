"""Reads and cancellation of an agent, run on the database thread."""

import datetime
import sqlite3

from angel_service.state import Status
from angel_service.storage.listing import agent_list
from angel_service.storage.records import NotFoundError, NotPendingError, Request
from angel_service.storage.requests import RequestStore


def visible(
    store: RequestStore, request_id: str, agent: str, now: datetime.datetime
) -> Request:
    """A request of this agent, expired first if its time is up.

    Args:
        store: the requests.
        request_id: the request.
        agent: the agent asking.
        now: the current time.

    Returns:
        The request.

    Raises:
        NotFoundError: no such request, or another agent's (R-API-1).
    """
    store.expire_due(now)
    request = store.get(request_id)
    if request is None or request.agent != agent:
        message = "demande inconnue"
        raise NotFoundError(message)
    return request


def listed(
    store: RequestStore,
    connection: sqlite3.Connection,
    agent: str,
    now: datetime.datetime,
) -> list[Request]:
    """The requests of the agent (R-API-4), expired first if their time is up.

    Args:
        store: the requests.
        connection: the database of the store.
        agent: the agent asking.
        now: the current time.

    Returns:
        The requests, in the order of R-API-4.
    """
    store.expire_due(now)
    return agent_list(connection, agent)


def cancel(
    store: RequestStore, request_id: str, agent: str, now: datetime.datetime
) -> Request:
    """Cancel a request of this agent still in preparation or pending.

    Args:
        store: the requests.
        request_id: the request.
        agent: the agent asking, who deposited it.
        now: the current time.

    Returns:
        The request, cancelled.

    Raises:
        NotPendingError: neither preparing nor pending, or expired.
    """
    request = visible(store, request_id, agent, now)
    if request.status not in {Status.PREPARING, Status.PENDING}:
        message = f"demande {request.status.value} : rien à annuler"
        raise NotPendingError(message)
    return store.transition(request_id, request.status, Status.CANCELLED, now)
