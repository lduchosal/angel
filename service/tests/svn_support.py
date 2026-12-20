"""A real repository served by svnserve, and working copies to change it."""

import contextlib
import os
import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from angel_service.signature.canonical import load_canonical

# Missing svn is a failure, not a skipped check (doc/quality.md).
SVN = shutil.which("svn") or "svn"
BRANCH = "branches/agent-a/1400"
CONF = """[general]
anon-access = write
auth-access = write
"""


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Served:
    """Repository playbooks, with trunk and the branch of task 1400."""

    def __init__(self, root: Path, port: int, name: str = "playbooks") -> None:
        self.root = root
        self.port = port
        self.name = name
        self.local = f"file://{root}/svnroot/{name}"
        self.url = f"svn://127.0.0.1:{port}/{name}"
        self._copies = 0

    def another(self, name: str) -> "Served":
        """A second repository on the same server: trunk and branches."""
        _create(self.root / "svnroot", name)
        other = Served(self.root, self.port, name)
        other.svn(
            "mkdir",
            "-q",
            "-m",
            "init",
            f"{other.local}/trunk",
            f"{other.local}/branches",
        )
        return other

    def svn(self, *arguments: str, cwd: Path | None = None) -> str:
        """Run svn as a person would, in UTF-8."""
        environment = {"PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8"}
        done = subprocess.run(
            [
                SVN,
                "--non-interactive",
                "--config-dir",
                str(self.root / "cfg"),
                *arguments,
            ],
            cwd=cwd,
            env=environment,
            check=True,
            capture_output=True,
        )
        return done.stdout.decode("utf-8")

    def change(self, path: str, edit: Callable[[Path], None], message="m") -> int:
        """Check out ``path``, edit it, add what is new, commit; the revision."""
        self._copies += 1
        copy = self.root / f"copy-{self.name}-{self._copies}"
        self.svn("checkout", "-q", f"{self.local}/{path}", str(copy))
        edit(copy)
        self.svn("add", "-q", "--force", ".", cwd=copy)
        self.svn("commit", "-q", "-m", message, ".", cwd=copy)
        return self.last(path)

    def last(self, path: str) -> int:
        """The last revision that changed ``path``."""
        url = f"{self.local}/{path}"
        return int(self.svn("info", "--show-item", "last-changed-revision", url))

    def branch(self) -> None:
        """Copy trunk to the branch of task 1400."""
        self.svn(
            "copy",
            "-q",
            "-m",
            "branche",
            f"{self.local}/trunk",
            f"{self.local}/{BRANCH}",
            "--parents",
        )


def _create(svnroot: Path, name: str) -> None:
    """A repository anyone on the server may write to."""
    subprocess.run(["svnadmin", "create", str(svnroot / name)], check=True)
    (svnroot / name / "conf" / "svnserve.conf").write_text(CONF, "utf-8")


@contextlib.contextmanager
def serving_svn(root: Path) -> Iterator[Served]:
    """Create the repository, serve it on svn://127.0.0.1, stop it after."""
    svnroot = root / "svnroot"
    svnroot.mkdir()
    _create(svnroot, "playbooks")
    port = _free_port()
    served = Served(root, port)
    served.svn(
        "mkdir", "-q", "-m", "init", f"{served.local}/trunk", f"{served.local}/branches"
    )
    server = subprocess.Popen(
        [
            "svnserve",
            "--foreground",
            "-d",
            "-r",
            str(svnroot),
            "--listen-host",
            "127.0.0.1",
            "--listen-port",
            str(port),
        ]
    )
    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                assert time.monotonic() < deadline
                time.sleep(0.05)
        yield served
    finally:
        server.terminate()
        server.wait()


def put(copy: Path, path: str, content: bytes | str) -> Path:
    """Write a file of a working copy, its folders made."""
    target = copy / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        content = content.encode("utf-8")
    target.write_bytes(content)
    return target


TRUNK_FILES = {"a.txt": "un\n", "é t.txt": "garder\n", "bin.dat": b"\x00\x01"}


def standard(served: Served) -> None:
    """Fill trunk with TRUNK_FILES, bin.dat binary, then make the branch."""

    def base(copy: Path) -> None:
        for path, content in TRUNK_FILES.items():
            put(copy, path, content)
        served.svn("add", "-q", "--force", ".", cwd=copy)  # to set a property
        mime = ("svn:mime-type", "application/octet-stream")
        served.svn("propset", "-q", *mime, "bin.dat", cwd=copy)

    served.change("trunk", base)
    served.branch()


def on_branch(served: Served, edit: Callable[[Path], None]) -> int:
    """Change the branch of task 1400; the revision committed."""
    return served.change(BRANCH, edit)


def deposit_merge(
    api, revision: int, message: str = "web: corrige le vhost", **others: int
):
    """Ask to merge the branch of task 1400 at ``revision`` into trunk.

    ``others`` gives the revision of the branch in more repositories.
    """
    merges = [{"repo": "playbooks", "revision": revision}]
    merges += [{"repo": name, "revision": number} for name, number in others.items()]
    merge = {"message": message, "merges": merges}
    body = {
        "kind": "merge",
        "agent": "agent-a",
        "task": "1400",
        "reason": "Fusionner la correction",
        "merge": merge,
    }
    return api.client.post("/v1/requests", json=body)


def payload_of(api, request_id: str) -> dict:
    """The payload frozen for a request."""
    request = api.db(api.side.store.get, request_id)
    return load_canonical(request.payload)
