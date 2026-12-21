# Publier une release

Une release part d'une étiquette `vX.Y.Z` posée par le mainteneur (R-QUA-6). Rien
n'est publié autrement : pas de publication planifiée, pas de PyPI, pas de place de
marché pour l'extension.

## Contenu

| Fichier | Programme | Version |
|---|---|---|
| `angel_service-X.Y.Z-py3-none-any.whl` | `angel-service` | celle de l'étiquette |
| `angel_mcp-X.Y.Z-py3-none-any.whl` | `angel-mcp` | la même que le service |
| `angel_cli-…-py3-none-any.whl` | `angel` | la sienne |
| `angel-code-server-….vsix` | extension code-server | la sienne (R-EXT-32) |
| `SHA256SUMS` | empreintes des fichiers ci-dessus | |

Chaque wheel et le `.vsix` ont une attestation de provenance GitHub, qui relie le
fichier au workflow et au commit qui l'ont construit.

## Étapes

1. Sur `main`, les contrôles sont verts, en local et dans la CI.
2. Mettre à jour les numéros de version qui changent :
   - `service/src/angel_service/__init__.py` et `mcp/src/angel_mcp/__init__.py`, avec
     le même numéro ;
   - `cli/src/angel_cli/__init__.py` et `extension/package.json`, s'ils ont changé.
3. Enregistrer les mesures dans l'historique (doc/quality.md, « Cliquet ») :

   ```sh
   .venv/bin/python scripts/quality_metrics.py --record
   ```

4. Committer, pousser, attendre la CI verte.
5. Poser l'étiquette sur ce commit et la pousser :

   ```sh
   git tag -s v1.0.0 -m "angel 1.0.0"
   git push origin v1.0.0
   ```

Le workflow `release` refait tous les contrôles sur l'étiquette, construit les
paquets sans droit d'écriture (`scripts/release.sh`), puis un dernier job atteste
les fichiers et crée la release. Il échoue si l'étiquette ne correspond pas à la
version du service, ou si le MCP n'a pas la même.

`./scripts/release.sh vX.Y.Z` construit les mêmes paquets en local, dans `dist/`,
sans rien publier.

## Protéger les étiquettes

Seul le mainteneur doit pouvoir poser une étiquette `v*`. Dans GitHub, **Settings →
Rules → Rulesets**, créer une règle pour les étiquettes `v*` qui limite leur création,
leur modification et leur suppression au mainteneur.

## Vérifier une release

```sh
gh release download v1.0.0 --repo lduchosal/angel --dir angel-1.0.0
cd angel-1.0.0
sha256sum -c SHA256SUMS          # FreeBSD : sha256 -c SHA256SUMS
for f in *.whl *.vsix; do
    gh attestation verify "$f" --repo lduchosal/angel
done
```

L'installation est décrite dans [installation.md](installation.md).
