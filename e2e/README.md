# Tests de bout en bout

Tests Playwright dans Chromium, avec son authentificateur virtuel
(specification-service.md §15, T-E2E-1 ; specification-extension.md §10, T-EXT-16).
Obligatoires sous Linux (R-QUA-4) ; `scripts/publish.sh --quality` les lance après
avoir téléchargé Chromium (`playwright install chromium`). Rien ne sort vers le
réseau pendant les tests.

| Fichier | Test |
|---|---|
| `test_t_e2e_1.py` | T-E2E-1 : run et fusion, du dépôt par l'agent jusqu'à `done` |
| `test_t_ext_16.py` | T-EXT-16 : l'extension dans un vrai code-server, jusqu'à « terminée » |

L'environnement est celui de `service/tests/test_e2e.py` : le service sur ses deux
sockets, angel-mcp, un faux Semaphore, et le vrai svn sur `svnserve` pour la fusion.
Devant `human.sock`, un frontal TLS joue le rôle du proxy de production (X-Real-IP).
Chromium résout `approve.example.org` vers 127.0.0.1 et accepte le certificat du test
par l'empreinte de sa clé : WebAuthn refuse une page en erreur de certificat, et
code-server réécrit les adresses `localhost` vers son propre proxy.

code-server vient de `scripts/code_server.sh` : version fixée, empreinte SHA-256
vérifiée, téléchargé une fois dans `.cache/code-server/`. Il tourne avec un `HOME`
privé, sans mot de passe, sur 127.0.0.1. L'extension est empaquetée depuis
`extension/` par `vsce`.

```sh
.venv/bin/playwright install chromium
.venv/bin/pytest -q e2e
```
