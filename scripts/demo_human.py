"""Local demonstration of the human pages: login, list, detail, signature, enroll.

Not part of the service, never installed. It serves the application of human.sock on
https://localhost:8443
with uvicorn, from a private folder
``.demo/`` (gitignored) holding its configuration, its database and its
certificate. Without Semaphore, nothing is executed: an approved request stays
approved, and the freshness check of R-UI-6 does nothing.

python scripts/demo_human.py           # start; sample requests on first run
python scripts/demo_human.py --reset   # new database, same configuration
"""

import argparse
import grp
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import uvicorn
from demo_requests import seed
from starlette.types import ASGIApp, Receive, Scope, Send

from angel_service.clock import utc_now
from angel_service.config import load_config
from angel_service.journal import Journal
from angel_service.storage.database import open_database
from angel_service.storage.state_dir import check_state_dir
from angel_service.storage.worker import Worker
from angel_service.web.app import build_human_app

REPO = Path(__file__).resolve().parent.parent
DEMO = REPO / ".demo"
STATE = DEMO / "state"
CONFIG = DEMO / "angel.toml"
CERT, KEY = DEMO / "localhost.pem", DEMO / "localhost-key.pem"
PORT = 8443
INSTALL_HINT = "brew install mkcert, puis TRUST_STORES=system mkcert -install"
ORIGIN = f"https://localhost:{PORT}"

CONFIG_TEXT = """\
# Configuration of the local demonstration (scripts/demo_human.py).
[server]
agent_socket = "{demo}/agent.sock"
agent_socket_group = "{group}"
human_socket = "{demo}/human.sock"
human_socket_group = "{group}"
state_dir = "{demo}/state"

[approval]
origin = "{origin}"
rp_id = "localhost"
rp_name = "angel (démo)"
request_ttl_seconds = 86400
challenge_ttl_seconds = 120
session_ttl_seconds = 28800
max_pending_per_agent = 20
prepare_timeout_seconds = 900
enrollment_enabled = true

[[agents]]
name = "agent-demo"
branch_prefix = "branches/agent-demo/"

[semaphore]
url = "https://semaphore.example.org"
project_id = 1
token_file = "{demo}/semaphore.token"
timeout_seconds = 30
poll_interval_seconds = 2
max_follow_seconds = 21600
code_repository = "playbooks"
code_repository_id = 4
denied_templates = []

[svn]
binary = "{demo}/svn"
ssh_command = "/usr/bin/ssh -i {demo}/svn.key -o BatchMode=yes"
timeout_seconds = 300
max_diff_bytes = 2097152
max_changed_files = 2000

[[repositories]]
name = "playbooks"
url = "svn+ssh://svn@svn.example.org/playbooks"
trunk = "trunk"

[[users]]
name = "demo"
user_handle = "{handle}"
# Remplacez la ligne suivante par le bloc [[users.credentials]] donné par
# {origin}/enroll, puis relancez la démo.
credentials = []
"""


def _private(path: Path, text: str, mode: int = 0o600) -> None:
    """Write a file of the demonstration, if absent, with the given mode.

    Args:
        path: the file.
        text: its content.
        mode: its permissions.
    """
    if not path.exists():
        path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def prepare(*, reset: bool) -> None:
    """Create ``.demo/``: secrets, svn stub, configuration, state folder.

    The configuration is written once, so that the keys pasted in it stay.

    Args:
        reset: start again from an empty database.
    """
    DEMO.mkdir(mode=0o700, exist_ok=True)
    if reset and STATE.exists():
        shutil.rmtree(STATE)
    STATE.mkdir(mode=0o700, exist_ok=True)
    _private(DEMO / "semaphore.token", "jeton-de-demo\n")
    _private(DEMO / "svn.key", "cle-de-demo\n")
    _private(DEMO / "svn", "#!/bin/sh\nexit 1\n", 0o700)
    group = grp.getgrgid(os.getgid()).gr_name
    text = CONFIG_TEXT.format(
        demo=DEMO, group=group, origin=ORIGIN, handle=secrets.token_hex(16)
    )
    _private(CONFIG, text)


def certificate() -> bool:
    """Make the certificate of localhost with mkcert, if missing.

    WebAuthn needs an https origin that the browser trusts: mkcert signs
    one with a local authority, installed once by ``mkcert -install``.

    Returns:
        Whether the certificate is there.
    """
    if CERT.exists() and KEY.exists():
        return True
    mkcert = shutil.which("mkcert")
    if mkcert is None:
        print(f"mkcert est nécessaire : {INSTALL_HINT}", file=sys.stderr)
        return False
    command = [mkcert, "-cert-file", str(CERT), "-key-file", str(KEY), "localhost"]
    # Only the system store: with Java present, mkcert would also try its
    # keystore and fail when there is none.
    env = os.environ | {"TRUST_STORES": "system"}
    if subprocess.run(command, check=False, env=env).returncode != 0:
        print(f"mkcert a échoué ; l'autorité est-elle installée ? {INSTALL_HINT}")
        return False
    return True


class ProxyHeaders:
    """What the reverse proxy does in production: X-Real-IP from the peer."""

    def __init__(self, app: ASGIApp) -> None:
        """Wrap the application.

        Args:
            app: the application of human.sock.
        """
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Replace X-Real-IP by the address of the peer, as R-SES-6 asks.

        Args:
            scope: the ASGI scope.
            receive: the ASGI receive channel.
            send: the ASGI send channel.
        """
        if scope["type"] == "http":
            peer = (scope.get("client") or ("127.0.0.1", 0))[0]
            headers = [(k, v) for k, v in scope["headers"] if k != b"x-real-ip"]
            scope = {**scope, "headers": [*headers, (b"x-real-ip", peer.encode())]}
        await self.app(scope, receive, send)


class NoExecution:
    """The demonstration has no Semaphore: nothing is refreshed nor executed."""

    async def refresh(self, request: object) -> None:
        """Keep the request as it is.

        Args:
            request: the request shown.
        """

    def approved(self, request_id: str) -> None:
        """Leave the approved request approved.

        Args:
            request_id: the request.
        """


def main(argv: list[str] | None = None) -> int:
    """Prepare the folder, add the sample requests, serve the pages.

    Args:
        argv: the arguments, without the program name.

    Returns:
        The exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true", help="base de données neuve")
    args = parser.parse_args(argv)
    prepare(reset=args.reset)
    if not certificate():
        return 1
    config = load_config(CONFIG)
    check_state_dir(STATE)
    connection = open_database(STATE)
    journal = Journal(sys.stdout)
    added = seed(connection, journal, utc_now())
    keys = sum(len(user.credentials) for user in config.users)
    print(f"\nangel, démonstration : {ORIGIN}  ({added} demandes ajoutées)")
    print(f"Configuration : {CONFIG}")
    if not keys:
        print(f"Aucune clé : ouvrez {ORIGIN}/enroll, remplacez la ligne")
        print("« credentials = [] » de la configuration par le bloc affiché,")
        print("puis relancez la démo.")
    print("Arrêt : Ctrl-C\n")
    app = build_human_app(config, Worker(connection), journal, NoExecution())
    uvicorn.run(
        ProxyHeaders(app),
        host="127.0.0.1",
        port=PORT,
        ssl_certfile=CERT,
        ssl_keyfile=KEY,
        log_level="warning",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
