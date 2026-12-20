"""Configuration of angel-mcp: [mcp] and [[agents]] (§3, R-MCP-5, R-MCP-6)."""

import dataclasses
import re
import tomllib
from pathlib import Path

AGENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
DIGEST = re.compile(r"[0-9a-f]{64}")
LISTEN = re.compile(r"(?P<host>127\.0\.0\.1|\[::1\]):(?P<port>\d{1,5})", re.ASCII)
MAX_PORT = 65535
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
TIMEOUT_BOUNDS = (52, 59)
MAX_TEXT = 1000


class ConfigError(Exception):
    """Invalid configuration; the message starts with the faulty key."""

    def __init__(self, *, key: str, problem: str) -> None:
        """Name the key and the problem.

        Args:
            key: dotted path, for example ``mcp.listen``.
            problem: what is wrong, in French.
        """
        super().__init__(f"{key} : {problem}")


@dataclasses.dataclass(frozen=True)
class Agent:
    """An agent and the SHA-256 of its token."""

    name: str
    token_sha256: bytes


@dataclasses.dataclass(frozen=True)
class McpConfig:
    """The whole configuration."""

    host: str
    port: int
    allowed_hosts: tuple[str, ...]
    service_socket: Path
    request_timeout_seconds: int
    agents: tuple[Agent, ...]


def _keys(data: object, path: str, expected: set[str]) -> dict[str, object]:
    """A table with exactly the expected keys (R-CFG-1).

    Args:
        data: the parsed value.
        path: its dotted path.
        expected: the keys it must have.

    Returns:
        The table.

    Raises:
        ConfigError: not a table, a key missing or unknown.
    """
    if not isinstance(data, dict):
        raise ConfigError(key=path, problem="table attendue")
    for name in sorted(expected | set(data)):
        key = f"{path}.{name}" if path else name
        if name not in data:
            raise ConfigError(key=key, problem="clé manquante")
        if name not in expected:
            raise ConfigError(key=key, problem="clé inconnue")
    return data


def _text(value: object, key: str, pattern: re.Pattern[str] | None = None) -> str:
    """A non-empty string without control character.

    Args:
        value: the parsed value.
        key: its dotted path.
        pattern: what the whole string must match, if anything.

    Returns:
        The string.

    Raises:
        ConfigError: anything else.
    """
    if not isinstance(value, str) or not value or len(value) > MAX_TEXT:
        raise ConfigError(
            key=key, problem=f"chaîne de 1 à {MAX_TEXT} caractères attendue"
        )
    if _CONTROL.search(value):
        raise ConfigError(key=key, problem="caractère de contrôle interdit")
    if pattern is not None and pattern.fullmatch(value) is None:
        raise ConfigError(
            key=key, problem=f"format invalide, attendu {pattern.pattern}"
        )
    return value


def _listen(value: object) -> tuple[str, int]:
    """The loopback address and port to listen on (R-MCP-6).

    Args:
        value: ``mcp.listen``.

    Returns:
        The host, as uvicorn takes it, and the port.

    Raises:
        ConfigError: not ``127.0.0.1:port`` or ``[::1]:port``.
    """
    match = LISTEN.fullmatch(_text(value, "mcp.listen"))
    port = int(match.group("port")) if match else 0
    if match is None or not 1 <= port <= MAX_PORT:
        raise ConfigError(
            key="mcp.listen", problem="127.0.0.1:port ou [::1]:port attendu"
        )
    return ("::1" if match.group("host") == "[::1]" else "127.0.0.1"), port


def _timeout(value: object) -> int:
    """request_timeout_seconds, between 52 and 59.

    Args:
        value: the parsed value.

    Returns:
        The seconds.

    Raises:
        ConfigError: not an integer within the bounds.
    """
    low, high = TIMEOUT_BOUNDS
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not low <= value <= high
    ):
        raise ConfigError(
            key="mcp.request_timeout_seconds",
            problem=f"entier de {low} à {high} attendu",
        )
    return value


def _hosts(value: object) -> tuple[str, ...]:
    """allowed_hosts: the Host headers accepted (R-MCP-11).

    Args:
        value: the parsed value.

    Returns:
        The hosts.

    Raises:
        ConfigError: not a non-empty list of strings.
    """
    if not isinstance(value, list) or not value:
        raise ConfigError(key="mcp.allowed_hosts", problem="liste non vide attendue")
    return tuple(_text(item, f"mcp.allowed_hosts[{i}]") for i, item in enumerate(value))


def _agents(value: object) -> tuple[Agent, ...]:
    """[[agents]]: unique names and unique digests (R-MCP-5).

    Args:
        value: the parsed value.

    Returns:
        The agents, in file order.

    Raises:
        ConfigError: malformed, or a name or a digest given twice.
    """
    if not isinstance(value, list) or not value:
        raise ConfigError(key="agents", problem="au moins un agent attendu")
    agents: list[Agent] = []
    for index, item in enumerate(value):
        path = f"agents[{index}]"
        table = _keys(item, path, {"name", "token_sha256"})
        name = _text(table["name"], f"{path}.name", AGENT_NAME)
        digest = _text(table["token_sha256"], f"{path}.token_sha256", DIGEST)
        if any(agent.name == name for agent in agents):
            raise ConfigError(key=f"{path}.name", problem="nom déjà utilisé")
        if any(agent.token_sha256.hex() == digest for agent in agents):
            raise ConfigError(
                key=f"{path}.token_sha256", problem="empreinte déjà utilisée"
            )
        agents.append(Agent(name, bytes.fromhex(digest)))
    return tuple(agents)


def load_config(path: Path) -> McpConfig:
    """Read and check the configuration file (R-CFG-1).

    Args:
        path: the TOML file.

    Returns:
        The configuration.

    Raises:
        ConfigError: unreadable, not TOML, or a key missing, unknown or
            invalid; the message names the key.
    """
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(key=str(path), problem=f"fichier illisible : {exc}") from None
    root = _keys(data, "", {"mcp", "agents"})
    mcp = _keys(
        root["mcp"],
        "mcp",
        {"listen", "allowed_hosts", "service_socket", "request_timeout_seconds"},
    )
    host, port = _listen(mcp["listen"])
    socket = Path(_text(mcp["service_socket"], "mcp.service_socket"))
    if not socket.is_absolute():
        raise ConfigError(key="mcp.service_socket", problem="chemin absolu attendu")
    return McpConfig(
        host=host,
        port=port,
        allowed_hosts=_hosts(mcp["allowed_hosts"]),
        service_socket=socket,
        request_timeout_seconds=_timeout(mcp["request_timeout_seconds"]),
        agents=_agents(root["agents"]),
    )
