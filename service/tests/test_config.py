"""Tests of configuration loading: structure, types and bounds (R-CFG-1)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from angel_service.config import Config, ConfigError, load_config

Write = Callable[[dict[str, Any]], Path]


def refused(data: dict[str, Any], write: Write) -> str:
    """Load an invalid configuration and return the error message."""
    path = write(data)
    with pytest.raises(ConfigError) as error:
        load_config(path)
    return str(error.value)


def test_r_cfg_1_valid_example_loads(
    config_file: Path, group: str, state_dir: Path
) -> None:
    config = load_config(config_file)
    assert isinstance(config, Config)
    assert config.server.agent_socket == Path("/var/run/angel-service/agent.sock")
    assert config.server.agent_socket_group == group
    assert config.server.human_socket_group == group
    assert config.server.state_dir == state_dir
    approval = config.approval
    assert (approval.origin, approval.rp_id) == (
        "https://approve.example.org",
        "approve.example.org",
    )
    assert approval.rp_name == "angel"
    assert approval.request_ttl_seconds == 1800
    assert approval.challenge_ttl_seconds == 120
    assert approval.session_ttl_seconds == 28800
    assert approval.max_pending_per_agent == 20
    assert approval.prepare_timeout_seconds == 900
    assert approval.enrollment_enabled is False


def test_r_cfg_1_valid_example_lists(config_file: Path) -> None:
    config = load_config(config_file)
    (user,) = config.users
    assert user.name == "alice"
    assert user.user_handle == bytes.fromhex("5f1d0c7be2a94c3f8a6b1e0d9c8b7a65")
    (credential,) = user.credentials
    assert credential.label == "cle principale"
    assert credential.credential_id == b"\x01\x02\x03\x04"
    assert credential.public_key == bytes.fromhex("a501020326")
    (agent,) = config.agents
    assert (agent.name, agent.branch_prefix) == ("agent-a", "branches/agent-a/")
    (repository,) = config.repositories
    assert repository.name == "playbooks"
    assert repository.url == "svn+ssh://svn@svn.example.org/playbooks"
    assert repository.trunk == "trunk"


def test_r_cfg_1_valid_example_services(config_file: Path) -> None:
    config = load_config(config_file)
    semaphore = config.semaphore
    assert semaphore.url == "https://semaphore.example.org"
    assert semaphore.project_id == 1
    assert semaphore.token_file.name == "semaphore.token"
    assert semaphore.timeout_seconds == 30
    assert semaphore.poll_interval_seconds == 2
    assert semaphore.max_follow_seconds == 21600
    assert semaphore.code_repository == "playbooks"
    assert semaphore.code_repository_id == 4
    assert semaphore.denied_templates == ()
    svn = config.svn
    assert svn.binary.name == "svn"
    assert svn.ssh_command.startswith("/usr/bin/ssh -i ")
    assert svn.timeout_seconds == 300
    assert svn.max_diff_bytes == 2097152
    assert svn.max_changed_files == 2000


@pytest.mark.parametrize(
    ("where", "key"),
    [
        ((), "colour"),
        (("approval",), "colour"),
        (("users", 0), "colour"),
        (("users", 0, "credentials", 0), "colour"),
        (("agents", 0), "colour"),
        (("repositories", 0), "colour"),
    ],
)
def test_r_cfg_1_unknown_key_is_named(
    data: dict[str, Any], write: Write, where: tuple[str | int, ...], key: str
) -> None:
    table: Any = data
    for step in where:
        table = table[step]
    table[key] = 1
    path = "".join(f"[{s}]" if isinstance(s, int) else f".{s}" for s in where)
    expected = f"{path}.{key}".lstrip(".")
    assert refused(data, write) == f"{expected} : clé inconnue"


@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("server", "state_dir"),
        ("approval", "prepare_timeout_seconds"),
        ("semaphore", "code_repository_id"),
        ("svn", "binary"),
    ],
)
def test_r_cfg_1_missing_key_is_named(
    data: dict[str, Any], write: Write, section: str, key: str
) -> None:
    del data[section][key]
    assert refused(data, write) == f"{section}.{key} : clé manquante"


def test_r_cfg_1_missing_section(data: dict[str, Any], write: Write) -> None:
    del data["svn"]
    assert refused(data, write) == "svn : clé manquante"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("request_ttl_seconds", 59),
        ("request_ttl_seconds", 86401),
        ("challenge_ttl_seconds", 29),
        ("challenge_ttl_seconds", 301),
        ("session_ttl_seconds", 299),
        ("session_ttl_seconds", 86401),
        ("max_pending_per_agent", 0),
        ("max_pending_per_agent", 101),
        ("prepare_timeout_seconds", 59),
        ("prepare_timeout_seconds", 3601),
    ],
)
def test_r_cfg_1_out_of_bounds(
    data: dict[str, Any], write: Write, key: str, value: int
) -> None:
    data["approval"][key] = value
    assert refused(data, write).startswith(f"approval.{key} : doit être entre ")


@pytest.mark.parametrize(
    ("key", "value", "problem"),
    [
        ("request_ttl_seconds", True, "entier attendu"),
        ("request_ttl_seconds", 1800.0, "entier attendu"),
        ("request_ttl_seconds", "1800", "entier attendu"),
        ("enrollment_enabled", 1, "booléen attendu"),
        ("rp_name", 3, "chaîne attendue"),
        ("rp_name", "", "chaîne vide"),
        ("rp_name", "a" * 65, "plus de 64 caractères"),
        ("rp_name", "angel\nAngel-Approved-By: eve", "caractère de contrôle interdit"),
    ],
)
def test_r_cfg_1_wrong_type(
    data: dict[str, Any], write: Write, key: str, value: object, problem: str
) -> None:
    data["approval"][key] = value
    assert refused(data, write) == f"approval.{key} : {problem}"


def test_r_cfg_1_section_must_be_a_table(data: dict[str, Any], write: Write) -> None:
    data["server"] = [data["server"]]
    assert refused(data, write) == "server : table attendue"


@pytest.mark.parametrize(
    ("value", "problem"),
    [("x", "liste attendue"), ([1], "chaîne attendue")],
)
def test_r_cfg_1_list_of_strings(
    data: dict[str, Any], write: Write, value: object, problem: str
) -> None:
    data["semaphore"]["denied_templates"] = value
    message = refused(data, write)
    assert message.startswith("semaphore.denied_templates")
    assert message.endswith(problem)


def test_r_cfg_1_array_of_tables(data: dict[str, Any], write: Write) -> None:
    data["users"] = {"name": "alice"}
    assert refused(data, write) == "users : tableau de tables attendu"


@pytest.mark.parametrize("key", ["users", "agents", "repositories"])
def test_r_cfg_1_empty_array(data: dict[str, Any], write: Write, key: str) -> None:
    data[key] = []
    assert refused(data, write) == f"{key} : au moins un élément attendu"


def test_r_cfg_1_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "angel.toml"
    path.write_text("[server\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="TOML invalide"):
        load_config(path)


def test_r_cfg_1_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="fichier illisible"):
        load_config(tmp_path / "absent.toml")


def test_r_cfg_1_not_utf8(tmp_path: Path) -> None:
    path = tmp_path / "angel.toml"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(ConfigError, match="fichier illisible"):
        load_config(path)
