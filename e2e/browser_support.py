"""Chromium signing on https://approve.example.org, in front of human.sock.

The front plays the part of the reverse proxy of production (T-E2E-1, T-EXT-16):
TLS, then the request relayed to human.sock with the address of the client in
X-Real-IP (R-SES-6). Chromium resolves approve.example.org to 127.0.0.1 and trusts
the certificate of the test by the digest of its key: no error of certificate, as
WebAuthn requires, and no localhost, which code-server rewrites to its own proxy.
"""

import asyncio
import base64
import concurrent.futures
import contextlib
import dataclasses
import datetime
import hashlib
import signal
import socket
import threading
import time
from collections.abc import Coroutine, Iterator
from pathlib import Path
from typing import Any

import httpx
import tomli_w
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from e2e_support import finished
from playwright.sync_api import BrowserContext, Page, expect
from service_support import Authenticator, with_keys
from starlette.types import Receive, Scope, Send

RP_ID = "approve.example.org"
ALICE = Authenticator()
ACTIVE = {"pending", "approved", "running", "preparing"}
RUN = {
    "task": "1400",
    "reason": "Vérifier le nouveau vhost",
    "template": "deploy-web",
    "limit": ["web1.example.org"],
    "check": True,
    "diff": True,
}
DROPPED = {b"host", b"x-real-ip", b"content-length", b"connection"}
NOT_RELAYED = {"content-length", "content-encoding", "transfer-encoding", "connection"}


@dataclasses.dataclass(frozen=True)
class Tls:
    """The certificate of the front, and the digest Chromium trusts it by."""

    cert: Path
    key: Path
    spki_sha256: str


def certificate(folder: Path) -> Tls:
    """A self-signed certificate for approve.example.org, valid one day.

    Args:
        folder: where its files go.

    Returns:
        Its files, and the base64 SHA-256 of its public key.
    """
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, RP_ID)])
    now = datetime.datetime.now(datetime.UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(RP_ID)]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    cert, private = folder / "front.pem", folder / "front-key.pem"
    cert.write_bytes(made.public_bytes(serialization.Encoding.PEM))
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    private.chmod(0o600)
    spki = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return Tls(cert, private, base64.b64encode(hashlib.sha256(spki).digest()).decode())


class Relay:
    """ASGI application relaying every request to human.sock, as nginx does."""

    def __init__(self, human_socket: Path) -> None:
        self.human_socket = human_socket

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        body = b""
        more = True
        while more:
            message = await receive()
            body += message.get("body", b"")
            more = message.get("more_body", False)
        peer = (scope.get("client") or ("127.0.0.1", 0))[0]
        headers = [(k, v) for k, v in scope["headers"] if k not in DROPPED]
        headers.append((b"x-real-ip", peer.encode()))
        path = scope["raw_path"].decode() or scope["path"]
        if scope["query_string"]:
            path += "?" + scope["query_string"].decode()
        transport = httpx.AsyncHTTPTransport(uds=str(self.human_socket))
        async with httpx.AsyncClient(transport=transport, trust_env=False) as client:
            response = await client.request(
                scope["method"], f"http://{RP_ID}{path}", headers=headers, content=body
            )
        relayed = [
            (k.encode(), v.encode())
            for k, v in response.headers.multi_items()
            if k.lower() not in NOT_RELAYED
        ]
        relayed.append((b"content-length", str(len(response.content)).encode()))
        await send(
            {
                "type": "http.response.start",
                "status": response.status_code,
                "headers": relayed,
            }
        )
        await send({"type": "http.response.body", "body": response.content})


@contextlib.contextmanager
def front(human_socket: Path, tls: Tls) -> Iterator[str]:
    """Serve https://approve.example.org:PORT in front of human.sock.

    Args:
        human_socket: the socket of the human pages; it may not exist yet.
        tls: the certificate.

    Yields:
        The origin, such as ``https://approve.example.org:43121``.
    """
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            Relay(human_socket),
            ssl_certfile=str(tls.cert),
            ssl_keyfile=str(tls.key),
            log_level="critical",
            lifespan="off",
            access_log=False,
        )
    )
    thread = threading.Thread(
        target=asyncio.run, args=(server.serve(sockets=[listener]),), daemon=True
    )
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    try:
        yield f"https://{RP_ID}:{port}"
    finally:
        server.handle_exit(signal.SIGTERM, None)
        thread.join(10)
        listener.close()


def with_key(context: BrowserContext, page: Page, key: Authenticator) -> None:
    """Give a page the virtual authenticator of Chromium, holding ``key``.

    The key signs with user verification, as a key with its PIN typed would.

    Args:
        context: the browser context of the page.
        page: the page that will sign.
        key: the test key, the one of the configuration.
    """
    devtools = context.new_cdp_session(page)
    devtools.send("WebAuthn.enable", {"enableUI": False})
    added = devtools.send(
        "WebAuthn.addVirtualAuthenticator",
        {
            "options": {
                "protocol": "ctap2",
                "transport": "usb",
                "hasResidentKey": False,
                "hasUserVerification": True,
                "isUserVerified": True,
                "automaticPresenceSimulation": True,
            }
        },
    )
    devtools.send(
        "WebAuthn.addCredential",
        {
            "authenticatorId": added["authenticatorId"],
            "credential": {
                "credentialId": base64.b64encode(key.credential_id).decode(),
                "isResidentCredential": False,
                "rpId": RP_ID,
                "privateKey": base64.b64encode(key.private_pkcs8()).decode(),
                "signCount": 0,
            },
        },
    )


def configure(data: dict[str, Any], origin: str, folder: Path) -> Path:
    """Write the configuration of the service for ``origin``, Alice's key in it."""
    data["approval"]["origin"] = origin
    data["approval"]["rp_id"] = RP_ID
    path = folder / "angel.toml"
    text = tomli_w.dumps(with_keys(data, {"alice": [ALICE]}))
    path.write_text(text, encoding="utf-8")
    return path


def on_agent(work: Coroutine[Any, Any, dict[str, Any]]) -> dict[str, Any]:
    """Run what the agent does in its own thread: Playwright holds this one's loop."""
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        return pool.submit(asyncio.run, work).result()


async def deposit(mcp: Any, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Deposit a request through angel-mcp, as agent-a; its state."""

    async with mcp.client("agent-a") as agent:
        deposited = await agent.call_tool(tool, arguments)
        assert not deposited.is_error, deposited.structured_content
        return dict(deposited.structured_content)


async def final(mcp: Any, state: dict[str, Any]) -> dict[str, Any]:
    """The state of a request once it has ended, read by agent-a."""

    async with mcp.client("agent-a") as agent:
        return dict(await finished(agent, state))


def log_in_and_sign(context: BrowserContext, page: Page, url: str, origin: str) -> None:
    """Log in with Alice's key, open ``url``, sign the request shown there."""
    with_key(context, page, ALICE)
    page.goto(f"{origin}/login")
    page.click("#login")
    page.wait_for_url(f"{origin}/")
    page.goto(url)
    sign = page.locator("#sign")
    expect(sign).to_be_enabled()
    sign.click()
    expect(page.locator("#request")).not_to_have_attribute("data-status", "pending")


def until_ended(page: Page) -> str:
    """Reload the page of a request until it has ended; its final status."""
    deadline = time.monotonic() + 60
    while True:
        status = page.locator("#request").get_attribute("data-status")
        if status not in ACTIVE:
            return str(status)
        assert time.monotonic() < deadline, status
        page.wait_for_timeout(500)
        page.reload()
