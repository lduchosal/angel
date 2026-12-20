"""Sample requests of the local demonstration (scripts/demo_human.py).

Five requests in the states a human meets: two to sign, one with hidden characters and
markup (R-UI-1 to R-UI-3), one rejected, one refused by the service. Their payloads have
the shape the service builds at lot 4; their sources are invented, nothing is ever
executed.
"""

import copy
import datetime
import sqlite3

from angel_service.human.pending import leave_pending
from angel_service.journal import Journal
from angel_service.state import Status
from angel_service.storage.database import transaction
from angel_service.storage.records import Failure, NewRequest
from angel_service.storage.requests import RequestStore

AGENT = "agent-demo"
LONG_TTL = datetime.timedelta(seconds=86400)
PARAMS: dict[str, object] = {
    "check": True,
    "diff": True,
    "limit": ["web1.example.org"],
    "skip_tags": [],
    "tags": [],
}

RUN: dict[str, object] = {
    "version": 1,
    "kind": "run",
    "agent": AGENT,
    "task": "1400",
    "project_id": 1,
    "template": {
        "id": 42,
        "name": "deploy-web",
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
        "task_params": {"limit": ["web"], "skip_tags": [], "tags": ["vhost"]},
    },
    "sources": {
        "environments": [{"id": 5, "name": "web", "sha256": "dd" * 32}],
        "inventory": {"id": 3, "name": "production", "sha256": "d3" * 32},
        "repository": {"id": 4, "name": "playbooks", "sha256": "66" * 32},
    },
    "params": PARAMS,
    "effective": {"limit": ["web1.example.org"], "skip_tags": [], "tags": ["vhost"]},
    "extra_vars": {"motd": "Bienvenue sur web1"},
    "code": {"repo": "playbooks", "revision": 1200},
}


def _file(path: str, action: str, *, binary: bool = False) -> dict[str, object]:
    """One changed file of a merge.

    Args:
        path: its path in the branch.
        action: added, modified or deleted.
        binary: whether svn marks it binary.

    Returns:
        The file, as the payload holds it.
    """
    return {
        "path": path,
        "action": action,
        "properties_changed": binary,
        "binary": binary,
        "copied_from": None,
        "sha256": None if action == "deleted" else "cd" * 32,
    }


MERGE: dict[str, object] = {
    "version": 1,
    "kind": "merge",
    "agent": AGENT,
    "task": "1401",
    "message": "web: corrige le modèle de vhost",
    "merges": [
        {
            "repo": "playbooks",
            "branch": f"branches/{AGENT}/1401",
            "branch_revision": 1204,
            "trunk_revision": 1200,
            "diff_sha256": "ab" * 32,
            "files": [
                _file("roles/web/templates/vhost.conf.j2", "modified"),
                _file("roles/web/files/logo.png", "added", binary=True),
                _file("roles/web/files/ancien.conf", "deleted"),
            ],
        }
    ],
}


def _trapped() -> dict[str, object]:
    """A run whose texts carry markup and hidden characters.

    Returns:
        The payload: every one of them must show as text or as a code.
    """
    payload = copy.deepcopy(RUN)
    payload["task"] = "1402"
    payload["params"] = PARAMS | {"check": False}
    payload["extra_vars"] = {
        "motd": '<script>alert("piège")</script><b onclick="x()">gras</b>',
        "fichier": "rapport\u202efdp.exe",
        "jeton": "a\x1bb\u200bc",
    }
    return payload


def _deposit(
    store: RequestStore, payload: dict[str, object], reason: str, now: datetime.datetime
) -> str:
    """Deposit a request and freeze its payload: it waits for a signature.

    Args:
        store: the requests.
        payload: what the human will sign.
        reason: the agent's text.
        now: the current time.

    Returns:
        The identifier of the request.
    """
    kind = str(payload["kind"])
    new = NewRequest(kind, AGENT, str(payload["task"]), reason, {"demo": reason})
    request = store.create(new, now).request
    store.set_pending(request.id, payload, now)
    return request.id


def seed(
    connection: sqlite3.Connection, journal: Journal, now: datetime.datetime
) -> int:
    """Add the sample requests to an empty database.

    Args:
        connection: the database.
        journal: where the events go.
        now: the current time.

    Returns:
        How many requests were added: 0 if the database had some already.
    """
    if connection.execute("SELECT count(*) FROM requests").fetchone()[0]:
        return 0
    store = RequestStore(connection, journal, request_ttl=LONG_TTL, max_pending=20)
    _deposit(store, RUN, "Déployer le nouveau vhost de web1, en simulation.", now)
    _deposit(store, MERGE, "Corriger le modèle de vhost (ticket 1401).", now)
    _deposit(store, _trapped(), 'Texte de l\'agent <img src=x onerror="alert(1)">', now)
    rejected = _deposit(
        store, RUN | {"task": "1403"}, "Redéployer web1 sans simulation.", now
    )
    with transaction(connection):
        comment = "Pas de modification réelle un vendredi."
        leave_pending(connection, rejected, Status.REJECTED, now, ("demo", comment))
    refused = NewRequest("run", AGENT, "1404", "Lancer un template inconnu.", {"n": 1})
    request = store.create(refused, now).request
    store.transition(
        request.id,
        Status.PREPARING,
        Status.REFUSED,
        now,
        Failure("semaphore_error", {"status": 404}),
    )
    return 5
