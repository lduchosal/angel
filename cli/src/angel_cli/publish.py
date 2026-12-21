"""``angel publish``: build, commit and deploy the wiki (specification-cli.md §7)."""

from pathlib import Path

from angel_cli.config import PublishSection
from angel_cli.process import colored
from angel_cli.session import Session

STEPS = (("groom",), ("sync",), ("build",))


def _committed(session: Session, publish: PublishSection) -> None:
    """Add new pages, remove missing ones, then commit only ``paths`` (R-PUB-1).

    Args:
        session: the command's context.
        publish: the section ``[publish]``.
    """
    root = session.config.root
    paths = [root / path for path in publish.paths]
    present = [str(path) for path in paths if path.exists()]
    if present:
        session.svn.call("add", "--force", "--", *present, cwd=root, show=True)
    changed: list[Path] = []
    for path in paths:
        changes = session.svn.status(path) if path.exists() else []
        for change in changes:
            if change.item == "missing":
                session.svn.call("rm", "--", change.path, cwd=root, show=True)
        changed += [path] if changes else []
    if not changed:
        session.runner.echo(colored("wiki : rien à committer", "warn"))
        return
    session.svn.commit(changed, "angel publish : wiki", root)


def run_publish(session: Session) -> None:
    """Groom, sync, build, commit, deploy; stop at the first failure (R-PUB-2).

    Args:
        session: the command's context.
    """
    publish = session.config.need(session.config.publish, "publish")
    if session.dry_run:
        for step in STEPS:
            session.runner.echo(f"à faire : ken wiki {step[0]}")
        session.runner.echo(f"à faire : commit de {', '.join(publish.paths)}")
        session.runner.echo(f"à faire : {' '.join(publish.deploy)}")
        return
    for step in STEPS:
        session.ken.wiki(*step)
    _committed(session, publish)
    session.runner.run(list(publish.deploy), cwd=session.config.root, show=True)
    session.runner.echo(colored("wiki publié", "ok"))
