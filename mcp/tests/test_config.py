"""Configuration of angel-mcp: R-MCP-5, R-MCP-6, T-MCP-12."""

from pathlib import Path

import pytest

from angel_mcp.config import ConfigError, load_config


def test_valid(data, write) -> None:
    config = load_config(write(data))
    assert (config.host, config.port) == ("127.0.0.1", 8750)
    assert config.allowed_hosts == ("127.0.0.1:8750",)
    assert config.request_timeout_seconds == 55
    assert [agent.name for agent in config.agents] == ["agent-a", "agent-b"]
    assert len(config.agents[0].token_sha256) == 32


def test_r_mcp_6_ipv6_loopback(data, write) -> None:
    data["mcp"]["listen"] = "[::1]:8750"
    assert load_config(write(data)).host == "::1"


@pytest.mark.parametrize(
    "listen",
    [
        "0.0.0.0:8750",
        "192.0.2.1:8750",
        "localhost:8750",
        "127.0.0.2:8750",
        "[::]:8750",
        "127.0.0.1",
        "127.0.0.1:0",
        "127.0.0.1:65536",
        "127.0.0.1:\uff18\uff17\uff15\uff10",
    ],
)
def test_t_mcp_12_listen_elsewhere(data, write, listen: str) -> None:
    data["mcp"]["listen"] = listen
    path = write(data)
    with pytest.raises(ConfigError, match=r"^mcp\.listen : "):
        load_config(path)


@pytest.mark.parametrize(
    ("field", "key"),
    [("name", "agents[1].name"), ("token_sha256", "agents[1].token_sha256")],
)
def test_t_mcp_12_twice(data, write, field: str, key: str) -> None:
    data["agents"][1][field] = data["agents"][0][field]
    path = write(data)
    with pytest.raises(ConfigError) as caught:
        load_config(path)
    assert str(caught.value).startswith(f"{key} : ")


@pytest.mark.parametrize(
    ("change", "key"),
    [
        (lambda d: d["mcp"].pop("listen"), "mcp.listen : clé manquante"),
        (lambda d: d["mcp"].update(extra=1), "mcp.extra : clé inconnue"),
        (lambda d: d.update(server={}), "server : clé inconnue"),
        (lambda d: d.pop("agents"), "agents : clé manquante"),
        (lambda d: d.update(agents=[]), "agents : au moins un agent"),
        (lambda d: d.update(mcp=[]), "mcp : table attendue"),
        (
            lambda d: d["agents"][0].update(extra=1),
            r"agents\[0\]\.extra : clé inconnue",
        ),
        (
            lambda d: d["agents"][0].update(name="Agent A"),
            r"agents\[0\]\.name : format",
        ),
        (
            lambda d: d["agents"][0].update(token_sha256="AB" * 32),
            r"agents\[0\]\.token_sha256",
        ),
        (lambda d: d["mcp"].update(allowed_hosts=[]), "mcp.allowed_hosts : liste"),
        (
            lambda d: d["mcp"].update(allowed_hosts=["a\nb"]),
            r"mcp\.allowed_hosts\[0\] : caractère",
        ),
        (
            lambda d: d["mcp"].update(service_socket="agent.sock"),
            "mcp.service_socket : chemin",
        ),
        (
            lambda d: d["mcp"].update(request_timeout_seconds=51),
            "mcp.request_timeout_seconds",
        ),
        (
            lambda d: d["mcp"].update(request_timeout_seconds=60),
            "mcp.request_timeout_seconds",
        ),
        (
            lambda d: d["mcp"].update(request_timeout_seconds=True),
            "mcp.request_timeout_seconds",
        ),
        (lambda d: d["mcp"].update(listen=8750), "mcp.listen : chaîne"),
    ],
)
def test_r_cfg_1_each_key_named(data, write, change, key: str) -> None:
    change(data)
    path = write(data)
    with pytest.raises(ConfigError, match=f"^{key}"):
        load_config(path)


def test_unreadable_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.toml"
    bad.write_text("[mcp\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="fichier illisible"):
        load_config(bad)
    with pytest.raises(ConfigError, match="fichier illisible"):
        load_config(tmp_path / "absent.toml")
