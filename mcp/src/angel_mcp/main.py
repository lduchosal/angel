"""Command line of angel-mcp (R-MCP-7, R-MCP-25)."""

import argparse
import asyncio
import base64
import contextlib
import hashlib
import secrets
import signal
import socket
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path

import uvicorn

from angel_mcp import __version__
from angel_mcp.app import build_app
from angel_mcp.config import ConfigError, McpConfig, load_config
from angel_mcp.guard import Guard
from angel_mcp.journal import Event, Journal
from angel_mcp.service import Service, ServiceError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CONFIG = 2
TOKEN_BYTES = 32
GRACEFUL_SECONDS = 30
SIGNALS = (signal.SIGTERM, signal.SIGINT)


def new_token() -> tuple[str, str]:
    """A new token and its SHA-256 (R-MCP-7).

    Returns:
        32 random bytes in base64url without padding, and the hexadecimal
        SHA-256 of that text, for token_sha256.
    """
    raw = secrets.token_bytes(TOKEN_BYTES)
    text = base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return text, hashlib.sha256(text.encode("ascii")).hexdigest()


def _parser() -> argparse.ArgumentParser:
    """The arguments of R-MCP-25 and R-MCP-7.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(
        prog="angel-mcp", description="Serveur MCP des agents pour angel-service."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, help="fichier de configuration TOML")
    parser.add_argument(
        "--check-config", action="store_true", help="valider la configuration et sortir"
    )
    parser.add_argument(
        "--new-token",
        action="store_true",
        help="afficher un nouveau jeton et son empreinte, sans rien écrire",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command.

    Args:
        argv: arguments, without the program name; default sys.argv.

    Returns:
        The exit code: 0, 2 for an invalid configuration, 1 otherwise.
    """
    args = _parser().parse_args(argv)
    if args.new_token:
        token, digest = new_token()
        print(f"jeton : {token}")
        print(f'token_sha256 = "{digest}"')
        return EXIT_OK
    if args.config is None:
        print("angel-mcp: --config FICHIER est obligatoire", file=sys.stderr)
        return EXIT_CONFIG
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"angel-mcp: configuration invalide : {exc}", file=sys.stderr)
        return EXIT_CONFIG
    if args.check_config:
        print(f"angel-mcp: configuration valide, {len(config.agents)} agent(s)")
        return EXIT_OK
    return asyncio.run(serve(config, Journal()))


class _Server(uvicorn.Server):
    """A uvicorn server that leaves the signals to serve()."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        """Install nothing: serve() handles SIGTERM and SIGINT on its loop."""
        yield


def _listen(config: McpConfig) -> socket.socket | None:
    """Open the loopback address (R-MCP-6).

    Args:
        config: the configuration.

    Returns:
        The listening socket, or None when the address cannot be used.
    """
    family = socket.AF_INET6 if ":" in config.host else socket.AF_INET
    try:
        return socket.create_server((config.host, config.port), family=family)
    except OSError as exc:
        where = f"{config.host}:{config.port}"
        print(
            f"angel-mcp: écoute impossible sur {where} : {exc.strerror}",
            file=sys.stderr,
        )
        return None


async def serve(config: McpConfig, journal: Journal) -> int:
    """Serve until SIGTERM or SIGINT (R-MCP-25, R-MCP-26).

    The signals are handled before the address is opened: a client may
    connect, and a signal arrive, as soon as it is.

    Args:
        config: the configuration.
        journal: the journal.

    Returns:
        0 after a normal stop, 1 when the server could not start.
    """
    service = Service(config.service_socket, config.request_timeout_seconds)
    app = build_app(config, service, journal)
    server = _Server(
        uvicorn.Config(
            app,
            log_config=None,
            access_log=False,
            # Le cycle de vie est mené par _run : uvicorn sortirait du
            # programme, avec son propre code, si son démarrage échouait.
            lifespan="off",
            server_header=False,
            date_header=False,
            proxy_headers=False,
            timeout_graceful_shutdown=GRACEFUL_SECONDS,
        )
    )
    loop = asyncio.get_running_loop()
    for number in SIGNALS:
        loop.add_signal_handler(number, server.handle_exit, number, None)
    try:
        return await _run(server, app, service, config, journal)
    finally:
        for number in SIGNALS:
            loop.remove_signal_handler(number)
        await service.close()


async def _run(
    server: uvicorn.Server,
    app: Guard,
    service: Service,
    config: McpConfig,
    journal: Journal,
) -> int:
    """Open the address and serve on it.

    Args:
        server: the server, its signals handled.
        app: the application, whose lifespan is run here.
        service: the client of agent.sock.
        config: the configuration.
        journal: the journal.

    Returns:
        0 after a normal stop, 1 when the address cannot be used.
    """
    listener = _listen(config)
    if listener is None:
        return EXIT_ERROR
    try:
        code = await _version(service)
        journal.emit(Event.STARTED, level="warning" if code else "info", code=code)
        async with app.lifespan():
            await server.serve(sockets=[listener])
    finally:
        listener.close()
        journal.emit(Event.STOPPED)
    return EXIT_OK


async def _version(service: Service) -> str | None:
    """Compare the major version with the service's (§9).

    Args:
        service: the client of agent.sock.

    Returns:
        ``version_mismatch``, or None when equal or the service is stopped.
    """
    try:
        answer = await service.call("GET", "/v1/health")
    except ServiceError:
        return None
    version = str(answer.body.get("version", ""))
    if version.split(".")[0] != __version__.split(".")[0]:
        return "version_mismatch"
    return None
