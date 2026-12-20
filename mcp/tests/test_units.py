"""Units of angel-mcp: validator, service client, guard, tools."""

import asyncio
import io
import json
from types import SimpleNamespace

import httpx
import pytest
from mcp import types
from mcp_support import TOKENS, synchronous

from angel_mcp import schemas
from angel_mcp.config import load_config
from angel_mcp.guard import Guard
from angel_mcp.journal import Journal
from angel_mcp.service import MAX_ANSWER, Service, ServiceError
from angel_mcp.tools import Tools, _abandonable
from angel_mcp.validate import Invalid, check

# -- the validator --------------------------------------------------------------


def test_valid_arguments_pass() -> None:
    check(
        {"task": "1", "reason": "r", "template": "t", "extra_vars": {"a": [1]}},
        schemas.SEMA_RUN,
    )
    check(
        {"request_id": "0" * 8 + "-0000-0000-0000-" + "0" * 12, "wait_seconds": 50},
        schemas.STATUS,
    )


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ([], "arguments : object attendu"),
        ({"task": "1", "reason": "r"}, "template : champ obligatoire"),
        ({"task": "1", "reason": "r", "template": "t", "x": 1}, "x : champ inconnu"),
        ({"task": "1\n", "reason": "r", "template": "t"}, "task : format invalide"),
    ],
)
def test_invalid_named(value, message: str) -> None:
    with pytest.raises(Invalid) as caught:
        check(value, schemas.SEMA_RUN)
    assert str(caught.value) == message


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "string", "format": "uuid"},
        {"type": "object", "properties": []},
        "string",
    ],
)
def test_unknown_schema_is_a_program_error(schema) -> None:
    with pytest.raises(TypeError):
        check({}, schema)


# -- the service client ---------------------------------------------------------


def _service(handler) -> Service:
    return Service(None, 5, transport=httpx.MockTransport(handler))


class _Broken(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b"{"
        message = "coupé"
        raise httpx.ReadError(message)


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(200, content=b"x" * (MAX_ANSWER + 1)), "internal_error"),
        (httpx.Response(200, content=b"not json"), "internal_error"),
        (httpx.Response(200, json=[1]), "internal_error"),
        (httpx.Response(200, stream=_Broken()), "service_timeout"),
    ],
)
@synchronous
async def test_service_answers_refused(response: httpx.Response, code: str) -> None:
    service = _service(lambda _request: response)
    with pytest.raises(ServiceError) as caught:
        await service.call("GET", "/v1/health")
    await service.close()
    assert caught.value.code == code
    assert caught.value.body()["error"]["details"] == {}
    if code == "internal_error":
        assert caught.value.message == "erreur interne"


@synchronous
async def test_service_sends_no_token() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={})

    service = _service(handler)
    await service.call("POST", "/v1/requests", body={"a": 1})
    await service.close()
    (request,) = seen
    assert "authorization" not in request.headers
    assert request.headers["connection"] == "close"
    assert json.loads(request.content) == {"a": 1}


# -- the guard, as ASGI -----------------------------------------------------------


@pytest.fixture
def config(data, write):
    return load_config(write(data))


async def _through(guard: Guard, messages: list[dict]) -> tuple[list[dict], list[dict]]:
    """Send ``messages`` through the guard; give what was sent and replayed."""
    sent: list[dict] = []
    incoming = list(messages)

    async def receive() -> dict:
        if incoming:
            return incoming.pop(0)
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "path": "/client/v1/whoami",
        "headers": [
            (b"host", b"127.0.0.1:8750"),
            (b"authorization", f"Bearer {TOKENS['agent-a']}".encode()),
        ],
    }
    await guard(scope, receive, send)
    return sent, scope


@synchronous
async def test_guard_body_in_chunks_then_disconnection(config) -> None:
    replayed: list[dict] = []

    async def app(scope, receive, send) -> None:
        replayed.append(await receive())
        replayed.append(await receive())
        replayed.append(scope["state"]["agent"])

    chunks = [
        {"type": "http.request", "body": b"ab", "more_body": True},
        {"type": "http.request", "body": b"cd", "more_body": False},
    ]
    await _through(Guard(app, config, Journal(io.StringIO())), chunks)
    assert replayed == [
        {"type": "http.request", "body": b"abcd", "more_body": False},
        {"type": "http.disconnect"},
        "agent-a",
    ]


@synchronous
async def test_guard_client_gone_while_sending(config) -> None:
    bodies: list[dict] = []

    async def app(_scope, receive, _send) -> None:
        bodies.append(await receive())

    await _through(Guard(app, config, Journal(io.StringIO())), [])
    assert bodies == [{"type": "http.request", "body": b"", "more_body": False}]


@synchronous
async def test_guard_passes_lifespan(config) -> None:
    seen: list[str] = []

    async def app(scope, _receive, _send) -> None:
        seen.append(scope["type"])

    await Guard(app, config, Journal(io.StringIO()))({"type": "lifespan"}, None, None)
    assert seen == ["lifespan"]


# -- the tools, without HTTP ------------------------------------------------------


@synchronous
async def test_tool_without_http_request() -> None:
    tools = Tools(
        _service(lambda _r: httpx.Response(200, json={})), Journal(io.StringIO())
    )
    params = types.CallToolRequestParams(name="angel_cancel", arguments={})
    result = await tools.call_tool(SimpleNamespace(request=None), params)
    assert result.is_error
    assert result.structured_content["error"]["code"] == "invalid_request"


@synchronous
async def test_abandoned_wait_returns_no_answer() -> None:
    gone = asyncio.Event()
    gone.set()
    never = asyncio.Event()

    async def wait_forever():
        await never.wait()

    assert await _abandonable(wait_forever(), gone) is None
