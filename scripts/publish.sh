#!/bin/sh
# Contrôles qualité d'angel (doc/quality.md), sur le modèle du publish.sh de
# kenboard. Une ligne par contrôle ; le détail de chaque commande va dans
# logs/publish/ ; le premier échec arrête tout.
#
#   ./scripts/publish.sh --quality      tous les contrôles
#
# La publication d'une release (R-QUA-6) n'existe pas encore.

set -u
cd "$(dirname "$0")/.." || exit 1

QUALITY=false
for arg in "$@"; do
    case $arg in
        --quality) QUALITY=true ;;
        -h|--help)
            echo "Usage: $0 --quality"
            exit 0
            ;;
        *)
            echo "Argument inconnu : $arg" >&2
            exit 2
            ;;
    esac
done
if [ "$QUALITY" != true ]; then
    echo "La publication n'existe pas encore : utiliser --quality." >&2
    exit 2
fi

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    RED='\033[0;31m' GREEN='\033[0;32m' YELLOW='\033[1;33m' BOLD='\033[1m' NC='\033[0m'
else
    RED='' GREEN='' YELLOW='' BOLD='' NC=''
fi

PYTHON=${PYTHON:-python3.12}
VENV=.venv
BIN="$VENV/bin"
PY_SRC="service/src mcp/src cli/src"
PY_ALL="service mcp cli scripts e2e"
LOGS=logs/publish
STEPS=18
STEP=0
rm -rf "$LOGS"
mkdir -p "$LOGS"

step() {
    STEP=$((STEP + 1))
    CMD=0
    printf '%b[%2d/%d]%b %s\n' "$BOLD" "$STEP" "$STEPS" "$NC" "$1"
}
ok() { printf '      %b✓%b %s\n' "$GREEN" "$NC" "$1"; }
warn() { printf '      %b⚠%b %s\n' "$YELLOW" "$NC" "$1"; }
fail() {
    printf '      %b✗ %s%b\n' "$RED" "$1" "$NC"
    exit 1
}

# run <commande> <description> : arrêt au premier échec, fin du journal affichée.
run() {
    local command="$1"
    local description="$2"
    CMD=$((CMD + 1))
    log="$LOGS/$(printf '%02d' "$STEP")-$CMD.log"
    started=$(date +%s)
    if sh -c "$command" > "$log" 2>&1; then
        ok "$description ($(( $(date +%s) - started ))s)"
        warnings=$(grep -ciE '(^|[^a-z_])(warn|warning|deprecat)' "$log")
        [ "$warnings" -eq 0 ] || warn "$warnings ligne(s) d'avertissement : $log"
    else
        printf '      %b✗ %s : échec, journal %s%b\n' "$RED" "$description" "$log" "$NC"
        tail -25 "$log" | sed 's/^/        /'
        exit 1
    fi
}

# Empreinte des sources : un outil de mise en forme qui les modifie fait échouer
# le contrôle, car le commit vérifié n'était pas conforme.
sources_sum() {
    find $PY_ALL extension/src extension/test -type f \( -name '*.py' -o -name '*.js' \) \
        -not -path '*/node_modules/*' -exec cksum {} + | sort | cksum
}

LOCK=.publish.lock
mkdir "$LOCK" 2>/dev/null || fail "un autre publish.sh tourne déjà ici ($LOCK)"
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

printf '%bangel — contrôles qualité%b  (journaux : %s/)\n' "$BOLD" "$NC" "$LOGS"

step "Environnement Python ($PYTHON, $VENV)"
[ -x "$BIN/python" ] || run "$PYTHON -m venv $VENV" "Création du venv"
run "$BIN/pip install --disable-pip-version-check -q --upgrade pip" "Mise à jour de pip"
run "$BIN/pip install --disable-pip-version-check -q -e ./service -e ./mcp -e ./cli -r requirements-dev.txt" \
    "Installation des paquets et des outils"

step "Dépendances déclarées et utilisées (deptry)"
for package in service mcp cli; do
    run "cd $package && ../$BIN/deptry src" "deptry $package"
done

step "Vulnérabilités connues, Python (pip-audit)"
run "$BIN/pip-audit --skip-editable --progress-spinner off" "pip-audit"

step "Dépendances et vulnérabilités, JavaScript (npm ci, npm audit)"
run "cd extension && npm ci --ignore-scripts --no-fund --no-audit" "npm ci"
run "cd extension && npm audit" "npm audit"

step "Paquets malveillants (GuardDog)"
if [ "$(uname -s)" = FreeBSD ]; then
    warn "non lancé : pas de paquet GuardDog sous FreeBSD ; obligatoire dans la CI"
else
    run "$BIN/python scripts/guarddog_gate.py" "GuardDog"
fi

step "Santé des dépendances (OpenSSF Scorecard, non bloquant)"
if $BIN/python scripts/dep_scorecard.py > "$LOGS/scorecard.log" 2>&1; then
    ok "Scorecard : $(tail -1 "$LOGS/scorecard.log" | cut -c1-90)"
else
    warn "Scorecard en échec, à signaler dans la PR : $LOGS/scorecard.log"
fi
grep '^warning:' "$LOGS/scorecard.log" | while read -r line; do
    warn "$line — à recopier dans la PR"
done

step "Mise en forme (absolufy-imports, isort, docformatter, black)"
before=$(sources_sum)
run "find $PY_ALL -name '*.py' -exec $BIN/absolufy-imports {} + || true" "absolufy-imports"
run "$BIN/isort -q $PY_ALL" "isort"
# The files are listed here: docformatter stops its whole walk at the first
# folder it excludes, so a .venv inside a package hid the rest of it.
run "$BIN/docformatter --in-place \$(find $PY_ALL -name '*.py' -not -path '*/.venv/*') || [ \$? -eq 3 ]" "docformatter"
run "$BIN/black -q $PY_ALL" "black"
[ "$before" = "$(sources_sum)" ] || fail "fichiers reformatés : vérifier 'git diff', puis committer"

step "Types (mypy --strict)"
run "$BIN/mypy --strict" "mypy"

step "Style, erreurs et sécurité (ruff, refurb)"
run "$BIN/ruff check $PY_ALL" "ruff"
run "$BIN/refurb $PY_SRC scripts" "refurb"

step "Docstrings (interrogate, flake8 DCO)"
run "$BIN/interrogate -c pyproject.toml $PY_SRC" "interrogate"
run "$BIN/flake8 $PY_SRC" "flake8 DCO"

step "Code mort (vulture)"
run "$BIN/vulture" "vulture"

step "JavaScript (biome, tsc --noEmit)"
run "cd extension && npx biome check --error-on-warnings src test" "biome extension"
run "cd extension && npx biome check --error-on-warnings ../service/src/angel_service/web/static" "biome page de signature"
run "cd extension && npx tsc --noEmit -p jsconfig.json" "tsc"
[ "$before" = "$(sources_sum)" ] || fail "fichiers modifiés par les contrôles : vérifier 'git diff'"

step "Tests Python (pytest, couverture des branches)"
run "$BIN/pytest -q --cov --cov-report=xml:logs/coverage.xml" "pytest"

step "Tests JavaScript (node --test, couverture)"
run "cd extension && npm test" "node --test"

step "Tests de bout en bout (Playwright)"
if [ "$(uname -s)" = FreeBSD ]; then
    warn "non lancé : pas de Chromium de Playwright sous FreeBSD ; obligatoire sous Linux (R-QUA-4)"
else
    run "$BIN/playwright install chromium" "Chromium de Playwright"
    run "$BIN/pytest -q e2e" "Playwright"
fi

step "Exigences et tests (doc/traceability.md, §16)"
run "$BIN/python scripts/traceability.py --check" "traceability.py --check"

step "Métriques : seuils et cliquet"
run "$BIN/python scripts/quality_metrics.py --gate" "quality_metrics.py --gate"

step "Analyse externe (SonarCloud)"
warn "non lancé ici : vérifiée par le job sonarcloud de la CI, sur le commit poussé"

printf '%b✓ Tous les contrôles lancés sont passés.%b\n' "$GREEN$BOLD" "$NC"
