"""What a merge changed: svn status in XML, and the diff (§7.2)."""

import dataclasses
from urllib.parse import unquote
from xml.etree import ElementTree
from xml.parsers import expat

from angel_service.sources.svn import SvnError

# item of svn status: what the merge did to the path, as written in "files".
ACTIONS = {
    "added": "added",
    "deleted": "deleted",
    "modified": "modified",
    "replaced": "replaced",
    "normal": "property",
}
UNCHANGED = frozenset({"normal", "none"})
INDEX = b"Index: "
PROPERTIES = b"Property changes on: "
BINARY = b"Cannot display: file marked as a binary type."
PROPERTY_CHANGES = (b"Added: ", b"Modified: ", b"Deleted: ")
LAST_PART = True  # the output is parsed in one piece


@dataclasses.dataclass(frozen=True)
class Change:
    """One path the merge touched, as svn status shows it."""

    path: str
    item: str
    props: str
    copied: bool
    tree_conflicted: bool
    within_copy: bool = False

    @property
    def conflicted(self) -> bool:
        """A conflict of text, property or tree (R-MRG-5).

        Returns:
            True for any of them.
        """
        return "conflicted" in {self.item, self.props} or self.tree_conflicted


@dataclasses.dataclass
class DiffFacts:
    """What the diff says of each path: binary, and properties changed."""

    binary: set[str] = dataclasses.field(default_factory=set)
    properties: dict[str, set[str]] = dataclasses.field(default_factory=dict)


def _no_doctype(*_declaration: object) -> None:
    """Refuse a document type: no entity can then be declared, nor expanded.

    Args:
        _declaration: the name and identifiers declared.

    Raises:
        SvnError: always; svn never writes one.
    """
    message = "svn : sortie XML avec déclaration de type refusée"
    raise SvnError(message)


def parse_xml(output: bytes) -> ElementTree.Element:
    """Parse an XML output of svn, without document type nor entity.

    Args:
        output: the output.

    Returns:
        Its root.

    Raises:
        SvnError: not XML, or with a document type.
    """
    builder = ElementTree.TreeBuilder()
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    handlers = {
        "StartDoctypeDeclHandler": _no_doctype,
        "StartElementHandler": builder.start,
        "EndElementHandler": builder.end,
        "CharacterDataHandler": builder.data,
    }
    for name, handler in handlers.items():  # read by expat, not by Python
        setattr(parser, name, handler)
    try:
        parser.Parse(output, LAST_PART)
    except expat.ExpatError:
        message = "svn : sortie XML illisible"
        raise SvnError(message) from None
    return builder.close()


def parse_status(output: bytes) -> list[Change]:
    """The paths a merge touched, from ``svn status --verbose --xml``.

    Without --verbose, svn shows a folder added with its history, but not
    what it holds.

    Args:
        output: the XML output.

    Returns:
        The changed paths; unchanged and external ones are left out.

    Raises:
        SvnError: an entry without state.
    """
    changes = []
    for entry in parse_xml(output).iter("entry"):
        status = entry.find("wc-status")
        if status is None:
            message = "svn status : état absent"
            raise SvnError(message)
        item = status.get("item", "")
        copied = status.get("copied") == "true"
        within = copied and item == "normal"
        change = Change(
            path=entry.get("path", ""),
            # Inside a folder added with its history: added with it.
            item="added" if within else item,
            props=status.get("props", "none"),
            copied=copied,
            tree_conflicted=status.get("tree-conflicted") == "true",
            within_copy=within,
        )
        if change.item == "external":
            continue
        unchanged = change.item in UNCHANGED and change.props in UNCHANGED
        if unchanged and not change.tree_conflicted:
            continue
        changes.append(change)
    return changes


def check_states(changes: list[Change]) -> None:
    """Refuse a path in a state a merge without conflict does not leave.

    Args:
        changes: the paths touched, none in conflict.

    Raises:
        SvnError: a path unversioned, missing, obstructed or else.
    """
    for change in changes:
        if change.item not in ACTIONS:
            message = f"svn status : état inattendu {change.item}"
            raise SvnError(message)


def _decoded(raw: bytes) -> str:
    """A path written by svn in UTF-8 (LC_ALL=C.UTF-8).

    Args:
        raw: the bytes of the path.

    Returns:
        The path.

    Raises:
        SvnError: not UTF-8.
    """
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        message = "svn diff : chemin illisible"
        raise SvnError(message) from None


def parse_diff(diff: bytes) -> DiffFacts:
    """Binary files and changed properties, from ``svn diff``.

    Only lines that start a section are read: in a diff, the lines of a file
    or of a property value start with a space, ``+``, ``-`` or ``@``.

    Args:
        diff: the diff.

    Returns:
        The facts, by path.
    """
    facts = DiffFacts()
    index = ""
    owner: str | None = None
    for line in diff.split(b"\n"):
        if line.startswith(INDEX):
            index, owner = _decoded(line[len(INDEX) :]), None
        elif line == BINARY:
            facts.binary.add(index)
        elif line.startswith(PROPERTIES):
            owner = _decoded(line[len(PROPERTIES) :])
            facts.properties.setdefault(owner, set())
        elif owner is not None and line.startswith(PROPERTY_CHANGES):
            name = _decoded(line.split(b": ", 1)[1])
            facts.properties[owner].add(name)
    return facts


def copy_sources(output: bytes) -> dict[str, str]:
    """Where copied paths come from, from ``svn info --xml``.

    Args:
        output: the XML output, for the copied paths.

    Returns:
        ``path@revision`` relative to the repository root, by path.
    """
    sources = {}
    for entry in parse_xml(output).iter("entry"):
        root = entry.findtext("repository/root", "")
        url = entry.findtext("wc-info/copy-from-url")
        revision = entry.findtext("wc-info/copy-from-rev")
        if url is not None and revision is not None and url.startswith(root):
            sources[entry.get("path", "")] = f"{unquote(url[len(root) :])}@{revision}"
    return sources
