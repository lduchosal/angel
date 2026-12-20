"""Checks of the URLs of the configuration: WebAuthn origin, Semaphore, svn."""

from urllib.parse import SplitResult, urlsplit

from angel_service.config.reader import ConfigError, Table

HTTPS_DEFAULT_PORT = 443


def _split(table: Table, name: str) -> tuple[str, SplitResult]:
    """Read a URL and refuse a query, a fragment or a password.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The URL and its parts.

    Raises:
        ConfigError: invalid URL, or with a query, fragment or password.
    """
    value = table.text(name)
    try:
        parts = urlsplit(value)
        port_ok = parts.port != 0  # parts.port lève ValueError hors de 0 à 65535
    except ValueError:
        raise ConfigError(table.key(name), "URL invalide") from None
    rejected = parts.query or parts.fragment or parts.password
    if not port_ok or not parts.hostname or rejected:
        problem = "URL invalide : hôte requis, sans requête, fragment ni mot de passe"
        raise ConfigError(table.key(name), problem)
    return value, parts


def https_url(table: Table, name: str) -> str:
    """Read an https URL (R-OPS-5: TLS always).

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The URL.

    Raises:
        ConfigError: not https.
    """
    value, parts = _split(table, name)
    if parts.scheme != "https":
        raise ConfigError(table.key(name), "URL https attendue")
    return value


def repository_url(table: Table, name: str) -> str:
    """Read the URL of a Subversion repository.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The URL.

    Raises:
        ConfigError: scheme other than svn+ssh, https or svn.
    """
    value, parts = _split(table, name)
    if parts.scheme not in {"svn+ssh", "https", "svn"}:
        raise ConfigError(table.key(name), "schéma svn+ssh, https ou svn attendu")
    return value


def origin(table: Table, name: str) -> tuple[str, str]:
    """Read the WebAuthn origin and return it with its host (R-CFG-3).

    The origin must be written as a browser serialises it, since
    ``clientDataJSON.origin`` is compared byte for byte: lowercase host,
    no default port, no path.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The origin and its host name.

    Raises:
        ConfigError: not https, with a path, or not in serialised form.
    """
    value, parts = _split(table, name)
    host = parts.hostname or ""
    port = parts.port
    expected = f"https://{host}" + (
        "" if port in {None, HTTPS_DEFAULT_PORT} else f":{port}"
    )
    if parts.scheme != "https" or parts.path or parts.username or value != expected:
        problem = f"origine https sans chemin attendue, de la forme {expected}"
        raise ConfigError(table.key(name), problem)
    return value, host
