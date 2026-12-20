"""The two Unix sockets and their uvicorn servers (R-ARC-2, R-ARC-3, R-REC-5)."""

import asyncio
import contextlib
import grp
import os
import signal
import socket
import stat
from collections.abc import Iterator, Sequence
from pathlib import Path

import uvicorn
from starlette.types import ASGIApp

SOCKET_MODE = 0o660
# A socket is created with 0666 minus the umask: 0117 leaves exactly 0660.
SOCKET_UMASK = 0o117
GRACEFUL_SECONDS = 30


class SocketError(Exception):
    """A socket that cannot be created with the rights of R-ARC-3."""


def _check_folder(folder: Path) -> None:
    """The folder of a socket belongs to the service and nobody else writes in it.

    Args:
        folder: where the socket goes.

    Raises:
        SocketError: missing, a link, owned by another account, or writable by
            the group or the others.
    """
    try:
        info = folder.lstat()
    except OSError as exc:
        message = f"{folder} : dossier inaccessible ({exc.strerror})"
        raise SocketError(message) from None
    if not stat.S_ISDIR(info.st_mode):
        message = f"{folder} : pas un dossier"
        raise SocketError(message)
    if info.st_uid != os.geteuid():
        message = f"{folder} : appartient à un autre compte"
        raise SocketError(message)
    if info.st_mode & 0o022:
        message = f"{folder} : modifiable par d'autres comptes"
        raise SocketError(message)


def _remove_old(path: Path) -> None:
    """Remove the socket left by a previous run; the lock is already held.

    Args:
        path: the socket path.

    Raises:
        SocketError: something else than a socket is there.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if not stat.S_ISSOCK(info.st_mode):
        message = f"{path} : existe et n'est pas un socket"
        raise SocketError(message)
    path.unlink()


def bind_socket(path: Path, group: str) -> socket.socket:
    """Create a socket in 0660 with its group, before anyone can connect.

    The mode comes from the umask at ``bind``; the group is set before
    ``listen``, so no connection is possible with other rights.

    Args:
        path: where to create it.
        group: the group allowed to connect.

    Returns:
        The bound socket, not listening yet: uvicorn will.

    Raises:
        SocketError: unsafe folder, unknown group, or creation impossible.
    """
    _check_folder(path.parent)
    _remove_old(path)
    try:
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        message = f"groupe {group} inconnu"
        raise SocketError(message) from None
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    previous = os.umask(SOCKET_UMASK)
    try:
        sock.bind(str(path))
        os.chown(path, -1, gid)
        path.chmod(SOCKET_MODE)
    except OSError as exc:
        sock.close()
        message = f"{path} : création impossible ({exc.strerror})"
        raise SocketError(message) from None
    finally:
        os.umask(previous)
    return sock


class QuietServer(uvicorn.Server):
    """A uvicorn server that leaves the signals to the service."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        """Install nothing: two servers would replace each other's handler."""
        yield


def quiet_server(app: ASGIApp) -> QuietServer:
    """A uvicorn server: no log of its own, no header added, 30 s to stop.

    Args:
        app: the application to serve.

    Returns:
        The server, not started.
    """
    config = uvicorn.Config(
        app,
        log_config=None,
        access_log=False,
        lifespan="off",
        server_header=False,
        date_header=False,
        proxy_headers=False,
        timeout_graceful_shutdown=GRACEFUL_SECONDS,
    )
    return QuietServer(config)


async def serve(apps: Sequence[tuple[ASGIApp, socket.socket]]) -> None:
    """Serve each application on its socket until SIGTERM or SIGINT.

    On a signal, no new connection is accepted and the requests under way
    have 30 seconds to finish (R-REC-5).

    Args:
        apps: each application with its socket.
    """
    servers = [(quiet_server(app), sock) for app, sock in apps]
    loop = asyncio.get_running_loop()

    def stop(number: int) -> None:
        """Ask every server to stop, as uvicorn does on its own signal.

        Args:
            number: the signal received.
        """
        for server, _sock in servers:
            server.handle_exit(number, None)

    for number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(number, stop, number)
    try:
        await asyncio.gather(
            *(server.serve(sockets=[sock]) for server, sock in servers)
        )
    finally:
        for number in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(number)
