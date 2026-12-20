"""Strict reading of a TOML table: every error names its key (R-CFG-1)."""

import re

# Caractères de contrôle C0 et C1, et DEL : refusés dans toute chaîne de la
# configuration. Un nom contenant un saut de ligne pourrait par exemple
# ajouter une ligne au message d'un commit.
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
DEFAULT_MAX_LENGTH = 1000


class ConfigError(Exception):
    """Invalid configuration.

    The message starts with the faulty key.
    """

    def __init__(self, key: str, problem: str) -> None:
        """Build the error from the dotted key and the problem found.

        Args:
            key: dotted path of the key, for example ``approval.origin``.
            problem: what is wrong with it, in French.
        """
        super().__init__(f"{key} : {problem}")
        self.key = key


class Table:
    """One TOML table, read key by key; unread keys are refused by finish()."""

    def __init__(self, data: object, path: str) -> None:
        """Wrap a parsed TOML value that must be a table.

        Args:
            data: the parsed value.
            path: dotted path of the table, empty for the document root.

        Raises:
            ConfigError: the value is not a table.
        """
        if not isinstance(data, dict):
            raise ConfigError(path or "(racine)", "table attendue")
        self._data: dict[str, object] = data
        self._path = path
        self._seen: set[str] = set()

    def key(self, name: str) -> str:
        """Return the dotted path of a key of this table.

        Args:
            name: key name.

        Returns:
            The dotted path, used in error messages.
        """
        return f"{self._path}.{name}" if self._path else name

    def raw(self, name: str) -> object:
        """Return a required value and mark the key as read.

        Args:
            name: key name.

        Returns:
            The parsed TOML value.

        Raises:
            ConfigError: the key is missing.
        """
        self._seen.add(name)
        if name not in self._data:
            raise ConfigError(self.key(name), "clé manquante")
        return self._data[name]

    def text(
        self,
        name: str,
        pattern: re.Pattern[str] | None = None,
        max_length: int = DEFAULT_MAX_LENGTH,
    ) -> str:
        """Read a non-empty string without control characters.

        Args:
            name: key name.
            pattern: regular expression the whole value must match.
            max_length: maximum number of characters.

        Returns:
            The string.
        """
        return check_text(self.raw(name), self.key(name), pattern, max_length)

    def integer(self, name: str, low: int, high: int) -> int:
        """Read an integer between two inclusive bounds.

        Args:
            name: key name.
            low: smallest accepted value.
            high: largest accepted value.

        Returns:
            The integer.

        Raises:
            ConfigError: not an integer, or out of bounds.
        """
        value = self.raw(name)
        if not isinstance(value, int) or isinstance(value, bool):
            raise ConfigError(self.key(name), "entier attendu")
        if not low <= value <= high:
            raise ConfigError(self.key(name), f"doit être entre {low} et {high}")
        return value

    def boolean(self, name: str) -> bool:
        """Read a boolean.

        Args:
            name: key name.

        Returns:
            The boolean.

        Raises:
            ConfigError: not a boolean.
        """
        value = self.raw(name)
        if not isinstance(value, bool):
            raise ConfigError(self.key(name), "booléen attendu")
        return value

    def texts(self, name: str, max_length: int = DEFAULT_MAX_LENGTH) -> list[str]:
        """Read a list of strings, possibly empty.

        Args:
            name: key name.
            max_length: maximum number of characters of each string.

        Returns:
            The strings, in their order.

        Raises:
            ConfigError: not a list, or an invalid element.
        """
        value = self.raw(name)
        if not isinstance(value, list):
            raise ConfigError(self.key(name), "liste attendue")
        return [
            check_text(item, f"{self.key(name)}[{index}]", None, max_length)
            for index, item in enumerate(value)
        ]

    def table(self, name: str) -> "Table":
        """Read a sub-table.

        Args:
            name: key name.

        Returns:
            The sub-table.
        """
        return Table(self.raw(name), self.key(name))

    def tables(self, name: str) -> list["Table"]:
        """Read an array of tables, possibly empty.

        Args:
            name: key name.

        Returns:
            One Table per element, in their order.

        Raises:
            ConfigError: not an array of tables.
        """
        value = self.raw(name)
        if not isinstance(value, list):
            raise ConfigError(self.key(name), "tableau de tables attendu")
        return [Table(item, f"{self.key(name)}[{i}]") for i, item in enumerate(value)]

    def finish(self) -> None:
        """Refuse the keys that were never read.

        Raises:
            ConfigError: the table contains an unknown key.
        """
        unknown = sorted(set(self._data) - self._seen)
        if unknown:
            raise ConfigError(self.key(unknown[0]), "clé inconnue")


def check_text(
    value: object, key: str, pattern: re.Pattern[str] | None, max_length: int
) -> str:
    """Check a configuration string.

    Args:
        value: the parsed TOML value.
        key: dotted path of the key, for the error message.
        pattern: regular expression the whole value must match, if any.
        max_length: maximum number of characters.

    Returns:
        The string.

    Raises:
        ConfigError: not a string, empty, too long, with a control character,
            or not matching the pattern.
    """
    if not isinstance(value, str):
        raise ConfigError(key, "chaîne attendue")
    if not value:
        raise ConfigError(key, "chaîne vide")
    if len(value) > max_length:
        raise ConfigError(key, f"plus de {max_length} caractères")
    if _CONTROL.search(value):
        raise ConfigError(key, "caractère de contrôle interdit")
    if pattern is not None and not pattern.fullmatch(value):
        raise ConfigError(key, f"format invalide, attendu {pattern.pattern}")
    return value
