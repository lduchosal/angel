"""Helpers of the CLI tests: real svn, fake programs that record their calls (§11)."""

import json
import os
import shutil
import subprocess
import wsgiref.simple_server
from collections.abc import Callable
from pathlib import Path

SVN = shutil.which("svn")
FAKE = """#!/bin/sh
# Faux {name} : enregistre son appel, répond ce que le test a prévu.
printf '%s\\n' "{name} $*" >> "$ANGEL_TEST_LOG"
previous=""
for argument in "$@"; do
    [ "$previous" = "--desc-file" ] && cp "$argument" "$ANGEL_TEST_DIR/{name}.desc"
    previous="$argument"
done
if [ -f "$ANGEL_TEST_DIR/fail" ]; then
    while IFS= read -r prefix; do
        case "{name} $*" in "$prefix"*) exit 1;; esac
    done < "$ANGEL_TEST_DIR/fail"
fi
answer="$ANGEL_TEST_DIR/{name}.out"
[ -f "$answer" ] && cat "$answer"
code="$ANGEL_TEST_DIR/{name}.code"
[ -f "$code" ] && exit "$(cat "$code")"
exit 0
"""


class Fakes:
    """Fake programs in a bin folder, and what they were asked."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.log = folder / "calls.log"
        self.log.touch()

    def add(self, name: str) -> None:
        program = self.folder / name
        program.write_text(FAKE.format(name=name), encoding="utf-8")
        program.chmod(0o755)

    def answer(self, name: str, output: str = "", code: int = 0) -> None:
        (self.folder / f"{name}.out").write_text(output, encoding="utf-8")
        (self.folder / f"{name}.code").write_text(str(code), encoding="utf-8")

    def fail(self, prefix: str) -> None:
        with (self.folder / "fail").open("a", encoding="utf-8") as file:
            file.write(prefix + "\n")

    def described(self, name: str) -> str:
        return (self.folder / f"{name}.desc").read_text(encoding="utf-8")

    def calls(self, name: str | None = None) -> list[str]:
        lines = self.log.read_text(encoding="utf-8").splitlines()
        return [line for line in lines if name is None or line.split(" ")[0] == name]


def svn(*args: str, cwd: Path | None = None) -> str:
    """Run the real svn, as the test's own tool."""
    assert SVN is not None
    return subprocess.run(
        [SVN, "--non-interactive", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C.UTF-8"},
    ).stdout


class Meta:
    """A meta-repository: a working copy of a real svn repository."""

    def __init__(self, root: Path, url: str) -> None:
        self.root = root
        self.url = url

    def write(self, text: str) -> None:
        (self.root / "angel.toml").write_text(text, encoding="utf-8")

    def status(self) -> str:
        return svn("status", cwd=self.root)


BEARER = "jeton-de-test-0123456789"


class FakeMcp:
    """A fake angel-mcp on 127.0.0.1: fixed answers by path, the bearer checked."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, bytes]] = {}
        self.server = wsgiref.simple_server.make_server("127.0.0.1", 0, self.app)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def answer(self, path: str, value: object, status: int = 200) -> None:
        body = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.answers[f"/client/v1/{path}"] = (status, body)

    def app(
        self, environ: dict[str, object], start: Callable[..., object]
    ) -> list[bytes]:
        status, body = self.answers.get(str(environ["PATH_INFO"]), (404, b"{}"))
        if environ.get("HTTP_AUTHORIZATION") != f"Bearer {BEARER}":
            status, body = 401, b""
        start(f"{status} X", [("Content-Type", "application/json")])
        return [body]
