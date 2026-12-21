"""Calls to svn (specification-cli.md R-CLI-12, R-CLI-13)."""

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import NoReturn
from xml.etree.ElementTree import Element, TreeBuilder
from xml.parsers import expat

from angel_cli.errors import StepError, UsageError
from angel_cli.process import Result, Runner

ENVIRONMENT = {"LC_ALL": "C.UTF-8"}
UNCHANGED = {"normal", "none", "external"}
LAST_PART = True  # expat : tout le document est donné en une fois


@dataclasses.dataclass(frozen=True)
class Change:
    """One line of ``svn status``."""

    path: str
    item: str
    props: str
    tree_conflicted: bool

    @property
    def conflicted(self) -> bool:
        """True for a text, property or tree conflict."""
        return "conflicted" in {self.item, self.props} or self.tree_conflicted


def _no_doctype(*_args: object) -> NoReturn:
    """Refuse a DTD: svn never sends one.

    Raises:
        StepError: always.
    """
    message = "XML de svn avec une DTD : refusé"
    raise StepError(message)


def parse_xml(output: str) -> Element:
    """Parse the XML output of svn, without DTD nor entity.

    Args:
        output: the output of an ``--xml`` command.

    Returns:
        The root element.

    Raises:
        StepError: malformed, or with a DTD.
    """
    builder = TreeBuilder()
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    handlers = {
        "StartElementHandler": builder.start,
        "EndElementHandler": builder.end,
        "CharacterDataHandler": builder.data,
        "StartDoctypeDeclHandler": _no_doctype,
    }
    for name, handler in handlers.items():
        setattr(parser, name, handler)
    try:
        parser.Parse(output, LAST_PART)
    except expat.ExpatError:
        message = "XML de svn illisible"
        raise StepError(message) from None
    return builder.close()


def peg(path: str | Path) -> str:
    """A path for svn: one holding ``@`` gets a final ``@`` (R-CLI-12).

    Args:
        path: a path or URL.

    Returns:
        The same, safe from svn's peg revisions.
    """
    text = str(path)
    return f"{text}@" if "@" in text else text


class Svn:
    """Svn, always ``--non-interactive`` and in ``LC_ALL=C.UTF-8``."""

    def __init__(self, runner: Runner) -> None:
        """Keep the runner, with the environment of svn.

        Args:
            runner: starts commands.
        """
        self.runner = Runner(runner.echo, {**runner.env, **ENVIRONMENT})

    def call(
        self,
        *args: str,
        cwd: Path | None = None,
        show: bool = False,
        check: bool = True,
    ) -> Result:
        """Run ``svn --non-interactive ARGS``.

        Args:
            args: the subcommand and its arguments.
            cwd: the folder it runs in.
            show: print it first, as it changes something.
            check: raise when it fails.

        Returns:
            Its result.
        """
        return self.runner.run(
            ["svn", "--non-interactive", *args], cwd=cwd, show=show, check=check
        )

    def xml(self, *args: str, cwd: Path | None = None) -> Element:
        """Run a reading command with ``--xml`` and parse it.

        Args:
            args: the subcommand and its arguments.
            cwd: the folder it runs in.

        Returns:
            The root element.
        """
        command, *rest = args
        return parse_xml(self.call(command, "--xml", *rest, cwd=cwd).stdout)

    def info(self, target: str | Path) -> Element | None:
        """``svn info`` of a working copy or a URL, or None if there is none.

        Args:
            target: a folder or a URL.

        Returns:
            The root element.
        """
        result = self.call("info", "--xml", "--", peg(target), check=False)
        if result.returncode != 0:
            return None
        return parse_xml(result.stdout)

    def revision(self, url: str) -> int:
        """The last revision that changed a URL.

        Args:
            url: a URL.

        Returns:
            The revision.

        Raises:
            StepError: no such URL.
        """
        info = self.info(url)
        commit = None if info is None else info.find("entry/commit")
        if commit is None or not commit.get("revision", "").isdigit():
            message = f"{url} introuvable"
            raise StepError(message)
        return int(commit.get("revision", ""))

    def url(self, target: str | Path) -> str | None:
        """The URL of a working copy, or None if it is not one.

        Args:
            target: a folder.

        Returns:
            Its URL.
        """
        info = self.info(target)
        return None if info is None else info.findtext("entry/url")

    def exists(self, url: str) -> bool:
        """Whether a URL exists in the repository.

        Args:
            url: a URL.

        Returns:
            True if ``svn info`` finds it.
        """
        return self.call("info", "--", peg(url), check=False).returncode == 0

    def status(self, folder: Path, *more: str, relative: bool = False) -> list[Change]:
        """The changes of a working copy, externals left out.

        Args:
            folder: the working copy.
            more: other options, such as ``--no-ignore``.
            relative: paths relative to the folder, instead of as given.

        Returns:
            One change per changed path.
        """
        target, cwd = (".", folder) if relative else (peg(folder), None)
        root = self.xml("status", "--ignore-externals", *more, "--", target, cwd=cwd)
        changes = []
        for entry in root.iter("entry"):
            status = entry.find("wc-status")
            if status is None:
                continue
            change = Change(
                entry.get("path", ""),
                status.get("item", ""),
                status.get("props", "none"),
                status.get("tree-conflicted") == "true",
            )
            if (
                change.item not in UNCHANGED
                or change.props not in UNCHANGED
                or change.tree_conflicted
            ):
                changes.append(change)
        return changes

    def commit(self, paths: Sequence[str | Path], message: str, cwd: Path) -> Result:
        """Commit explicit paths, never a whole folder by default (R-CLI-13).

        Args:
            paths: what to commit.
            message: the log message.
            cwd: the working copy.

        Returns:
            The result of the commit.

        Raises:
            UsageError: no path given.
        """
        if not paths:
            message = "commit sans chemin explicite : refusé (R-CLI-13)"
            raise UsageError(message)
        return self.call(
            "commit",
            "-m",
            message,
            "--",
            *(peg(path) for path in paths),
            cwd=cwd,
            show=True,
        )
