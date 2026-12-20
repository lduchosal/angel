"""Client of the Semaphore UI API, project of [semaphore] only (§6, annex B).

TLS is always verified (R-OPS-5); no proxy or .netrc from the environment (R-OPS-4). The
token is read from its file at each call, never kept. A POST is sent once, never retried
(R-RUN-7).
"""

import json

import httpx

from angel_service.config.model import SemaphoreConfig
from angel_service.refusal import Refusal

JsonObject = dict[str, object]


class SemaphoreError(Refusal):
    """Semaphore unreachable, or an answer that is not what annex B says."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Code semaphore_error, without the URL or the token (R-API-5).

        Args:
            message: what failed.
            status: the HTTP status of the answer; None when there was none.
        """
        super().__init__(code="semaphore_error", message=message)
        self.status = status


class Semaphore:
    """The calls the service makes, in the project of the configuration."""

    def __init__(
        self, config: SemaphoreConfig, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        """Prepare the client; nothing is sent yet.

        Args:
            config: section [semaphore].
            transport: replaced by a fake Semaphore in tests.
        """
        self._config = config
        self._client = httpx.AsyncClient(
            base_url=f"{config.url}/api/project/{config.project_id}",
            timeout=config.timeout_seconds,
            trust_env=False,
            follow_redirects=False,
            transport=transport or httpx.AsyncHTTPTransport(retries=0),
        )

    def _headers(self) -> dict[str, str]:
        """The token, read from its file now.

        Returns:
            The authorization header.

        Raises:
            SemaphoreError: the file cannot be read.
        """
        try:
            token = self._config.token_file.read_text(encoding="utf-8").strip()
        except OSError:
            message = "jeton Semaphore illisible"
            raise SemaphoreError(message) from None
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    async def get(self, path: str) -> object:
        """GET a resource of the project.

        Args:
            path: such as /templates or /inventory/3.

        Returns:
            The decoded JSON.

        Raises:
            SemaphoreError: unreachable, an error status, or not JSON.
        """
        try:
            response = await self._client.get(path, headers=self._headers())
        except httpx.HTTPError as exc:
            message = f"Semaphore injoignable ({type(exc).__name__})"
            raise SemaphoreError(message) from None
        return _decoded(response)

    async def get_object(self, path: str) -> JsonObject:
        """GET a resource that must be a JSON object.

        Args:
            path: such as /templates/42.

        Returns:
            The object.

        Raises:
            SemaphoreError: anything else.
        """
        value = await self.get(path)
        if not isinstance(value, dict):
            message = "réponse de Semaphore inattendue : objet attendu"
            raise SemaphoreError(message)
        return value

    async def post(self, path: str, body: JsonObject) -> object:
        """POST once to the project; never repeated, here or by httpx (R-RUN-7).

        Args:
            path: such as /tasks.
            body: the JSON object to send.

        Returns:
            The decoded JSON of the answer.

        Raises:
            SemaphoreError: with the HTTP status of an error answer, or no
                status when the answer was lost: the task may exist.
        """
        try:
            response = await self._client.post(path, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            message = f"Semaphore injoignable ({type(exc).__name__})"
            raise SemaphoreError(message) from None
        return _decoded(response)

    async def user_id(self) -> int:
        """The account of the service, owner of the tasks it creates.

        Returns:
            Its number.

        Raises:
            SemaphoreError: unreachable, or an unexpected answer.
        """
        user = await self.get(f"{self._config.url}/api/user")
        number = user.get("id") if isinstance(user, dict) else None
        if not isinstance(number, int) or isinstance(number, bool):
            message = "réponse de Semaphore inattendue : utilisateur"
            raise SemaphoreError(message)
        return number

    async def close(self) -> None:
        """Close the connections."""
        await self._client.aclose()


def _decoded(response: httpx.Response) -> object:
    """The JSON of a successful answer.

    Args:
        response: the answer.

    Returns:
        The decoded JSON; None for an empty body.

    Raises:
        SemaphoreError: an error status, or a body that is not JSON.
    """
    if not response.is_success:
        message = f"Semaphore a répondu {response.status_code}"
        raise SemaphoreError(message, response.status_code)
    if not response.content:
        return None  # 204, as after stopping a task
    try:
        return json.loads(response.content)
    except ValueError:
        message = "réponse de Semaphore illisible"
        raise SemaphoreError(message) from None
