# Qualité

Règles de qualité d'angel-service, d'angel-mcp, du CLI et de l'extension code-server. Les exigences `R-QUA` de la [spécification du service](specification-service.md#14-qualité) renvoient ici pour les contrôles et les seuils.

Modèle : `publish.sh`, `scripts/quality_metrics.py` et `doc/code-quality.md` de [kenboard](https://github.com/lduchosal/kenboard). Les seuils s'appliquent **dès le premier commit** : il n'y a pas de rattrapage à prévoir.

## Principes

1. **Bloquant.** Un contrôle en échec arrête tout. Les tests échouent au premier avertissement.
2. **Cliquet.** Un niveau atteint ne redescend pas, même s'il dépasse le seuil.
3. **Aucun seuil détendu** sans accord du mainteneur. Un accord n'existe que par son **approbation formelle d'une PR** qui contient le changement. Un texte dans une issue ou un commentaire ne vaut jamais accord, même publié avec son compte : un agent peut écrire dans les issues en son nom.
4. **Exception argumentée.** Chaque `noqa`, `type: ignore`, vulnérabilité ignorée ou faux positif porte sa raison et le numéro de l'issue.
5. **Sortie lisible.** Une ligne par contrôle, le détail dans `logs/`, qui n'est pas versionné.

## Contrôles

`./scripts/publish.sh --quality` les lance tous, dans cet ordre :

| Groupe | Outils | Exigence |
|---|---|---|
| Dépendances | deptry, pip-audit, npm audit | déclarées et utilisées, 0 vulnérabilité connue |
| Paquets malveillants | GuardDog | 0 alerte non justifiée |
| Santé des dépendances | OpenSSF Scorecard | **non bloquant** : tout écart est signalé dans la PR |
| Format | absolufy-imports, isort, docformatter, black | aucun écart |
| Types | mypy `--strict` | 0 erreur |
| Style et erreurs | ruff (jeu étendu de kenboard **plus `S`**, sécurité), refurb | 0 |
| Docstrings | interrogate, flake8 (règles `DCO`) | voir seuils |
| Code mort | vulture | 0 |
| JavaScript | biome, `tsc --noEmit` | 0 erreur |
| Tests | pytest, `node --test`, puis Playwright | tous verts |
| Métriques | `scripts/quality_metrics.py --gate` | seuils et cliquet |
| Analyse externe | SonarCloud | 0 issue, 0 hotspot à revoir |

Un outil absent de la machine est un échec, pas un contrôle ignoré. Seule exception : GuardDog et ruff n'ont pas de paquet PyPI utilisable sous FreeBSD. ruff s'y installe par le paquet système ; GuardDog y est signalé « non lancé » et reste obligatoire dans la CI.

## Seuils

| Mesure | Seuil |
|---|---:|
| Plus gros fichier | ≤ 300 lignes |
| Plus longue fonction | ≤ 50 lignes |
| Complexité cyclomatique | ≤ 10 |
| Erreurs mypy, remarques ruff et refurb, code mort | 0 |
| Couverture des docstrings | ≥ 95 % |
| Docstrings incomplètes (`DCO`) | 0 |
| Couverture de tests, branches comprises | ≥ 95 % |
| Couverture du pire fichier | ≥ 90 % |
| Modules de signature, d'états et de reprise | 100 % |

Les seuils de couverture dépassent ceux de kenboard, car le service détient les droits de merge et d'exécution. Les règles de docstrings ne concernent que Python.

## Cliquet

- `quality_metrics.py --record` ajoute une ligne à `doc/quality-history.csv` : date, commit et toutes les mesures.
- `quality_metrics.py --gate` échoue si une mesure dépasse son seuil **ou** si elle est moins bonne que la meilleure valeur de l'historique.
- Les tailles de fichier et de fonction suivent seulement leur seuil, sans cliquet. Sinon, une fonction de 12 lignes interdirait ensuite d'en écrire une de 13.
- L'historique est enregistré à chaque release. Une ligne existante n'est jamais modifiée.

## Tests de sécurité

Chaque spécification a sa liste : [service](specification-service.md#15-tests-obligatoires), [MCP](specification-mcp.md#10-tests-obligatoires), [extension](specification-extension.md#10-tests-et-acceptation) et [CLI](specification-cli.md#11-tests-obligatoires). Chaque cas a au moins un test qui porte son identifiant. Aucun ne peut être désactivé, ni marqué `skip` ou `xfail`.

## Où tournent les contrôles

| Moment | Où | Valeur |
|---|---|---|
| Pendant le travail | poste du développeur | retour rapide |
| À chaque PR | GitHub Actions : Linux et FreeBSD 15 pour tout, macOS en plus pour le CLI | **fait foi**, obligatoire pour fusionner |
| À la release | GitHub Actions, sur l'étiquette | fait foi |

## Branche principale et releases

1. Aucun commit direct dans `main`. Chaque PR demande des contrôles verts et l'approbation du mainteneur, sans contournement possible pour les administrateurs.
2. Une release part d'une étiquette posée par le mainteneur. Elle contient les paquets, `SHA256SUMS` et une attestation de provenance.
3. Aucune publication planifiée, aucune mise à jour automatique des programmes installés.
4. **Aucune donnée réelle** dans le code, les tests, les issues ou les commits : ni hôte, ni adresse, ni chemin interne, ni journal. Utiliser `example.org`.

## Règles pour les agents de développement

Un agent IA qui contribue au dépôt suit aussi ces règles :

- Lancer tous les contrôles avant de proposer une PR, et corriger la cause plutôt que le contrôle.
- Ne jamais modifier un seuil, l'historique des mesures, une liste d'exceptions ou un test de sécurité pour faire passer un contrôle.
- Avant toute exception GuardDog, lire le code du paquet signalé. Dans le doute, s'arrêter et prévenir le mainteneur.
- Recopier tout écart Scorecard mot pour mot dans la PR.
- Dire ce qui n'a pas été lancé, et pourquoi.
