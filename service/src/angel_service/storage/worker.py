"""The only thread that touches SQLite (ken #1394).

Routes and background tasks are asynchronous; the storage is synchronous. Every access
goes through one thread: the event loop is never blocked by a write and its fsync, and
transactions still run one after the other, never interleaved.
"""

import asyncio
import concurrent.futures
import functools
import sqlite3
from collections.abc import Callable


class Worker:
    """The database, and the thread of its own that runs the storage in order."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """Keep the connection; the thread starts with the first call.

        Args:
            connection: the database, used only from this thread once served.
        """
        self.connection = connection
        self._pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="angel-sqlite"
        )

    async def run[**P, T](
        self, function: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> T:
        """Run ``function`` on the storage thread and wait for its result.

        Args:
            function: a synchronous function of the storage.
            args: its positional arguments.
            kwargs: its keyword arguments.

        Returns:
            What it returns; what it raises is raised here.
        """
        call = functools.partial(function, *args, **kwargs)
        return await asyncio.get_running_loop().run_in_executor(self._pool, call)

    def close(self) -> None:
        """Wait for the running call, then stop the thread."""
        self._pool.shutdown(wait=True)
