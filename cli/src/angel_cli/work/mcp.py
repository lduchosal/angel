"""The routes of angel-mcp for the CLI: whoami, requests (MCP §6)."""

import http.client
import json
from pathlib import Path
from urllib.parse import urlsplit

from angel_cli.config import McpSection

TIMEOUT_SECONDS = 10
MAX_BYTES = 1024 * 1024
HTTP_OK = 200


class UnreachableError(Exception):
    """Angel-mcp did not answer, or not as expected."""


def _token(mcp: McpSection) -> str:
    """The token of the agent, from ``mcp.token_file``.

    Args:
        mcp: the section ``[mcp]``.

    Returns:
        The token.

    Raises:
        UnreachableError: no token file, or unreadable.
    """
    if not mcp.token_file:
        raise UnreachableError
    try:
        token = Path(mcp.token_file).expanduser().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise UnreachableError from None
    if not token:
        raise UnreachableError
    return token


def get(mcp: McpSection, path: str) -> object:
    """GET a route of ``/client/v1``, on the loopback address only.

    Args:
        mcp: the section ``[mcp]``.
        path: such as ``whoami``.

    Returns:
        The JSON answer.

    Raises:
        UnreachableError: not loopback http, no token, no answer, error or bad JSON.
    """
    parts = urlsplit(mcp.url)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "::1"}:
        raise UnreachableError
    headers = {"Authorization": f"Bearer {_token(mcp)}", "Accept": "application/json"}
    connection = http.client.HTTPConnection(parts.netloc, timeout=TIMEOUT_SECONDS)
    try:
        connection.request("GET", f"/client/v1/{path}", headers=headers)
        response = connection.getresponse()
        body = response.read(MAX_BYTES + 1)
    except OSError:
        raise UnreachableError from None
    finally:
        connection.close()
    if response.status != HTTP_OK or len(body) > MAX_BYTES:
        raise UnreachableError
    try:
        return json.loads(body)
    except ValueError:
        raise UnreachableError from None


def whoami(mcp: McpSection) -> str:
    """The name of the agent, given by its token.

    Args:
        mcp: the section ``[mcp]``.

    Returns:
        The name.

    Raises:
        UnreachableError: no usable answer.
    """
    answer = get(mcp, "whoami")
    agent = answer.get("agent") if isinstance(answer, dict) else None
    if not isinstance(agent, str):
        raise UnreachableError
    return agent


def requests(mcp: McpSection) -> list[dict[str, object]]:
    """The requests of the agent.

    Args:
        mcp: the section ``[mcp]``.

    Returns:
        Their states.

    Raises:
        UnreachableError: no usable answer.
    """
    answer = get(mcp, "requests")
    items = answer.get("requests") if isinstance(answer, dict) else None
    if not isinstance(items, list):
        raise UnreachableError
    return [item for item in items if isinstance(item, dict)]
