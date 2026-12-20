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
        # Tasks: created by POST /tasks; each GET of a task takes the next
        # status of ``progress``, the last one stays.
        self.tasks: dict[int, dict] = {}
        self.posted: list[dict] = []
        self.post_answer = (
            "created"  # rejected, error_created, error_lost, cut_created, cut
        )
        self.progress = ["waiting", "running", "success"]
        self.task_changes: dict = {}
        self.outputs: dict[int, list] = {}
        self.stopped: list[int] = []
        self.user = 3
        self.flaky: dict[str, int] = {}  # path: answers 503 before working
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

    def _canned(self, request: httpx.Request) -> httpx.Response | None:
        """An answer set by the test: cut, refused, failing or raw."""
        path = request.url.path
        if path in self.broken:
            message = "connexion coupée"
            raise httpx.ConnectError(message, request=request)
        answer = None
        if request.headers.get("authorization") != f"Bearer {FIXTURE_KEY}":
            answer = httpx.Response(401)
        elif self.flaky.get(path, 0) > 0:
            self.flaky[path] -= 1
            answer = httpx.Response(503)
        elif path in self.status:
            answer = httpx.Response(self.status[path])
        elif path in self.raw:
            answer = httpx.Response(200, content=self.raw[path])
        return answer

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append((request.method, path))
        canned = self._canned(request)
        if canned is not None:
            return canned
        if "/tasks" in path or path == "/api/user":
            return self._task_route(request)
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

    def create_task(self, body: dict) -> dict:
        """A task as Semaphore records it, from the body of the POST."""
        number = 7712 + len(self.tasks)
        task = {
            "id": number,
            "template_id": body["template_id"],
            "status": "waiting",
            "user_id": self.user,
            "message": body["message"],
            "params": copy.deepcopy(body.get("params", {})),
            "commit_hash": None,
            **copy.deepcopy(self.task_changes),
        }
        self.tasks[number] = {"task": task, "steps": list(self.progress)}
        return task

    def _post_task(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.posted.append(body)
        answer = self.post_answer
        if answer == "rejected":
            return httpx.Response(400, json={"error": "invalid"})
        if answer in {"created", "error_created", "cut_created"}:
            task = self.create_task(body)
            if answer == "created":
                return httpx.Response(201, json=task)
        if answer.startswith("cut"):
            message = "connexion coupée"
            raise httpx.ReadError(message, request=request)
        return httpx.Response(500)

    def _task_route(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        if path == "/api/user":
            return httpx.Response(200, json={"id": self.user, "username": "angel"})
        if (method, path) == ("POST", "/api/project/1/tasks"):
            return self._post_task(request)
        if (method, path) == ("GET", "/api/project/1/tasks"):
            return httpx.Response(200, json=[t["task"] for t in self.tasks.values()])
        match = re.fullmatch(r"/api/project/1/tasks/(\d+)(/output|/stop)?", path)
        entry = self.tasks.get(int(match.group(1))) if match else None
        if entry is None:
            return httpx.Response(404)
        return self._task(int(match.group(1)), match.group(2), entry)

    def _task(self, number: int, part: str | None, entry: dict) -> httpx.Response:
        """A task, its output, or its stop."""
        if part == "/output":
            return httpx.Response(200, json=self.outputs.get(number, []))
        if part == "/stop":
            self.stopped.append(number)
            entry["steps"] = ["stopped"]
            return httpx.Response(204)
        if len(entry["steps"]) > 1:
            entry["task"]["status"] = entry["steps"].pop(0)
        else:
            entry["task"]["status"] = entry["steps"][0]
        return httpx.Response(200, json=entry["task"])
