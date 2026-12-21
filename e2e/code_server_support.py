"""A real code-server with the extension installed, for T-EXT-16.

code-server comes from scripts/code_server.sh, fixed by version and digest; the
extension is packaged from extension/ with vsce. Everything code-server writes goes in a
private folder: its HOME, its configuration, its data and its extensions.
"""

import contextlib
import json
import os
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parent.parent
EXTENSION = REPO / "extension"


def program() -> Path:
    """The code-server program, downloaded on first use."""
    found = subprocess.run(
        [str(REPO / "scripts" / "code_server.sh")],
        capture_output=True,
        text=True,
        check=True,
    )
    return Path(found.stdout.strip())


def package(folder: Path) -> Path:
    """The .vsix of the extension, made from the sources of the working copy."""
    vsix = folder / "angel.vsix"
    subprocess.run(
        [
            str(EXTENSION / "node_modules" / ".bin" / "vsce"),
            "package",
            "--no-dependencies",
            "--out",
            str(vsix),
        ],
        cwd=EXTENSION,
        capture_output=True,
        check=True,
    )
    return vsix


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _settings(data: Path, settings: dict[str, object]) -> None:
    """The settings of the user, also as the machine's: angel.* have scope machine."""
    for scope in ("User", "Machine"):
        folder = data / scope
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "settings.json").write_text(json.dumps(settings), encoding="utf-8")


@contextlib.contextmanager
def code_server(
    folder: Path, vsix: Path, settings: dict[str, object], trusted: str
) -> Iterator[str]:
    """Run code-server without password on 127.0.0.1, until the block ends.

    Args:
        folder: its private folder.
        vsix: the extension to install.
        settings: the settings of the user.
        trusted: the origin opened without confirmation.

    Yields:
        Its address, such as ``http://127.0.0.1:41233/``.
    """
    binary = program()
    home, data, extensions = folder / "home", folder / "data", folder / "extensions"
    for path in (home, data, extensions):
        path.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
    }
    common = [
        str(binary),
        "--config",
        str(folder / "config.yaml"),
        "--user-data-dir",
        str(data),
        "--extensions-dir",
        str(extensions),
    ]
    subprocess.run(
        [*common, "--install-extension", str(vsix)],
        env=env,
        capture_output=True,
        check=True,
    )
    _settings(data, settings)
    port = _free_port()
    started = subprocess.Popen(
        [
            *common,
            "--auth",
            "none",
            "--bind-addr",
            f"127.0.0.1:{port}",
            "--disable-telemetry",
            "--disable-update-check",
            "--disable-workspace-trust",
            "--disable-getting-started-override",
            "--link-protection-trusted-domains",
            trusted,
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    address = f"http://127.0.0.1:{port}/"
    try:
        _ready(address, started)
        yield address
    finally:
        started.terminate()
        try:
            started.wait(10)
        except subprocess.TimeoutExpired:
            started.kill()
            started.wait(10)


def _ready(address: str, started: subprocess.Popen[bytes]) -> None:
    """Wait until code-server answers on /healthz."""
    deadline = time.monotonic() + 60
    while True:
        assert started.poll() is None, "code-server s'est arrêté"
        assert time.monotonic() < deadline, "code-server ne répond pas"
        with contextlib.suppress(httpx.HTTPError):
            if httpx.get(f"{address}healthz", trust_env=False).status_code == 200:
                return
        time.sleep(0.2)
