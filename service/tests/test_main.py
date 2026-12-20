"""Tests of the angel-service command line (R-OPS-1, R-OPS-2)."""

import runpy
from pathlib import Path

import pytest

from angel_service import __version__
from angel_service.main import main


def test_r_ops_1_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == __version__


def test_r_ops_1_check_config_valid(
    config_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(config_file), "--check-config"]) == 0
    assert "configuration valide" in capsys.readouterr().out


def test_r_ops_2_invalid_config_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "angel.toml"
    path.write_text("[server]\n", encoding="utf-8")
    assert main(["--config", str(path), "--check-config"]) == 2
    assert "server.agent_socket : clé manquante" in capsys.readouterr().err


def test_r_ops_2_service_not_available_exits_1(config_file: Path) -> None:
    assert main(["--config", str(config_file)]) == 1


def test_r_ops_1_config_is_required() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2


def test_r_ops_1_python_m(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["angel-service", "--version"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("angel_service", run_name="__main__")
    assert exit_info.value.code == 0
