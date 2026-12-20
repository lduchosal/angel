"""Tests of the angel-mcp command line skeleton (R-MCP-25)."""

import pytest

from angel_mcp import __version__
from angel_mcp.main import main


def test_r_mcp_25_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == __version__


def test_r_mcp_25_server_not_available_exits_1() -> None:
    assert main([]) == 1
