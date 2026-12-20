"""Defences that the routes alone do not reach."""

import asyncio
import copy
import datetime

import pytest
from service_support import MERGE_PAYLOAD, RUN_PAYLOAD
from starlette.requests import Request as HttpRequest

from angel_service.human.pending import leave_pending
from angel_service.state import Status
from angel_service.storage.database import transaction
from angel_service.storage.records import NotPendingError
from angel_service.web.display import Visible
from angel_service.web.guard import ClientAddress, SecurityHeaders
from angel_service.web.http import ApiError, Limiter, client_address
from angel_service.web.views import _json, merge_view, run_view


def test_leave_pending_refuses_another_state(database, reach, now) -> None:
    request = reach(Status.REJECTED, 1)
    with pytest.raises(NotPendingError), transaction(database):
        leave_pending(database, request.id, Status.APPROVED, now, ("alice", None))


@pytest.mark.parametrize("middleware", [SecurityHeaders, ClientAddress])
def test_middlewares_pass_lifespan(middleware) -> None:
    seen = []

    async def app(scope, receive, send) -> None:
        seen.append(scope["type"])

    asyncio.run(middleware(app)({"type": "lifespan"}, None, None))
    assert seen == ["lifespan"]


@pytest.mark.parametrize("value", [None, "", "x", "::1x"])
def test_r_ses_6_client_address_checked_again(value) -> None:
    headers = [] if value is None else [(b"x-real-ip", value.encode())]
    request = HttpRequest({"type": "http", "headers": headers})
    with pytest.raises(ApiError):
        client_address(request)


def test_r_ses_6_client_address_normalised() -> None:
    request = HttpRequest({"type": "http", "headers": [(b"x-real-ip", b"2001:DB8::1")]})
    assert client_address(request) == "2001:db8::1"


def test_r_ses_5_old_failures_forgotten() -> None:
    limiter = Limiter()
    start = datetime.datetime(2026, 1, 15, tzinfo=datetime.UTC)
    for second in range(10):
        limiter.fail("k", start + datetime.timedelta(seconds=second))
    later = start + datetime.timedelta(seconds=65)
    limiter.fail("k", later)
    limiter.check("k", later)
    for _ in range(10):
        limiter.fail("k", later)
    with pytest.raises(ApiError):
        limiter.check("k", later)
    limiter.check("other", later)


def test_t_ui_2_nested_extra_vars() -> None:
    show = Visible()
    text = _json({"a\u202e": [1, {"b": "c\x1b"}, None, True]}, show)
    assert text == '{"a⟨U+202E⟩": [1, {"b": "c⟨U+001B⟩"}, null, true]}'
    assert show.alert


def test_r_ui_1_run_view_fields() -> None:
    show = Visible()
    payload = copy.deepcopy(RUN_PAYLOAD)
    view = run_view(payload, show)
    assert (view.template, view.targets) == ("deploy-web", "web1.example.org")
    assert not view.whole_inventory
    assert not view.real
    assert view.arguments is None
    notes = {row.label: row.note for row in view.rows}
    assert notes["Tags"] == "défaut du template"
    assert notes["Cible (limit)"] == ""
    payload["params"]["check"] = False
    payload["effective"]["limit"] = []
    changed = run_view(payload, show)
    assert changed.real
    assert changed.whole_inventory
    assert changed.targets == "Tout l'inventaire"


def test_r_ui_1_merge_view_fields() -> None:
    view = merge_view(MERGE_PAYLOAD, Visible())
    assert view.branches == 1
    assert view.repos == "playbooks"
    assert view.counts == "1 modifié(s), 1 ajouté(s), 1 supprimé(s)"
    rows, files = view.merges[0]
    assert [row.label for row in rows] == [
        "Dépôt",
        "Branche",
        "trunk",
        "Empreinte du diff",
    ]
    assert [(f.path, f.binary, f.properties_changed) for f in files] == [
        ("roles/web/vhost.conf", False, False),
        ("files/logo.png", True, True),
        ("old.txt", False, False),
    ]
    assert merge_view({"merges": []}, Visible()).counts == "aucun fichier"
