"""Checks of configuration values that need more than a type and bounds."""

import base64
import binascii
import grp
import os
import re
import shlex
import stat
from pathlib import Path, PurePosixPath

from angel_service.config.reader import ConfigError, Table

_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")
_BASE64URL_PROBLEM = "base64url sans remplissage attendu"
_HEX = re.compile(r"(?:[0-9a-f]{2}){16,64}")
_SEGMENT = r"[A-Za-z0-9_-][A-Za-z0-9._-]{0,99}"
# Chemin relatif dans un dépôt, sans segment « . » ni « .. ».
RELATIVE_PATH = re.compile(rf"{_SEGMENT}(?:/{_SEGMENT})*")
# Ni le groupe ni les autres ne doivent avoir le moindre droit (R-CFG-2).
_GROUP_OR_OTHERS = 0o077


def absolute_path(table: Table, name: str) -> Path:
    """Read an absolute path without ``.`` or ``..`` segment.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The path.

    Raises:
        ConfigError: relative path, or with a ``.`` or ``..`` segment.
    """
    value = table.text(name)
    parts = value.split("/")
    if not value.startswith("/") or any(part in {".", ".."} for part in parts):
        raise ConfigError(table.key(name), "chemin absolu attendu, sans . ni ..")
    return Path(value)


def group_name(table: Table, name: str) -> str:
    """Read the name of a system group that exists.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The group name.

    Raises:
        ConfigError: the group does not exist.
    """
    value = table.text(name, max_length=64)
    try:
        grp.getgrnam(value)
    except KeyError:
        raise ConfigError(table.key(name), f"groupe {value!r} inconnu") from None
    return value


def secret_file(table: Table, name: str) -> Path:
    """Read the path of a secret file that only its owner can read (R-CFG-2).

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The path. The file content is not read.
    """
    path = absolute_path(table, name)
    check_secret_file(path, table.key(name))
    return path


def check_secret_file(path: Path, key: str) -> None:
    """Refuse a secret file that is missing or open to the group or others.

    Args:
        path: absolute path of the file.
        key: dotted path of the key, for the error message.

    Raises:
        ConfigError: missing, not a regular file, or mode open to others.
    """
    try:
        info = path.stat()
    except OSError as exc:
        raise ConfigError(key, f"fichier secret illisible : {exc.strerror}") from None
    if not stat.S_ISREG(info.st_mode):
        raise ConfigError(key, "le fichier secret n'est pas un fichier ordinaire")
    mode = stat.S_IMODE(info.st_mode)
    if mode & _GROUP_OR_OTHERS:
        problem = f"fichier secret accessible au groupe ou aux autres (mode {mode:04o})"
        raise ConfigError(key, problem)


def executable(table: Table, name: str) -> Path:
    """Read the absolute path of an executable file.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The path.

    Raises:
        ConfigError: missing, or not executable.
    """
    path = absolute_path(table, name)
    if not path.is_file() or not os.access(path, os.X_OK):
        raise ConfigError(table.key(name), "fichier exécutable introuvable")
    return path


def ssh_command(table: Table, name: str) -> str:
    """Read the ssh command given to svn; its ``-i`` key is a secret file.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The command, unchanged.

    Raises:
        ConfigError: unparsable, relative program, or ``-i`` without file.
    """
    value = table.text(name)
    key = table.key(name)
    try:
        words = shlex.split(value)
    except ValueError:
        raise ConfigError(key, "commande illisible") from None
    if not words or not words[0].startswith("/"):
        raise ConfigError(key, "le programme doit être un chemin absolu")
    for index, word in enumerate(words):
        if word == "-i":
            if index + 1 == len(words):
                raise ConfigError(key, "-i sans fichier de clé")
            check_secret_file(Path(words[index + 1]), key)
    return value


def base64url(table: Table, name: str) -> bytes:
    """Read non-empty base64url data, without padding.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The decoded bytes.

    Raises:
        ConfigError: not canonical base64url.
    """
    value = table.text(name, max_length=4096)
    key = table.key(name)
    if not _BASE64URL.fullmatch(value):
        raise ConfigError(key, _BASE64URL_PROBLEM)
    try:
        data = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except binascii.Error:
        raise ConfigError(key, _BASE64URL_PROBLEM) from None
    if base64.urlsafe_b64encode(data).rstrip(b"=").decode() != value:
        raise ConfigError(key, _BASE64URL_PROBLEM)
    return data


def hex_bytes(table: Table, name: str) -> bytes:
    """Read 16 to 64 bytes written in lowercase hexadecimal.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The decoded bytes.
    """
    return bytes.fromhex(table.text(name, pattern=_HEX))


def branch_prefix(table: Table, name: str) -> str:
    """Read a branch prefix such as ``branches/agent-a/``.

    Args:
        table: table holding the key.
        name: key name.

    Returns:
        The prefix, which ends with a slash.

    Raises:
        ConfigError: not a relative path ending with a slash.
    """
    value = table.text(name)
    if not value.endswith("/") or not RELATIVE_PATH.fullmatch(value[:-1]):
        problem = "chemin relatif terminé par / attendu, sans . ni .."
        raise ConfigError(table.key(name), problem)
    return value


def nested(prefix: str, other: str) -> bool:
    """Tell whether one branch prefix contains the other.

    Args:
        prefix: a branch prefix, ending with a slash.
        other: another branch prefix, ending with a slash.

    Returns:
        True when one is a prefix of the other, or both are equal.
    """
    return PurePosixPath(prefix).is_relative_to(other) or PurePosixPath(
        other
    ).is_relative_to(prefix)
