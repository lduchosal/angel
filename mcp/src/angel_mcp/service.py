"""Calls to angel-service on agent.sock (R-MCP-19 to R-MCP-22, R-MCP-26)."""

import dataclasses
import json
from pathlib import Path

import httpx

MAX_ANSWER = 1024 * 1024
UNAVAILABLE = 503
TIMEOUT = 504
INTERNAL = 500
TIMEOUT_MESSAGE = (
    "pas de réponse d'angel-service : le dépôt a pu avoir lieu ; un dépôt"
    " identique renvoie la même demande tant qu'elle est en préparation"
    " ou en attente"
)
INTERNAL_MESSAGE = "erreur interne"


class ServiceError(Exception):
    """A failure of the call itself, with its code of R-MCP-20."""

    def __init__(self, *, code: str, message: str, status: int) -> None:
        """Keep the code, the message and the HTTP status for /client/v1.

        Args:
            code: service_unavailable, service_timeout or internal_error.
            message: for the agent, without token nor path (R-MCP-12).
            status: 503, 504 or 500.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def body(self) -> dict[str, object]:
        """The error in the form of the service.

        Returns:
            ``{"error": {"code", "message", "details"}}``.
        """
        return {"error": {"code": self.code, "message": self.message, "details": {}}}


@dataclasses.dataclass(frozen=True)
class Answer:
    """What the service answered: its status and its JSON object."""

    status: int
    body: dict[str, object]


class Service:
    """A client of agent.sock.

    One connection per call: a restarted service is reached again without
    restarting the MCP (R-MCP-26).
    """

    def __init__(
        self,
        socket: Path,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """Prepare the client; nothing is sent yet.

        Args:
            socket: the path of agent.sock.
            timeout: request_timeout_seconds.
            transport: replaced in tests.
        """
        self._client = httpx.AsyncClient(
            base_url="http://angel-service",
            transport=transport or httpx.AsyncHTTPTransport(uds=str(socket), retries=0),
            timeout=timeout,
            headers={"Connection": "close"},
            trust_env=False,
            follow_redirects=False,
        )

    async def call(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        body: dict[str, object] | None = None,
    ) -> Answer:
        """One call, never repeated (R-MCP-21).

        Args:
            method: GET or POST.
            path: built from checked values, never copied (R-MCP-19).
            params: the query.
            body: the JSON body of a POST.

        Returns:
            The status and the JSON object answered.

        Raises:
            ServiceError: no connection (nothing was sent), no answer in time
                (a deposit may have happened), or an answer too large or not
                a JSON object.
        """
        request = self._client.build_request(method, path, params=params, json=body)
        try:
            response = await self._client.send(request, stream=True)
        except httpx.ConnectError:
            message = "angel-service injoignable : rien n'a été déposé"
            raise ServiceError(
                code="service_unavailable", message=message, status=UNAVAILABLE
            ) from None
        except httpx.HTTPError:
            raise ServiceError(
                code="service_timeout", message=TIMEOUT_MESSAGE, status=TIMEOUT
            ) from None
        try:
            content = await _read(response)
        except httpx.HTTPError:
            raise ServiceError(
                code="service_timeout", message=TIMEOUT_MESSAGE, status=TIMEOUT
            ) from None
        finally:
            await response.aclose()
        return Answer(response.status_code, _decoded(content))

    async def close(self) -> None:
        """Close the client."""
        await self._client.aclose()


async def _read(response: httpx.Response) -> bytes:
    """The body, 1 MiB at most (R-MCP-22).

    Args:
        response: an answer being received.

    Returns:
        The bytes.

    Raises:
        ServiceError: over 1 MiB.
    """
    content = bytearray()
    async for chunk in response.aiter_bytes():
        content += chunk
        if len(content) > MAX_ANSWER:
            raise ServiceError(
                code="internal_error", message=INTERNAL_MESSAGE, status=INTERNAL
            )
    return bytes(content)


def _decoded(content: bytes) -> dict[str, object]:
    """The JSON object of an answer.

    Args:
        content: the body.

    Returns:
        The object.

    Raises:
        ServiceError: not a JSON object.
    """
    try:
        value = json.loads(content)
    except ValueError:
        raise ServiceError(
            code="internal_error", message=INTERNAL_MESSAGE, status=INTERNAL
        ) from None
    if not isinstance(value, dict):
        raise ServiceError(
            code="internal_error", message=INTERNAL_MESSAGE, status=INTERNAL
        )
    return value
