"""What the CLI never does, read in its source (specification-cli.md §2, §3)."""

import ast
import re
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "src" / "angel_cli"
FILES = sorted(SOURCE.rglob("*.py"))
DOMAIN = re.compile(r"\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:ch|com|org|net|lan|local|io)\b")
NOT_A_SITE = {"api.github.com"}


def _imported(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


def _strings(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def test_r_cli_2_no_code_of_the_service_nor_the_mcp() -> None:
    assert FILES
    for path in FILES:
        assert not _imported(path) & {"angel_service", "angel_mcp", "mcp"}, path


def test_r_cli_1_no_secret_nor_other_rights() -> None:
    """The token is only read, from mcp.token_file; tools run as the user."""
    for path in FILES:
        text = path.read_text(encoding="utf-8")
        for word in ["sudo", "setuid", "seteuid", "doas", "write_text(token"]:
            assert word not in text, (path, word)
        assert not re.search(r"(?i)(password|secret)\s*=", text), path


def test_r_cli_4_signs_nothing_and_files_no_request() -> None:
    """Only GET towards angel-mcp: no request filed, cancelled or approved."""
    for path in FILES:
        strings = _strings(path)
        assert "POST" not in strings, path
        assert not [
            s for s in strings if re.search(r"approve|challenge|/cancel", s)
        ], path


def test_r_cli_8_no_site_name_in_the_code() -> None:
    for path in FILES:
        for value in _strings(path):
            found = set(DOMAIN.findall(value)) - NOT_A_SITE
            assert not found, (path, found)
