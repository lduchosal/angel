"""Tests of configuration values: secrets, origin, keys, names (R-CFG-2 to 5)."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from angel_service.config import ConfigError, load_config

Write = Callable[[dict[str, Any]], Path]


def refused(data: dict[str, Any], write: Write) -> str:
    """Load an invalid configuration and return the error message."""
    path = write(data)
    with pytest.raises(ConfigError) as error:
        load_config(path)
    return str(error.value)


@pytest.mark.parametrize("mode", [0o640, 0o604, 0o620, 0o601])
def test_r_cfg_2_token_open_to_others(
    data: dict[str, Any], write: Write, secrets: dict[str, Path], mode: int
) -> None:
    secrets["token"].chmod(mode)
    message = refused(data, write)
    assert message == (
        "semaphore.token_file : fichier secret accessible au groupe ou aux autres"
        f" (mode {mode:04o})"
    )


def test_r_cfg_2_token_missing(
    data: dict[str, Any], write: Write, secrets: dict[str, Path]
) -> None:
    secrets["token"].unlink()
    assert refused(data, write).startswith(
        "semaphore.token_file : fichier secret illisible"
    )


def test_r_cfg_2_token_is_a_directory(
    data: dict[str, Any], write: Write, tmp_path: Path
) -> None:
    data["semaphore"]["token_file"] = str(tmp_path)
    assert "n'est pas un fichier ordinaire" in refused(data, write)


def test_r_cfg_2_svn_key_open_to_others(
    data: dict[str, Any], write: Write, secrets: dict[str, Path]
) -> None:
    secrets["key"].chmod(0o644)
    assert refused(data, write).startswith("svn.ssh_command : fichier secret")


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        ("/usr/bin/ssh -i", "-i sans fichier de clé"),
        ("ssh -o BatchMode=yes", "le programme doit être un chemin absolu"),
        ("/usr/bin/ssh 'unterminated", "commande illisible"),
    ],
)
def test_r_cfg_2_ssh_command(
    data: dict[str, Any], write: Write, command: str, problem: str
) -> None:
    data["svn"]["ssh_command"] = command
    assert refused(data, write) == f"svn.ssh_command : {problem}"


def test_r_cfg_2_ssh_command_without_key(data: dict[str, Any], write: Write) -> None:
    data["svn"]["ssh_command"] = "/usr/bin/ssh -o BatchMode=yes"
    assert load_config(write(data)).svn.ssh_command == "/usr/bin/ssh -o BatchMode=yes"


@pytest.mark.parametrize(
    "origin",
    [
        "http://approve.example.org",
        "https://approve.example.org/",
        "https://approve.example.org/approve",
        "https://Approve.example.org",
        "https://approve.example.org:443",
        "https://user@approve.example.org",
        "https://approve.example.org?x=1",
        "https://approve.example.org:99999",
        "https://",
    ],
)
def test_r_cfg_3_origin_refused(
    data: dict[str, Any], write: Write, origin: str
) -> None:
    data["approval"]["origin"] = origin
    assert refused(data, write).startswith("approval.origin : ")


def test_r_cfg_3_origin_with_port(data: dict[str, Any], write: Write) -> None:
    data["approval"]["origin"] = "https://approve.example.org:8443"
    approval = load_config(write(data)).approval
    assert approval.origin == "https://approve.example.org:8443"
    assert approval.rp_id == "approve.example.org"


@pytest.mark.parametrize(
    "rp_id", ["example.org", "other.example.org", "APPROVE.example.org"]
)
def test_r_cfg_3_rp_id_is_exactly_the_host(
    data: dict[str, Any], write: Write, rp_id: str
) -> None:
    data["approval"]["rp_id"] = rp_id
    assert refused(data, write) == (
        "approval.rp_id : doit être exactement 'approve.example.org'"
    )


@pytest.mark.parametrize("value", ["AQIDBA==", "AQID+A", "AQIDBB", "", "A"])
def test_r_cfg_4_credential_id_base64url(
    data: dict[str, Any], write: Write, value: str
) -> None:
    data["users"][0]["credentials"][0]["id"] = value
    assert refused(data, write).startswith("users[0].credentials[0].id : ")


def test_r_cfg_4_credential_id_shared_by_two_users(
    data: dict[str, Any], write: Write
) -> None:
    other = dict(data["users"][0], name="bob", user_handle="00" * 16)
    data["users"].append(other)
    assert refused(data, write) == "users[1].credentials[0].id : valeur en double"


def test_r_cfg_4_user_without_credential(data: dict[str, Any], write: Write) -> None:
    data["users"][0]["credentials"] = []
    assert load_config(write(data)).users[0].credentials == ()


@pytest.mark.parametrize(
    ("key", "change"),
    [("name", {"user_handle": "00" * 16}), ("user_handle", {"name": "bob"})],
)
def test_users_duplicates(
    data: dict[str, Any], write: Write, key: str, change: dict[str, str]
) -> None:
    data["users"].append(dict(data["users"][0], credentials=[], **change))
    assert refused(data, write) == f"users[1].{key} : valeur en double"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("name", "Alice"),
        ("name", "alice bob"),
        ("user_handle", "5F1D0C7BE2A94C3F8A6B1E0D9C8B7A65"),
        ("user_handle", "5f1d"),
    ],
)
def test_users_format(data: dict[str, Any], write: Write, key: str, value: str) -> None:
    data["users"][0][key] = value
    assert refused(data, write).startswith(f"users[0].{key} : format invalide")


def test_r_cfg_5_code_repository_unknown(data: dict[str, Any], write: Write) -> None:
    data["semaphore"]["code_repository"] = "wiki"
    assert refused(data, write) == (
        "semaphore.code_repository : ne désigne aucun dépôt de [[repositories]]"
    )


@pytest.mark.parametrize(
    "prefix",
    ["branches/agent-a", "/branches/a/", "branches/../a/", "branches//a/", "../a/"],
)
def test_agents_branch_prefix_format(
    data: dict[str, Any], write: Write, prefix: str
) -> None:
    data["agents"][0]["branch_prefix"] = prefix
    assert refused(data, write).startswith("agents[0].branch_prefix : ")


@pytest.mark.parametrize(
    "prefix", ["branches/agent-a/", "branches/agent-a/x/", "branches/"]
)
def test_r_mrg_1_branch_prefixes_never_nested(
    data: dict[str, Any], write: Write, prefix: str
) -> None:
    data["agents"].append({"name": "agent-b", "branch_prefix": prefix})
    assert refused(data, write) == (
        "agents[1].branch_prefix : recouvre le préfixe de l'agent 'agent-a'"
    )


def test_agents_distinct_prefixes(data: dict[str, Any], write: Write) -> None:
    data["agents"].append({"name": "agent-ab", "branch_prefix": "branches/agent-ab/"})
    assert len(load_config(write(data)).agents) == 2


def test_agents_duplicate_name(data: dict[str, Any], write: Write) -> None:
    data["agents"].append({"name": "agent-a", "branch_prefix": "branches/b/"})
    assert refused(data, write) == "agents[1].name : valeur en double"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("url", "http://svn.example.org/playbooks"),
        ("url", "file:///var/svn/playbooks"),
        ("url", "svn+ssh://svn:pw@svn.example.org/playbooks"),
        ("trunk", "../trunk"),
        ("trunk", "trunk/"),
        ("name", "-playbooks"),
    ],
)
def test_repositories_values(
    data: dict[str, Any], write: Write, key: str, value: str
) -> None:
    data["repositories"][0][key] = value
    assert refused(data, write).startswith(f"repositories[0].{key} : ")


def test_repositories_duplicate_name(data: dict[str, Any], write: Write) -> None:
    data["repositories"].append(dict(data["repositories"][0]))
    assert refused(data, write) == "repositories[1].name : valeur en double"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("agent_socket", "run/agent.sock"),
        ("state_dir", "/var/db/../tmp"),
        ("agent_socket_group", "groupe-qui-n-existe-pas"),
        ("human_socket", "/var/run/angel-service/agent.sock"),
    ],
)
def test_server_values(
    data: dict[str, Any], write: Write, key: str, value: str
) -> None:
    data["server"][key] = value
    assert refused(data, write).startswith(f"server.{key} : ")


def test_r_ops_5_semaphore_url_is_https(data: dict[str, Any], write: Write) -> None:
    data["semaphore"]["url"] = "http://semaphore.example.org"
    assert refused(data, write) == "semaphore.url : URL https attendue"


def test_svn_binary_must_be_executable(
    data: dict[str, Any], write: Write, secrets: dict[str, Path]
) -> None:
    secrets["svn"].chmod(0o644)
    assert refused(data, write) == "svn.binary : fichier exécutable introuvable"


@pytest.mark.parametrize(
    "url",
    [
        "https://semaphore.example.org:0",
        "https://[::1",
        "https://semaphore.example.org#x",
    ],
)
def test_r_ops_5_semaphore_url_invalid(
    data: dict[str, Any], write: Write, url: str
) -> None:
    data["semaphore"]["url"] = url
    assert refused(data, write).startswith("semaphore.url : URL invalide")
