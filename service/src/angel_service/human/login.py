"""Login by a configured key, then a session (§9.3)."""

import dataclasses
import datetime
import sqlite3

from angel_service.clock import stamp
from angel_service.config.model import ApprovalConfig
from angel_service.human.keys import Keys, save_count, stored_count
from angel_service.journal import Event, Journal, Level, Subject
from angel_service.signature.assertion import (
    Assertion,
    Expected,
    SignatureInvalidError,
    b64url_decode,
    b64url_encode,
    client_challenge,
    verify_assertion,
)
from angel_service.signature.challenge import login_challenge, new_nonce
from angel_service.storage import challenges
from angel_service.storage.database import transaction
from angel_service.storage.sessions import open_session


@dataclasses.dataclass(frozen=True)
class LoggedIn:
    """A successful login: the human and the value of the session cookie."""

    user: str
    token: str


class Logins:
    """Login challenges are bound to the client address (R-SES-7)."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        journal: Journal,
        approval: ApprovalConfig,
        keys: Keys,
    ) -> None:
        """Use the database, the journal and the configured keys.

        Args:
            connection: from open_database.
            journal: where events are written.
            approval: section [approval].
            keys: the configured keys.
        """
        self._db = connection
        self._journal = journal
        self._config = approval
        self._keys = keys

    def options(self, client_address: str, now: datetime.datetime) -> dict[str, object]:
        """Give the options of navigator.credentials.get() for a login.

        Args:
            client_address: from X-Real-IP.
            now: the current time.

        Returns:
            The options; every configured key is allowed.
        """
        ttl = self._config.challenge_ttl_seconds
        nonce = new_nonce()
        value = login_challenge(nonce)
        with transaction(self._db):
            challenges.purge(self._db, now)
            challenges.add_login(
                self._db,
                value,
                nonce,
                client_address,
                now + datetime.timedelta(seconds=ttl),
            )
        return {
            "challenge": b64url_encode(value),
            "rpId": self._config.rp_id,
            "timeout": ttl * 1000,
            "userVerification": "required",
            "allowCredentials": [
                {"type": "public-key", "id": credential_id}
                for credential_id in self._keys.all_ids()
            ],
        }

    def login(
        self, client_address: str, assertion: Assertion, now: datetime.datetime
    ) -> LoggedIn:
        """Check a login assertion and open a session.

        Args:
            client_address: from X-Real-IP.
            assertion: the response of the authenticator.
            now: the current time.

        Returns:
            The human and the cookie value.

        Raises:
            SignatureInvalidError: unknown or expired challenge, unknown key,
                or an assertion refused by verify_assertion.
        """
        try:
            received = client_challenge(assertion.client_data_json)
        except SignatureInvalidError:
            received = b""
        refusal: SignatureInvalidError | None = None
        result = None
        with transaction(self._db):
            found = challenges.take_login(self._db, client_address, received)
            try:
                result = self._check(found, assertion, now)
            except SignatureInvalidError as exc:
                refusal = exc
        if result is None:
            details: dict[str, object] = {
                "reason": str(refusal),
                "client_address": client_address,
            }
            self._journal.emit(Event.LOGIN_FAILED, level=Level.WARNING, details=details)
            raise refusal or SignatureInvalidError("connexion refusée")
        self._journal.emit(Event.LOGIN_SUCCEEDED, Subject(user=result.user))
        return result

    def _check(
        self,
        found: challenges.Challenge | None,
        assertion: Assertion,
        now: datetime.datetime,
    ) -> LoggedIn:
        """Check the challenge and the key, then open the session.

        Args:
            found: the consumed login challenge equal to the received one.
            assertion: the response of the authenticator.
            now: the current time.

        Returns:
            The human and the cookie value.

        Raises:
            SignatureInvalidError: unknown or expired challenge, unknown key.
        """
        if found is None:
            message = "challenge de connexion inconnu ou déjà utilisé"
            raise SignatureInvalidError(message)
        if found.expires_at <= stamp(now):
            message = "challenge de connexion expiré"
            raise SignatureInvalidError(message)
        owner = self._keys.find(b64url_decode(assertion.credential_id))
        if owner is None:
            message = "clé non configurée"
            raise SignatureInvalidError(message)
        user, credential = owner
        count = verify_assertion(
            assertion,
            Expected(found.challenge, self._config.origin, self._config.rp_id),
            credential.public_key,
            stored_count(self._db, credential),
        )
        save_count(self._db, credential, count)
        ttl = datetime.timedelta(seconds=self._config.session_ttl_seconds)
        return LoggedIn(user.name, open_session(self._db, user.name, now, ttl))
