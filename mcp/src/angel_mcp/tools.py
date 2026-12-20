"""The calls of the five tools, relayed to angel-service (§5, R-MCP-20, R-MCP-24)."""

import asyncio
import json
import time
from collections.abc import Awaitable, Mapping
from typing import Any

from mcp import types
from mcp.server.context import ServerRequestContext
from starlette.datastructures import State

from angel_mcp import schemas
from angel_mcp.journal import Event, Journal
from angel_mcp.service import Answer, Service, ServiceError
from angel_mcp.validate import Invalid, check

FAILED = 400
RUN_FIELDS = ("template", "limit", "tags", "skip_tags", "check", "diff", "extra_vars")


def _result(body: Mapping[str, object], *, error: bool) -> types.CallToolResult:
    """A result: the object, structured and as JSON text.

    Args:
        body: the state, the log, or ``{"error": ...}``.
        error: whether it is an error (isError).

    Returns:
        The result.
    """
    text = json.dumps(body, ensure_ascii=False)
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)],
        structured_content=dict(body),
        is_error=error,
    )


def _refusal(message: str) -> types.CallToolResult:
    """An invalid_request, nothing sent to the service.

    Args:
        message: what is wrong.

    Returns:
        The result.
    """
    body = {"error": {"code": "invalid_request", "message": message, "details": {}}}
    return _result(body, error=True)


class Tools:
    """Tools/list and tools/call for one service."""

    def __init__(self, service: Service, journal: Journal) -> None:
        """Relay to ``service``.

        Args:
            service: the client of agent.sock.
            journal: where each call is written.
        """
        self._service = service
        self._journal = journal

    def list_tools(
        self, _ctx: ServerRequestContext[Any, Any], _params: object
    ) -> Awaitable[types.ListToolsResult]:
        """Tools/list: the list is ready, given as a completed future.

        Returns:
            The five tools.
        """
        listed = asyncio.get_running_loop().create_future()
        listed.set_result(types.ListToolsResult(tools=schemas.tools()))
        return listed

    async def call_tool(
        self, ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        """Tools/call: check the arguments, then relay.

        Args:
            ctx: the context; its request carries the agent (R-MCP-31).
            params: the tool and its arguments.

        Returns:
            The state or the log, or the error with its code (R-MCP-20).
        """
        start = time.monotonic()
        if ctx.request is None:
            return _refusal("transport HTTP attendu")
        state = ctx.request.state
        arguments = dict(params.arguments or {})
        result = await self._checked(params.name, arguments, state)
        body = result.structured_content or {}
        error = body.get("error") if result.is_error else None
        self._journal.emit(
            Event.CALL_FINISHED,
            agent=str(state.agent),
            tool=params.name if params.name in schemas.SPECS else None,
            request_id=_request_id(arguments, body),
            code=str(error["code"]) if isinstance(error, dict) else None,
            duration_ms=round((time.monotonic() - start) * 1000),
        )
        return result

    async def _checked(
        self, name: str, arguments: dict[str, object], state: State
    ) -> types.CallToolResult:
        """Refuse what the schema refuses, then relay.

        Args:
            name: the tool.
            arguments: its arguments.
            state: the request state, with agent and disconnected.

        Returns:
            The result.
        """
        spec = schemas.SPECS.get(name)
        if spec is None:
            return _refusal(f"outil inconnu {name[:64]!r}")
        if "agent" in arguments:
            return _refusal("agent : vient du jeton, jamais d'un paramètre")
        try:
            check(arguments, spec.schema)
        except Invalid as exc:
            return _refusal(str(exc))
        call = self._call(name, arguments, str(state.agent))
        try:
            if name == "angel_status":
                answer = await _abandonable(call, state.disconnected)
            else:
                answer = await call
        except ServiceError as exc:
            return _result(exc.body(), error=True)
        if answer is None:
            return _refusal("client déconnecté")
        return _result(answer.body, error=answer.status >= FAILED)

    def _call(
        self, name: str, arguments: dict[str, Any], agent: str
    ) -> Awaitable[Answer]:
        """The call to the service; paths built from checked values (R-MCP-19).

        Args:
            name: the tool.
            arguments: its checked arguments.
            agent: the agent of the token.

        Returns:
            The call, not started.
        """
        if name in {"sema_run", "svn_merge"}:
            return self._service.call(
                "POST", "/v1/requests", body=_deposit(name, arguments, agent)
            )
        path = f"/v1/requests/{arguments['request_id']}"
        if name == "angel_cancel":
            return self._service.call("POST", f"{path}/cancel", body={"agent": agent})
        if name == "angel_output":
            query = {"agent": agent, "offset": str(arguments.get("offset", 0))}
            return self._service.call("GET", f"{path}/output", params=query)
        query = {"agent": agent, "wait": str(arguments.get("wait_seconds", 0))}
        return self._service.call("GET", path, params=query)


def _deposit(name: str, arguments: dict[str, Any], agent: str) -> dict[str, object]:
    """The body of a deposit (§10.1 of the service).

    Args:
        name: sema_run or svn_merge.
        arguments: the checked arguments.
        agent: the agent of the token.

    Returns:
        The body.
    """
    body: dict[str, object] = {
        "agent": agent,
        "task": arguments["task"],
        "reason": arguments["reason"],
    }
    if name == "svn_merge":
        merge = {"message": arguments["message"], "merges": arguments["merges"]}
        return body | {"kind": "merge", "merge": merge}
    run = {key: arguments[key] for key in RUN_FIELDS if key in arguments}
    return body | {"kind": "run", "run": run}


async def _abandonable(
    call: Awaitable[Answer], disconnected: asyncio.Event
) -> Answer | None:
    """Abandon a wait when the client goes away (R-MCP-24).

    Args:
        call: the call to the service.
        disconnected: set when the client disconnects.

    Returns:
        The answer, or None when the client went away first.
    """
    task = asyncio.ensure_future(call)
    gone = asyncio.ensure_future(disconnected.wait())
    try:
        done, _ = await asyncio.wait({task, gone}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        gone.cancel()
        task.cancel()
    return task.result() if task in done else None


def _request_id(
    arguments: Mapping[str, object], body: Mapping[str, object]
) -> str | None:
    """The request of a call, for the journal.

    Args:
        arguments: the arguments.
        body: the answer.

    Returns:
        The identifier given or answered, if it is one.
    """
    for value in (arguments.get("request_id"), body.get("id")):
        if isinstance(value, str) and schemas.REQUEST_ID_TEXT.fullmatch(value):
            return value
    return None
