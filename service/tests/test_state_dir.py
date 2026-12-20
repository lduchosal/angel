"""state_dir private to the service, or no start (R-ARC-4, R-DB-1)."""

import os
from pathlib import Path

import pytest

from angel_service.main import main
from angel_service.storage.state_dir import StateDirError, check_state_dir


def test_state_dir_private_accepted(state_dir: Path) -> None:
    check_state_dir(state_dir)


def test_state_dir_missing(tmp_path: Path) -> None:
    with pytest.raises(StateDirError, match="state_dir inaccessible"):
        check_state_dir(tmp_path / "absent")


def test_state_dir_is_a_file(tmp_path: Path) -> None:
    path = tmp_path / "fichier"
    path.touch()
    with pytest.raises(StateDirError, match="pas un dossier"):
        check_state_dir(path)


def test_state_dir_symbolic_link_refused(state_dir: Path, tmp_path: Path) -> None:
    link = tmp_path / "lien"
    link.symlink_to(state_dir)
    with pytest.raises(StateDirError, match="lien symbolique refusé"):
        check_state_dir(link)


@pytest.mark.parametrize("mode", [0o750, 0o755, 0o770, 0o707, 0o701, 0o710])
def test_state_dir_open_to_others(state_dir: Path, mode: int) -> None:
    state_dir.chmod(mode)
    with pytest.raises(StateDirError, match=f"mode {mode:04o}"):
        check_state_dir(state_dir)


def test_state_dir_of_another_user(state_dir: Path, monkeypatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: state_dir.stat().st_uid + 1)
    with pytest.raises(StateDirError, match="autre utilisateur"):
        check_state_dir(state_dir)


def test_r_ops_2_state_dir_open_exits_1(
    config_file: Path, state_dir: Path, capsys
) -> None:
    state_dir.chmod(0o755)
    assert main(["--config", str(config_file)]) == 1
    assert "mode 0755" in capsys.readouterr().err
    assert not (state_dir / "angel.db").exists()
    assert not (state_dir / "angel.lock").exists()


def test_r_ops_2_lock_impossible_exits_1(
    config_file: Path, state_dir: Path, capsys
) -> None:
    (state_dir / "angel.lock").symlink_to(state_dir / "ailleurs")
    assert main(["--config", str(config_file)]) == 1
    assert "verrou impossible" in capsys.readouterr().err
