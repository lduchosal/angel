"""One process per state_dir (R-ARC-4)."""

import fcntl
import os
from pathlib import Path

LOCK_NAME = "angel.lock"


class LockHeldError(Exception):
    """Another process holds the lock of state_dir."""


class StateLock:
    """Exclusive lock on state_dir, held until released or the process ends."""

    def __init__(self, state_dir: Path) -> None:
        """Take the lock.

        Args:
            state_dir: the configured state directory.

        Raises:
            LockHeldError: another process holds it.
        """
        flags = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC
        self._descriptor = os.open(state_dir / LOCK_NAME, flags, 0o600)
        try:
            fcntl.flock(self._descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(self._descriptor)
            message = f"{state_dir} est déjà utilisé par un autre processus"
            raise LockHeldError(message) from None

    def release(self) -> None:
        """Release the lock."""
        os.close(self._descriptor)
