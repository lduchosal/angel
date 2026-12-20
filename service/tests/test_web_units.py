"""Defences that the routes alone do not reach."""

import asyncio
import copy
import datetime
import hashlib

import pytest
from service_support import MERGE_DIFF, MERGE_PAYLOAD, MERGE_SIZES, RUN_PAYLOAD
from starlette.requests import Request as HttpRequest

from angel_service.human.pending import leave_pending
from angel_service.merge.diffs import Shown, pack
from angel_service.state import Status
from angel_service.storage.database import transaction
from angel_service.storage.records import NotPendingError
from angel_service.web.display import Visible
from angel_service.web.guard import ClientAddress, SecurityHeaders
from angel_service.web.http import ApiError, Limiter, client_address
from angel_service.web.merge_view import blocks, merge_view
from angel_service.web.views import _json, run_view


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
    stored = pack([Shown(MERGE_DIFF, MERGE_SIZES)])
    view = merge_view(MERGE_PAYLOAD, stored, Visible())
    assert view.branches == 1
    assert view.repos == "playbooks"
    assert view.counts == "1 modifié(s), 1 ajouté(s), 1 supprimé(s)"
    assert view.diff_error == ""
    (repo,) = view.merges
    assert [label for label, _value in repo.rows] == [
        "Dépôt",
        "Branche",
        "trunk",
        "Empreinte du diff",
    ]
    assert [(f.path, f.binary, f.properties_changed, f.size) for f in repo.files] == [
        ("roles/web/vhost.conf", False, False, 24),
        ("files/logo.png", True, True, 4096),
        ("old.txt", False, False, None),
    ]
    assert "\n".join(block.text for block in repo.blocks) == MERGE_DIFF.decode()[:-1]
    assert [block.folded for block in repo.blocks] == [False, True]
    assert merge_view({"merges": []}, b"[]", Visible()).counts == "aucun fichier"


def test_r_ui_4_every_mergeinfo_folded_and_nothing_else() -> None:
    diff = (
        b"Property changes on: a\n"
        b"Modified: svn:mergeinfo\n   Merged /b:r2\n"
        b"Added: svn:executable\n+*\n"
        b"Deleted: svn:mergeinfo\n   Reverse-merged /b:r3\n"
        b"Index: b\n+\xff" + "\u202e".encode()
    )
    show = Visible()
    parts = blocks(diff, show)
    assert [(part.folded, part.lines) for part in parts] == [
        (False, 1),
        (True, 2),
        (False, 2),
        (True, 2),
        (False, 2),
    ]
    assert parts[-1].text == "Index: b\n+\\xff\u27e8U+202E\u27e9"
    assert show.alert


def test_r_ui_4_attention_points_of_a_merge() -> None:
    diff = (
        b"Property changes on: x\nAdded: svn:externals\n+e https://example.org/e\n"
        b"Property changes on: y\nAdded: svn:special\n+*\nAdded: svn:executable\n+*\n"
    )
    payload = copy.deepcopy(MERGE_PAYLOAD)
    payload["merges"][0]["diff_sha256"] = hashlib.sha256(diff).hexdigest()
    view = merge_view(payload, pack([Shown(diff, MERGE_SIZES)]), Visible())
    assert view.attention[2:] == [
        "Propriété svn:externals : x",
        "Propriété svn:executable : y",
        "Propriété svn:special : y",
    ]
