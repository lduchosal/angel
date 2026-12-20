"""Pages of human.sock: text only, visible characters, content of §11 (T-UI-1,
T-UI-2).
"""

import copy
import html

import pytest
from agent_support import approve_in_sql
from service_support import (
    MERGE_DIFF,
    MERGE_PAYLOAD,
    MERGE_SIZES,
    RUN_PAYLOAD,
    Authenticator,
    Recorder,
    credential_json,
    with_keys,
)
from starlette.testclient import TestClient

from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.merge.diffs import Shown, pack
from angel_service.signature.assertion import b64url_decode
from angel_service.state import Status
from angel_service.storage.records import Failure, NewRequest
from angel_service.storage.runs import record_task, write_result
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app
from angel_service.web.display import Visible, summary
from angel_service.web.pages import remaining

ORIGIN = "https://approve.example.org"
ALICE = Authenticator()
SCRIPT = '<script>alert("x")</script><b onclick="x()">gras</b>'


@pytest.fixture
def checked():
    return Recorder()


@pytest.fixture
def client(fx):
    data, write, database, journal_stream, checked, now = (
        fx.data,
        fx.write,
        fx.database,
        fx.journal_stream,
        fx.checked,
        fx.now,
    )
    config = load_config(write(with_keys(data, {"alice": [ALICE]})))
    app = build_human_app(
        config, Worker(database), Journal(journal_stream), checked, lambda: now
    )
    client = TestClient(
        app, base_url=ORIGIN, headers={"X-Real-IP": "192.0.2.1", "Origin": ORIGIN}
    )
    options = client.post("/api/login/options", json={}).json()
    assertion = ALICE.sign(b64url_decode(options["challenge"]))
    assert client.post("/api/login", json=credential_json(assertion)).status_code == 200
    return client


@pytest.fixture
def deposit(store, now):
    def make(payload, kind="run", reason="motif", number=1):
        new = NewRequest(kind, "agent-a", str(number), reason, {"n": number})
        request = store.create(new, now).request
        diffs = None
        if kind == "merge":
            diffs = pack([Shown(MERGE_DIFF, MERGE_SIZES)])
        return store.set_pending(request.id, payload, now, diffs)

    return make


def _page(client, request) -> str:
    response = client.get(f"/requests/{request.id}")
    assert response.status_code == 200
    return response.text


def test_r_ui_8_pages_need_a_session(data, write, database, journal_stream) -> None:
    config = load_config(write(with_keys(data, {"alice": [ALICE]})))
    app = build_human_app(config, Worker(database), Journal(journal_stream), Recorder())
    anonymous = TestClient(app, base_url=ORIGIN, headers={"X-Real-IP": "192.0.2.1"})
    for path in ("/", "/requests/018f3c1e-7b2a-7c4d-9e5f-0123456789ab"):
        response = anonymous.get(path, follow_redirects=False)
        assert (response.status_code, response.headers["location"]) == (303, "/login")
    assert "Se connecter" in anonymous.get("/login").text


def test_r_ui_1_run_detail(client, deposit, checked) -> None:
    """R-UI-5: Signer is inactive in the page as sent."""
    request = deposit(RUN_PAYLOAD)
    page = _page(client, request)
    assert [r.id for r in checked] == [request.id]
    order = [
        (
            "Exécuter <strong>deploy-web</strong> sur <strong>web1.example.org</strong>"
            " en <strong>simulation</strong>"
        ),
        "Mode : Simulation",
        "<dt>Tags</dt><dd>vhost <em>(défaut du template)</em></dd>",
        "<dt>Variable motd</dt><dd>&#34;été&#34;</dd>",
        "<dt>Playbook</dt><dd>deploy-web.yml</dd>",
        "<dt>Révision du code</dt><dd>playbooks r1200</dd>",
        "<dt>Environnement</dt><dd>web <em>(contenu non affiché, contrôlé par empreinte)</em>",
        "<dt>Inventaire</dt><dd>production",
        "<dt>Agent</dt><dd>agent-a</dd>",
        "Texte de l'agent, non vérifié",
        "Refuser",
        "Signer et exécuter",
    ]
    positions = [page.index(text) for text in order]
    assert positions == sorted(positions)
    assert f'data-payload-sha256="{request.payload_sha256.hex()}"' in page
    assert '<button type="button" id="sign" class="primary" disabled>' in page
    assert "Tout l'inventaire" not in page
    assert "Arguments du template" not in page


def test_r_ui_1_run_whole_inventory_real_and_arguments(client, deposit) -> None:
    payload = copy.deepcopy(RUN_PAYLOAD)
    payload["effective"]["limit"] = []
    payload["params"]["limit"] = []
    payload["params"]["check"] = False
    payload["template"]["arguments"] = '["--become-user", "root"]'
    page = _page(client, deposit(payload))
    assert '<p class="alert">Tout l\'inventaire</p>' in page
    assert '<strong class="real">Modification réelle</strong>' in page
    assert "Arguments du template" in page
    assert "--become-user" in page


@pytest.mark.parametrize("limit", [["all"], ["*"], ["web1", "all"]])
def test_r_ui_1_all_means_whole_inventory(client, deposit, limit) -> None:
    payload = copy.deepcopy(RUN_PAYLOAD)
    payload["effective"]["limit"] = limit
    assert "Tout l'inventaire</p>" in _page(client, deposit(payload))


def test_r_ui_1_merge_detail(client, deposit) -> None:
    page = _page(client, deposit(MERGE_PAYLOAD, kind="merge"))
    assert (
        "Fusionner <strong>1 branche</strong> dans <strong>playbooks</strong>" in page
    )
    assert "1 modifié(s), 1 ajouté(s), 1 supprimé(s)" in page
    assert "Binaire : files/logo.png, 4096 octets, SHA-256 " + "ef" * 32 in page
    assert "Suppression : old.txt" in page
    assert "branches/agent-a/1400 r1204" in page
    assert "web: corrige le modèle de vhost" in page
    assert "+ServerName b.example.org" in page
    assert "<summary>svn:mergeinfo, 3 lignes repliées</summary>" in page
    assert "Merged /branches/agent-a/1400:r1201-1204" in page
    assert 'id="sign"' in page


def test_r_ui_4_diff_not_that_of_the_payload(client, store, now) -> None:
    new = NewRequest("merge", "agent-a", "1", "motif", {"n": 1})
    request = store.create(new, now).request
    diffs = pack([Shown(MERGE_DIFF + b"+cache\n", MERGE_SIZES)])
    store.set_pending(request.id, MERGE_PAYLOAD, now, diffs)
    page = _page(client, request)
    assert "empreinte différente de celle du payload" in page
    assert 'id="sign"' not in page
    assert 'id="reject"' in page
    assert "+cache" not in page


def test_t_ui_1_data_shown_as_text(client, deposit) -> None:
    """R-UI-2: every data shown as text."""
    payload = copy.deepcopy(RUN_PAYLOAD)
    payload["template"]["name"] = SCRIPT
    payload["extra_vars"] = {"html": SCRIPT}
    payload["effective"]["limit"] = [SCRIPT]
    merge = copy.deepcopy(MERGE_PAYLOAD)
    merge["merges"][0]["files"][0]["path"] = SCRIPT
    merge["message"] = SCRIPT
    for page in (
        _page(client, deposit(payload, reason=SCRIPT)),
        _page(client, deposit(merge, kind="merge", reason=SCRIPT, number=2)),
    ):
        assert "<script>alert" not in page
        assert "<b onclick" not in page
        assert html.escape(SCRIPT) in page or "&lt;script&gt;" in page


def test_t_ui_1_list_as_text(client, deposit) -> None:
    payload = copy.deepcopy(RUN_PAYLOAD)
    payload["template"]["name"] = SCRIPT
    deposit(payload)
    page = client.get("/").text
    assert "<script>alert" not in page
    assert "&lt;script&gt;" in page


@pytest.mark.parametrize(
    ("hidden", "code"),
    [
        ("\u202e", "⟨U+202E⟩"),
        ("\u200b", "⟨U+200B⟩"),
        ("\u2066", "⟨U+2066⟩"),
        ("\ufeff", "⟨U+FEFF⟩"),
        ("\x1b", "⟨U+001B⟩"),
        ("\x7f", "⟨U+007F⟩"),
        ("\x85", "⟨U+0085⟩"),
    ],
)
def test_t_ui_2_hidden_characters(client, deposit, hidden, code) -> None:
    payload = copy.deepcopy(RUN_PAYLOAD)
    payload["extra_vars"] = {"motd": f"a{hidden}b"}
    page = _page(client, deposit(payload))
    assert f"a{code}b" in page
    assert hidden not in page
    assert "Caractères invisibles ou bidirectionnels" in page


def test_t_ui_2_hidden_in_reason_and_path(client, deposit) -> None:
    merge = copy.deepcopy(MERGE_PAYLOAD)
    merge["merges"][0]["files"][0]["path"] = "roles/\u202egnp.exe"
    page = _page(client, deposit(merge, kind="merge", reason="ok\u200b"))
    assert "roles/⟨U+202E⟩gnp.exe" in page
    assert "ok⟨U+200B⟩" in page


def test_r_ui_3_tab_and_newline_kept() -> None:
    show = Visible()
    assert show("a\tb\nc") == "a\tb\nc"
    assert not show.alert


def test_no_alert_on_clean_page(client, deposit) -> None:
    assert "Caractères invisibles" not in _page(client, deposit(RUN_PAYLOAD))


def test_r_api_3_summary() -> None:
    assert summary("run", RUN_PAYLOAD) == "deploy-web, web1.example.org, simulation"
    assert summary("merge", MERGE_PAYLOAD) == "3 fichiers dans playbooks"
    assert summary("run", None) == "run en préparation"
    long = copy.deepcopy(RUN_PAYLOAD)
    long["template"]["name"] = "x\n" * 300
    text = summary("run", long)
    assert len(text) == 200
    assert "\n" not in text
    assert text.endswith("…")
    one = copy.deepcopy(MERGE_PAYLOAD)
    one["merges"][0]["files"] = one["merges"][0]["files"][:1]
    assert summary("merge", one) == "1 fichier dans playbooks"
    assert summary("run", {"template": {"name": "a\u202e"}}).startswith("a⟨U+202E⟩")


def test_list_order_and_json(client, deposit, store, now) -> None:
    done = deposit({**RUN_PAYLOAD, "task": "3"}, number=3)
    store.transition(done.id, Status.PENDING, Status.REJECTED, now)
    refused = store.create(
        NewRequest("run", "agent-a", "5", "m", {"n": 5}), now
    ).request
    store.transition(
        refused.id, Status.PREPARING, Status.REFUSED, now, Failure("svn_error")
    )
    first = deposit(RUN_PAYLOAD, number=1)
    second = deposit({**RUN_PAYLOAD, "task": "2"}, number=2)
    preparing = store.create(
        NewRequest("run", "agent-a", "4", "m", {"n": 4}), now
    ).request
    items = client.get("/", headers={"Accept": "application/json"}).json()["requests"]
    ids = [item["id"] for item in items]
    assert ids[:2] == [first.id, second.id]
    assert ids[2] == preparing.id
    assert ids[3:] == [refused.id, done.id]
    assert items[0]["remaining"] == 1800
    assert items[0]["status_label"] == "à signer"
    assert items[2]["summary"] == "run en préparation"
    assert items[2]["remaining"] is None
    page = client.get("/").text
    assert page.count('<tr class="status-') == 5


def test_list_keeps_100_finished(client, store, now) -> None:
    for number in range(105):
        request = store.create(
            NewRequest("run", "a", str(number), "m", {"n": number}), now
        ).request
        store.transition(request.id, Status.PREPARING, Status.CANCELLED, now)
    items = client.get("/", headers={"Accept": "application/json"}).json()["requests"]
    assert len(items) == 100


def test_remaining_never_negative(deposit, now, ttl) -> None:
    request = deposit(RUN_PAYLOAD)
    assert remaining(request, now) == 1800
    assert remaining(request, now + ttl * 2) == 0


def test_detail_of_a_refused_request(client, store, now) -> None:
    request = store.create(
        NewRequest("run", "agent-a", "1", "m", {"n": 1}), now
    ).request
    store.transition(
        request.id, Status.PREPARING, Status.REFUSED, now, Failure("prepare_timeout")
    )
    page = client.get(f"/requests/{request.id}").text
    assert "Demande run en préparation" in page
    assert "refusée par le service" in page
    assert "prepare_timeout" in page
    assert 'id="sign"' not in page


def test_decision_shown(client, deposit) -> None:
    request = deposit(RUN_PAYLOAD)
    response = client.post(
        f"/api/requests/{request.id}/reject", json={"comment": "<b>pas\u202e</b>"}
    )
    assert response.status_code == 200, response.text
    page = client.get(f"/requests/{request.id}").text
    expected = "Refusée par <strong>alice</strong> : « &lt;b&gt;pas⟨U+202E⟩&lt;/b&gt; »"
    assert expected in page


def test_r_ui_6_freshness_only_for_pending(
    client, deposit, store, now, checked
) -> None:
    request = deposit(RUN_PAYLOAD)
    store.transition(request.id, Status.PENDING, Status.REJECTED, now)
    client.get(f"/requests/{request.id}")
    assert checked == []


def test_r_run_10_r_sta_4_result_shown(client, deposit, store, database, now) -> None:
    request = deposit(RUN_PAYLOAD)
    approve_in_sql(database, request.id)
    store.transition(request.id, Status.APPROVED, Status.RUNNING, now)
    record_task(database, request.id, 7712, now)
    warning = {"code": "revision_mismatch", "message": "révision 1201 exécutée"}
    result = {"task_id": 7712, "semaphore_status": "running", "warnings": [warning]}
    write_result(database, request.id, result, now)
    page = client.get(f"/requests/{request.id}").text
    assert "Tâche Semaphore n° <strong>7712</strong>, état : running" in page
    assert '<p class="alert">révision 1201 exécutée</p>' in page
    failure = Failure("follow_timeout", {}, "suivi plus long que max_follow_seconds")
    store.transition(request.id, Status.RUNNING, Status.UNKNOWN, now, failure)
    page = client.get(f"/requests/{request.id}").text
    assert "suivi plus long que max_follow_seconds" in page
    assert f"le message est « angel {request.id} »" in page


def test_r_sta_4_unknown_merge_says_how_to_check(
    client, deposit, store, database, now
) -> None:
    request = deposit(MERGE_PAYLOAD, kind="merge")
    approve_in_sql(database, request.id)
    store.transition(request.id, Status.APPROVED, Status.RUNNING, now)
    commits = [{"repo": "playbooks", "status": "unknown", "revision": None}]
    write_result(database, request.id, {"commits": commits}, now)
    failure = Failure(
        "commit_unconfirmed", {"repo": "playbooks"}, "commit non confirmé"
    )
    store.transition(request.id, Status.RUNNING, Status.UNKNOWN, now, failure)
    page = client.get(f"/requests/{request.id}").text
    assert "<li>playbooks : unknown</li>" in page
    assert f"la ligne « Angel-Request: {request.id} »" in page
