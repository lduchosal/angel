"""The routes of agent.sock (§10.1)."""

import asyncio
import sqlite3

from starlette.requests import Request as HttpRequest
from starlette.responses import JSONResponse, Response

from angel_service import __version__
from angel_service.agent import reading
from angel_service.agent.context import AgentSide
from angel_service.agent.deposit import read_agent, read_deposit
from angel_service.agent.state import error_body, request_state
from angel_service.codes import HTTP_STATUS
from angel_service.refusal import Refusal
from angel_service.run.output import chunk, log_text
from angel_service.state import FINAL, Status
from angel_service.storage.database import transaction
from angel_service.storage.records import Request, found
from angel_service.web.http import read_object

MAX_WAIT = 50
MAX_DIGITS = 10
CREATED = 201
ACCEPTED = 202
UNAVAILABLE = 503


def _writable(connection: sqlite3.Connection) -> None:
    """Take the write lock of the database and read it, then let go (R-OPS-3).

    Args:
        connection: the database.
    """
    with transaction(connection):
        connection.execute("SELECT count(*) FROM requests").fetchone()


def _number(request: HttpRequest, name: str, upper: int | None) -> int:
    """A whole number of the query, 0 when absent.

    Args:
        request: the request.
        name: the parameter.
        upper: its largest value, if any.

    Returns:
        The number.

    Raises:
        Refusal: not a number, negative or too large.
    """
    text = request.query_params.get(name, "0")
    if not text.isascii() or not text.isdigit() or len(text) > MAX_DIGITS:
        raise Refusal(code="invalid_request", message=f"{name} : entier attendu")
    value = int(text)
    if upper is not None and value > upper:
        raise Refusal(code="invalid_request", message=f"{name} : {upper} au plus")
    return value


class AgentRoutes:
    """Deposit, list, state, output, cancel and health."""

    def __init__(self, side: AgentSide) -> None:
        """Serve with what the routes share.

        Args:
            side: configuration, database and background work.
        """
        self.side = side

    def _state(self, request: Request, *, duplicate: bool = False) -> dict[str, object]:
        """The state of a request for its agent.

        Args:
            request: the request.
            duplicate: it answers an identical deposit.

        Returns:
            The state of §10.1.
        """
        return request_state(
            request, self.side.config.approval.origin, duplicate=duplicate
        )

    async def _visible(self, request: HttpRequest) -> Request:
        """The request of the path, if it belongs to the agent of the query.

        Args:
            request: the request.

        Returns:
            The stored request.
        """
        agent = read_agent(request.query_params.get("agent"), self.side.config)
        side = self.side
        return await side.worker.run(
            reading.visible,
            side.store,
            request.path_params["request_id"],
            agent,
            side.clock(),
        )

    async def deposit(self, request: HttpRequest) -> Response:
        """Record a deposit and wait 45 s at most for its preparation (R-REQ-5).

        Args:
            request: the request.

        Returns:
            201 if pending, 202 if still preparing, 200 for a duplicate, or
            the error of a failed preparation (R-REQ-6).
        """
        side = self.side
        new, entry = read_deposit(await read_object(request), side.config)
        deposit = await side.worker.run(side.store.create, new, side.clock())
        task = side.preparations.running(deposit.request.id)
        if task is None and not deposit.duplicate:
            task = side.preparations.start(deposit.request, entry)
        if task is not None:
            await asyncio.wait({task}, timeout=side.deposit_wait)
        current = found(await side.worker.run(side.store.get, deposit.request.id))
        return await self._deposited(current, duplicate=deposit.duplicate)

    async def _deposited(self, current: Request, *, duplicate: bool) -> Response:
        """The answer to a deposit, from the state of its request.

        Args:
            current: the request, read after the wait.
            duplicate: the deposit was identical to a request in preparation.

        Returns:
            The response of §10.1.
        """
        failure = current.error if current.status == Status.REFUSED else None
        if failure is not None and failure.code == "duplicate_pending":
            existing = str(failure.details["existing"])
            twin = found(await self.side.worker.run(self.side.store.get, existing))
            return JSONResponse(self._state(twin, duplicate=True))
        if failure is not None and failure.code in HTTP_STATUS:
            body = {"error": error_body(failure)}
            return JSONResponse(body, status_code=HTTP_STATUS[failure.code])
        if duplicate:
            return JSONResponse(self._state(current, duplicate=True))
        status = CREATED if current.status == Status.PENDING else ACCEPTED
        return JSONResponse(self._state(current), status_code=status)

    async def listing(self, request: HttpRequest) -> Response:
        """The requests of the agent (R-API-4).

        Args:
            request: the request.

        Returns:
            ``{"requests": [state, ...]}``.
        """
        side = self.side
        agent = read_agent(request.query_params.get("agent"), side.config)
        requests = await side.worker.run(
            reading.listed, side.store, side.worker.connection, agent, side.clock()
        )
        return JSONResponse({"requests": [self._state(item) for item in requests]})

    async def state(self, request: HttpRequest) -> Response:
        """The state of a request, after waiting up to ``wait`` s for a change.

        Args:
            request: the request.

        Returns:
            The state, as soon as the status changes or the wait is over.
        """
        wait = _number(request, "wait", MAX_WAIT)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait
        current = await self._visible(request)
        start = current.status
        while current.status == start and start not in FINAL:
            left = deadline - loop.time()
            if left <= 0:
                break
            await asyncio.sleep(min(left, self.side.poll_interval))
            current = await self._visible(request)
        return JSONResponse(self._state(current))

    async def output(self, request: HttpRequest) -> Response:
        """The log of the task of a run (R-API-2).

        Args:
            request: the request.

        Returns:
            ``{"text", "next_offset", "complete"}``; 409 for a merge.

        Raises:
            Refusal: a merge, whose result holds everything; Semaphore
                unreachable.
        """
        offset = _number(request, "offset", None)
        current = await self._visible(request)
        if current.kind == "merge":
            raise Refusal(code="no_output", message="un merge n'a pas de journal")
        finished = current.status in FINAL
        if current.task_id is None:
            body = {"text": "", "next_offset": offset, "complete": finished}
            return JSONResponse(body)
        semaphore = self.side.runs.context.sources.semaphore
        text = log_text(await semaphore.get(f"/tasks/{current.task_id}/output"))
        piece = chunk(text, offset)
        end = offset + len(piece)
        body = {
            "text": piece,
            "next_offset": end,
            "complete": finished and end >= len(text),
        }
        return JSONResponse(body)

    async def cancel(self, request: HttpRequest) -> Response:
        """Cancel a request in preparation or pending, for its agent only.

        Args:
            request: the request.

        Returns:
            200 with the state; 409 if neither preparing nor pending.

        Raises:
            Refusal: the body holds another field than ``agent``.
        """
        side = self.side
        body = await read_object(request)
        if set(body) - {"agent"}:
            raise Refusal(
                code="invalid_request", message="seul le champ agent est admis"
            )
        agent = read_agent(body.get("agent"), side.config)
        request_id = request.path_params["request_id"]
        current = await side.worker.run(
            reading.cancel, side.store, request_id, agent, side.clock()
        )
        task = side.preparations.running(request_id)
        if task is not None:
            task.cancel()
        return JSONResponse(self._state(current))

    async def health(self, _request: HttpRequest) -> Response:
        """The database in writing, and the last state of svn and Semaphore.

        Returns:
            200, or 503 if the database cannot be written (R-OPS-3).
        """
        body: dict[str, object] = {"status": "ok", "version": __version__}
        try:
            await self.side.worker.run(_writable, self.side.worker.connection)
            body["database"] = "ok"
        except sqlite3.Error:
            body.update(status="error", database="error")
        for name, probe in self.side.probes.items():
            body[name] = probe.read()
        status = UNAVAILABLE if body["database"] == "error" else 200
        return JSONResponse(body, status_code=status)
