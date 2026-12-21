# Spécification du CLI angel

Version 1.0-rc3, 20 décembre 2026. Destiné au développeur. Complète la [spécification d'angel-service](specification-service.md), dont elle reprend le vocabulaire et les conventions (**DOIT**, identifiants `R-`, questions dans une issue avant de coder).

## 1. But

`angel` est la commande locale des agents et des opérateurs, dans un **méta-dépôt** : un dépôt svn qui réunit plusieurs dépôts par `svn:externals`. Elle sert à :

- gérer un **workitem** : une tâche [kenboard](https://github.com/lduchosal/kenboard), ses branches et ses dossiers (`angel work`) ;
- mettre à jour la copie de travail, les outils et les extensions (`angel update`) ;
- publier le wiki (`angel publish`) et clôturer une tâche (`angel cloture`) ;
- suivre les redémarrages d'un parc de machines (`angel ping`).

Un programme interne couvre déjà ces besoins, sauf `work`. Cette version le remplace : mêmes noms de commandes et d'options, code réécrit, valeurs propres au site déplacées dans un fichier de configuration.

## 2. Place dans l'ensemble

- **R-CLI-1.** Le CLI tourne sous le compte de l'agent. Il n'est **pas une barrière de sécurité** et ne détient aucun secret. Il utilise les outils `svn`, `ken` et `semacli`, avec les droits de celui qui le lance.
- **R-CLI-2.** Il n'importe aucun code d'angel-service ni d'angel-mcp, et fonctionne sans eux.
- **R-CLI-3.** `angel work` n'écrit jamais dans `trunk`. Le merge passe par l'outil MCP `svn_merge`.
- **R-CLI-4.** Le CLI ne signe rien, et ne dépose aucune demande de signature.

### 2.1 Technique

| Sujet | Choix imposé |
|---|---|
| Langage | Python ≥ 3.12, typé |
| Dépendance d'exécution | `click` 8.x, seule |
| Cibles | FreeBSD 15, Linux, macOS |
| Paquet | `angel-cli`, module `angel_cli`, commande `angel`, dossier `cli/` du dépôt |
| Versions | numéro propre, indépendant du service |

```text
cli/
  pyproject.toml
  src/angel_cli/
    main.py          groupe click, options communes
    config.py        lecture d'angel.toml
    process.py       lancement des commandes
    svn.py  ken.py   appels aux outils
    update.py  vsix.py  publish.py  cloture.py
    work/            une commande par fichier
    ping/            inventaire, mesure, affichage
  tests/
```

## 3. Configuration

**R-CLI-5.** `angel.toml` est à la racine du méta-dépôt, versionné avec lui. Le CLI le cherche dans le dossier courant, puis dans ses parents. Absent : code de sortie 2 et message clair. **R-CLI-6.** Clé inconnue ou invalide : code 2, avec le nom de la clé.

```toml
[repositories]
externals = ["playbooks", "monitoring"]

[update]
self_update = ["ken", "semacli"]
vsix_dir = "vscode"
editors = ["code-server", "code"]

[[update.extensions]]
id = "example.semacli-vscode"
github = "example/semacli"

[publish]
paths = ["wiki", "wiki-html"]
deploy = ["semacli", "run", "wiki", "--limit", "web1"]

[work]
directory = "~/work"
agent = ""
trunk = "trunk"
branches = "branches"
root_name = "meta"

[ping]
inventory = "playbooks/hosts"
group_pattern = "^update_(\\d+)$"
dns_suffixes = ["lan.example.org", "dmz.example.org", ""]

[mcp]
url = "http://127.0.0.1:8750"
token_file = ""
```

- **R-CLI-7.** Une section absente désactive les commandes qui en dépendent, avec un message qui la nomme. `[mcp]` est facultative.
- **R-CLI-8.** Aucun nom d'hôte, de dépôt, de domaine ou de groupe propre à un site dans le code.
- **R-CLI-19. Compte d'agent ou d'opérateur.** Le compte est celui d'un agent si le fichier `mcp.token_file` existe et peut être lu. Sinon, c'est celui d'un opérateur. Ce n'est qu'une aide : ce sont les droits svn qui interdisent `trunk` à l'agent.
- **R-CLI-20.** `publish` et `cloture` committent dans le `trunk` du méta-dépôt : sur un compte d'agent, elles sont refusées avec le code 2 avant toute action, sauf avec `--dry-run`. `update` y applique `--no-commit` d'office.
- **R-CLI-21.** Sur un compte d'agent, le nom de l'agent vient de `GET /client/v1/whoami`. Si `work.agent` est rempli et différent : code 2. Si angel-mcp ne répond pas : `work.agent`, ou à défaut une erreur, jamais le nom d'hôte. Une branche créée sous un autre nom ne pourrait pas être fusionnée.
- **R-CLI-9.** Sur un compte d'opérateur, `work.agent` vide : nom d'hôte court. Il DOIT correspondre à `^[a-z0-9][a-z0-9-]{0,31}$`.

## 4. Règles communes

- **R-CLI-10.** Commandes lancées avec une liste d'arguments, jamais par un shell. Chaque commande qui modifie quelque chose est affichée avant d'être lancée, précédée de `$`.
- **R-CLI-11.** `ken`, `semacli` et les autres outils sont cherchés d'abord dans le venv du CLI, puis dans le `PATH`.
- **R-CLI-12.** `svn` est appelé avec `--non-interactive` et `LC_ALL=C.UTF-8`. Un résultat à analyser est demandé en XML quand svn le permet. Un chemin contenant `@` reçoit un `@` final.
- **R-CLI-13.** `svn commit` reçoit **toujours** des chemins explicites. Jamais de commit de tout le dossier courant : une autre session peut y avoir des modifications en cours.
- **R-CLI-14.** Codes de sortie : 0 succès, 1 échec d'une étape, 2 usage ou configuration, 3 refus pour protéger des données.
- **R-CLI-15.** Textes en français. Erreurs sur la sortie d'erreur. Couleurs seulement sur un terminal, et jamais si `NO_COLOR` est défini.
- **R-CLI-16.** `--dry-run`, quand il existe, n'écrit rien : ni fichier, ni svn, ni ken, ni réseau autre qu'en lecture.

## 5. `angel work`

Un workitem porte l'identifiant de sa tâche kenboard (`^[0-9]{1,10}$`).

| Élément | Emplacement |
|---|---|
| Branche | `<dépôt>/branches/<agent>/<id>`, une par dépôt touché |
| Dossier de travail | `<directory>/<id>/<dépôt>` |

**R-WRK-1.** Aucun état local : il se lit dans kenboard, svn et le dossier de travail. **R-WRK-2.** Un dépôt est désigné par son nom dans `externals`, ou par `root_name` pour le méta-dépôt lui-même. Son URL est lue dans la copie de travail.

| Commande | Effet |
|---|---|
| `work new "TITRE" [--desc-file F] [--repo R]...` | crée la tâche en `todo` ; avec `--repo`, enchaîne sur `start` |
| `work start ID --repo R...` | crée branches et dossiers, passe la tâche de `todo` à `doing` |
| `work list [--json]` | workitems de l'agent : tâche, dépôts, modifications locales, révisions non fusionnées, demandes |
| `work diff ID [--repo R]` | ce que le merge apporterait à `trunk` |
| `work sync ID [--repo R]` | fusionne `trunk` dans le dossier de travail, sans committer |
| `work drop ID [--force]` | supprime dossiers et branches |

### 5.1 start

- **R-WRK-3.** Peut être relancé sans risque, par exemple pour ajouter un dépôt. Ce qui existe n'est pas modifié.
- **R-WRK-4.** Vérifier que la branche n'existe pas **avant** `svn copy --parents`. Sur une branche existante, svn ne signale pas d'erreur : il crée un sous-dossier `trunk/` dans la branche. Juste après la copie, vérifier aussi l'absence de ce sous-dossier, au cas où deux sessions auraient créé la branche en même temps.
- **R-WRK-5.** Extraction avec `--ignore-externals`.
- **R-WRK-6.** Dossier déjà présent mais relié à une autre URL : code 3, sans y toucher.
- **R-WRK-7.** Une tâche `done` est refusée avec le code 2. Une tâche `doing` ou `review` garde son état.

### 5.2 diff

- **R-WRK-8.** Même méthode que la [section 7.2 du service](specification-service.md#72-préparation), dans un dossier temporaire supprimé ensuite, même après une erreur. Un simple `svn diff` entre `trunk` et la branche est faux dès que `trunk` a avancé.
- **R-WRK-9.** En conflit : code 1, liste des chemins et conseil de lancer `work sync`.
- **R-WRK-10.** Signaler sur la sortie d'erreur les modifications locales non committées : elles ne sont pas dans le résultat. Afficher la révision à donner à `svn_merge`.

### 5.3 sync

- **R-WRK-11.** Refuser avec le code 3 si le dossier contient des modifications non committées.
- **R-WRK-12.** `svn update`, puis merge de `trunk` avec `--accept postpone`. Le CLI ne résout pas les conflits et ne committe pas : il liste les conflits et la suite à donner.

### 5.4 drop

- **R-WRK-13.** Sans `--force`, refuser avec le code 3 s'il reste, dans un seul des dépôts : une modification locale, un fichier non versionné et non ignoré, ou un changement non fusionné. Dire lequel. Rien n'est supprimé tant que **tous** les dépôts n'ont pas été contrôlés.
- **R-WRK-14.** « Non fusionné » se décide avec la méthode de `work diff` : un résultat limité à `svn:mergeinfo` signifie que tout est fusionné. `svn mergeinfo --show-revs eligible` ne suffit pas, car il annonce encore une révision après un `sync` fait une fois la branche fusionnée.
- **R-WRK-15.** Avec `--force`, afficher ce qui est perdu et la commande svn qui restaure la branche. Les modifications jamais committées ne sont pas récupérables : le dire.
- **R-WRK-16.** Avant de supprimer un dossier, vérifier que son chemin réel est sous `work.directory` et qu'il est relié à la branche attendue. Ne jamais suivre un lien symbolique.
- **R-WRK-17.** `drop` ne change pas l'état de la tâche.

### 5.5 list

**R-WRK-18.** Les demandes viennent de `GET /client/v1/requests` ([section 6 du MCP](specification-mcp.md#6-routes-pour-lextension-et-le-cli)). Sans `[mcp]`, ou si angel-mcp ne répond pas : colonne « inconnu », sans échec.

## 6. `angel update`

Trois étapes. Un échec n'empêche pas les suivantes ; la fin résume les échecs, code 1.

1. `svn update <external>` pour chaque external, un par un. Un external absent est signalé et sauté.
2. `<outil> self-update` pour chaque outil de `self_update`.
3. Extensions :
   1. chercher la release GitHub publiée la plus récente, hors brouillon et préversion, qui contient `<nom>-<version>.vsix`. Ne pas utiliser `releases/latest` : certaines releases n'ont pas ce fichier ;
   2. le télécharger dans `vsix_dir` s'il manque, supprimer l'ancien de svn, puis committer les seuls chemins changés ;
   3. l'installer avec le premier outil d'`editors` trouvé, si la version installée diffère.

- **R-UPD-1.** Télécharger dans un fichier temporaire, vérifier l'empreinte `digest` donnée par l'API GitHub, puis renommer. Empreinte absente ou différente : échec, rien n'est installé ni committé.
- **R-UPD-2.** HTTPS seulement, y compris après redirection. Taille limitée à 50 Mio, délai de 120 s.
- **R-UPD-3.** Le nom du fichier vient de l'API : il DOIT correspondre exactement à `<nom>-[0-9][0-9A-Za-z.+-]*\.vsix`.
- **R-UPD-4.** `GITHUB_TOKEN` est utilisé s'il existe, envoyé seulement à `api.github.com`, jamais affiché.
- **R-UPD-5.** `--no-commit` ne modifie **rien** dans `vsix_dir` : ni ajout, ni suppression, ni commit. L'extension est téléchargée dans un dossier temporaire, vérifiée (R-UPD-1), installée, puis effacée. Si la bonne version est déjà dans `vsix_dir`, elle est vérifiée puis installée depuis là. Aucune modification ne reste donc en attente dans la copie de travail.
- **R-UPD-6.** `angel` ne se met pas à jour lui-même.

## 7. `angel publish`

`ken wiki groom`, `ken wiki sync`, `ken wiki build`, commit de `publish.paths`, puis `publish.deploy`.

- **R-PUB-1.** Avant le commit : `svn add --force` des nouveaux fichiers et `svn rm` des fichiers disparus. `svn commit` seul les ignorerait.
- **R-PUB-2.** S'arrêter au premier échec. Ne jamais déployer un wiki mal généré ou non committé.
- **R-PUB-3.** Rien à committer : le dire et continuer.

## 8. `angel cloture`

`angel cloture ID --tldr TEXTE --section SECTION [--detail-file F] [--commit CHEMIN]... [-m MESSAGE] [--allow-pending] [--no-publish] [--dry-run]`

| Étape | Action |
|---|---|
| 1. commit | `svn commit` des chemins `--commit`. Message : `-m` ou titre de la tâche, suivi de « (ken #ID) » |
| 2. contrôle | plus aucune modification versionnée en attente dans le méta-dépôt et ses externals, sauf `--allow-pending` |
| 3. tldr | description = `**TL;DR** — TEXTE`, description d'origine, puis `---` et le contenu de `--detail-file` |
| 4. classement | `ken wiki groom ID SECTION` |
| 5. fin | `ken done ID` |
| 6. publication | comme `angel publish`, sauf `--no-publish` |
| 7. mise à jour | comme `angel update` |

- **R-CLO-1.** Un échec aux étapes 1 à 4 arrête tout : la tâche reste ouverte, et le message le dit.
- **R-CLO-2.** Après l'étape 5, un échec ne rouvre pas la tâche. Le message donne la commande à relancer. L'étape 7 est lancée même si l'étape 6 échoue.
- **R-CLO-3.** Relancer la commande remplace le TL;DR existant, sans l'empiler ni répéter le détail. La description d'origine n'est jamais perdue.
- **R-CLO-4.** L'aide précise que cette commande se lance seulement à la demande d'un humain.

## 9. `angel ping`

`angel ping [--interval S] [--timeout MS] [--only H1,H2] [--sort alpha|wave] [--ticks N]`

Lit l'inventaire ansible au format INI, garde les groupes qui correspondent à `group_pattern` (le nombre capturé est la vague), puis teste tous les hôtes à chaque intervalle.

- **R-PNG-1.** Adresse : `ansible_host` si c'est une adresse IP, sinon le nom avec chaque suffixe de `dns_suffixes`, dans l'ordre. Hôte non résolu : affiché « n/a », sans arrêter.
- **R-PNG-2.** Une ligne par hôte : vague, nom, état, délai ou durée d'arrêt, nombre de redémarrages, historique en blocs colorés. En tête : totaux et ange animé (annexe A). En bas : les 6 derniers changements d'état.
- **R-PNG-3.** Un redémarrage est un retour après un arrêt constaté. Un hôte jamais vu en marche reste « n/a ».
- **R-PNG-4.** L'option `-W` de `ping` est en millisecondes sous FreeBSD et macOS, en secondes sous Linux. Convertir selon le système.
- **R-PNG-5.** Ctrl-C rétablit le curseur, puis affiche le journal des changements. Hors d'un terminal : sortie simple, sans séquence de contrôle.

## 10. Qualité et livraison

**R-CLI-17.** Les règles de [quality.md](quality.md) s'appliquent dès le premier commit. **R-CLI-18.** Livraison : un wheel et son SHA-256 dans la release GitHub. Pas de PyPI.

| Lot | Contenu | Terminé quand |
|---|---|---|
| CLI-1 | configuration, `update`, `publish`, `cloture`, `ping` | remplace le programme interne |
| CLI-2 | `work` | T-WRK |

Ces lots demandent seulement le lot 1 du [plan de livraison](specification-service.md#16-livraison).

## 11. Tests obligatoires

Utiliser de vrais dépôts svn temporaires, et de faux programmes `ken`, `semacli`, `ping` et `code-server` qui enregistrent leurs appels.

| Id | Cas | Attendu |
|---|---|---|
| T-CLI-1 | configuration absente, clé inconnue, section manquante | code 2, message qui nomme la cause |
| T-CLI-2 | lancement depuis un sous-dossier | racine trouvée |
| T-CLI-3 | modification d'une autre session dans la copie de travail, pour chaque commande qui committe | jamais committée |
| T-CLI-4 | `--dry-run` de `cloture` | aucune écriture |
| T-CLI-5 | compte d'agent : `publish`, `cloture`, `update` | code 2 sans aucune action ; extensions installées, aucun commit, `svn status` inchangé |
| T-CLI-6 | `work.agent` différent de `whoami` ; angel-mcp arrêté | code 2 ; `work.agent`, sinon erreur |
| T-WRK-1 | `start` deux fois ; puis avec un dépôt de plus | rien de modifié ; branche ajoutée ; aucun `trunk/` dans la branche |
| T-WRK-2 | `start` sur un dossier relié à une autre URL | code 3, dossier intact |
| T-WRK-3 | `diff` alors que `trunk` a avancé ailleurs | seuls les changements de la branche |
| T-WRK-4 | `diff` et `sync` avec un conflit | chemins listés, rien de committé |
| T-WRK-5 | `drop` : modification locale, fichier non versionné, commit non fusionné, dans un dépôt sur deux | code 3, **rien** de supprimé |
| T-WRK-6 | `drop` après merge, puis après merge et `sync` | accepté |
| T-WRK-7 | `drop` avec un dossier remplacé par un lien symbolique | refus, cible intacte |
| T-WRK-8 | `list` sans angel-mcp | « inconnu », code 0 |
| T-UPD-1 | empreinte fausse ou absente, fichier trop gros, nom avec `../`, redirection en HTTP | échec, rien d'installé ni de committé |
| T-UPD-2 | dernière release sans `.vsix` | release précédente utilisée |
| T-UPD-3 | échec d'une étape | les suivantes sont lancées, code 1 |
| T-PUB-1 | page ajoutée, page supprimée, aucun changement | committées ; dit et continue |
| T-PUB-2 | échec de chaque étape | pas de déploiement |
| T-CLO-1 | échec de chaque étape de 1 à 4 | `ken done` jamais appelé |
| T-CLO-2 | commande relancée avec TL;DR et détail | pas de doublon, description d'origine intacte |
| T-PNG-1 | inventaire avec commentaires, plages et variables, hôte inconnu | vagues correctes, « n/a » |
| T-PNG-2 | arrêt puis retour ; jamais en marche | un redémarrage ; zéro |
| T-PNG-3 | `-W` sous FreeBSD et sous Linux | bonne unité |

Accepté quand chaque exigence des sections 2 à 10 renvoie à un test, et quand tous passent sous FreeBSD et Linux dans la CI. macOS reste une cible, vérifiée sur le poste du développeur seulement.

## Annexe A. Ange animé

Deux images, alternées à chaque mesure. Un caractère `▀` affiche deux pixels : la couleur du texte donne celui du haut, la couleur du fond celui du bas. Couleurs (palette 256) : `Y` 220, `y` 227, `F` 224, `E` 16, `R` 255, `W` 195, `w` 159, `.` transparent.

```text
......YYYY......      ......yyyy......
................      ................
......FFFF......      ......FFFF......
.....FEFFEF.....      w....FEFFEF....w
W....FFFFFF....W      ww...FFFFFF...ww
WW....FFFF....WW      www...FFFF...www
WWW..RRRRRR..WWW      wwww.RRRRRR.wwww
WWWW.RRRRRR.WWWW      ww...RRRRRR...ww
WW..RRRRRRRR..WW      w...RRRRRRRR...w
W...RRRRRRRR...W      ....RRRRRRRR....
....RRRRRRRR....      ....RRRRRRRR....
...RRRRRRRRRR...      ...RRRRRRRRRR...
```
