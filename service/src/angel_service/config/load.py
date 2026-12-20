"""Loading of the configuration file and checks across sections."""

import tomllib
from collections.abc import Callable, Iterable
from pathlib import Path

from angel_service.config import checks, sections
from angel_service.config.model import Agent, Config, User
from angel_service.config.reader import ConfigError, Table


def load_config(path: Path) -> Config:
    """Read and validate the configuration file.

    Args:
        path: the TOML file.

    Returns:
        The validated configuration.

    Raises:
        ConfigError: unreadable file, invalid TOML, or invalid key; the
            message names the key (R-CFG-1).
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(str(path), f"fichier illisible : {exc}") from None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(str(path), f"TOML invalide : {exc}") from None
    root = Table(data, "")
    config = Config(
        server=sections.server(root.table("server")),
        approval=sections.approval(root.table("approval")),
        users=sections.users(root.tables("users")),
        agents=sections.agents(root.tables("agents")),
        semaphore=sections.semaphore(root.table("semaphore")),
        svn=sections.svn(root.table("svn")),
        repositories=sections.repositories(root.tables("repositories")),
    )
    root.finish()
    _check_users(config.users)
    _check_agents(config.agents)
    _check_repositories(config)
    return config


def _require(items: tuple[object, ...], key: str) -> None:
    """Refuse an empty array of tables.

    Args:
        items: the parsed elements.
        key: name of the array, for the error message.

    Raises:
        ConfigError: no element.
    """
    if not items:
        raise ConfigError(key, "au moins un élément attendu")


def _unique[T](values: Iterable[T], key: Callable[[int], str]) -> None:
    """Refuse a value that appears twice.

    Args:
        values: the values, in file order.
        key: gives the dotted key of the element at an index.

    Raises:
        ConfigError: a duplicate, named by its second occurrence.
    """
    seen: set[T] = set()
    for index, value in enumerate(values):
        if value in seen:
            raise ConfigError(key(index), "valeur en double")
        seen.add(value)


def _check_users(users: tuple[User, ...]) -> None:
    """Refuse duplicate names, user handles and credential ids.

    A credential id shared by two users would make a signature ambiguous.

    Args:
        users: the parsed users.
    """
    _require(users, "users")
    _unique((u.name for u in users), lambda i: f"users[{i}].name")
    _unique((u.user_handle for u in users), lambda i: f"users[{i}].user_handle")
    owners = [(i, j) for i, u in enumerate(users) for j in range(len(u.credentials))]
    _unique(
        (users[i].credentials[j].credential_id for i, j in owners),
        lambda n: "users[{}].credentials[{}].id".format(*owners[n]),
    )


def _check_agents(agents: tuple[Agent, ...]) -> None:
    """Refuse duplicate names, and branch prefixes nested in one another.

    Agent A must never be able to merge a branch of agent B (R-MRG-1).

    Args:
        agents: the parsed agents.

    Raises:
        ConfigError: a prefix contains or equals another one.
    """
    _require(agents, "agents")
    _unique((a.name for a in agents), lambda i: f"agents[{i}].name")
    for index, agent in enumerate(agents):
        for other in agents[:index]:
            if checks.nested(agent.branch_prefix, other.branch_prefix):
                key = f"agents[{index}].branch_prefix"
                problem = f"recouvre le préfixe de l'agent {other.name!r}"
                raise ConfigError(key, problem)


def _check_repositories(config: Config) -> None:
    """Refuse duplicate repositories and an unknown code repository (R-CFG-5).

    Args:
        config: the parsed configuration.

    Raises:
        ConfigError: ``semaphore.code_repository`` names no repository.
    """
    _require(config.repositories, "repositories")
    names = [r.name for r in config.repositories]
    _unique(names, lambda i: f"repositories[{i}].name")
    if config.semaphore.code_repository not in names:
        key = "semaphore.code_repository"
        problem = "ne désigne aucun dépôt de [[repositories]]"
        raise ConfigError(key, problem)
