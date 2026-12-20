"""Runtime dependency closure of angel-service, angel-mcp and angel-cli.

Shared by scripts/guarddog_gate.py and scripts/dep_scorecard.py: both judge what lands
on a production host. The closure starts from the ``dependencies`` of the three
pyproject.toml files and follows the unconditional requirements of each package, at the
version installed in the venv. Dev tools are out of scope.
"""

import json
import re
import ssl
import tomllib
import urllib.parse
import urllib.request
from importlib import metadata
from pathlib import Path

import certifi
from packaging.requirements import Requirement

REPO = Path(__file__).resolve().parent.parent
PYPROJECT = REPO / "pyproject.toml"
COMPONENTS = ("service", "mcp", "cli")
FIRST_PARTY = {"angel-service", "angel-mcp", "angel-cli"}
TIMEOUT = 20
# Seuls services interrogés par les contrôles de la chaîne d'approvisionnement.
ALLOWED_HOSTS = {"api.deps.dev", "api.securityscorecards.dev"}


def canonical(name: str) -> str:
    """Normalise a distribution name (PEP 503).

    Args:
        name: the distribution name.

    Returns:
        The normalised name.
    """
    return re.sub(r"[-_.]+", "-", name).lower()


def unconditional(requirements: list[str] | None) -> list[str]:
    """Return the names of the requirements this interpreter installs.

    A marker is evaluated for Python 3.12 or later, as in production; an
    ``extra`` marker is false.

    Args:
        requirements: Requires-Dist lines.

    Returns:
        The canonical names.
    """
    names = []
    for line in requirements or []:
        requirement = Requirement(line)
        marker = requirement.marker
        if marker is None or marker.evaluate({"extra": ""}):
            names.append(canonical(requirement.name))
    return names


def declared() -> list[str]:
    """Read the runtime dependencies declared by the three components.

    Returns:
        Their canonical names.
    """
    names = []
    for component in COMPONENTS:
        text = (REPO / component / "pyproject.toml").read_text(encoding="utf-8")
        names += unconditional(tomllib.loads(text)["project"].get("dependencies"))
    return names


def runtime_closure() -> dict[str, str]:
    """Return ``{name: version}`` for every package production installs.

    Returns:
        The closure, sorted by name.

    Raises:
        SystemExit: a dependency is not installed in the venv.
    """
    closure: dict[str, str] = {}
    todo = declared()
    while todo:
        name = todo.pop()
        if name in closure or name in FIRST_PARTY:
            continue
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            message = f"{name} n'est pas installé dans le venv"
            raise SystemExit(message) from None
        closure[name] = dist.version
        todo += unconditional(dist.requires)
    return dict(sorted(closure.items()))


def get_json(url: str) -> object:
    """GET ``url`` over verified TLS (certifi's CA bundle) and decode its JSON body.

    Args:
        url: an https URL.

    Returns:
        The decoded body.

    Raises:
        ValueError: not https, or a host outside ALLOWED_HOSTS.
    """
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        message = f"URL refusée : {url}"
        raise ValueError(message)
    request = urllib.request.Request(url, headers={"User-Agent": "angel-quality-gate"})
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, timeout=TIMEOUT, context=context) as response:
        return json.load(response)


if __name__ == "__main__":
    for package, version in runtime_closure().items():
        print(f"{package}=={version}")
