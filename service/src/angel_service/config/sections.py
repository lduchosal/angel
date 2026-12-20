"""Reading of each section of the configuration file (specification §4)."""

import re

from angel_service.config import checks, urls
from angel_service.config.model import (
    Agent,
    ApprovalConfig,
    Credential,
    Repository,
    SemaphoreConfig,
    ServerConfig,
    SvnConfig,
    User,
)
from angel_service.config.reader import ConfigError, Table

USER_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
# Même forme que work.agent du CLI (R-CLI-9) : le nom entre dans les branches.
AGENT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
REPOSITORY_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
MAX_ID = 2**31 - 1
TEMPLATE_NAME_LENGTH = 200


def server(table: Table) -> ServerConfig:
    """Read [server].

    Args:
        table: the section.

    Returns:
        The section, validated.

    Raises:
        ConfigError: the two sockets have the same path.
    """
    config = ServerConfig(
        agent_socket=checks.absolute_path(table, "agent_socket"),
        agent_socket_group=checks.group_name(table, "agent_socket_group"),
        human_socket=checks.absolute_path(table, "human_socket"),
        human_socket_group=checks.group_name(table, "human_socket_group"),
        state_dir=checks.absolute_path(table, "state_dir"),
    )
    table.finish()
    if config.agent_socket == config.human_socket:
        raise ConfigError(table.key("human_socket"), "même chemin que agent_socket")
    return config


def approval(table: Table) -> ApprovalConfig:
    """Read [approval]; ``rp_id`` must be exactly the host of ``origin``.

    Args:
        table: the section.

    Returns:
        The section, validated.

    Raises:
        ConfigError: ``rp_id`` differs from the host of ``origin`` (R-CFG-3).
    """
    origin, host = urls.origin(table, "origin")
    rp_id = table.text("rp_id", max_length=253)
    if rp_id != host:
        raise ConfigError(table.key("rp_id"), f"doit être exactement {host!r}")
    config = ApprovalConfig(
        origin=origin,
        rp_id=rp_id,
        rp_name=table.text("rp_name", max_length=64),
        request_ttl_seconds=table.integer("request_ttl_seconds", 60, 86400),
        challenge_ttl_seconds=table.integer("challenge_ttl_seconds", 30, 300),
        session_ttl_seconds=table.integer("session_ttl_seconds", 300, 86400),
        max_pending_per_agent=table.integer("max_pending_per_agent", 1, 100),
        prepare_timeout_seconds=table.integer("prepare_timeout_seconds", 60, 3600),
        enrollment_enabled=table.boolean("enrollment_enabled"),
    )
    table.finish()
    return config


def users(tables: list[Table]) -> tuple[User, ...]:
    """Read [[users]] and their [[users.credentials]].

    Args:
        tables: one table per user.

    Returns:
        The users, in file order.
    """
    result = []
    for table in tables:
        result.append(
            User(
                name=table.text("name", pattern=USER_NAME),
                user_handle=checks.hex_bytes(table, "user_handle"),
                credentials=tuple(
                    _credential(item) for item in table.tables("credentials")
                ),
            )
        )
        table.finish()
    return tuple(result)


def _credential(table: Table) -> Credential:
    """Read one [[users.credentials]] entry.

    Args:
        table: the entry.

    Returns:
        The credential.
    """
    credential = Credential(
        label=table.text("label", max_length=100),
        credential_id=checks.base64url(table, "id"),
        public_key=checks.base64url(table, "public_key"),
    )
    table.finish()
    return credential


def agents(tables: list[Table]) -> tuple[Agent, ...]:
    """Read [[agents]].

    Args:
        tables: one table per agent.

    Returns:
        The agents, in file order.
    """
    result = []
    for table in tables:
        result.append(
            Agent(
                name=table.text("name", pattern=AGENT_NAME),
                branch_prefix=checks.branch_prefix(table, "branch_prefix"),
            )
        )
        table.finish()
    return tuple(result)


def semaphore(table: Table) -> SemaphoreConfig:
    """Read [semaphore].

    Args:
        table: the section.

    Returns:
        The section, validated.
    """
    config = SemaphoreConfig(
        url=urls.https_url(table, "url"),
        project_id=table.integer("project_id", 1, MAX_ID),
        token_file=checks.secret_file(table, "token_file"),
        timeout_seconds=table.integer("timeout_seconds", 1, 300),
        poll_interval_seconds=table.integer("poll_interval_seconds", 1, 60),
        max_follow_seconds=table.integer("max_follow_seconds", 60, 604800),
        code_repository=table.text("code_repository", pattern=REPOSITORY_NAME),
        code_repository_id=table.integer("code_repository_id", 1, MAX_ID),
        denied_templates=tuple(
            table.texts("denied_templates", max_length=TEMPLATE_NAME_LENGTH)
        ),
    )
    table.finish()
    return config


def svn(table: Table) -> SvnConfig:
    """Read [svn].

    Args:
        table: the section.

    Returns:
        The section, validated.
    """
    config = SvnConfig(
        binary=checks.executable(table, "binary"),
        ssh_command=checks.ssh_command(table, "ssh_command"),
        timeout_seconds=table.integer("timeout_seconds", 1, 3600),
        max_diff_bytes=table.integer("max_diff_bytes", 1024, 64 * 1024 * 1024),
        max_changed_files=table.integer("max_changed_files", 1, 100000),
    )
    table.finish()
    return config


def repositories(tables: list[Table]) -> tuple[Repository, ...]:
    """Read [[repositories]].

    Args:
        tables: one table per repository.

    Returns:
        The repositories, in file order.
    """
    result = []
    for table in tables:
        result.append(
            Repository(
                name=table.text("name", pattern=REPOSITORY_NAME),
                url=urls.repository_url(table, "url"),
                trunk=table.text("trunk", pattern=checks.RELATIVE_PATH),
            )
        )
        table.finish()
    return tuple(result)
