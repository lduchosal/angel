"""Quality metrics of angel, with a blocking gate and a ratchet (doc/quality.md).

Usage:
    .venv/bin/python scripts/quality_metrics.py [--json] [--record] [--gate]

--gate fails when a metric is past its threshold, or worse than the best value
ever recorded in doc/quality-history.csv (ratchet). File and function sizes only
follow their threshold. --record appends one line to the history; existing lines
are never modified. Coverage comes from the last ``pytest --cov`` run: the gate
fails without it.
"""

import argparse
import ast
import csv
import datetime
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BIN = Path(sys.executable).parent
HISTORY = REPO / "doc" / "quality-history.csv"
PACKAGES = (
    REPO / "service" / "src" / "angel_service",
    REPO / "mcp" / "src" / "angel_mcp",
    REPO / "cli" / "src" / "angel_cli",
)
SOURCES = [str(p.parent.relative_to(REPO)) for p in PACKAGES]
JS_SOURCES = (REPO / "extension" / "src",)
# Modules de signature, d'états et de reprise : 100 % (doc/quality.md).
CRITICAL = (
    "*/angel_service/signature*",
    "*/angel_service/state*",
    "*/angel_service/recovery*",
)

MAX = {
    "max_file_lines": 300,
    "max_func_lines": 50,
    "c901_over_10": 0,
    "mypy_errors": 0,
    "ruff_findings": 0,
    "refurb_findings": 0,
    "vulture_findings": 0,
    "dco_findings": 0,
}
MIN = {
    "docstring_cov": 95.0,
    "test_cov": 95.0,
    "min_file_cov": 90.0,
    "critical_cov": 100.0,
}
# Tailles : seuil seulement, sans cliquet (doc/quality.md § Cliquet).
NO_RATCHET = {"max_file_lines", "max_func_lines"}
Metrics = dict[str, object]


def run(tool: str, *args: str) -> str:
    """Run a tool of the venv from the repository root.

    Args:
        tool: program name in the venv.
        *args: its arguments.

    Returns:
        Standard output and error, joined.
    """
    proc = subprocess.run(
        [str(BIN / tool), *args], cwd=REPO, capture_output=True, text=True, check=False
    )
    return proc.stdout + proc.stderr


def _lines(path: Path) -> int:
    """Count the lines of a file.

    Args:
        path: the file.

    Returns:
        Its number of lines.
    """
    return len(path.read_text(encoding="utf-8").splitlines())


def size_metrics() -> Metrics:
    """Measure files and functions with the AST.

    Returns:
        Number of files, lines, largest file and longest function.
    """
    files = sorted(f for p in PACKAGES for f in p.rglob("*.py"))
    js_files = sorted(f for p in JS_SOURCES for f in p.rglob("*.js"))
    functions = [
        (node.end_lineno or node.lineno) - node.lineno + 1
        for f in files
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]
    sizes = [_lines(f) for f in files + js_files]
    return {
        "py_files": len(files),
        "loc": sum(sizes),
        "max_file_lines": max(sizes),
        "max_func_lines": max(functions, default=0),
    }


def tool_metrics() -> Metrics:
    """Count the findings of each static analysis tool.

    Returns:
        One count per tool, and the docstring coverage.
    """
    ruff = json.loads(run("ruff", "check", *SOURCES, "--output-format", "json") or "[]")
    mypy = re.search(r"Found (\d+) error", run("mypy", "--strict", *SOURCES))
    docstrings = re.search(
        r"actual: ([\d.]+)%", run("interrogate", "-c", "pyproject.toml", *SOURCES)
    )
    return {
        "c901_over_10": sum(1 for f in ruff if f["code"] == "C901"),
        "ruff_findings": len(ruff),
        "mypy_errors": int(mypy.group(1)) if mypy else 0,
        "refurb_findings": run("refurb", *SOURCES).count("[FURB"),
        "vulture_findings": len(run("vulture").strip().splitlines()),
        "dco_findings": len(run("flake8", *SOURCES).strip().splitlines()),
        "docstring_cov": float(docstrings.group(1)) if docstrings else 0.0,
    }


def coverage_metrics() -> Metrics:
    """Read the coverage of the last test run, branches included.

    Returns:
        Total, worst file and critical modules; None when unavailable.
    """
    if not (REPO / ".coverage").exists():
        return {key: None for key in ("test_cov", "min_file_cov", "critical_cov")}
    target = REPO / "logs" / "coverage.json"
    target.parent.mkdir(exist_ok=True)
    run("coverage", "json", "-q", "-o", str(target))
    report = json.loads(target.read_text(encoding="utf-8"))
    files = {
        name: f["summary"]["percent_covered"] for name, f in report["files"].items()
    }
    critical = [
        cov
        for name, cov in files.items()
        if any(fnmatch.fnmatch(name, p) for p in CRITICAL)
    ]
    return {
        "test_cov": round(report["totals"]["percent_covered"], 2),
        "min_file_cov": round(min(files.values()), 2),
        "critical_cov": round(min(critical), 2) if critical else None,
    }


def collect() -> Metrics:
    """Collect all the metrics.

    Returns:
        The snapshot, with date and commit.
    """
    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    metrics: Metrics = {
        "date": datetime.datetime.now(datetime.UTC).date().isoformat(),
        "commit": commit,
    }
    metrics.update(size_metrics())
    metrics.update(tool_metrics())
    metrics.update(coverage_metrics())
    return metrics


def best_values(path: Path = HISTORY) -> dict[str, float]:
    """Read the best value ever recorded for each ratcheted metric.

    Args:
        path: the history file.

    Returns:
        The lowest count or the highest coverage of each metric.
    """
    best: dict[str, float] = {}
    if not path.exists():
        return best
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            for key in (*MAX, *MIN):
                raw = (row.get(key) or "").strip()
                if key in NO_RATCHET or not raw:
                    continue
                value = float(raw)
                pick = min if key in MAX else max
                best[key] = pick(best.get(key, value), value)
    return best


def evaluate(metrics: Metrics, best: dict[str, float]) -> list[str]:
    """Apply the thresholds and the ratchet.

    Args:
        metrics: the current snapshot.
        best: best recorded values.

    Returns:
        One message per failure; empty when the gate passes.
    """
    failures = []
    for key, limit in (MAX | MIN).items():
        value = metrics.get(key)
        if value is None:
            if key != "critical_cov":
                failures.append(f"{key} : mesure absente (lancer pytest --cov avant)")
            continue
        number = float(str(value))
        lower_is_better = key in MAX
        if (number > limit) if lower_is_better else (number < limit):
            failures.append(f"{key} = {value}, seuil {limit}")
        record = best.get(key)
        if record is not None and (
            (number > record) if lower_is_better else (number < record)
        ):
            failures.append(
                f"{key} = {value}, moins bon que le meilleur historique {record:g}"
            )
    return failures


def record(metrics: Metrics, path: Path = HISTORY) -> None:
    """Append the snapshot to the history, without touching existing lines.

    Args:
        metrics: the snapshot.
        path: the history file.

    Raises:
        SystemExit: the history has other columns than the snapshot.
    """
    fields = list(metrics)
    if path.exists():
        with path.open(newline="", encoding="utf-8") as handle:
            header = next(csv.reader(handle), [])
        if header != fields:
            message = f"{path.name} : colonnes différentes, ajout refusé"
            raise SystemExit(message)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        if new:
            writer.writeheader()
        writer.writerow(metrics)


def main() -> int:
    """Run the command.

    Returns:
        1 when the gate fails, else 0.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--record", action="store_true", help="ajouter à l'historique")
    parser.add_argument(
        "--gate", action="store_true", help="appliquer seuils et cliquet"
    )
    args = parser.parse_args()
    metrics = collect()
    if args.json:
        print(json.dumps(metrics, indent=2))
    else:
        for key, value in metrics.items():
            print(f"{key:<17} {'n/a' if value is None else value}")
    if args.record:
        record(metrics)
    if not args.gate:
        return 0
    failures = evaluate(metrics, best_values())
    for failure in failures:
        print(f"  ✗ {failure}")
    print(f"gate : {'ÉCHEC' if failures else 'OK'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
