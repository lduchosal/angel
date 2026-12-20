# Scorecard des dépendances runtime

<!-- Généré par scripts/dep_scorecard.py depuis doc/dep-scorecard.csv — ne pas éditer. -->

Snapshot **2026-12-20T17:05Z** — 20 paquets de la fermeture d'exécution d'angel, score médian **6.1**, 3 sous 5, 3 sans scorecard, 12 avec attestation PyPI.

## Divergences

Snapshot 2026-12-20T17:05Z vs 2026-12-20T16:52Z :

- ⚠ new runtime dependency certifi==2026.11.20 — score 6.7 (github.com/certifi/python-certifi, attested: yes)
- ⚠ new runtime dependency httpcore==1.0.9 — score 4.7 (github.com/encode/httpcore, attested: no)
- ⚠ new runtime dependency httpx==0.29.0 — score 5.7 (github.com/encode/httpx, attested: no)

## État

| Paquet | Version | Score | Maintained | Code-Review | Dangerous-Workflow | Signed-Releases | Attestation | Scorecard du | Repo |
|---|---|---|---|---|---|---|---|---|---|
| pyasn1-modules | 0.4.2 | — |  |  |  |  | no |  | github.com/pyasn1/pyasn1-modules |
| starlette | 1.11.2 | — |  |  |  |  | yes |  | github.com/kludex/starlette |
| uvicorn | 0.58.0 | — |  |  |  |  | yes |  | github.com/kludex/uvicorn |
| webauthn | 3.1.0 | 3.3 | 4 | 0 | 10 | -1 | no | 2026-11-30 | github.com/duo-labs/py_webauthn |
| h11 | 0.16.0 | 4.4 | 0 | 5 | 10 | -1 | no | 2026-11-30 | github.com/python-hyper/h11 |
| httpcore | 1.0.9 | 4.7 | 0 | 7 | 10 | -1 | no | 2026-12-14 | github.com/encode/httpcore |
| cffi | 2.1.1 | 5.0 | 10 | 8 | 10 | -1 | no | 2026-11-23 | github.com/python-cffi/cffi |
| anyio | 4.16.0 | 5.4 | 10 | 6 | 10 | -1 | yes | 2026-11-30 | github.com/agronholm/anyio |
| httpx | 0.29.0 | 5.7 | 7 | 9 | 10 | -1 | no | 2026-12-14 | github.com/encode/httpx |
| jinja2 | 3.1.6 | 5.9 | 5 | 0 | 10 | 10 | yes | 2026-11-30 | github.com/pallets/jinja |
| pyasn1 | 0.6.5 | 5.9 | 4 | 1 | 10 | 0 | no | 2026-11-23 | github.com/pyasn1/pyasn1 |
| cbor2 | 6.3.0 | 6.1 | 10 | 3 | 10 | -1 | yes | 2026-11-30 | github.com/agronholm/cbor2 |
| pycparser | 3.12 | 6.2 | 10 | 1 | 10 | -1 | no | 2026-11-30 | github.com/eliben/pycparser |
| certifi | 2026.11.20 | 6.7 | 10 | 6 | 10 | -1 | yes | 2026-11-30 | github.com/certifi/python-certifi |
| pyopenssl | 26.5.1 | 6.7 | 7 | 10 | 10 | -1 | yes | 2026-11-23 | github.com/pyca/pyopenssl |
| click | 8.5.1 | 7.3 | 10 | 8 | 10 | 0 | yes | 2026-11-30 | github.com/pallets/click |
| markupsafe | 3.0.4 | 7.3 | 10 | 2 | 10 | 6 | yes | 2026-11-30 | github.com/pallets/markupsafe |
| cryptography | 51.0.1 | 8.5 | 10 | 10 | 10 | -1 | yes | 2026-11-23 | github.com/pyca/cryptography |
| idna | 3.22 | 8.7 | 10 | 3 | 10 | 8 | yes | 2026-12-17 | github.com/kjd/idna |
| typing-extensions | 4.16.0 | 8.7 | 10 | 10 | 10 | -1 | yes | 2026-11-23 | github.com/python/typing_extensions |

## Angles morts

Aucun scorecard (ni OpenSSF ni deps.dev) : rien ne mesure ces projets, à surveiller d'autant plus s'ils sont sensibles.

- pyasn1-modules 0.4.2 — github.com/pyasn1/pyasn1-modules, sans attestation PyPI
- starlette 1.11.2 — github.com/kludex/starlette, attestation PyPI
- uvicorn 0.58.0 — github.com/kludex/uvicorn, attestation PyPI
