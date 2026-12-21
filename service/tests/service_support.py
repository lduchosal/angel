"""A software authenticator for the tests: ES256 or EdDSA, as a FIDO2 key."""

import dataclasses
import hashlib
import http.client
import json
import secrets
import socket
from pathlib import Path
from typing import Any

import cbor2
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519

from angel_service.signature.assertion import Assertion, b64url_encode

FLAG_UP = 0x01
FLAG_UV = 0x04
FLAG_BE = 0x08


@dataclasses.dataclass
class Authenticator:
    """One credential: its key, its identifier and its counter."""

    algorithm: int = -7
    counter: int = 0
    credential_id: bytes = dataclasses.field(
        default_factory=lambda: secrets.token_bytes(16)
    )

    def __post_init__(self) -> None:
        if self.algorithm == -7:
            self._key = ec.generate_private_key(ec.SECP256R1())
        else:
            self._key = ed25519.Ed25519PrivateKey.generate()

    @property
    def credential_b64(self) -> str:
        return b64url_encode(self.credential_id)

    def public_key(self) -> bytes:
        """The COSE key, as stored in the configuration."""
        if isinstance(self._key, ec.EllipticCurvePrivateKey):
            numbers = self._key.public_key().public_numbers()
            return cbor2.dumps(
                {
                    1: 2,
                    3: -7,
                    -1: 1,
                    -2: numbers.x.to_bytes(32, "big"),
                    -3: numbers.y.to_bytes(32, "big"),
                }
            )
        raw = self._key.public_key().public_bytes_raw()
        return cbor2.dumps({1: 1, 3: -8, -1: 6, -2: raw})

    def private_pkcs8(self) -> bytes:
        """The private key in PKCS #8, for the virtual authenticator of Chromium."""
        return self._key.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )

    def sign(
        self,
        challenge: bytes,
        origin: str = "https://approve.example.org",
        rp_id: str = "approve.example.org",
        *,
        flags: int = FLAG_UP | FLAG_UV,
        counter: int | None = None,
        client: dict[str, object | None] | None = None,
    ) -> Assertion:
        """Sign ``challenge`` as navigator.credentials.get() would."""
        if counter is None:
            self.counter += 1
            counter = self.counter
        data: dict[str, object] = {
            "type": "webauthn.get",
            "challenge": b64url_encode(challenge),
            "origin": origin,
            "crossOrigin": False,
        }
        for name, value in (client or {}).items():
            if value is None:
                data.pop(name, None)
            else:
                data[name] = value
        client_data = json.dumps(data).encode()
        authenticator_data = (
            hashlib.sha256(rp_id.encode()).digest()
            + bytes([flags])
            + counter.to_bytes(4, "big")
        )
        signed = authenticator_data + hashlib.sha256(client_data).digest()
        if isinstance(self._key, ec.EllipticCurvePrivateKey):
            signature = self._key.sign(signed, ec.ECDSA(hashes.SHA256()))
        else:
            signature = self._key.sign(signed)
        return Assertion(
            credential_id=self.credential_b64,
            client_data_json=client_data,
            authenticator_data=authenticator_data,
            signature=signature,
        )


def credential_json(assertion: Assertion) -> dict[str, object]:
    """The JSON the page sends, as PublicKeyCredential.toJSON()."""
    return {
        "id": assertion.credential_id,
        "rawId": assertion.credential_id,
        "type": "public-key",
        "response": {
            "clientDataJSON": b64url_encode(assertion.client_data_json),
            "authenticatorData": b64url_encode(assertion.authenticator_data),
            "signature": b64url_encode(assertion.signature),
        },
    }


def with_keys(data: dict, keys: dict[str, list[Authenticator]]) -> dict:
    """The configuration ``data`` whose users are ``keys``: name → authenticators."""
    data = {**data}
    data["users"] = [
        {
            "name": name,
            "user_handle": f"{index:032x}",
            "credentials": [
                {
                    "label": f"clé {number}",
                    "id": key.credential_b64,
                    "public_key": b64url_encode(key.public_key()),
                }
                for number, key in enumerate(authenticators)
            ],
        }
        for index, (name, authenticators) in enumerate(keys.items(), start=1)
    ]
    return data


class Recorder(list[object]):
    """Executions that only record: the requests refreshed, the ones approved."""

    def __init__(self) -> None:
        super().__init__()
        self.approvals: list[str] = []

    async def refresh(self, request: object) -> None:
        self.append(request)

    def approved(self, request_id: str) -> None:
        self.approvals.append(request_id)


RUN_PAYLOAD: dict = {
    "version": 1,
    "kind": "run",
    "agent": "agent-a",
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
    "params": {
        "check": True,
        "diff": True,
        "limit": ["web1.example.org"],
        "skip_tags": [],
        "tags": [],
    },
    "effective": {"limit": ["web1.example.org"], "skip_tags": [], "tags": ["vhost"]},
    "extra_vars": {"motd": "été"},
    "code": {"repo": "playbooks", "revision": 1200},
}

SEPARATOR = b"=" * 67 + b"\n"
# The diff of MERGE_PAYLOAD, as svn diff writes it.
MERGE_DIFF = (
    b"Index: files/logo.png\n"
    + SEPARATOR
    + b"Cannot display: file marked as a binary type.\n"
    b"svn:mime-type = application/octet-stream\n\n"
    b"Property changes on: files/logo.png\n" + b"_" * 67 + b"\n"
    b"Added: svn:mime-type\n## -0,0 +1 ##\n+application/octet-stream\n"
    b"\\ No newline at end of property\n"
    b"Index: old.txt\n"
    + SEPARATOR
    + b"--- old.txt\t(revision 1200)\n+++ old.txt\t(nonexistent)\n"
    b"@@ -1 +0,0 @@\n-ancien\n"
    b"Index: roles/web/vhost.conf\n"
    + SEPARATOR
    + b"--- roles/web/vhost.conf\t(revision 1200)\n"
    b"+++ roles/web/vhost.conf\t(working copy)\n"
    b"@@ -1 +1 @@\n-ServerName a.example.org\n+ServerName b.example.org\n"
    b"Index: .\n" + SEPARATOR + b"--- .\t(revision 1200)\n+++ .\t(working copy)\n\n"
    b"Property changes on: .\n" + b"_" * 67 + b"\n"
    b"Added: svn:mergeinfo\n## -0,0 +0,1 ##\n"
    b"   Merged /branches/agent-a/1400:r1201-1204\n"
)
MERGE_SIZES = [24, 4096, None]

MERGE_PAYLOAD: dict = {
    "version": 1,
    "kind": "merge",
    "agent": "agent-a",
    "task": "1400",
    "message": "web: corrige le modèle de vhost",
    "merges": [
        {
            "repo": "playbooks",
            "branch": "branches/agent-a/1400",
            "branch_revision": 1204,
            "trunk_revision": 1200,
            "diff_sha256": hashlib.sha256(MERGE_DIFF).hexdigest(),
            "files": [
                {
                    "path": "roles/web/vhost.conf",
                    "action": "modified",
                    "properties_changed": False,
                    "binary": False,
                    "copied_from": None,
                    "sha256": "cd" * 32,
                },
                {
                    "path": "files/logo.png",
                    "action": "added",
                    "properties_changed": True,
                    "binary": True,
                    "copied_from": None,
                    "sha256": "ef" * 32,
                },
                {
                    "path": "old.txt",
                    "action": "deleted",
                    "properties_changed": False,
                    "binary": False,
                    "copied_from": None,
                    "sha256": None,
                },
            ],
        }
    ],
}


class UnixConnection(http.client.HTTPConnection):
    """HTTP over a Unix socket, as angel-mcp and nginx talk to the service."""

    def __init__(self, path: Path) -> None:
        super().__init__("angel", timeout=10)
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(10)
        self.sock.connect(str(self._path))


def unix_get(path: Path, target: str, headers: dict[str, str] | None = None):
    """GET ``target`` on the socket ``path``: (status, decoded JSON or text)."""
    connection = UnixConnection(path)
    try:
        connection.request("GET", target, headers=headers or {})
        response = connection.getresponse()
        body = response.read().decode()
    finally:
        connection.close()
    try:
        return response.status, json.loads(body)
    except ValueError:
        return response.status, body


def secret_files(tmp_path: Path) -> dict[str, Path]:
    """Secret files with mode 0600 and a fake svn program."""
    paths = {"token": tmp_path / "semaphore.token", "key": tmp_path / "svn.key"}
    for path in paths.values():
        path.write_text("secret-de-test\n", encoding="utf-8")
        path.chmod(0o600)
    svn = tmp_path / "svn"
    svn.write_text("#!/bin/sh\n", encoding="utf-8")
    svn.chmod(0o755)
    paths["svn"] = svn
    return paths


def base_data(group: str, paths: dict[str, Path], state_dir: Path) -> dict[str, Any]:
    """A valid configuration, as the example of the specification."""
    return {
        "server": {
            "agent_socket": "/var/run/angel-service/agent.sock",
            "agent_socket_group": group,
            "human_socket": "/var/run/angel-service/human.sock",
            "human_socket_group": group,
            "state_dir": str(state_dir),
        },
        "approval": {
            "origin": "https://approve.example.org",
            "rp_id": "approve.example.org",
            "rp_name": "angel",
            "request_ttl_seconds": 1800,
            "challenge_ttl_seconds": 120,
            "session_ttl_seconds": 28800,
            "max_pending_per_agent": 20,
            "prepare_timeout_seconds": 900,
            "enrollment_enabled": False,
        },
        "users": [
            {
                "name": "alice",
                "user_handle": "5f1d0c7be2a94c3f8a6b1e0d9c8b7a65",
                "credentials": [
                    {"label": "cle principale", "id": "AQIDBA", "public_key": "pQECAyY"}
                ],
            }
        ],
        "agents": [{"name": "agent-a", "branch_prefix": "branches/agent-a/"}],
        "semaphore": {
            "url": "https://semaphore.example.org",
            "project_id": 1,
            "token_file": str(paths["token"]),
            "timeout_seconds": 30,
            "poll_interval_seconds": 2,
            "max_follow_seconds": 21600,
            "code_repository": "playbooks",
            "code_repository_id": 4,
            "denied_templates": [],
        },
        "svn": {
            "binary": str(paths["svn"]),
            "ssh_command": f"/usr/bin/ssh -i {paths['key']} -o BatchMode=yes",
            "timeout_seconds": 300,
            "max_diff_bytes": 2097152,
            "max_changed_files": 2000,
        },
        "repositories": [
            {
                "name": "playbooks",
                "url": "svn+ssh://svn@svn.example.org/playbooks",
                "trunk": "trunk",
            }
        ],
    }
