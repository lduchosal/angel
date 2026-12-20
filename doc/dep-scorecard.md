# Scorecard des dépendances runtime

<!-- Généré par scripts/dep_scorecard.py depuis doc/dep-scorecard.csv — ne pas éditer. -->

Snapshot **2026-12-20T14:56Z** — 15 paquets de la fermeture d'exécution d'angel, score médian **6.2**, 1 sous 5, 2 sans scorecard, 10 avec attestation PyPI.

## Divergences

Snapshot 2026-12-20T14:56Z vs 2026-12-20T13:28Z :

- ⚠ new runtime dependency anyio==4.16.0 — score 5.4 (github.com/agronholm/anyio, attested: yes)
- ⚠ new runtime dependency cbor2==6.3.0 — score 6.1 (github.com/agronholm/cbor2, attested: yes)
- ⚠ new runtime dependency cffi==2.1.1 — score 5.0 (github.com/python-cffi/cffi, attested: no)
- ⚠ new runtime dependency cryptography==51.0.1 — score 8.5 (github.com/pyca/cryptography, attested: yes)
- ⚠ new runtime dependency idna==3.22 — score 8.7 (github.com/kjd/idna, attested: yes)
- ⚠ new runtime dependency jinja2==3.1.6 — score 5.9 (github.com/pallets/jinja, attested: yes)
- ⚠ new runtime dependency markupsafe==3.0.4 — score 7.3 (github.com/pallets/markupsafe, attested: yes)
- ⚠ new runtime dependency pyasn1==0.6.5 — score 5.9 (github.com/pyasn1/pyasn1, attested: no)
- ⚠ new runtime dependency pyasn1-modules==0.4.2 — score no scorecard (github.com/pyasn1/pyasn1-modules, attested: no)
- ⚠ new runtime dependency pycparser==3.12 — score 6.2 (github.com/eliben/pycparser, attested: no)
- ⚠ new runtime dependency pyopenssl==26.5.1 — score 6.7 (github.com/pyca/pyopenssl, attested: yes)
- ⚠ new runtime dependency starlette==1.11.2 — score no scorecard (github.com/kludex/starlette, attested: yes)
- ⚠ new runtime dependency typing-extensions==4.16.0 — score 8.7 (github.com/python/typing_extensions, attested: yes)
- ⚠ new runtime dependency webauthn==3.1.0 — score 3.3 (github.com/duo-labs/py_webauthn, attested: no)

## État

| Paquet | Version | Score | Maintained | Code-Review | Dangerous-Workflow | Signed-Releases | Attestation | Scorecard du | Repo |
|---|---|---|---|---|---|---|---|---|---|
| pyasn1-modules | 0.4.2 | — |  |  |  |  | no |  | github.com/pyasn1/pyasn1-modules |
| starlette | 1.11.2 | — |  |  |  |  | yes |  | github.com/kludex/starlette |
| webauthn | 3.1.0 | 3.3 | 4 | 0 | 10 | -1 | no | 2026-11-30 | github.com/duo-labs/py_webauthn |
| cffi | 2.1.1 | 5.0 | 10 | 8 | 10 | -1 | no | 2026-11-23 | github.com/python-cffi/cffi |
| anyio | 4.16.0 | 5.4 | 10 | 6 | 10 | -1 | yes | 2026-11-30 | github.com/agronholm/anyio |
| jinja2 | 3.1.6 | 5.9 | 5 | 0 | 10 | 10 | yes | 2026-11-30 | github.com/pallets/jinja |
| pyasn1 | 0.6.5 | 5.9 | 4 | 1 | 10 | 0 | no | 2026-11-23 | github.com/pyasn1/pyasn1 |
| cbor2 | 6.3.0 | 6.1 | 10 | 3 | 10 | -1 | yes | 2026-11-30 | github.com/agronholm/cbor2 |
| pycparser | 3.12 | 6.2 | 10 | 1 | 10 | -1 | no | 2026-11-30 | github.com/eliben/pycparser |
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
