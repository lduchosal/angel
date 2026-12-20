"""A fake Semaphore UI that behaves as annex B says, with the data of annex A."""

import copy
import json
import re

import httpx

# What the secrets fixture writes in the token file.
FIXTURE_KEY = "secret-de-test"

TASK_PARAMS = {
    "allow_debug": False,
    "allow_override_inventory": False,
    "allow_override_limit": True,
    "allow_override_skip_tags": True,
    "allow_override_tags": True,
    "limit": ["web"],
    "skip_tags": [],
    "tags": ["vhost"],
}


def annex_a_template() -> dict:
    """The template of annex A, with fields the payload leaves out."""
    return {
        "id": 42,
        "project_id": 1,
        "name": "deploy-web",
        "description": "Déploie le serveur web",
        "type": None,
        "app": "ansible",
        "playbook": "deploy-web.yml",
        "working_directory": None,
        "git_branch": None,
        "arguments": "[]",
        "inventory_id": 3,
        "repository_id": 4,
        "environment_ids": [5],
        "runner_tag": None,
        "allow_override_args_in_task": False,
        "task_params": copy.deepcopy(TASK_PARAMS),
    }


class FakeSemaphore:
    """Templates, environments, inventories and repositories of project 1."""

    def __init__(self) -> None:
        self.templates = {42: annex_a_template()}
        self.environments = {
            5: {
                "id": 5,
                "project_id": 1,
                "name": "web",
                "json": '{"motd":"bonjour"}',
                "env": None,
                "secrets": [{"id": 9, "name": "api_key", "type": "var"}],
            }
        }
        self.inventories = {
            3: {
                "id": 3,
                "project_id": 1,
                "name": "production",
                "type": "file",
                "inventory": "hosts",
                "ssh_key_id": 7,
            }
        }
        self.repositories = {
            4: {
                "id": 4,
                "project_id": 1,
                "name": "playbooks",
                "git_url": "svn+ssh://svn@svn.example.org/playbooks",
                "git_branch": "trunk",
                "ssh_key_id": 7,
            }
        }
        self.calls: list[tuple[str, str]] = []
        self.status: dict[str, int] = {}
        self.raw: dict[str, bytes] = {}
        self.broken: set[str] = set()

    def transport(self) -> httpx.MockTransport:
        """The transport to give to the client."""
        return httpx.MockTransport(self.handle)

    def _template(self, template: dict) -> dict:
        shown = copy.deepcopy(template)
        ids = shown.get("environment_ids") or []
        shown["environment_id"] = ids[0] if isinstance(ids, list) and ids else None
        return shown

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        if path in self.broken:
            message = "connexion coupée"
            raise httpx.ConnectError(message, request=request)
        if request.headers.get("authorization") != f"Bearer {FIXTURE_KEY}":
            return httpx.Response(401)
        if path in self.status:
            return httpx.Response(self.status[path])
        if path in self.raw:
            return httpx.Response(200, content=self.raw[path])
        body = self._route(request.method, path)
        if body is None:
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(200, content=json.dumps(body).encode())

    def _route(self, method: str, path: str) -> object:
        match = re.fullmatch(r"/api/project/1(/[a-z]+)(?:/(\d+))?", path)
        if method != "GET" or match is None:
            return None
        kind, number = match.group(1), match.group(2)
        if kind == "/templates" and number is None:
            return [self._template(t) for t in self.templates.values()]
        tables = {
            "/templates": {k: self._template(v) for k, v in self.templates.items()},
            "/environment": self.environments,
            "/inventory": self.inventories,
            "/repositories": self.repositories,
        }
        if kind not in tables or number is None:
            return None
        return tables[kind].get(int(number))
