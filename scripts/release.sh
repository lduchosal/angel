#!/bin/sh
# Paquets d'une release (R-QUA-6, doc/release.md) : un wheel par programme, le
# .vsix de l'extension et SHA256SUMS, dans dist/. Lancé par .github/workflows/
# release.yml sur l'étiquette posée par le mainteneur ; jamais de publication ici.
#
#   ./scripts/release.sh vX.Y.Z
#
# L'étiquette est le numéro du service, que le MCP porte aussi. Le CLI et
# l'extension ont chacun le leur (R-EXT-32, specification-cli.md §2.1).

set -eu
cd "$(dirname "$0")/.." || exit 1

TAG=${1:?"usage : scripts/release.sh vX.Y.Z"}
PYTHON=${PYTHON:-python3}
OUT=dist

fail() {
    printf 'release : %s\n' "$1" >&2
    exit 1
}

version() {
    local file="$1"
    sed -n 's/^__version__ = "\(.*\)"$/\1/p' "$file"
}

SERVICE=$(version service/src/angel_service/__init__.py)
MCP=$(version mcp/src/angel_mcp/__init__.py)
[ "$TAG" = "v$SERVICE" ] || fail "étiquette $TAG, mais le service est en $SERVICE"
[ "$MCP" = "$SERVICE" ] || fail "le MCP est en $MCP, le service en $SERVICE"
printf '%s\n' "$TAG" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$' \
    || fail "étiquette $TAG : attendu vX.Y.Z"

rm -rf "$OUT"
mkdir "$OUT"
"$PYTHON" -m pip wheel --quiet --no-deps --wheel-dir "$OUT" ./service ./mcp ./cli
(cd extension && npm ci --ignore-scripts --no-fund --no-audit && npm run --silent package)

(cd "$OUT" && sha256sum -- *.whl *.vsix > SHA256SUMS)
cat "$OUT/SHA256SUMS"
