"""Editor extensions from GitHub releases (specification-cli.md §6, R-UPD-1 to 5)."""

import dataclasses
import hashlib
import http.client
import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from angel_cli.config import Extension
from angel_cli.errors import StepError

API_HOST = "api.github.com"
MAX_BYTES = 50 * 1024 * 1024
TIMEOUT_SECONDS = 120
MAX_REDIRECTS = 5
HTTP_OK = 200
REDIRECTS = frozenset({301, 302, 303, 307, 308})
CHUNK = 64 * 1024
DIGEST = re.compile(r"sha256:([0-9a-f]{64})", re.ASCII)
USER_AGENT = "angel-cli"

Connect = Callable[[str], http.client.HTTPSConnection]


@dataclasses.dataclass(frozen=True)
class Asset:
    """The .vsix of a release."""

    name: str
    url: str
    sha256: str


def _connect(host: str) -> http.client.HTTPSConnection:
    """An HTTPS connection, certificates checked.

    Args:
        host: the host, with its port if any.

    Returns:
        The connection.
    """
    return http.client.HTTPSConnection(host, timeout=TIMEOUT_SECONDS)


class GitHub:
    """Reads releases and downloads files, over HTTPS only (R-UPD-2)."""

    def __init__(
        self, connect: Connect | None = None, token: str | None = None
    ) -> None:
        """Keep how to connect, and the token, if any.

        Args:
            connect: opens an HTTPS connection to a host.
            token: GITHUB_TOKEN, sent only to api.github.com (R-UPD-4).
        """
        self.connect = connect or _connect
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")

    def _get(self, url: str, sink: Callable[[bytes], None]) -> str | None:
        """One GET over HTTPS; the body goes to ``sink`` unless it is a redirect.

        Args:
            url: an https URL.
            sink: receives each chunk of the body.

        Returns:
            The URL a redirect leads to, or None once the body is read.

        Raises:
            StepError: not HTTPS, an HTTP error, a network error, or too large.
        """
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.netloc:
            message = "téléchargement refusé : HTTPS seulement"
            raise StepError(message)
        headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"}
        if parts.netloc == API_HOST and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        connection = self.connect(parts.netloc)
        try:
            path = parts.path + (f"?{parts.query}" if parts.query else "")
            connection.request("GET", path or "/", headers=headers)
            response = connection.getresponse()
            location = response.getheader("Location")
            if response.status in REDIRECTS and location:
                return urljoin(url, location)
            if response.status != HTTP_OK:
                message = f"téléchargement refusé : HTTP {response.status}"
                raise StepError(message)
            _read(response, sink)
        except OSError:
            message = "téléchargement impossible : réseau"
            raise StepError(message) from None
        finally:
            connection.close()
        return None

    def _open(self, url: str, sink: Callable[[bytes], None]) -> None:
        """GET a URL, following HTTPS redirects only, at most 50 MiB.

        Args:
            url: an https URL.
            sink: receives each chunk of the body.

        Raises:
            StepError: too many redirects.
        """
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            following = self._get(current, sink)
            if following is None:
                return
            current = following
        message = "téléchargement refusé : trop de redirections"
        raise StepError(message)

    def releases(self, repository: str) -> list[object]:
        """The releases of a repository, newest first.

        Args:
            repository: ``owner/name``.

        Returns:
            The releases, as GitHub gives them.

        Raises:
            StepError: unreadable answer.
        """
        chunks: list[bytes] = []
        self._open(
            f"https://{API_HOST}/repos/{repository}/releases?per_page=30", chunks.append
        )
        try:
            value = json.loads(b"".join(chunks))
        except ValueError:
            value = None
        if not isinstance(value, list):
            message = f"releases de {repository} illisibles"
            raise StepError(message)
        return value

    def download(self, asset: Asset, target: Path) -> None:
        """Download to a temporary file, check its digest, then rename (R-UPD-1).

        Args:
            asset: the file to download.
            target: where it goes.

        Raises:
            StepError: download refused, or digest different.
        """
        partial = target.with_name(f".{target.name}.partiel")
        digest = hashlib.sha256()
        try:
            with partial.open("xb") as file:

                def sink(chunk: bytes) -> None:
                    """Hash and write a chunk."""
                    digest.update(chunk)
                    file.write(chunk)

                self._open(asset.url, sink)
            if digest.hexdigest() != asset.sha256:
                message = f"{asset.name} : empreinte différente de celle de GitHub"
                raise StepError(message)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)


def _read(response: http.client.HTTPResponse, sink: Callable[[bytes], None]) -> None:
    """Read a body, refusing more than 50 MiB.

    Args:
        response: the HTTP response.
        sink: receives each chunk.

    Raises:
        StepError: larger than 50 MiB.
    """
    size = 0
    while chunk := response.read(CHUNK):
        size += len(chunk)
        if size > MAX_BYTES:
            message = "téléchargement refusé : plus de 50 Mio"
            raise StepError(message)
        sink(chunk)


def file_pattern(extension: Extension) -> re.Pattern[str]:
    r"""The name its .vsix must have (R-UPD-3).

    Args:
        extension: the extension.

    Returns:
        ``<nom>-[0-9][0-9A-Za-z.+-]*\.vsix``, exactly.
    """
    name = extension.id.split(".", 1)[1]
    return re.compile(re.escape(name) + r"-[0-9][0-9A-Za-z.+-]*\.vsix", re.ASCII)


def _published(release: object) -> bool:
    """Whether a release is published: neither a draft nor a pre-release.

    Args:
        release: a release, as GitHub gives it.

    Returns:
        True if published.
    """
    if not isinstance(release, dict):
        return False
    return not release.get("draft") and not release.get("prerelease")


def _asset(asset: object, pattern: re.Pattern[str]) -> Asset | None:
    """The file of a release, if its name is the .vsix of the extension.

    Args:
        asset: a file of a release, as GitHub gives it.
        pattern: the name it must have exactly (R-UPD-3).

    Returns:
        The file, or None for another file.

    Raises:
        StepError: the .vsix has no digest, or a malformed one (R-UPD-1).
    """
    name = asset.get("name") if isinstance(asset, dict) else None
    if not isinstance(asset, dict) or not isinstance(name, str):
        return None
    if pattern.fullmatch(name) is None:
        return None
    found = DIGEST.fullmatch(str(asset.get("digest") or ""))
    if found is None:
        message = f"{name} : empreinte absente ou illisible"
        raise StepError(message)
    url = str(asset.get("browser_download_url") or "")
    return Asset(name, url, found.group(1))


def latest_asset(releases: list[object], extension: Extension) -> Asset | None:
    """The .vsix of the newest published release that has one (R-UPD-3).

    Drafts and pre-releases are skipped; ``releases/latest`` is not used, as some
    releases have no .vsix (T-UPD-2).

    Args:
        releases: the releases, newest first.
        extension: the extension.

    Returns:
        Its file, or None if no release has one.
    """
    pattern = file_pattern(extension)
    for release in releases:
        if not _published(release):
            continue
        assets = release.get("assets") if isinstance(release, dict) else None
        for asset in assets or []:
            found = _asset(asset, pattern)
            if found is not None:
                return found
    return None


def version_of(asset: Asset, extension: Extension) -> str:
    """The version written in the name of a .vsix.

    Args:
        asset: the file.
        extension: its extension.

    Returns:
        Such as ``1.2.0``.
    """
    name = extension.id.split(".", 1)[1]
    return asset.name.removeprefix(f"{name}-").removesuffix(".vsix")


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file.

    Args:
        path: the file.

    Returns:
        Its digest, in hexadecimal.
    """
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
