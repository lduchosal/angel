"""The client of angel-mcp for ``work`` (R-CLI-21, R-WRK-18), its refusals."""

from pathlib import Path

import pytest
from cli_support import BEARER, FakeMcp

from angel_cli.config import McpSection
from angel_cli.work import mcp
from angel_cli.work.mcp import UnreachableError, requests, whoami


@pytest.fixture
def token(tmp_path: Path) -> Path:
    path = tmp_path / "token"
    path.write_text(BEARER, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (401, b""),
        (200, b"pas du json"),
        (200, b"[]"),
        (200, b'{"agent": 3}'),
        (200, b"x" * (mcp.MAX_BYTES + 1)),
    ],
)
def test_whoami_refusals(
    fake_mcp: FakeMcp, token: Path, status: int, body: bytes
) -> None:
    fake_mcp.answer("whoami", body, status)
    with pytest.raises(UnreachableError):
        whoami(McpSection(fake_mcp.url, str(token)))


def test_wrong_bearer(fake_mcp: FakeMcp, tmp_path: Path) -> None:
    fake_mcp.answer("whoami", {"agent": "agent-a"})
    other = tmp_path / "other"
    other.write_text("un-autre-jeton-0123456789", encoding="utf-8")
    with pytest.raises(UnreachableError):
        whoami(McpSection(fake_mcp.url, str(other)))


def test_requests_refusals(fake_mcp: FakeMcp, token: Path) -> None:
    section = McpSection(fake_mcp.url, str(token))
    fake_mcp.answer("requests", {"requests": {}})
    with pytest.raises(UnreachableError):
        requests(section)
    fake_mcp.answer("requests", {"requests": [{"task": "1"}, 2]})
    assert requests(section) == [{"task": "1"}]


def test_token_and_address(tmp_path: Path, token: Path) -> None:
    empty = tmp_path / "vide"
    empty.write_text("\n", encoding="utf-8")
    for section in [
        McpSection("http://127.0.0.1:1", ""),
        McpSection("http://127.0.0.1:1", str(tmp_path / "absent")),
        McpSection("http://127.0.0.1:1", str(empty)),
        McpSection("https://127.0.0.1:1", str(token)),
        McpSection("http://mcp.example.org:8750", str(token)),
        McpSection("http://127.0.0.1:1", str(token)),
    ]:
        with pytest.raises(UnreachableError):
            whoami(section)
