"""Rules of the repository itself: CI, exceptions, connections (§13, §14)."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
PYTHON = ("service", "mcp", "cli", "scripts")
EXCEPTION = re.compile(r"#\s*(noqa\b|type:\s*ignore\b)(?P<rest>.*)$")
SOURCE = ROOT / "service" / "src" / "angel_service"
# Modules that may reach the network or start a program, and why (R-OPS-4).
NETWORK = {
    "httpx": {"sources/semaphore.py"},
    "socket": {"server.py", "service.py"},
    "subprocess": set(),
    "urllib.request": set(),
    "http.client": set(),
}


def _python_files() -> list[Path]:
    return [
        path
        for folder in PYTHON
        for path in (ROOT / folder).rglob("*.py")
        if not {".venv", "node_modules"} & set(path.parts)
    ]


def test_r_qua_3_every_exception_says_why() -> None:
    silent = []
    for path in _python_files():
        for number, line in enumerate(path.read_text("utf-8").splitlines(), 1):
            found = EXCEPTION.search(line)
            if found is None:
                continue
            reason = re.sub(r"^(:\s*[A-Z0-9, ]+|\[[\w, -]+\])", "", found["rest"])
            if len(re.findall(r"\w", reason)) < 3:
                silent.append(f"{path.relative_to(ROOT)}:{number}")
    assert silent == []


def test_r_qua_4_checks_on_linux_and_freebsd() -> None:
    workflow = (ROOT / ".github" / "workflows" / "quality.yml").read_text("utf-8")
    assert 'python-version: ["3.12", "3.13"]' in workflow
    assert "freebsd" in workflow
    assert "./scripts/publish.sh --quality" in workflow
    assert re.search(r"^  pull_request:", workflow, re.MULTILINE)
    assert "macos" not in workflow


def test_r_qua_4_chromium_end_to_end_on_linux() -> None:
    publish = (ROOT / "scripts" / "publish.sh").read_text("utf-8")
    step = publish[publish.index('step "Tests de bout en bout') :]
    step = step[: step.index("\nstep ")]
    skipped, ran = step.split("else", 1)
    assert 'uname -s)" = FreeBSD' in skipped
    assert "playwright install chromium" in ran
    assert "pytest -q e2e" in ran
    assert sorted(path.name for path in (ROOT / "e2e").glob("test_*.py")) == [
        "test_t_e2e_1.py",
        "test_t_ext_16.py",
    ]


def test_r_qua_5_actions_pinned_and_read_only() -> None:
    for path in WORKFLOWS:
        workflow = path.read_text("utf-8")
        for action in re.findall(r"uses:\s*(\S+)", workflow):
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action), action
        assert re.search(r"^permissions:\n  contents: read$", workflow, re.MULTILINE)
        code = re.sub(r"#.*$", "", workflow, flags=re.MULTILINE)
        assert "pull_request_target" not in code


def _jobs(workflow: str) -> dict[str, str]:
    """The text of each job of a workflow, by name."""
    body = workflow[workflow.index("\njobs:\n") :]
    parts = re.split(r"^  ([a-z-]+):\n", body, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_r_qua_6_release_from_a_tag_only() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text("utf-8")
    code = re.sub(r"#.*$", "", workflow, flags=re.MULTILINE)
    trigger = code[code.index("\non:\n") : code.index("\npermissions:")]
    assert trigger.split() == ["on:", "push:", "tags:", '["v*"]']
    assert "schedule" not in code
    assert "workflow_dispatch" not in code
    jobs = _jobs(code)
    assert list(jobs) == ["checks", "build", "publish"]
    assert "./scripts/publish.sh --quality" in jobs["checks"]
    assert "needs: checks" in jobs["build"]
    assert "./scripts/release.sh" in jobs["build"]
    writing = [name for name, job in jobs.items() if "write" in job]
    assert writing == ["publish"]
    # The job that may write runs no code of the repository nor of its packages.
    assert "checkout" not in jobs["publish"]
    assert "npm" not in jobs["publish"]
    assert "pip" not in jobs["publish"]
    assert "attest-build-provenance" in jobs["publish"]
    assert "sha256sum --check --strict SHA256SUMS" in jobs["publish"]


def test_r_qua_6_packages_of_a_release() -> None:
    script = (ROOT / "scripts" / "release.sh").read_text("utf-8")
    assert "pip wheel --quiet --no-deps --wheel-dir" in script
    assert "./service ./mcp ./cli" in script
    assert "npm run --silent package" in script
    assert "sha256sum -- *.whl *.vsix > SHA256SUMS" in script
    assert '[ "$TAG" = "v$SERVICE" ]' in script
    assert '[ "$MCP" = "$SERVICE" ]' in script


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_r_ops_4_only_svn_and_semaphore() -> None:
    """No update, no telemetry: only Semaphore over HTTP, svn as a program."""
    found: dict[str, set[str]] = {name: set() for name in NETWORK}
    programs = set()
    for path in SOURCE.rglob("*.py"):
        where = path.relative_to(SOURCE).as_posix()
        for name in _imports(path) & NETWORK.keys():
            found[name].add(where)
        if "create_subprocess_exec" in path.read_text("utf-8"):
            programs.add(where)
    assert found == NETWORK
    assert programs == {"sources/svn.py"}


def test_r_qua_1_first_failure_stops_everything() -> None:
    script = (ROOT / "scripts" / "publish.sh").read_text("utf-8")
    start = script.index("run() {")
    body = script[start : script.index("\n}\n", start)]
    assert re.search(r"else\n(.*\n)*?\s+exit 1\n\s+fi$", body)


def test_r_ext_31_extension_in_the_quality_checks() -> None:
    script = (ROOT / "scripts" / "publish.sh").read_text("utf-8")
    for command in ["npm audit", "biome", "tsc", "cd extension && npm test"]:
        assert command in script, command
    package = (ROOT / "extension" / "package.json").read_text("utf-8")
    for threshold in ["lines=95", "branches=95", "functions=95"]:
        assert f"--test-coverage-{threshold}" in package


def test_r_cli_17_cli_in_the_quality_checks() -> None:
    script = (ROOT / "scripts" / "publish.sh").read_text("utf-8")
    assert 'PY_SRC="service/src mcp/src cli/src"' in script
    assert "-e ./cli" in script
    settings = (ROOT / "pyproject.toml").read_text("utf-8")
    assert '"cli/tests"]' in settings
    assert '"angel_cli"]' in settings


def test_r_cli_18_wheel_and_digest_in_the_release_no_pypi() -> None:
    script = (ROOT / "scripts" / "release.sh").read_text("utf-8")
    assert "./service ./mcp ./cli" in script
    assert "SHA256SUMS" in script
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text("utf-8").lower()
        for word in ["pypi", "twine", "pypa/gh-action"]:
            assert word not in text, (path.name, word)
