"""Preparation of a run against a fake Semaphore (§6.1, §6.2, T-RUN-4, 7, 8, 10, 12)."""

import asyncio
import hashlib
import re
from pathlib import Path

import httpx
import pytest
from fake_semaphore import FakeSemaphore

from angel_service.config import load_config
from angel_service.refusal import Refusal
from angel_service.run.entry import read_entry
from angel_service.run.payload import source_digest
from angel_service.run.prepare import Sources, build_run
from angel_service.signature.canonical import canonical_bytes
from angel_service.sources.semaphore import Semaphore

SPECIFICATION = Path(__file__).parents[2] / "doc" / "specification-service.md"
ANNEX_A_ENTRY = {
    "template": "deploy-web",
    "limit": ["web1.example.org"],
    "check": True,
    "diff": True,
    "extra_vars": {"motd": "été"},
}


class FixedSvn:
    """Trunk of playbooks last changed at 1200, as in annex A."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    async def last_changed_revision(self, repository) -> int:
        self.asked.append(repository.name)
        return 1200


@pytest.fixture
def fake() -> FakeSemaphore:
    return FakeSemaphore()


@pytest.fixture
def prepare(config_file, fake):
    config = load_config(config_file)

    def run(entry=None, **changes):
        semaphore = Semaphore(config.semaphore, transport=fake.transport())
        sources = Sources(
            config=changes.get("config", config), semaphore=semaphore, svn=FixedSvn()
        )
        coroutine = build_run(
            read_entry(entry or ANNEX_A_ENTRY), "agent-a", "1400", sources
        )

        async def scenario():
            try:
                return await coroutine
            finally:
                await semaphore.close()

        return asyncio.run(scenario())

    return run


def _refused(prepare, entry=None) -> Refusal:
    with pytest.raises(Refusal) as caught:
        prepare(entry)
    return caught.value


def test_t_sig_10_annex_a_payload_rebuilt(prepare, fake) -> None:
    """R-REQ-1: the payload is built from the sources."""
    text = SPECIFICATION.read_text(encoding="utf-8")
    annex = text[text.index("## Annexe A") : text.index("## Annexe B")]
    expected = re.findall(r"```text\n(.*?)\n```", annex, re.DOTALL)[0].encode()
    payload = prepare()
    assert canonical_bytes(payload) == expected
    assert "POST" not in {method for method, _ in fake.calls}


def test_r_run_14_digest_fields_only(fake) -> None:
    environment = fake.environments[5]
    before = source_digest(environment, ("id", "name", "secrets"))
    environment["project_id"] = 2
    environment["secrets"][0]["id"] = 99
    environment["secrets"][0]["value"] = "jamais"
    assert source_digest(environment, ("id", "name", "secrets")) == before


def test_r_run_14_secrets_sorted(fake) -> None:
    environment = fake.environments[5]
    environment["secrets"] = [
        {"name": "b", "type": "var"},
        {"name": "z", "type": "env"},
        {"name": "a", "type": "var"},
    ]
    selected = {
        "id": 5,
        "name": "web",
        "secrets": [
            {"name": "z", "type": "env"},
            {"name": "a", "type": "var"},
            {"name": "b", "type": "var"},
        ],
    }
    expected = hashlib.sha256(canonical_bytes(selected)).hexdigest()
    assert source_digest(environment, ("id", "name", "secrets")) == expected


@pytest.mark.parametrize(
    ("field", "setting", "value"),
    [
        ("limit", "allow_override_limit", ["web1"]),
        ("tags", "allow_override_tags", ["vhost"]),
        ("skip_tags", "allow_override_skip_tags", ["vhost"]),
    ],
)
def test_t_run_4_override_not_allowed(prepare, fake, field, setting, value) -> None:
    """R-RUN-4: what the template does not allow is refused."""
    fake.templates[42]["task_params"][setting] = False
    refusal = _refused(prepare, {"template": "deploy-web", field: value})
    assert (refusal.code, refusal.details) == ("override_not_allowed", {"field": field})


def test_t_run_4_without_task_params(prepare, fake) -> None:
    del fake.templates[42]["task_params"]
    assert _refused(prepare, {"template": "deploy-web", "limit": ["w"]}).code == (
        "override_not_allowed"
    )
    payload = prepare({"template": "deploy-web"})
    assert payload["template"]["task_params"] is None
    assert payload["effective"] == {"limit": [], "skip_tags": [], "tags": []}


@pytest.mark.parametrize(
    ("field", "setting"), [("check", "hide_dry_run"), ("diff", "hide_diff")]
)
def test_t_run_7_hidden_option(prepare, fake, field, setting) -> None:
    fake.templates[42]["task_params"][setting] = True
    refusal = _refused(prepare, {"template": "deploy-web", field: True})
    assert (refusal.code, refusal.details) == ("override_not_allowed", {"field": field})
    assert prepare({"template": "deploy-web"})["params"][field] is False
    assert "POST" not in {method for method, _ in fake.calls}


def test_t_run_8_effective_from_the_template(prepare) -> None:
    payload = prepare({"template": "deploy-web"})
    assert payload["effective"] == {
        "limit": ["web"],
        "skip_tags": [],
        "tags": ["vhost"],
    }
    assert payload["params"] == {
        "check": False,
        "diff": False,
        "limit": [],
        "skip_tags": [],
        "tags": [],
    }


def test_r_run_12_request_wins_when_not_empty(prepare) -> None:
    payload = prepare({"template": "deploy-web", "tags": ["nginx"], "limit": ["w2"]})
    assert payload["effective"] == {"limit": ["w2"], "skip_tags": [], "tags": ["nginx"]}


def test_r_run_12_unknown_task_params_kept(prepare, fake) -> None:
    fake.templates[42]["task_params"]["galaxy_option"] = "x"
    assert prepare()["template"]["task_params"]["galaxy_option"] == "x"


def test_t_run_10_other_app(prepare, fake) -> None:
    """R-RUN-13: only ansible templates."""
    fake.templates[42]["app"] = "terraform"
    assert _refused(prepare).code == "template_unsupported"


def test_t_run_12_template_of_another_repository(prepare, fake) -> None:
    """R-RUN-15: the template uses code_repository_id."""
    fake.templates[42]["repository_id"] = 8
    assert _refused(prepare).code == "template_unsupported"


def test_t_run_12_inventory_of_another_repository(prepare, fake) -> None:
    """R-RUN-15: the inventory has no other repository."""
    fake.inventories[3]["repository_id"] = 8
    refusal = _refused(prepare)
    assert (refusal.code, refusal.message) == (
        "template_unsupported",
        "inventaire d'un autre dépôt",
    )
    fake.inventories[3]["repository_id"] = 4
    assert prepare()["sources"]["inventory"]["id"] == 3


def test_r_run_3_denied(prepare, config_file, write, data) -> None:
    data["semaphore"]["denied_templates"] = ["deploy-web"]
    config = load_config(write(data))
    with pytest.raises(Refusal) as caught:
        prepare(ANNEX_A_ENTRY, config=config)
    assert caught.value.code == "template_denied"


def test_template_not_found_or_ambiguous(prepare, fake) -> None:
    assert _refused(prepare, {"template": "Deploy-web"}).code == "template_not_found"
    fake.templates[43] = {**fake.templates[42], "id": 43}
    assert _refused(prepare).code == "template_ambiguous"


def test_environments_kept_in_order(prepare, fake) -> None:
    fake.environments[6] = {"id": 6, "name": "prod"}
    fake.templates[42]["environment_ids"] = [6, 5]
    names = [e["name"] for e in prepare()["sources"]["environments"]]
    assert names == ["prod", "web"]
    fake.templates[42]["environment_ids"] = None
    assert prepare()["sources"]["environments"] == []


@pytest.mark.parametrize(
    "damage",
    [
        lambda f: f.status.update({"/api/project/1/templates": 500}),
        lambda f: f.raw.update({"/api/project/1/templates": b"<html>"}),
        lambda f: f.raw.update({"/api/project/1/templates": b"{}"}),
        lambda f: f.raw.update({"/api/project/1/templates/42": b"[]"}),
        lambda f: f.broken.add("/api/project/1/inventory/3"),
        lambda f: f.templates[42].update({"id": "42"}),
        lambda f: f.templates[42].update({"inventory_id": None}),
        lambda f: f.templates[42].update({"environment_ids": 5}),
        lambda f: f.templates[42].update({"environment_ids": [True]}),
        lambda f: f.environments[5].update({"secrets": {"a": 1}}),
        lambda f: f.inventories[3].update({"ssh_key_id": 7.5}),
        lambda f: f.templates[42]["task_params"].update({"x": 0.5}),
        lambda f: f.repositories.clear(),
    ],
)
def test_semaphore_error(prepare, fake, damage) -> None:
    """R-API-5: no host nor secret in the message of the error."""
    damage(fake)
    refusal = _refused(prepare)
    assert refusal.code == "semaphore_error"
    assert "example.org" not in refusal.message
    assert "secret-de-test" not in refusal.message


def test_semaphore_token_required(prepare, secrets) -> None:
    secrets["token"].write_text("autre\n", encoding="utf-8")
    assert _refused(prepare).message == "Semaphore a répondu 401"
    secrets["token"].unlink()
    assert _refused(prepare).message == "jeton Semaphore illisible"


def test_semaphore_client_ignores_the_environment(config_file, monkeypatch) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.org:3128")
    config = load_config(config_file)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json=[])

    async def scenario():
        semaphore = Semaphore(config.semaphore, transport=httpx.MockTransport(handler))
        try:
            return await semaphore.get("/templates")
        finally:
            await semaphore.close()

    assert asyncio.run(scenario()) == []
    assert seen == ["https://semaphore.example.org/api/project/1/templates"]
