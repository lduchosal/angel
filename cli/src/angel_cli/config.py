"""Reading angel.toml, at the root of the meta-repository (specification-cli.md §3)."""

import dataclasses
import re
import tomllib
from collections.abc import Callable
from pathlib import Path

from angel_cli.errors import UsageError
from angel_cli.table import NAME, Table, names

CONFIG_NAME = "angel.toml"
AGENT = re.compile(r"[a-z0-9][a-z0-9-]{0,31}", re.ASCII)
EXTENSION_ID = re.compile(r"[a-z0-9][a-z0-9-]*\.[a-z0-9][a-z0-9-]*", re.ASCII)
GITHUB = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", re.ASCII)


@dataclasses.dataclass(frozen=True)
class Extension:
    """An editor extension published in the releases of a GitHub repository."""

    id: str
    github: str


@dataclasses.dataclass(frozen=True)
class UpdateSection:
    """``[update]``: tools that update themselves, and extensions."""

    self_update: tuple[str, ...]
    vsix_dir: str
    editors: tuple[str, ...]
    extensions: tuple[Extension, ...]


@dataclasses.dataclass(frozen=True)
class PublishSection:
    """``[publish]``: the wiki folders to commit, and the deploy command."""

    paths: tuple[str, ...]
    deploy: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class WorkSection:
    """``[work]``: where workitems live, and how branches are named."""

    directory: Path
    agent: str
    trunk: str
    branches: str
    root_name: str


@dataclasses.dataclass(frozen=True)
class PingSection:
    """``[ping]``: the ansible inventory and how to reach its hosts."""

    inventory: str
    group_pattern: re.Pattern[str]
    dns_suffixes: tuple[str, ...]


@dataclasses.dataclass(frozen=True)
class McpSection:
    """``[mcp]``: angel-mcp, read with the token of the agent."""

    url: str
    token_file: str


@dataclasses.dataclass(frozen=True)
class Config:
    """angel.toml; a missing section is None and disables its commands (R-CLI-7)."""

    root: Path
    externals: tuple[str, ...] | None
    update: UpdateSection | None
    publish: PublishSection | None
    work: WorkSection | None
    ping: PingSection | None
    mcp: McpSection | None

    def need[T](self, section: T | None, name: str) -> T:
        """A section a command depends on.

        Args:
            section: the section, or None when it is missing.
            name: its name, for the message.

        Returns:
            The section.

        Raises:
            UsageError: the section is missing (code 2).
        """
        if section is None:
            message = f"section [{name}] absente de {self.root / CONFIG_NAME}"
            raise UsageError(message)
        return section


def find_root(start: Path) -> Path:
    """The meta-repository: the first folder, from ``start`` up, with angel.toml.

    Args:
        start: the current folder.

    Returns:
        The folder that holds angel.toml (R-CLI-5).

    Raises:
        UsageError: no angel.toml up to the root of the file system.
    """
    for folder in (start, *start.parents):
        if (folder / CONFIG_NAME).is_file():
            return folder
    message = f"{CONFIG_NAME} introuvable dans {start} ni dans ses parents"
    raise UsageError(message)


def _update(table: Table) -> UpdateSection:
    """Read ``[update]``."""
    extensions = []
    for item in table.tables("extensions"):
        extensions.append(
            Extension(
                item.text("id", "", EXTENSION_ID), item.text("github", "", GITHUB)
            )
        )
        item.done()
    section = UpdateSection(
        names(table, "self_update", ()),
        table.text("vsix_dir", "vscode", NAME),
        names(table, "editors", ("code-server", "code")),
        tuple(extensions),
    )
    table.done()
    return section


def _publish(table: Table) -> PublishSection:
    """Read ``[publish]``."""
    section = PublishSection(table.texts("paths", ()), table.texts("deploy", ()))
    if not section.deploy:
        message = "publish.deploy : commande attendue"
        raise UsageError(message)
    table.done()
    return section


def _work(table: Table) -> WorkSection:
    """Read ``[work]``."""
    agent = table.text("agent", "")
    if agent and AGENT.fullmatch(agent) is None:
        message = f"work.agent : forme attendue {AGENT.pattern}"
        raise UsageError(message)
    section = WorkSection(
        Path(table.text("directory", "~/work")).expanduser(),
        agent,
        table.text("trunk", "trunk", NAME),
        table.text("branches", "branches", NAME),
        table.text("root_name", "meta", NAME),
    )
    table.done()
    return section


def _ping(table: Table) -> PingSection:
    """Read ``[ping]``."""
    inventory = table.text("inventory", "")
    pattern = table.text("group_pattern", "")
    try:
        group = re.compile(pattern, re.ASCII)
    except re.error:
        message = "ping.group_pattern : expression régulière invalide"
        raise UsageError(message) from None
    if group.groups != 1:
        message = "ping.group_pattern : un seul groupe capturant, la vague"
        raise UsageError(message)
    section = PingSection(inventory, group, table.texts("dns_suffixes", ("",)))
    table.done()
    return section


def _mcp(table: Table) -> McpSection:
    """Read ``[mcp]``."""
    section = McpSection(
        table.text("url", "http://127.0.0.1:8750"), table.text("token_file", "")
    )
    table.done()
    return section


def _externals(table: Table) -> tuple[str, ...]:
    """Read ``[repositories]``."""
    externals = names(table, "externals", ())
    table.done()
    return externals


def _section[T](top: Table, name: str, read: Callable[[Table], T]) -> T | None:
    """Read one section of angel.toml, if present.

    Args:
        top: the whole file.
        name: the section.
        read: its reader.

    Returns:
        The section, or None when absent.
    """
    if name not in top.values:
        return None
    return read(Table(top.take(name, None), name))


def load(root: Path) -> Config:
    """Read angel.toml of a meta-repository.

    Args:
        root: the meta-repository.

    Returns:
        The configuration.

    Raises:
        UsageError: unreadable file, unknown or invalid key (code 2).
    """
    path = root / CONFIG_NAME
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        message = f"{path} illisible : {exc}"
        raise UsageError(message) from None
    top = Table(data, "angel.toml")
    config = Config(
        root,
        _section(top, "repositories", _externals),
        _section(top, "update", _update),
        _section(top, "publish", _publish),
        _section(top, "work", _work),
        _section(top, "ping", _ping),
        _section(top, "mcp", _mcp),
    )
    top.done()
    return config
