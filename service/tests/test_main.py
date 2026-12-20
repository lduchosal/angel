"""Tests of the angel-service command line (R-OPS-1, R-OPS-2)."""

import runpy
from pathlib import Path

import pytest

from angel_service import __version__
from angel_service.main import main
from angel_service.storage.lock import StateLock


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


def test_r_arc_3_socket_folder_missing_exits_1(
    config_file: Path, state_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--config", str(config_file)]) == 1
    assert "/var/run/angel-service : dossier inaccessible" in capsys.readouterr().err
    assert (state_dir / "angel.db").is_file()


def test_r_ops_2_lock_held_exits_3(
    config_file: Path, state_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = StateLock(state_dir)
    try:
        assert main(["--config", str(config_file)]) == 3
    finally:
        lock.release()
    assert "déjà utilisé par un autre processus" in capsys.readouterr().err


def test_r_ops_2_state_dir_missing_exits_1(
    config_file: Path, state_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state_dir.rmdir()
    assert main(["--config", str(config_file)]) == 1
    assert "state_dir inaccessible" in capsys.readouterr().err


def test_r_ops_2_bad_database_exits_1(
    config_file: Path, state_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (state_dir / "angel.db").touch(mode=0o644)
    (state_dir / "angel.db").chmod(0o644)
    assert main(["--config", str(config_file)]) == 1
    assert "mode 0644" in capsys.readouterr().err
    StateLock(state_dir).release()


def test_r_ops_1_config_is_required() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2


def test_r_ops_1_python_m(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["angel-service", "--version"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("angel_service", run_name="__main__")
    assert exit_info.value.code == 0
