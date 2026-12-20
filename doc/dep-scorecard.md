# Scorecard des dépendances runtime

<!-- Généré par scripts/dep_scorecard.py depuis doc/dep-scorecard.csv — ne pas éditer. -->

Snapshot **2026-12-20T21:00Z** — 38 paquets de la fermeture d'exécution d'angel, score médian **6.7**, 4 sous 5, 10 sans scorecard, 27 avec attestation PyPI.

## Divergences

Snapshot 2026-12-20T21:00Z vs 2026-12-20T17:05Z :

- ⚠ new runtime dependency annotated-types==0.8.0 — score 5.2 (github.com/annotated-types/annotated-types, attested: no)
- ⚠ new runtime dependency attrs==26.1.0 — score 8.4 (github.com/python-attrs/attrs, attested: yes)
- ⚠ new runtime dependency httpcore2==2.18.1 — score no scorecard (github.com/pydantic/httpx2, attested: yes)
- ⚠ new runtime dependency httpx2==2.18.1 — score no scorecard (github.com/pydantic/httpx2, attested: yes)
- ⚠ new runtime dependency jsonschema==4.26.0 — score 7.7 (github.com/python-jsonschema/jsonschema, attested: yes)
- ⚠ new runtime dependency jsonschema-specifications==2025.9.1 — score 4.9 (github.com/python-jsonschema/jsonschema-specifications, attested: yes)
- ⚠ new runtime dependency mcp==2.3.0 — score no scorecard (github.com/modelcontextprotocol/python-sdk, attested: yes)
- ⚠ new runtime dependency mcp-types==2.3.0 — score no scorecard (github.com/modelcontextprotocol/python-sdk, attested: yes)
- ⚠ new runtime dependency opentelemetry-api==1.46.2 — score 8.0 (github.com/open-telemetry/opentelemetry-python, attested: no)
- ⚠ new runtime dependency pydantic==2.14.4 — score 6.8 (github.com/pydantic/pydantic, attested: yes)
- ⚠ new runtime dependency pydantic-core==2.50.5 — score 6.8 (github.com/pydantic/pydantic, attested: no)
- ⚠ new runtime dependency pyjwt==2.15.1 — score 8.0 (github.com/jpadilla/pyjwt, attested: yes)
- ⚠ new runtime dependency python-multipart==0.0.37 — score no scorecard (github.com/kludex/python-multipart, attested: yes)
- ⚠ new runtime dependency referencing==0.37.0 — score 7.4 (github.com/python-jsonschema/referencing, attested: yes)
- ⚠ new runtime dependency rpds-py==2026.9.1 — score no scorecard (github.com/crate-py/rpds, attested: yes)
- ⚠ new runtime dependency sse-starlette==4.0.1 — score 5.6 (github.com/sysid/sse-starlette, attested: yes)
- ⚠ new runtime dependency truststore==0.10.5 — score 7.4 (github.com/sethmlarson/truststore, attested: yes)
- ⚠ new runtime dependency typing-inspection==0.4.5 — score no scorecard (github.com/pydantic/typing-inspection, attested: yes)

## État

| Paquet | Version | Score | Maintained | Code-Review | Dangerous-Workflow | Signed-Releases | Attestation | Scorecard du | Repo |
|---|---|---|---|---|---|---|---|---|---|
| httpcore2 | 2.18.1 | — |  |  |  |  | yes |  | github.com/pydantic/httpx2 |
| httpx2 | 2.18.1 | — |  |  |  |  | yes |  | github.com/pydantic/httpx2 |
| mcp | 2.3.0 | — |  |  |  |  | yes |  | github.com/modelcontextprotocol/python-sdk |
| mcp-types | 2.3.0 | — |  |  |  |  | yes |  | github.com/modelcontextprotocol/python-sdk |
| pyasn1-modules | 0.4.2 | — |  |  |  |  | no |  | github.com/pyasn1/pyasn1-modules |
| python-multipart | 0.0.37 | — |  |  |  |  | yes |  | github.com/kludex/python-multipart |
| rpds-py | 2026.9.1 | — |  |  |  |  | yes |  | github.com/crate-py/rpds |
| starlette | 1.11.2 | — |  |  |  |  | yes |  | github.com/kludex/starlette |
| typing-inspection | 0.4.5 | — |  |  |  |  | yes |  | github.com/pydantic/typing-inspection |
| uvicorn | 0.58.0 | — |  |  |  |  | yes |  | github.com/kludex/uvicorn |
| webauthn | 3.1.0 | 3.3 | 4 | 0 | 10 | -1 | no | 2026-11-30 | github.com/duo-labs/py_webauthn |
| h11 | 0.16.0 | 4.4 | 0 | 5 | 10 | -1 | no | 2026-11-30 | github.com/python-hyper/h11 |
| httpcore | 1.0.9 | 4.7 | 0 | 7 | 10 | -1 | no | 2026-12-14 | github.com/encode/httpcore |
| jsonschema-specifications | 2025.9.1 | 4.9 | 10 | 5 | 10 | 0 | yes | 2026-11-23 | github.com/python-jsonschema/jsonschema-specifications |
| cffi | 2.1.1 | 5.0 | 10 | 8 | 10 | -1 | no | 2026-11-23 | github.com/python-cffi/cffi |
| annotated-types | 0.8.0 | 5.2 | 9 | 9 | 10 | -1 | no | 2026-11-30 | github.com/annotated-types/annotated-types |
| anyio | 4.16.0 | 5.4 | 10 | 6 | 10 | -1 | yes | 2026-11-30 | github.com/agronholm/anyio |
| sse-starlette | 4.0.1 | 5.6 | 10 | 2 | 10 | -1 | yes | 2026-12-14 | github.com/sysid/sse-starlette |
| httpx | 0.29.0 | 5.7 | 7 | 9 | 10 | -1 | no | 2026-12-14 | github.com/encode/httpx |
| jinja2 | 3.1.6 | 5.9 | 5 | 0 | 10 | 10 | yes | 2026-11-30 | github.com/pallets/jinja |
| pyasn1 | 0.6.5 | 5.9 | 4 | 1 | 10 | 0 | no | 2026-11-23 | github.com/pyasn1/pyasn1 |
| cbor2 | 6.3.0 | 6.1 | 10 | 3 | 10 | -1 | yes | 2026-11-30 | github.com/agronholm/cbor2 |
| pycparser | 3.12 | 6.2 | 10 | 1 | 10 | -1 | no | 2026-11-30 | github.com/eliben/pycparser |
| certifi | 2026.11.20 | 6.7 | 10 | 6 | 10 | -1 | yes | 2026-11-30 | github.com/certifi/python-certifi |
| pyopenssl | 26.5.1 | 6.7 | 7 | 10 | 10 | -1 | yes | 2026-11-23 | github.com/pyca/pyopenssl |
| pydantic | 2.14.4 | 6.8 | 10 | 5 | 10 | -1 | yes | 2026-11-30 | github.com/pydantic/pydantic |
| pydantic-core | 2.50.5 | 6.8 | 10 | 5 | 10 | -1 | no | 2026-11-30 | github.com/pydantic/pydantic |
| click | 8.5.1 | 7.3 | 10 | 8 | 10 | 0 | yes | 2026-11-30 | github.com/pallets/click |
| markupsafe | 3.0.4 | 7.3 | 10 | 2 | 10 | 6 | yes | 2026-11-30 | github.com/pallets/markupsafe |
| referencing | 0.37.0 | 7.4 | 10 | -1 | 10 | 0 | yes | 2026-11-23 | github.com/python-jsonschema/referencing |
| truststore | 0.10.5 | 7.4 | 10 | 8 | 10 | -1 | yes | 2026-11-16 | github.com/sethmlarson/truststore |
| jsonschema | 4.26.0 | 7.7 | 10 | 0 | 10 | 0 | yes | 2026-11-23 | github.com/python-jsonschema/jsonschema |
| opentelemetry-api | 1.46.2 | 8.0 | 10 | 10 | 10 | -1 | no | 2026-12-19 | github.com/open-telemetry/opentelemetry-python |
| pyjwt | 2.15.1 | 8.0 | 10 | 5 | 10 | -1 | yes | 2026-11-30 | github.com/jpadilla/pyjwt |
| attrs | 26.1.0 | 8.4 | 10 | 2 | 10 | -1 | yes | 2026-11-23 | github.com/python-attrs/attrs |
| cryptography | 51.0.1 | 8.5 | 10 | 10 | 10 | -1 | yes | 2026-11-23 | github.com/pyca/cryptography |
| idna | 3.22 | 8.7 | 10 | 3 | 10 | 8 | yes | 2026-12-17 | github.com/kjd/idna |
| typing-extensions | 4.16.0 | 8.7 | 10 | 10 | 10 | -1 | yes | 2026-11-23 | github.com/python/typing_extensions |

## Angles morts

Aucun scorecard (ni OpenSSF ni deps.dev) : rien ne mesure ces projets, à surveiller d'autant plus s'ils sont sensibles.

- httpcore2 2.18.1 — github.com/pydantic/httpx2, attestation PyPI
- httpx2 2.18.1 — github.com/pydantic/httpx2, attestation PyPI
- mcp 2.3.0 — github.com/modelcontextprotocol/python-sdk, attestation PyPI
- mcp-types 2.3.0 — github.com/modelcontextprotocol/python-sdk, attestation PyPI
- pyasn1-modules 0.4.2 — github.com/pyasn1/pyasn1-modules, sans attestation PyPI
- python-multipart 0.0.37 — github.com/kludex/python-multipart, attestation PyPI
- rpds-py 2026.9.1 — github.com/crate-py/rpds, attestation PyPI
- starlette 1.11.2 — github.com/kludex/starlette, attestation PyPI
- typing-inspection 0.4.5 — github.com/pydantic/typing-inspection, attestation PyPI
- uvicorn 0.58.0 — github.com/kludex/uvicorn, attestation PyPI
