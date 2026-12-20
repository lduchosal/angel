"""A refusal with its code of §10.3 or §10.4, raised by a preparation."""


class Refusal(Exception):
    """The deposit cannot become a payload: its code, message and details."""

    def __init__(
        self, *, code: str, message: str, details: dict[str, object] | None = None
    ) -> None:
        """Keep the code, the message for the agent, and the details.

        Args:
            code: a code of §10.3 or §10.4.
            message: a sentence without secret, local path or trace (R-API-5).
            details: data for the agent, such as the fields that differ.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
