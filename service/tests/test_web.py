"""human.sock over HTTP: login, signature, refusal, rights (T-API-3, T-SES-1,
T-UI-3).
"""

import copy
import datetime
import re

import pytest
from service_support import (
    RUN_PAYLOAD,
    Authenticator,
    Recorder,
    credential_json,
    with_keys,
)
from starlette.testclient import TestClient

from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.signature.assertion import b64url_decode, b64url_encode
from angel_service.state import Status
from angel_service.storage.records import NewRequest
from angel_service.storage.worker import Worker
from angel_service.web.app import STATIC, build_human_app
from angel_service.web.guard import HEADERS

ORIGIN = "https://approve.example.org"
ADDRESS = "192.0.2.10"
ALICE = Authenticator()


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def config(data, write):
    return load_config(write(with_keys(data, {"alice": [ALICE]})))


@pytest.fixture
def checked():
    return Recorder()


@pytest.fixture
def clock(now):
    return Clock(now)


@pytest.fixture
def app(config, database, journal_stream, checked, clock):
    return build_human_app(
        config, Worker(database), Journal(journal_stream), checked, clock
    )


@pytest.fixture
def client(app):
    return TestClient(
        app, base_url=ORIGIN, headers={"X-Real-IP": ADDRESS, "Origin": ORIGIN}
    )


@pytest.fixture
def pending(store, now):
    def make(number=1, payload=None):
        new = NewRequest("run", "agent-a", str(number), "motif", {"n": number})
        request = store.create(new, now).request
        body = copy.deepcopy(payload or RUN_PAYLOAD)
        body["task"] = str(number)
        return store.set_pending(request.id, body, now)

    return make


def login(client, key=ALICE, address=ADDRESS):
    headers = {"X-Real-IP": address}
    options = client.post("/api/login/options", json={}, headers=headers)
    if options.status_code != 200:
        return options
    assertion = key.sign(b64url_decode(options.json()["challenge"]))
    return client.post("/api/login", json=credential_json(assertion), headers=headers)


def sign(client, request, key=ALICE):
    options = client.post(
        f"/api/requests/{request.id}/challenge",
        json={"payload_sha256": request.payload_sha256.hex()},
    )
    assert options.status_code == 200, options.text
    assertion = key.sign(b64url_decode(options.json()["challenge"]))
    return client.post(
        f"/api/requests/{request.id}/approve", json=credential_json(assertion)
    )


def test_r_ses_3_login_sets_the_cookie(client) -> None:
    response = login(client)
    assert response.status_code == 200
    assert response.json() == {"user": "alice"}
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-angel_session=")
    for flag in ("Secure", "HttpOnly", "SameSite=strict", "Path=/"):
        assert flag in cookie
    assert "Domain" not in cookie


def test_full_signature(client, pending, store, checked) -> None:
    request = pending()
    login(client)
    response = sign(client, request)
    assert response.json() == {"status": "approved"}
    assert store.get(request.id).status is Status.APPROVED
    assert [r.id for r in checked] == [request.id]
    page = client.get(f"/requests/{request.id}").text
    assert "Approuvée par <strong>alice</strong></p>" in page


def test_r_ses_2_reject_with_session(client, pending, store) -> None:
    request = pending()
    login(client)
    response = client.post(
        f"/api/requests/{request.id}/reject", json={"comment": "non"}
    )
    assert response.json() == {"status": "rejected"}
    assert store.get(request.id).status is Status.REJECTED


@pytest.mark.parametrize("comment", [5, "x" * 501])
def test_r_ses_2_reject_comment_checked(client, pending, comment) -> None:
    request = pending()
    login(client)
    response = client.post(
        f"/api/requests/{request.id}/reject", json={"comment": comment}
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "path",
    [
        "/api/logout",
        "/api/requests/018f3c1e-7b2a-7c4d-9e5f-0123456789ab/challenge",
        "/api/requests/018f3c1e-7b2a-7c4d-9e5f-0123456789ab/approve",
        "/api/requests/018f3c1e-7b2a-7c4d-9e5f-0123456789ab/reject",
    ],
)
def test_api_needs_a_session(client, path) -> None:
    response = client.post(path, json={})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize(
    "path",
    [
        "/api/login/options",
        "/api/login",
        "/api/logout",
        "/api/requests/018f3c1e-7b2a-7c4d-9e5f-0123456789ab/approve",
    ],
)
@pytest.mark.parametrize("origin", [None, "https://evil.example.org", "null"])
def test_t_api_3_origin(client, path, origin) -> None:
    headers = {"Origin": origin} if origin else {}
    if origin is None:
        client.headers.pop("Origin")
    response = client.post(path, json={}, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_invalid"


@pytest.mark.parametrize(
    "content_type", [None, "text/plain", "application/x-www-form-urlencoded"]
)
def test_r_ses_4_content_type(client, content_type) -> None:
    headers = {"Content-Type": content_type} if content_type else {}
    response = client.post("/api/login/options", content=b"{}", headers=headers)
    assert response.status_code == 400


def test_body_limit(client) -> None:
    response = client.post(
        "/api/login/options",
        content=b'{"a":"' + b"x" * 70000 + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "body_too_large"


@pytest.mark.parametrize("body", [b"[]", b"{", b"\xff"])
def test_body_not_an_object(client, body) -> None:
    response = client.post(
        "/api/login/options", content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 400


@pytest.mark.parametrize("address", [None, "", "abc", "192.0.2.300"])
def test_r_ses_6_client_address(client, address) -> None:
    client.headers.pop("X-Real-IP")
    headers = {"X-Real-IP": address} if address is not None else {}
    response = client.get("/login", headers=headers)
    assert response.status_code == 400
    assert response.headers["x-frame-options"] == "DENY"


def test_t_ses_1_fifty_failures(client, pending, store) -> None:
    attacker = "198.51.100.7"
    codes = [login(client, Authenticator(), attacker).status_code for _ in range(50)]
    assert codes[:11] == [401] * 11
    assert set(codes[11:]) == {429}
    assert login(client).status_code == 200
    request = pending()
    assert sign(client, request).json() == {"status": "approved"}
    assert store.get(request.id).status is Status.APPROVED


def test_r_ses_5_block_lasts_60_seconds(client, clock) -> None:
    attacker = "198.51.100.7"
    for _ in range(11):
        login(client, Authenticator(), attacker)
    assert login(client, ALICE, attacker).status_code == 429
    clock.now += datetime.timedelta(seconds=61)
    assert login(client, ALICE, attacker).status_code == 200


def test_r_ses_5_approval_failures_per_session(client, pending, store) -> None:
    request = pending()
    login(client)
    other = Authenticator()
    codes = [sign(client, request, other).status_code for _ in range(12)]
    assert codes[:11] == [401] * 11
    assert codes[11] == 429


def test_malformed_credential(client) -> None:
    client.post("/api/login/options", json={})
    for body in ({}, {"type": "public-key", "id": "a", "rawId": "b", "response": {}}):
        assert client.post("/api/login", json=body).status_code == 400
    bad = {
        "type": "public-key",
        "id": "AQ",
        "rawId": "AQ",
        "response": {"clientDataJSON": "a+", "authenticatorData": "", "signature": ""},
    }
    assert client.post("/api/login", json=bad).status_code == 400


def test_logout(client) -> None:
    login(client)
    response = client.post("/api/logout", json={})
    assert response.status_code == 200
    assert (
        "Max-Age=0" in response.headers["set-cookie"]
        or "expires" in response.headers["set-cookie"].lower()
    )
    assert client.get("/", headers={"Accept": "application/json"}).status_code == 401


@pytest.mark.parametrize("digest", ["", "zz", "ab" * 31, None])
def test_challenge_payload_sha256_checked(client, pending, digest) -> None:
    request = pending()
    login(client)
    response = client.post(
        f"/api/requests/{request.id}/challenge", json={"payload_sha256": digest}
    )
    assert response.status_code == 400


def test_r_sig_3_payload_mismatch(client, pending) -> None:
    request = pending()
    login(client)
    response = client.post(
        f"/api/requests/{request.id}/challenge", json={"payload_sha256": "00" * 32}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "payload_mismatch"


@pytest.mark.parametrize(
    "request_id",
    [
        "inconnue",
        "018F3C1E-7B2A-7C4D-9E5F-0123456789AB",
        "018f3c1e-7b2a-7c4d-9e5f-0123456789ab",
    ],
)
def test_unknown_request(client, request_id) -> None:
    login(client)
    assert client.get(f"/requests/{request_id}").status_code == 404
    response = client.post(
        f"/api/requests/{request_id}/challenge", json={"payload_sha256": "00" * 32}
    )
    assert response.status_code == 404


def test_session_of_a_removed_user(client, app, pending, database) -> None:
    login(client)
    database.execute("UPDATE sessions SET user = 'mallory'")
    assert client.get("/", headers={"Accept": "application/json"}).status_code == 401


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/login"),
        ("GET", "/"),
        ("GET", "/inexistant"),
        ("GET", "/static/angel.js"),
        ("GET", "/static/../app.py"),
        ("POST", "/api/login"),
        ("GET", "/api/login"),
        ("GET", "/enroll"),
    ],
)
def test_t_ui_3_headers_on_every_response(client, method, path) -> None:
    response = client.request(method, path, json={} if method == "POST" else None)
    for name, value in HEADERS.items():
        assert response.headers[name] == value


def test_r_ui_7_static_files(client) -> None:
    script = client.get("/static/angel.js")
    assert script.status_code == 200
    assert script.headers["content-type"].startswith("text/javascript")
    assert (
        client.get("/static/angel.css").headers["content-type"].startswith("text/css")
    )
    assert client.get("/static/app.py").status_code == 404


def test_r_enr_1_enroll_absent_by_default(client) -> None:
    assert client.get("/enroll").status_code == 404
    assert client.post("/api/enroll/options", json={"user": "alice"}).status_code == 404


def test_r_enr_2_enroll_options(data, write, database, journal_stream, now) -> None:
    data = with_keys(data, {"alice": [ALICE]})
    data["approval"]["enrollment_enabled"] = True
    config = load_config(write(data))
    app = build_human_app(config, Worker(database), Journal(journal_stream), Recorder())
    client = TestClient(
        app, base_url=ORIGIN, headers={"X-Real-IP": ADDRESS, "Origin": ORIGIN}
    )
    page = client.get("/enroll")
    assert page.status_code == 200
    assert "alice" not in page.text
    options = client.post("/api/enroll/options", json={"user": "alice"}).json()
    assert options["attestation"] == "none"
    assert options["authenticatorSelection"]["userVerification"] == "required"
    assert [p["alg"] for p in options["pubKeyCredParams"]] == [-7, -8]
    assert options["rp"] == {"id": "approve.example.org", "name": "angel"}
    assert options["user"]["id"] == b64url_encode(config.users[0].user_handle)
    assert "excludeCredentials" not in options
    for name in ["", "Alice", "a" * 33, None]:
        refused = client.post("/api/enroll/options", json={"user": name})
        assert refused.json()["error"]["code"] == "invalid_request"
    assert database.execute("SELECT count(*) FROM challenges").fetchone() == (0,)


def _read_by_script(function: str) -> set[str]:
    """The fields of ``options`` that a function of angel.js reads."""
    script = (STATIC / "angel.js").read_text(encoding="utf-8")
    start = script.index(f"function {function}(")
    end = re.compile(r"\n(async )?function ").search(script, start).start()
    return set(re.findall(r"options\.(\w+)", script[start:end]))


def test_script_reads_only_what_the_service_sends(client, pending, fx) -> None:
    data, write, database, journal_stream = (
        fx.data,
        fx.write,
        fx.database,
        fx.journal_stream,
    )
    request = pending()
    login(client)
    login_options = client.post("/api/login/options", json={}).json()
    challenge = client.post(
        f"/api/requests/{request.id}/challenge",
        json={"payload_sha256": request.payload_sha256.hex()},
    ).json()
    data["approval"]["enrollment_enabled"] = True
    config = load_config(write(data))
    app = build_human_app(config, Worker(database), Journal(journal_stream), Recorder())
    other = TestClient(
        app, base_url=ORIGIN, headers={"X-Real-IP": ADDRESS, "Origin": ORIGIN}
    )
    enroll = other.post("/api/enroll/options", json={"user": "alice"}).json()
    assert _read_by_script("getAssertion") <= login_options.keys() & challenge.keys()
    assert _read_by_script("setupEnroll") <= enroll.keys()


def test_r_enr_2_unknown_name_not_revealed(
    data, write, database, journal_stream
) -> None:
    data["approval"]["enrollment_enabled"] = True
    config = load_config(write(data))
    app = build_human_app(config, Worker(database), Journal(journal_stream), Recorder())
    client = TestClient(
        app, base_url=ORIGIN, headers={"X-Real-IP": ADDRESS, "Origin": ORIGIN}
    )
    first = client.post("/api/enroll/options", json={"user": "bob"})
    again = client.post("/api/enroll/options", json={"user": "bob"}).json()
    known = client.post("/api/enroll/options", json={"user": "alice"}).json()
    assert first.status_code == 200
    assert first.json().keys() == known.keys()
    assert first.json()["user"]["id"] == again["user"]["id"]
    assert len(first.json()["user"]["id"]) == len(known["user"]["id"])


def test_r_enr_3_backup_flag_shown() -> None:
    """The enrollment page says whether the key is synchronised (flag BE)."""
    script = (STATIC / "angel.js").read_text(encoding="utf-8")
    page = (STATIC.parent / "templates" / "enroll.html").read_text(encoding="utf-8")
    assert "backup: (flags & 0x08) !== 0" in script
    assert 'document.getElementById("backup").textContent = block.backup' in script
    assert '<p id="backup"></p>' in page
