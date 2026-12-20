"""The state directory: private to the service, or the service does not start."""

import os
import stat
from pathlib import Path


class StateDirError(Exception):
    """state_dir is missing, not a directory, or not private to the service."""


def check_state_dir(path: Path) -> None:
    """Refuse a state_dir that someone else could read or replace.

    It must be a real directory (not a symbolic link), owned by the user of
    the service, with no right for the group or others.

    Args:
        path: the configured state_dir.

    Raises:
        StateDirError: one of these conditions is not met.
    """
    try:
        info = os.lstat(path)
    except OSError as exc:
        message = f"state_dir inaccessible : {exc.strerror}"
        raise StateDirError(message) from None
    if not stat.S_ISDIR(info.st_mode):
        message = "state_dir n'est pas un dossier (lien symbolique refusé)"
        raise StateDirError(message)
    if info.st_uid != os.geteuid():
        message = f"state_dir appartient à un autre utilisateur (uid {info.st_uid})"
        raise StateDirError(message)
    if info.st_mode & 0o077:
        mode = stat.S_IMODE(info.st_mode)
        message = f"state_dir accessible au groupe ou aux autres (mode {mode:04o})"
        raise StateDirError(message)
