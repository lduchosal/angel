"""A table of angel.toml, read key by key (specification-cli.md R-CLI-6)."""

import re

from angel_cli.errors import UsageError

NAME = re.compile(r"[A-Za-z0-9_.-]+", re.ASCII)


class Table:
    """A TOML table whose keys are read once each, then checked for leftovers."""

    def __init__(self, value: object, name: str) -> None:
        """Keep the table.

        Args:
            value: the value read from TOML.
            name: its name, such as ``update`` or ``update.extensions[0]``.

        Raises:
            UsageError: the value is not a table.
        """
        if not isinstance(value, dict):
            message = f"{name} : table attendue"
            raise UsageError(message)
        self.values: dict[str, object] = dict(value)
        self.name = name

    def take(self, key: str, default: object) -> object:
        """Remove a key and return its value, or the default when absent."""
        return self.values.pop(key, default)

    def problem(self, key: str, expected: str) -> str:
        """The message for a key of the wrong form (R-CLI-6)."""
        return f"{self.name}.{key} : {expected}"

    def text(
        self, key: str, default: str, pattern: re.Pattern[str] | None = None
    ) -> str:
        """A string, optionally matching a pattern.

        Args:
            key: the key.
            default: its value when absent.
            pattern: the form it must have, if any.

        Returns:
            The string.

        Raises:
            UsageError: not a string, or not of the form.
        """
        value = self.take(key, default)
        if not isinstance(value, str):
            raise UsageError(self.problem(key, "texte attendu"))
        if pattern is not None and pattern.fullmatch(value) is None:
            raise UsageError(self.problem(key, f"forme attendue {pattern.pattern}"))
        return value

    def texts(self, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
        """A list of strings.

        Args:
            key: the key.
            default: its value when absent.

        Returns:
            The strings.

        Raises:
            UsageError: not a list of strings.
        """
        value = self.take(key, list(default))
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise UsageError(self.problem(key, "liste de textes attendue"))
        return tuple(value)

    def tables(self, key: str) -> list["Table"]:
        """An array of tables, possibly empty.

        Args:
            key: the key.

        Returns:
            One table per item.

        Raises:
            UsageError: not an array of tables.
        """
        value = self.take(key, [])
        if not isinstance(value, list):
            raise UsageError(self.problem(key, "liste de tables attendue"))
        return [Table(item, f"{self.name}.{key}[{i}]") for i, item in enumerate(value)]

    def done(self) -> None:
        """Refuse any key left unread.

        Raises:
            UsageError: an unknown key (R-CLI-6).
        """
        if self.values:
            message = f"{self.name}.{min(self.values)} : clé inconnue"
            raise UsageError(message)


def names(table: Table, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """A list of plain names: tools, editors, folders.

    Args:
        table: the table.
        key: the key.
        default: its value when absent.

    Returns:
        The names.

    Raises:
        UsageError: a name holds a separator or other character.
    """
    names = table.texts(key, default)
    for name in names:
        if NAME.fullmatch(name) is None or name in {".", ".."}:
            message = f"{table.name}.{key} : nom invalide {name!r}"
            raise UsageError(message)
    return names
