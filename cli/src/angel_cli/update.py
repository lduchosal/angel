"""``angel update``: externals, tools, extensions (specification-cli.md §6)."""

import functools
import tempfile
from collections.abc import Callable
from pathlib import Path

from angel_cli.config import Extension, UpdateSection
from angel_cli.errors import StepError
from angel_cli.process import colored, error
from angel_cli.session import Session
from angel_cli.vsix import Asset, file_pattern, latest_asset, sha256_of, version_of


def _externals(session: Session) -> None:
    """Step 1: ``svn update`` of each external, one by one; a missing one is skipped.

    Args:
        session: the command's context.
    """
    for external in session.config.externals or ():
        folder = session.config.root / external
        if not folder.is_dir():
            session.runner.echo(colored(f"{external} : absent, sauté", "warn"))
            continue
        session.svn.call("update", "--", external, cwd=session.config.root, show=True)


def _tools(session: Session, update: UpdateSection) -> Callable[[], None]:
    """Step 2: ``<tool> self-update`` for each tool.

    Args:
        session: the command's context.
        update: the section ``[update]``.

    Returns:
        The step.
    """

    def step() -> None:
        """Update each tool."""
        for tool in update.self_update:
            session.runner.run([tool, "self-update"], show=True)

    return step


def _editor(session: Session, update: UpdateSection) -> str:
    """The first editor of ``editors`` that is installed.

    Args:
        session: the command's context.
        update: the section ``[update]``.

    Returns:
        Its name.

    Raises:
        StepError: none is installed.
    """
    for editor in update.editors:
        try:
            session.runner.tool(editor)
        except StepError:
            continue
        return editor
    message = f"aucun éditeur parmi {', '.join(update.editors)}"
    raise StepError(message)


def _installed(session: Session, editor: str, extension: Extension) -> str | None:
    """The version of an extension installed in an editor.

    Args:
        session: the command's context.
        editor: the editor.
        extension: the extension.

    Returns:
        Its version, or None when not installed.
    """
    listing = session.runner.run([editor, "--list-extensions", "--show-versions"])
    for line in listing.stdout.splitlines():
        name, _, version = line.strip().partition("@")
        if name.lower() == extension.id.lower():
            return version
    return None


def _install(session: Session, editor: str, extension: Extension, source: Path) -> None:
    """Install a .vsix if the version installed differs.

    Args:
        session: the command's context.
        editor: the editor.
        extension: the extension.
        source: the checked .vsix.
    """
    version = version_of(Asset(source.name, "", ""), extension)
    if _installed(session, editor, extension) == version:
        return
    session.runner.run([editor, "--install-extension", str(source)], show=True)


def _versioned(session: Session, path: Path) -> bool:
    """Whether svn knows a file.

    Args:
        session: the command's context.
        path: the file.

    Returns:
        True if it is versioned.
    """
    return session.svn.url(path) is not None


def _committed(
    session: Session, extension: Extension, asset: Asset, folder: Path
) -> Path:
    """Keep the .vsix in ``vsix_dir``, older ones removed, and commit them.

    Args:
        session: the command's context.
        extension: the extension.
        asset: its newest .vsix.
        folder: ``vsix_dir``.

    Returns:
        The kept .vsix.

    Raises:
        StepError: a file of the same name differs from GitHub's.
    """
    folder.mkdir(exist_ok=True)
    kept = folder / asset.name
    if not kept.is_file():
        session.github.download(asset, kept)
    elif sha256_of(kept) != asset.sha256:
        message = f"{kept.name} : différent du fichier de GitHub"
        raise StepError(message)
    pattern = file_pattern(extension)
    changed: list[Path] = []
    for old in sorted(folder.iterdir()):
        if old != kept and pattern.fullmatch(old.name):
            if _versioned(session, old):
                session.svn.call("rm", "--", str(old), show=True)
            else:
                old.unlink()
            changed.append(old)
    if not _versioned(session, folder):
        changed.append(folder)
    if not _versioned(session, kept):
        session.svn.call("add", "--parents", "--", str(kept), show=True)
        changed.append(kept)
    if changed:
        message = f"angel update : {asset.name}"
        session.svn.commit(changed, message, session.config.root)
    return kept


def _extension(session: Session, update: UpdateSection, extension: Extension) -> None:
    """Step 3, for one extension: find, check, keep, install.

    Args:
        session: the command's context.
        update: the section ``[update]``.
        extension: the extension.

    Raises:
        StepError: no release with a .vsix.
    """
    asset = latest_asset(session.github.releases(extension.github), extension)
    if asset is None:
        message = f"{extension.id} : aucune release publiée avec un .vsix"
        raise StepError(message)
    editor = _editor(session, update)
    folder = session.config.root / update.vsix_dir
    if not session.no_commit:
        _install(
            session, editor, extension, _committed(session, extension, asset, folder)
        )
        return
    kept = folder / asset.name
    if kept.is_file() and sha256_of(kept) == asset.sha256:
        _install(session, editor, extension, kept)
        return
    with tempfile.TemporaryDirectory(prefix="angel-vsix-") as temporary:
        source = Path(temporary) / asset.name
        session.github.download(asset, source)
        _install(session, editor, extension, source)


def run_update(session: Session) -> None:
    """Run the three steps; a failure does not stop the next ones.

    Args:
        session: the command's context.

    Raises:
        StepError: at least one step failed (code 1), after the summary.
    """
    update = session.config.need(session.config.update, "update")
    steps: list[tuple[str, Callable[[], None]]] = [
        ("externals", lambda: _externals(session)),
        ("outils", _tools(session, update)),
    ]
    steps += [
        (extension.id, functools.partial(_extension, session, update, extension))
        for extension in update.extensions
    ]
    failed = []
    for name, step in steps:
        try:
            step()
        except StepError as exc:
            error(f"{name} : {exc.message}")
            failed.append(name)
    if failed:
        message = f"échec : {', '.join(failed)}"
        raise StepError(message)
    session.runner.echo(colored("mise à jour terminée", "ok"))
