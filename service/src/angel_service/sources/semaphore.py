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

    def __init__(self, message: str) -> None:
        """Code semaphore_error, without the URL or the token (R-API-5).

        Args:
            message: what failed.
        """
        super().__init__(code="semaphore_error", message=message)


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

    async def close(self) -> None:
        """Close the connections."""
        await self._client.aclose()


def _decoded(response: httpx.Response) -> object:
    """The JSON of a successful answer.

    Args:
        response: the answer.

    Returns:
        The decoded JSON.

    Raises:
        SemaphoreError: an error status, or a body that is not JSON.
    """
    if not response.is_success:
        message = f"Semaphore a répondu {response.status_code}"
        raise SemaphoreError(message)
    try:
        return json.loads(response.content)
    except ValueError:
        message = "réponse de Semaphore illisible"
        raise SemaphoreError(message) from None
