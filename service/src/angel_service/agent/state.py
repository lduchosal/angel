"""What an agent reads of a request: the state of §10.1."""

from angel_service.signature.canonical import load_canonical
from angel_service.state import Status
from angel_service.storage.records import Failure, Request
from angel_service.web.display import summary

# A human signed these; the rejected ones keep their decider for the page only.
_SIGNED = frozenset(
    {Status.APPROVED, Status.RUNNING, Status.DONE, Status.FAILED, Status.UNKNOWN}
)


def error_body(failure: Failure) -> dict[str, object]:
    """The error of a request, in the form of §10.

    Args:
        failure: its code, details and message.

    Returns:
        ``{"code", "message", "details"}``; the code stands for a missing message.
    """
    return {
        "code": failure.code,
        "message": failure.message or failure.code,
        "details": failure.details,
    }


def request_state(
    request: Request, origin: str, *, duplicate: bool = False
) -> dict[str, object]:
    """The state of a request (§10.1), built from what the service stored.

    Args:
        request: the request.
        origin: the origin of the signature page, for ``url``.
        duplicate: the request answers an identical deposit (R-REQ-3).

    Returns:
        The state; ``summary`` comes from the payload, never from ``reason``
        (R-API-3).
    """
    payload = load_canonical(request.payload) if request.payload else None
    signed = request.status in _SIGNED
    return {
        "id": request.id,
        "kind": request.kind,
        "task": request.task,
        "summary": summary(request.kind, payload),
        "status": request.status.value,
        "duplicate": duplicate,
        "url": f"{origin}/requests/{request.id}",
        "created_at": request.created_at,
        "expires_at": request.expires_at,
        "approved_by": request.decided_by if signed else None,
        "result": None,
        "error": error_body(request.error) if request.error else None,
    }
