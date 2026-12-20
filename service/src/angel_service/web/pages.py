"""HTML pages: Jinja2 templates, every value escaped (R-UI-2)."""

import datetime
from collections.abc import Mapping
from pathlib import Path

import jinja2
from starlette.responses import HTMLResponse

from angel_service.signature.canonical import load_canonical
from angel_service.storage.records import Request
from angel_service.web.display import Visible, as_dict, as_list, summary
from angel_service.web.merge_view import merge_view
from angel_service.web.views import run_view

TEMPLATES = Path(__file__).parent / "templates"
STATUS_LABELS = {
    "preparing": "en préparation",
    "pending": "à signer",
    "approved": "signée",
    "running": "en cours",
    "done": "terminée",
    "failed": "échec",
    "unknown": "résultat inconnu",
    "refused": "refusée par le service",
    "rejected": "refusée",
    "cancelled": "annulée",
    "expired": "expirée",
    "stale": "périmée",
}


class Pages:
    """Renders the templates of ``web/templates``."""

    def __init__(self) -> None:
        """Load the templates, with autoescape everywhere."""
        self._env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(TEMPLATES),
            autoescape=True,
            undefined=jinja2.StrictUndefined,
        )

    def render(self, name: str, context: Mapping[str, object]) -> HTMLResponse:
        """Render a page.

        Args:
            name: the template.
            context: its values.

        Returns:
            The response.
        """
        return HTMLResponse(self._env.get_template(name).render(**context))


def remaining(request: Request, now: datetime.datetime) -> int | None:
    """Seconds before a pending request expires.

    Args:
        request: the request.
        now: the current time.

    Returns:
        The seconds, at least 0, or None if it is not pending.
    """
    if request.status != "pending" or request.expires_at is None:
        return None
    left = datetime.datetime.fromisoformat(request.expires_at) - now
    return max(0, int(left.total_seconds()))


def list_item(request: Request, now: datetime.datetime) -> dict[str, object]:
    """One line of the list (§11.1).

    Args:
        request: the request.
        now: the current time.

    Returns:
        Its columns, every text visible.
    """
    show = Visible()
    payload = load_canonical(request.payload) if request.payload else None
    return {
        "id": request.id,
        "kind": request.kind,
        "agent": show(request.agent),
        "task": show(request.task),
        "summary": summary(request.kind, payload),
        "status": request.status.value,
        "status_label": STATUS_LABELS[request.status],
        "remaining": remaining(request, now),
    }


def _commits(result: dict[str, object], show: Visible) -> list[dict[str, str]]:
    """The commits of a merge, as its result lists them (R-MRG-12).

    Args:
        result: the result of the request.
        show: makes the text visible.

    Returns:
        repo, status and revision of each repository, as text.
    """
    return [
        {key: show(value) for key, value in as_dict(commit).items()}
        for commit in as_list(result.get("commits"))
    ]


def detail(
    request: Request, now: datetime.datetime, diffs: bytes | None = None
) -> dict[str, object]:
    """Everything the detail page shows (§11.2, §11.3).

    Args:
        request: the request.
        now: the current time.
        diffs: the diffs frozen with the payload of a merge.

    Returns:
        The context of ``detail.html``.
    """
    show = Visible()
    payload = as_dict(load_canonical(request.payload)) if request.payload else None
    run = run_view(payload, show) if payload and request.kind == "run" else None
    merge = None
    if payload and request.kind == "merge":
        merge = merge_view(payload, diffs, show)
    reason = show(request.reason)
    result = request.result or {}
    return {
        "error_message": show(request.error.message) if request.error else "",
        "task": (
            {"id": request.task_id, "status": show(str(result.get("semaphore_status")))}
            if request.task_id
            else None
        ),
        "commits": _commits(result, show),
        "warnings": [
            show(str(as_dict(warning).get("message")))
            for warning in as_list(result.get("warnings"))
        ],
        "request": list_item(request, now),
        "run": run,
        "merge": merge,
        "reason": reason,
        "created_at": request.created_at,
        "expires_at": request.expires_at or "",
        "error": show(request.error.code) if request.error else "",
        "decided_by": show(request.decided_by) if request.decided_by else "",
        "decision_comment": (
            show(request.decision_comment) if request.decision_comment else ""
        ),
        "payload_sha256": (
            request.payload_sha256.hex() if request.payload_sha256 else ""
        ),
        "alert": show.alert,
    }
