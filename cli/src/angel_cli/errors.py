"""Errors of the CLI and their exit codes (specification-cli.md R-CLI-14)."""


class CliError(Exception):
    """An error shown on standard error, ending the command with its code."""

    code = 1

    def __init__(self, message: str) -> None:
        """Keep the message.

        Args:
            message: shown to the user, in French.
        """
        super().__init__(message)
        self.message = message


class StepError(CliError):
    """A step failed: code 1."""

    code = 1


class UsageError(CliError):
    """Wrong usage or configuration: code 2."""

    code = 2


class Refused(CliError):
    """Refused to protect data: code 3."""

    code = 3
