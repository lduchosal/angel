"""Each requirement R- of the specifications, and its tests (§16).

A Python test names the requirements it checks in its name (``test_r_mrg_9_...``,
``test_r_sig_5_9_...`` for two) or in its docstring (``R-MRG-9``). The module
docstring of a test file names those that all its tests check together. A test
of the extension names them in its title (``test("T-EXT-9, R-EXT-24 : ...")``).

Usage: .venv/bin/python scripts/traceability.py [--check]
    Fails when a requirement has no test.
    --check fails too when doc/traceability.md is not what this script writes.
"""

import argparse
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPECIFICATIONS = (
    "doc/specification-service.md",
    "doc/specification-mcp.md",
    "doc/specification-extension.md",
    "doc/specification-cli.md",
)
TESTS = ("service/tests", "mcp/tests", "cli/tests")
JS_TESTS = "extension/test"
JS_TITLE = re.compile(r"""\btest\(\s*(["`])((?:(?!\1).)*)\1""", re.ASCII | re.DOTALL)
TABLE = ROOT / "doc" / "traceability.md"
DEFINED = re.compile(r"\*\*(R-[A-Z]+-\d+)\b", re.ASCII)
NAMED = re.compile(r"R-[A-Z]+-\d+", re.ASCII)
IN_NAME = re.compile(r"(?:^|_)r_([a-z]+)((?:_\d+)+)", re.ASCII)
SHOWN = 4
# Requirements that no test can check, and how they are checked instead.
OTHERWISE = {
    "R-CFG-6": "droits svn de l'installation : doc/installation.md",
    "R-QUA-2": "règle de travail : doc/quality.md, revue du mainteneur",
    "R-RUN-16": "limite connue, sans comportement à tester",
}
HEADER = """# Exigences et tests

Généré par `scripts/traceability.py` : ne pas modifier à la main.

Chaque exigence `R-` des spécifications du service, du MCP, de l'extension et du CLI, et les
tests qui la vérifient. Un test la nomme dans son nom, dans sa docstring ou, pour
l'extension, dans son titre. Une exigence
qu'aucun test ne peut vérifier dit comment elle l'est, en italique.

| Exigence | Tests |
|---|---|
"""


def _key(requirement: str) -> tuple[str, int]:
    """Sort R-MRG-2 before R-MRG-10.

    Args:
        requirement: such as R-MRG-10.

    Returns:
        Its area and number.
    """
    area, number = requirement[2:].rsplit("-", 1)
    return area, int(number)


def requirements() -> list[str]:
    """Every requirement the specifications define, in their order of areas.

    Returns:
        The identifiers.
    """
    found: set[str] = set()
    for name in SPECIFICATIONS:
        found |= set(DEFINED.findall((ROOT / name).read_text(encoding="utf-8")))
    return sorted(found, key=_key)


def _from_name(name: str) -> set[str]:
    """The requirements a test names in its name.

    Args:
        name: such as test_r_sig_5_9_algorithm.

    Returns:
        Such as {R-SIG-5, R-SIG-9}.
    """
    named = set()
    for area, numbers in IN_NAME.findall(name):
        named |= {f"R-{area.upper()}-{n}" for n in numbers.strip("_").split("_")}
    return named


def _named_by(path: Path) -> dict[str, set[str]]:
    """The requirements each test of a file names, the file docstring included.

    Args:
        path: a test file.

    Returns:
        The requirements, by ``file::test``; the file alone for its docstring.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    where = path.relative_to(ROOT).as_posix()
    named = {where: set(NAMED.findall(ast.get_docstring(tree) or ""))}
    functions = (
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    )
    for node in functions:
        if node.name.startswith("test_"):
            found = set(NAMED.findall(ast.get_docstring(node) or ""))
            named[f"{where}::{node.name}"] = found | _from_name(node.name)
    return named


def _js_named() -> dict[str, set[str]]:
    """The requirements each test of the extension names in its title.

    Returns:
        The requirements, by ``file « title »``.
    """
    named: dict[str, set[str]] = {}
    for path in sorted((ROOT / JS_TESTS).glob("*.test.js")):
        where = path.relative_to(ROOT).as_posix()
        for _, title in JS_TITLE.findall(path.read_text(encoding="utf-8")):
            test = f"{where} « {title.split(' : ')[0]} »"
            named[test] = named.get(test, set()) | set(NAMED.findall(title))
    return named


def references() -> dict[str, set[str]]:
    """The tests of each requirement, as ``file::test``.

    Returns:
        The tests, by requirement.
    """
    tests: dict[str, set[str]] = defaultdict(set)
    for test, named in _js_named().items():
        for requirement in named:
            tests[requirement].add(test)
    for folder in TESTS:
        for path in sorted((ROOT / folder).glob("test_*.py")):
            for test, named in _named_by(path).items():
                for requirement in named:
                    tests[requirement].add(test)
    return tests


def table() -> tuple[str, list[str]]:
    """The table, and the requirements without test.

    Returns:
        The Markdown, and the identifiers no test names.
    """
    tests = references()
    lines, missing = [], []
    for requirement in requirements():
        found = sorted(tests.get(requirement, ()))
        if requirement in OTHERWISE:
            lines.append(f"| {requirement} | *{OTHERWISE[requirement]}* |")
            continue
        if not found:
            missing.append(requirement)
        shown = ", ".join(f"`{test}`" for test in found[:SHOWN])
        more = f" et {len(found) - SHOWN} autre(s)" if len(found) > SHOWN else ""
        lines.append(f"| {requirement} | {shown or '**aucun**'}{more} |")
    return HEADER + "\n".join(lines) + "\n", missing


def main() -> int:
    """Write the table, or check it.

    Returns:
        0, or 1 when a requirement has no test, or when --check finds the table
        stale.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare only")
    check = parser.parse_args().check
    text, missing = table()
    if missing:
        print(f"sans test : {' '.join(missing)}")
        return 1
    if check:
        current = TABLE.read_text(encoding="utf-8") if TABLE.exists() else ""
        if current != text:
            print("doc/traceability.md n'est pas à jour : relancer le script")
            return 1
        return 0
    TABLE.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
