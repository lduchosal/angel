"""State of svn and Semaphore for /v1/health, tested once a minute at most (R-OPS-3)."""

import asyncio
import time
from collections.abc import Awaitable, Callable

from angel_service.refusal import Refusal

PERIOD = 60.0


class Probe:
    """One source, tested in the background; a reading never waits for it."""

    def __init__(
        self,
        check: Callable[[], Awaitable[object]],
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        """Test with ``check``, which raises a Refusal when the source fails.

        Args:
            check: one call to the source.
            monotonic: gives seconds, for the period.
        """
        self._check = check
        self._monotonic = monotonic
        self._started: float | None = None
        self._task: asyncio.Task[None] | None = None
        self.status = "unknown"

    def read(self) -> str:
        """The last result, and a new test if the last one is a minute old.

        Returns:
            ``ok``, ``error``, or ``unknown`` before the first result.
        """
        now = self._monotonic()
        due = self._started is None or now - self._started >= PERIOD
        if due and self._task is None:
            self._started = now
            self._task = asyncio.create_task(self._test())
        return self.status

    async def _test(self) -> None:
        """Call the source once and keep the result."""
        try:
            await self._check()
            self.status = "ok"
        except Refusal:
            self.status = "error"
        finally:
            self._task = None

    async def stop(self) -> None:
        """Stop a test still running."""
        task = self._task
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
