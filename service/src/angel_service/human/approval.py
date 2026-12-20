"""Challenge, signature and refusal of a request by a human (§9.1, §9.2)."""

import datetime
import hmac
import sqlite3
import uuid

from angel_service.clock import stamp
from angel_service.config.model import ApprovalConfig, Credential
from angel_service.human.keys import Keys, save_count, stored_count
from angel_service.human.pending import Signable, leave_pending, signable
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
from angel_service.signature.challenge import approval_challenge, new_nonce
from angel_service.state import Status
from angel_service.storage import challenges
from angel_service.storage.database import transaction
from angel_service.storage.events import change_details, record
from angel_service.storage.records import NotPendingError, PayloadMismatchError
from angel_service.storage.sessions import Session

_REFUSALS = (SignatureInvalidError, NotPendingError)


class Approvals:
    """Signing and refusing, each in one transaction (R-SIG-6)."""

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

    def challenge(
        self, request_id: str, session: Session, shown: bytes, now: datetime.datetime
    ) -> dict[str, object]:
        """Give the options of navigator.credentials.get() (R-SIG-2 to R-SIG-4).

        Args:
            request_id: the request.
            session: the session of the human.
            shown: the payload_sha256 the page displays.
            now: the current time.

        Returns:
            The options, with the challenge bound to the request.

        Raises:
            PayloadMismatchError: the page shows another payload.
        """
        ttl = self._config.challenge_ttl_seconds
        nonce = new_nonce()
        with transaction(self._db):
            current = signable(self._db, request_id, now)
            if not hmac.compare_digest(shown, current.payload_sha256):
                message = "le payload affiché n'est pas celui de la demande"
                raise PayloadMismatchError(message)
            value = approval_challenge(
                uuid.UUID(request_id), current.payload_sha256, nonce
            )
            expires = stamp(now + datetime.timedelta(seconds=ttl))
            challenges.add_approval(
                self._db,
                challenges.Challenge(value, nonce, session.user, expires),
                challenges.Binding(request_id, session.user, session.token_sha256),
            )
        credentials = self._keys.users[session.user].credentials
        return {
            "challenge": b64url_encode(value),
            "rpId": self._config.rp_id,
            "timeout": ttl * 1000,
            "userVerification": "required",
            "allowCredentials": [
                {"type": "public-key", "id": b64url_encode(c.credential_id)}
                for c in credentials
            ],
        }

    def approve(
        self,
        request_id: str,
        session: Session,
        assertion: Assertion,
        now: datetime.datetime,
    ) -> None:
        """Check the signature and approve, or refuse (R-SIG-5, R-SIG-6).

        Every challenge of this request and session is consumed, even when
        the signature is refused (R-SIG-2).

        Args:
            request_id: the request.
            session: the session of the human.
            assertion: the response of the authenticator.
            now: the current time.

        Raises:
            SignatureInvalidError: points 1 to 11 of R-SIG-5.
            NotPendingError: point 12, the request is no longer signable.
        """
        try:
            received = client_challenge(assertion.client_data_json)
        except SignatureInvalidError:
            received = b""
        refusal: SignatureInvalidError | NotPendingError | None = None
        agent = None
        binding = challenges.Binding(request_id, session.user, session.token_sha256)
        with transaction(self._db):
            found = challenges.take_approval(self._db, binding, received)
            try:
                agent = self._record(found, binding, assertion, now)
            except _REFUSALS as exc:
                refusal = exc
        subject = Subject(request_id=request_id, agent=agent, user=session.user)
        if refusal is not None:
            details: dict[str, object] = {"reason": str(refusal)}
            self._journal.emit(
                Event.APPROVAL_REFUSED, subject, level=Level.WARNING, details=details
            )
            if isinstance(refusal, NotPendingError):
                raise NotPendingError(str(refusal)) from None
            raise SignatureInvalidError(str(refusal)) from None
        self._journal.emit(Event.APPROVAL_VERIFIED, subject)
        self._journal.emit(
            Event.REQUEST_STATE_CHANGED,
            subject,
            details=change_details(Status.PENDING, Status.APPROVED, None),
        )

    def reject(
        self,
        request_id: str,
        session: Session,
        comment: str | None,
        now: datetime.datetime,
    ) -> None:
        """Refuse a pending request; a session is enough (R-SES-2).

        Args:
            request_id: the request.
            session: the session of the human.
            comment: optional, 500 characters at most, checked by the caller.
            now: the current time.
        """
        details = change_details(Status.PENDING, Status.REJECTED, None)
        details["by"] = session.user
        if comment:
            details["comment"] = comment
        with transaction(self._db):
            current = signable(self._db, request_id, now)
            leave_pending(
                self._db,
                request_id,
                Status.REJECTED,
                now,
                (session.user, comment or None),
            )
            record(self._db, Event.REQUEST_STATE_CHANGED, request_id, details, now)
        subject = Subject(request_id=request_id, agent=current.agent, user=session.user)
        self._journal.emit(Event.REQUEST_STATE_CHANGED, subject, details=details)

    def _record(
        self,
        found: challenges.Challenge | None,
        binding: challenges.Binding,
        assertion: Assertion,
        now: datetime.datetime,
    ) -> str:
        """Check every point of R-SIG-5, then write the approval.

        Args:
            found: the consumed challenge equal to the received one.
            binding: the request, the human and the session.
            assertion: the response of the authenticator.
            now: the current time.

        Returns:
            The agent of the request.
        """
        credential, current, consumed = self._check(found, binding, assertion, now)
        count = verify_assertion(
            assertion,
            Expected(consumed.value, self._config.origin, self._config.rp_id),
            credential.public_key,
            stored_count(self._db, credential),
        )
        save_count(self._db, credential, count)
        self._db.execute(
            "INSERT INTO approvals (request_id, user, credential_id, public_key,"
            " authenticator_data, client_data_json, signature, nonce,"
            " payload_sha256, approved_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                binding.request_id,
                binding.user,
                assertion.credential_id,
                credential.public_key,
                assertion.authenticator_data,
                assertion.client_data_json,
                assertion.signature,
                consumed.nonce,
                current.payload_sha256,
                stamp(now),
            ),
        )
        leave_pending(
            self._db, binding.request_id, Status.APPROVED, now, (binding.user, None)
        )
        details = change_details(Status.PENDING, Status.APPROVED, None)
        details["by"] = binding.user
        record(self._db, Event.REQUEST_STATE_CHANGED, binding.request_id, details, now)
        return current.agent

    def _check(
        self,
        found: challenges.Challenge | None,
        binding: challenges.Binding,
        assertion: Assertion,
        now: datetime.datetime,
    ) -> tuple[Credential, Signable, challenges.Challenge]:
        """Points 1, 2 and 12 of R-SIG-5: challenge, key, request.

        Args:
            found: the consumed challenge equal to the received one.
            binding: the request, the human and the session.
            assertion: the response of the authenticator.
            now: the current time.

        Returns:
            The key, the request, and the challenge.

        Raises:
            SignatureInvalidError: unknown or expired challenge, key of
                another user, or a challenge of another payload.
        """
        if found is None or found.user != binding.user:
            message = "challenge inconnu, déjà utilisé ou d'une autre session"
            raise SignatureInvalidError(message)
        if found.expires_at <= stamp(now):
            message = "challenge expiré"
            raise SignatureInvalidError(message)
        owner = self._keys.find(b64url_decode(assertion.credential_id))
        if owner is None or owner[0].name != binding.user:
            message = "clé non configurée pour cet utilisateur"
            raise SignatureInvalidError(message)
        current = signable(self._db, binding.request_id, now)
        expected = approval_challenge(
            uuid.UUID(binding.request_id), current.payload_sha256, found.nonce
        )
        if not hmac.compare_digest(expected, found.value):
            message = "le challenge porte sur un autre payload"
            raise SignatureInvalidError(message)
        return owner[1], current, found
