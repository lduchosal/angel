"""Configured FIDO2 keys and their counters (R-CFG-4, R-SIG-5 points 2 and 11)."""

import sqlite3

from angel_service.config.model import Credential, User
from angel_service.signature.assertion import b64url_encode


class Keys:
    """The keys of the configuration: the only ones accepted."""

    def __init__(self, users: tuple[User, ...]) -> None:
        """Index the keys of every user.

        Args:
            users: the configured users.
        """
        self._owners: dict[bytes, tuple[User, Credential]] = {
            credential.credential_id: (user, credential)
            for user in users
            for credential in user.credentials
        }
        self.users = {user.name: user for user in users}

    def find(self, credential_id: bytes) -> tuple[User, Credential] | None:
        """Find a key and its owner.

        Args:
            credential_id: the raw identifier of the key.

        Returns:
            Its owner and the key, or None if it is not configured.
        """
        return self._owners.get(credential_id)

    def all_ids(self) -> list[str]:
        """Identifiers of every configured key, for the login.

        Returns:
            The identifiers in base64url.
        """
        return [b64url_encode(credential_id) for credential_id in self._owners]


def stored_count(connection: sqlite3.Connection, credential: Credential) -> int:
    """Read the last counter seen for a key.

    Args:
        connection: the database.
        credential: the key.

    Returns:
        The counter, 0 for a key never used.
    """
    row = connection.execute(
        "SELECT sign_count FROM credential_counters WHERE credential_id = ?",
        (b64url_encode(credential.credential_id),),
    ).fetchone()
    return 0 if row is None else int(row[0])


def save_count(
    connection: sqlite3.Connection, credential: Credential, count: int
) -> None:
    """Record the counter of the last valid assertion.

    Args:
        connection: inside a transaction.
        credential: the key.
        count: the new counter.
    """
    connection.execute(
        "INSERT INTO credential_counters (credential_id, sign_count) VALUES (?, ?)"
        " ON CONFLICT (credential_id) DO UPDATE SET sign_count = excluded.sign_count",
        (b64url_encode(credential.credential_id), count),
    )
