# Spécification d'angel-service

C'est le document principal. Trois autres parties ont leur propre spécification : le [MCP](specification-mcp.md), l'[extension pour code-server](specification-extension.md) et le [CLI](specification-cli.md).

Version 1.0-rc3, 20 décembre 2026. Destiné au développeur.

Les noms d'hôtes, de dépôts et de personnes sont des exemples (`example.org`, `agent-a`, `alice`).

**DOIT**, **NE DOIT PAS** et **PEUT** ont le sens de la RFC 2119. Chaque exigence a un identifiant (`R-RUN-3`), à citer dans les commits, les tests et les PR. En cas de doute ou de contradiction, **poser la question dans une issue avant de coder**. Ne jamais combler seul un vide qui touche à la sécurité.

## 1. But

Des agents IA préparent des modifications de code et d'infrastructure. Deux actions exigent la signature d'un humain, avec une clé FIDO2 (WebAuthn) :

- **merge** : fusionner une branche Subversion dans `trunk` ;
- **run** : lancer une tâche dans [Semaphore UI](https://semaphoreui.com).

Le système reçoit la demande de l'agent, montre à l'humain l'action exacte, vérifie sa signature, puis exécute avec ses propres secrets. L'agent ne détient jamais ces secrets.

### 1.1 Dans la version 1

Outils `sema_run`, `svn_merge`, `angel_status`, `angel_output`, `angel_cancel` ; page de signature ; page d'enregistrement d'une clé ; journal d'audit.

### 1.2 Hors version 1

Publication d'un wiki, clôture de tâches, notifications par e-mail ou messagerie, page intégrée dans une iframe, plusieurs signataires pour une demande, git, arrêt d'une tâche à la demande de l'agent. NE PAS les préparer dans le code.

## 2. Menaces

L'attaquant principal est **l'agent lui-même**, trompé ou défaillant. Il a un shell sur la machine où tourne le service, sous un autre compte système, sans droits root.

| L'attaquant peut | L'attaquant ne peut pas (hypothèse) |
|---|---|
| appeler le MCP avec n'importe quelles données | devenir root ni lire les fichiers du service |
| écrire n'importe quoi dans sa branche | écrire dans `trunk` |
| ouvrir des ports locaux, saturer les appels | modifier le proxy HTTPS |
| faire afficher un texte trompeur | utiliser la clé FIDO2 d'un humain |
| compromettre le processus MCP | compromettre le processus du service |

Trois propriétés DOIVENT tenir, même si le MCP est compromis :

- **P1.** Aucune action sans signature valide, faite pour cette action exacte.
- **P2.** Une signature produit au plus une exécution.
- **P3.** Ce qui est exécuté est ce qui a été affiché.

En cas d'incertitude, le système s'arrête et demande un humain. Il ne réessaie jamais une action qui a pu partir.

## 3. Architecture

```text
agent ──HTTP, jeton──▶ angel-mcp ──agent.sock──▶ angel-service ──▶ svn
                       127.0.0.1                  │     ▲     └──▶ Semaphore
                                                  │     │
                                              SQLite   human.sock
                                                        ▲
navigateur ──HTTPS──▶ proxy nginx ──────────────────────┘
```

- **R-ARC-1.** Deux programmes, deux comptes système : `angel-mcp` et `angel-service`. `angel-service` NE DOIT PAS faire confiance à `angel-mcp` : il valide tout ce qu'il reçoit.
- **R-ARC-2.** `angel-service` écoute sur deux sockets Unix, et sur aucun port TCP. Chaque socket a sa propre application et ses propres routes. Une route humaine appelée sur `agent.sock` répond 404, et inversement.
- **R-ARC-3.** Les sockets sont créés en mode `0660`, avec le groupe configuré, dans un dossier appartenant au service et non accessible en écriture aux autres. Le service les crée lui-même, avec ces droits dès `bind`, puis les passe à `uvicorn` (`serve(sockets=[...])`). Avec l'option `uds`, `uvicorn` les ouvre à tous les comptes (`0666`). Le service supprime un ancien socket au démarrage, une fois le verrou de R-ARC-4 pris, et les siens à l'arrêt.
- **R-ARC-4.** Un seul processus, une seule instance. Un verrou sur `state_dir` empêche un second démarrage.

### 3.1 Technique

| Sujet | Choix imposé |
|---|---|
| Langage | Python ≥ 3.12, typé |
| Cibles | FreeBSD 15 (production), Linux (CI) |
| Dépendances d'exécution | `webauthn` 3.x, `starlette`, `uvicorn`, `httpx`, `jinja2` |
| Stockage | SQLite par `sqlite3`, sans ORM |
| svn | commande `svn` ≥ 1.14, lancée sans shell |
| JavaScript | un seul fichier écrit à la main, sans framework ni étape de build |

Toute autre dépendance d'exécution demande un accord préalable : en production, elles viennent des paquets FreeBSD, pas de PyPI.

### 3.2 Arborescence du dépôt

```text
service/    pyproject.toml  src/angel_service/  tests/
mcp/        pyproject.toml  src/angel_mcp/      tests/
extension/  package.json    src/                test/
cli/        pyproject.toml  src/angel_cli/      tests/
e2e/        tests de bout en bout
scripts/    publish.sh      .github/workflows/
```

## 4. Configuration

Fichiers TOML, lus au démarrage. **R-CFG-1.** Une clé inconnue, manquante ou hors bornes empêche le démarrage, avec un message qui nomme la clé. **R-CFG-2.** Les secrets sont dans des fichiers séparés ; le démarrage échoue si l'un d'eux est lisible par le groupe ou les autres.

```toml
[server]
agent_socket = "/var/run/angel-service/agent.sock"
agent_socket_group = "angelmcp"
human_socket = "/var/run/angel-service/human.sock"
human_socket_group = "www"
state_dir = "/var/db/angel-service"

[approval]
origin = "https://approve.example.org"
rp_id = "approve.example.org"
rp_name = "angel"
request_ttl_seconds = 1800      # 60 à 86400
challenge_ttl_seconds = 120     # 30 à 300
session_ttl_seconds = 28800     # 300 à 86400
max_pending_per_agent = 20      # 1 à 100
prepare_timeout_seconds = 900   # 60 à 3600
enrollment_enabled = false

[[users]]
name = "alice"
user_handle = "5f1d0c7be2a94c3f8a6b1e0d9c8b7a65"

[[users.credentials]]
label = "cle principale"
id = "base64url"
public_key = "base64url de la cle COSE"

[[agents]]
name = "agent-a"
branch_prefix = "branches/agent-a/"

[semaphore]
url = "https://semaphore.example.org"
project_id = 1
token_file = "/usr/local/etc/angel-service/semaphore.token"
timeout_seconds = 30
poll_interval_seconds = 2
max_follow_seconds = 21600
code_repository = "playbooks"
code_repository_id = 4          # numéro du même dépôt dans Semaphore
denied_templates = []

[svn]
binary = "/usr/local/bin/svn"
ssh_command = "/usr/bin/ssh -i /usr/local/etc/angel-service/svn.key -o BatchMode=yes"
timeout_seconds = 300
max_diff_bytes = 2097152
max_changed_files = 2000

[[repositories]]
name = "playbooks"
url = "svn+ssh://svn@svn.example.org/playbooks"
trunk = "trunk"
```

- **R-CFG-3.** `origin` est en `https`, sans chemin. `rp_id` est **exactement** l'hôte d'`origin`, pas un domaine parent.
- **R-CFG-4.** Les clés publiques FIDO2 viennent **uniquement** de ce fichier. Aucune route ne permet d'en ajouter.
- **R-CFG-6.** L'agent ne doit pouvoir écrire dans le `trunk` d'**aucun** dépôt de `[[repositories]]`, méta-dépôt compris. Ce sont les droits svn qui l'imposent ; la documentation d'installation explique comment le vérifier.
- **R-CFG-5.** `code_repository` désigne le dépôt dont Semaphore exécute le `trunk`.

## 5. Demandes

### 5.1 Champs communs

| Champ | Règle |
|---|---|
| `id` | UUID version 7, généré par le service |
| `kind` | `run` ou `merge` |
| `agent` | nom configuré, fourni par le MCP d'après le jeton |
| `task` | `^[0-9]{1,10}$`, identifiant de la tâche de l'agent |
| `reason` | texte libre, 1 à 2000 caractères. **Non vérifié, jamais signé** |
| `payload` | l'action exacte, figée au passage à `pending` ; `null` avant |
| `payload_sha256` | empreinte du payload canonique ; `null` tant que `payload` l'est |
| dates | UTC, RFC 3339, à la seconde, suffixe `Z` |

- **R-REQ-1.** Le service construit le payload lui-même, à partir des sources (svn, Semaphore). Il ne recopie jamais une description donnée par l'agent.
- **R-REQ-2.** Le payload ne change plus après le passage à `pending`. Aucune fonction ne permet de le modifier.
- **R-REQ-3.** Même agent, même `payload_sha256`, demande encore `pending` : renvoyer la demande existante avec `duplicate: true`. De même pour un dépôt identique (mêmes champs, `reason` exclu) encore en `preparing`.
- **R-REQ-4.** Au-delà de `max_pending_per_agent` demandes `preparing` ou `pending`, refuser avec `too_many_pending`.
- **R-REQ-5.** Le dépôt enregistre la demande en `preparing`, puis la prépare en arrière-plan. La réponse attend la fin de la préparation pendant 45 s au plus ; au-delà, elle est rendue avec l'état `preparing`. Les clients MCP peuvent couper un appel sans réponse après 60 s, alors que préparer un merge peut prendre plusieurs minutes.
- **R-REQ-6.** Une préparation qui échoue ou dépasse `prepare_timeout_seconds` donne l'état `refused`, avec le code d'erreur dans `error`. Si la réponse au dépôt n'est pas encore partie, elle porte le code HTTP de cette erreur.
- **R-REQ-7.** `request_ttl_seconds` se compte à partir du passage à `pending`.

### 5.2 Forme canonique

**R-CAN-1.** JSON en UTF-8, clés triées, sans espace, caractères non ASCII non échappés. En Python :

```python
json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
```

**R-CAN-2.** Clés en ASCII. Entiers entre −(2⁵³−1) et 2⁵³−1. Nombres à virgule refusés. **R-CAN-3.** Les octets canoniques sont stockés tels quels ; l'affichage et l'exécution les relisent, jamais une autre copie. **R-CAN-4.** L'annexe A donne un vecteur de test à reproduire à l'octet près.

### 5.3 États

```text
preparing ──▶ refused, cancelled
   │
   ▼
pending ──signature──▶ approved ──▶ running ──▶ done
   │                      │            ├──────▶ failed
   │                      │            └──────▶ unknown
   ├─▶ rejected           ├─▶ stale
   ├─▶ cancelled          └─▶ failed
   ├─▶ expired
   └─▶ stale
```

| De | Vers | Déclencheur |
|---|---|---|
| `preparing` | `pending` | payload construit et enregistré |
| `preparing` | `refused` | préparation impossible, trop longue ou interrompue |
| `preparing` | `cancelled` | annulation par l'agent auteur |
| `pending` | `approved` | signature valide |
| `pending` | `rejected` | refus par l'humain |
| `pending` | `cancelled` | annulation par l'agent auteur |
| `pending` | `expired` | `request_ttl_seconds` écoulé |
| `pending` | `stale` | changement constaté à l'ouverture de la page ou à la signature |
| `approved` | `stale` | changement constaté juste avant l'exécution |
| `approved` | `failed` | contrôle préalable impossible (source injoignable) |
| `approved` | `running` | contrôles passés, exécution engagée |
| `running` | `done` | succès confirmé |
| `running` | `failed` | échec confirmé |
| `running` | `unknown` | résultat impossible à établir |

- **R-STA-1.** Toute autre transition est interdite. `refused`, `rejected`, `cancelled`, `expired`, `stale`, `done`, `failed` et `unknown` sont définitifs.
- **R-STA-2.** Chaque transition est une transaction SQLite conditionnée par l'état de départ (`UPDATE ... WHERE id = ? AND status = ?`). Si aucune ligne n'est modifiée, l'opération est abandonnée.
- **R-STA-3.** L'expiration est vérifiée dans la transaction de signature, pas seulement par une tâche de fond.
- **R-STA-4.** `unknown` affiche à l'humain ce qui a été tenté et comment le vérifier.

## 6. Run

### 6.1 Entrée

| Champ | Type | Règle |
|---|---|---|
| `template` | chaîne | nom exact, sensible à la casse ; exactement un résultat |
| `limit` | liste | 0 à 50 ; chaque entrée : `^[!&]?[A-Za-z0-9*][A-Za-z0-9_.*-]{0,127}$` |
| `tags`, `skip_tags` | liste | 0 à 50 ; chaque entrée : `^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$` |
| `check`, `diff` | booléen | défaut `false` |
| `extra_vars` | objet | voir R-RUN-2 |

- **R-RUN-1.** Champ inconnu : refus. En particulier `playbook`, `inventory`, `arguments`, `debug`.
- **R-RUN-2.** `extra_vars` : 50 clés au plus, 5 niveaux, 16 Kio en forme canonique ; clés de premier niveau `^[A-Za-z_][A-Za-z0-9_]{0,63}$`. **Refuser** une clé de premier niveau commençant par `ansible_`, et toute chaîne contenant `{{`, `{%` ou `{#`, à tous les niveaux, clés comprises. Ces formes permettent d'exécuter du code ou de changer la connexion.
- **R-RUN-3.** Un template listé dans `denied_templates` est refusé.
- **R-RUN-4.** Semaphore **ignore en silence** un paramètre que le template n'autorise pas. Refuser avec `override_not_allowed` si :

| Demandé | Réglage dans `task_params` du template |
|---|---|
| `limit` non vide | `allow_override_limit` n'est pas `true` |
| `tags` non vide | `allow_override_tags` n'est pas `true` |
| `skip_tags` non vide | `allow_override_skip_tags` n'est pas `true` |
| `check: true` | `hide_dry_run` est `true`. Sinon, **une simulation demandée modifierait réellement les machines** |
| `diff: true` | `hide_diff` est `true` |

- **R-RUN-12.** Un template peut avoir ses propres `limit`, `tags` et `skip_tags` dans `task_params`. Ils s'appliquent quand la demande n'en donne pas. Le payload contient dans `effective` les valeurs réellement appliquées : celles de la demande si elles ne sont pas vides, sinon celles du template. La page et `summary` montrent `effective`.
- **R-RUN-13.** Seuls les templates dont `app` vaut `ansible` sont acceptés. Sinon : `template_unsupported`.

### 6.2 Payload

```json
{
  "version": 1,
  "kind": "run",
  "agent": "agent-a",
  "task": "1400",
  "project_id": 1,
  "template": {
    "id": 42,
    "name": "deploy-web",
    "type": null,
    "app": "ansible",
    "playbook": "deploy-web.yml",
    "working_directory": null,
    "git_branch": null,
    "arguments": "[]",
    "inventory_id": 3,
    "repository_id": 4,
    "environment_ids": [5],
    "runner_tag": null,
    "allow_override_args_in_task": false,
    "task_params": {
      "allow_debug": false,
      "allow_override_inventory": false,
      "allow_override_limit": true,
      "allow_override_skip_tags": true,
      "allow_override_tags": true,
      "limit": ["web"],
      "skip_tags": [],
      "tags": ["vhost"]
    }
  },
  "sources": {
    "environments": [
      {
        "id": 5,
        "name": "web",
        "sha256": "dd470bedf3a00c801f812336e14d7ddcb899f558aa4a097f74726a8d7bb7cb3d"
      }
    ],
    "inventory": {
      "id": 3,
      "name": "production",
      "sha256": "d3b1bf887222a7ad537188a7f838cb121f0c36a1b9d388ba986dd3c9ff0f7e6a"
    },
    "repository": {
      "id": 4,
      "name": "playbooks",
      "sha256": "666a8ff5ae78b525db35cde387d781f8b97ece56ce393d8726bee1d444135617"
    }
  },
  "params": {
    "check": true,
    "diff": true,
    "limit": ["web1.example.org"],
    "skip_tags": [],
    "tags": []
  },
  "effective": {
    "limit": ["web1.example.org"],
    "skip_tags": [],
    "tags": ["vhost"]
  },
  "extra_vars": {
    "motd": "été"
  },
  "code": {
    "repo": "playbooks",
    "revision": 1200
  }
}
```

`code.revision` est la dernière révision modifiée de `trunk` dans `code_repository`.

`template` contient exactement les champs ci-dessus. Un champ absent de la réponse de Semaphore vaut `null`. `task_params` est recopié **en entier**, champs inconnus compris : il change le comportement de la tâche.

`environment_id` est exclu : Semaphore le calcule, c'est toujours le premier élément d'`environment_ids`, et le lancement n'utilise que cette liste. Son **ordre** est conservé, car le dernier environnement l'emporte.

- **R-RUN-14.** Un numéro ne suffit pas : le contenu d'un environnement, d'un inventaire ou d'un dépôt peut changer sans que le numéro change. `sources` contient pour chacun l'empreinte SHA-256 de la forme canonique de ces champs, lus par l'API. Un champ absent vaut `null`, une liste absente `[]`.

| Source | Champs |
|---|---|
| environnement | `id`, `name`, `json`, `env`, `secrets`, `secret_storage_id`, `secret_storage_key_prefix`, `sync_paths` |
| inventaire | `id`, `name`, `type`, `inventory`, `variables`, `repository_id`, `ssh_key_id`, `become_key_id`, `runner_tag` |
| dépôt | `id`, `name`, `git_url`, `git_branch`, `ssh_key_id` |

  `secrets` est réduit à `name` et `type`, trié par type puis par nom. `sync_paths` est recopié tel quel. Un nombre à virgule donne `semaphore_error`.

- **R-RUN-15.** Le template DOIT utiliser le dépôt `code_repository_id`, et l'inventaire DOIT avoir `repository_id` à `null` ou égal à celui-ci. Sinon : `template_unsupported`. Autrement, `code.revision` ne décrirait pas le code exécuté.
- **R-RUN-16. Limite connue.** Semaphore ne renvoie pas la valeur des secrets : leur changement n'est pas détecté. Seul un gestionnaire du projet Semaphore peut les modifier, ce qui est hors de portée de l'agent.

### 6.3 Exécution

1. Relire le template, ses sources et `code.revision`. Reconstruire le payload. S'il diffère du payload signé : `stale`.
2. Dans une transaction : passer à `running` et enregistrer `dispatched_at`. **Avant** l'appel.
3. `POST /api/project/{project_id}/tasks`, en-tête `Authorization: Bearer <jeton>` :

```json
{
  "template_id": 42,
  "message": "angel 018f3c1e-7b2a-7c4d-9e5f-0123456789ab",
  "environment": "{\"motd\":\"été\"}",
  "params": {"limit": ["web1.example.org"], "dry_run": true, "diff": true}
}
```

   `tags` et `skip_tags` ont les mêmes noms dans `params`, en listes de chaînes : `"tags": ["vhost"]`.

4. Enregistrer le numéro de tâche reçu.
5. Relire la tâche et comparer `template_id` et `params` avec la demande. En cas d'écart : `POST .../tasks/{id}/stop`, puis `failed` avec `params_mismatch`.
6. Suivre l'état toutes les `poll_interval_seconds` jusqu'à `success` (→ `done`), `error` ou `stopped` (→ `failed`).

- **R-RUN-5.** Les options vont dans `params`. Au premier niveau, Semaphore les ignore sans erreur.
- **R-RUN-6.** Omettre les listes vides, les booléens faux et `environment` si `extra_vars` est vide.
- **R-RUN-7.** Le `POST` est envoyé **une seule fois**. Aucun réessai automatique, y compris dans la bibliothèque HTTP. Les `GET` peuvent être réessayés.
- **R-RUN-8.** Délai dépassé ou connexion coupée pendant le `POST` : appliquer la recherche de la section 8, sans renvoyer.
- **R-RUN-9.** Une réponse 4xx au `POST` signifie que rien n'a été exécuté : `failed`. Une réponse 5xx est ambiguë : section 8.
- **R-RUN-10.** À la fin, si `commit_hash` de la tâche est numérique et différent de `code.revision`, ajouter l'avertissement `revision_mismatch` au résultat, visible par l'humain et l'agent.
- **R-RUN-11.** Suivi plus long que `max_follow_seconds` : `unknown`.

## 7. Merge

### 7.1 Entrée

| Champ | Règle |
|---|---|
| `message` | 1 à 500 caractères, sans caractère de contrôle ; aucune ligne ne commence par `Angel-` |
| `merges` | 1 à 10 éléments `{repo, revision}`, dépôts distincts, dans l'ordre d'exécution |

- **R-MRG-1.** La branche n'est **pas** fournie : c'est `branch_prefix` de l'agent suivi de `task`. Un agent ne peut donc pas fusionner la branche d'un autre.
- **R-MRG-2.** `revision` DOIT être la dernière révision modifiée de la branche. Sinon `branch_moved`.

### 7.2 Préparation

Pour chaque dépôt, avec `B` la révision de la branche et `T` la dernière révision modifiée de `trunk` :

```text
svn checkout --ignore-externals -r T  URL/trunk  DOSSIER
cd DOSSIER
svn merge    --accept postpone        URL/BRANCHE@B  .
svn status   --ignore-externals --xml .
svn diff     --internal-diff          .
```

- **R-MRG-3.** Options communes : `--non-interactive`, `--config-dir` propre au service. Environnement minimal : `PATH`, `HOME`, `LC_ALL=C.UTF-8`, `SVN_SSH`. Arguments passés en liste, jamais par un shell.
- **R-MRG-4.** Merge, status et diff sont exécutés **depuis** le dossier, sur `.` (répertoire courant du processus, pas de `cd` par un shell), pour que le résultat ne contienne pas de chemin local.
- **R-MRG-5.** Conflit de texte, de propriété ou d'arborescence : refus avec `merge_conflict` et la liste des chemins. Le service ne résout jamais un conflit.
- **R-MRG-6.** Aucun changement autre que `svn:mergeinfo` : refus avec `nothing_to_merge`.
- **R-MRG-7.** Diff plus grand que `max_diff_bytes`, ou plus de `max_changed_files` : refus avec `diff_too_large`. **Ne jamais tronquer un diff à signer.**
- **R-MRG-8.** Un dossier de travail peut être réutilisé après `svn revert -R --remove-added`, `svn cleanup --remove-unversioned --remove-ignored` et mise à jour à `T`. Un verrou par dépôt interdit deux usages simultanés.

### 7.3 Payload

```json
{
  "version": 1,
  "kind": "merge",
  "agent": "agent-a",
  "task": "1400",
  "message": "web: corrige le modèle de vhost",
  "merges": [
    {
      "repo": "playbooks",
      "branch": "branches/agent-a/1400",
      "branch_revision": 1204,
      "trunk_revision": 1200,
      "diff_sha256": "64 caractères hexadécimaux",
      "files": [
        {
          "path": "roles/web/vhost.conf",
          "action": "modified",
          "properties_changed": false,
          "binary": false,
          "copied_from": null,
          "sha256": "64 caractères hexadécimaux"
        }
      ]
    }
  ]
}
```

- **R-MRG-9.** `files` liste **tous** les chemins touchés, triés par octets UTF-8. `action` : `added`, `modified`, `deleted`, `replaced`, ou `property` si seules les propriétés changent. `sha256` est celui du contenu après merge, `null` pour un dossier ou une suppression.
- **R-MRG-10.** Cette liste est indispensable : `svn diff` ne montre pas le contenu d'un fichier binaire. Deux binaires différents donnent le même diff.

### 7.4 Exécution

1. Pour **tous** les dépôts, refaire la préparation. Si un payload reconstruit diffère : `stale`, rien n'est committé.
2. Passer à `running` et enregistrer `dispatched_at`.
3. Dépôt par dépôt, dans l'ordre : enregistrer le début du commit, puis `svn commit --file MESSAGE --encoding UTF-8`.
4. Lire la révision créée avec `svn log`, pas dans la sortie du commit.

Message de commit :

```text
web: corrige le modèle de vhost

Angel-Request: 018f3c1e-7b2a-7c4d-9e5f-0123456789ab
Angel-Agent: agent-a
Angel-Task: 1400
Angel-Source: branches/agent-a/1400@1204
Angel-Approved-By: alice
```

- **R-MRG-11.** Commit refusé parce que `trunk` a changé (`E155011`, `E160028`) : `failed` avec `trunk_moved`. Pas de mise à jour suivie d'un nouvel essai : le résultat n'aurait pas été signé.
- **R-MRG-12.** Au premier échec, s'arrêter. Le résultat liste chaque dépôt : `committed` avec sa révision, `failed`, ou `not_attempted`. Aucun retour arrière automatique.
- **R-MRG-13.** Le service ne supprime jamais la branche.

## 8. Arrêts et reprises

**R-REC-1.** Au démarrage, avant d'ouvrir les sockets, traiter chaque demande non terminée :

| Situation | Action |
|---|---|
| `preparing` | `refused` avec `interrupted` |
| `pending` expirée | `expired` |
| `approved`, signée depuis 300 s au plus | reprendre à l'étape 1 de l'exécution |
| `approved`, signée depuis plus longtemps | `failed` avec `interrupted` |
| run `running` avec numéro de tâche | reprendre le suivi |
| run `running` sans numéro de tâche | rechercher la tâche |
| merge `running` | rechercher chaque commit commencé |

**R-REC-2. Recherche d'une tâche.** Parmi les tâches récentes de Semaphore : `message` exactement égal à `angel <id>`, `template_id` et `user_id` du compte du service. Semaphore conserve `message` (250 caractères) et le renvoie dans la liste des tâches. Une seule tâche trouvée : la suivre. Zéro ou plusieurs, après 60 s d'essais : `unknown`.

**R-REC-3. Recherche d'un commit.** Dans `svn log` de `trunk`, de `trunk_revision + 1` à `HEAD`, chercher la ligne `Angel-Request: <id>`. Trouvée : `committed`. Absente après 60 s d'essais : `unknown`. Les dépôts suivants restent `not_attempted`.

**R-REC-4.** Une action qui a pu partir n'est **jamais** relancée. **R-REC-5.** Sur `SIGTERM`, refuser les nouvelles demandes, laisser finir un commit en cours pendant 30 s au plus, puis s'arrêter. Le suivi d'un run est simplement interrompu.

## 9. Signature WebAuthn

### 9.1 Challenge

**R-SIG-1.** Le challenge est lié à la demande :

```text
challenge = SHA-256( "angel-approval-v1" || 0x00 || id || payload_sha256 || nonce )
```

`id` : les 16 octets de l'UUID. `payload_sha256` : 32 octets bruts. `nonce` : 32 octets aléatoires (`secrets.token_bytes`). Vecteur en annexe A.

- **R-SIG-2.** Un challenge vaut pour une demande, un utilisateur et une session. Il expire après `challenge_ttl_seconds` et disparaît à la première tentative, réussie ou non.
- **R-SIG-3.** La page envoie le `payload_sha256` qu'elle affiche pour obtenir un challenge. S'il ne correspond pas, refus.
- **R-SIG-4.** Options : `rpId` configuré, `userVerification: "required"`, `allowCredentials` limité aux clés de l'utilisateur connecté, `timeout` égal à la durée du challenge.

### 9.2 Vérification

**R-SIG-5.** Toutes ces conditions, sinon refus. La demande reste `pending` :

1. le challenge existe, n'a pas expiré et appartient à cette demande, cet utilisateur et cette session ;
2. la clé est configurée pour cet utilisateur ;
3. `clientDataJSON.type` vaut `webauthn.get` ;
4. `clientDataJSON.challenge` est égal au challenge, comparé en temps constant ;
5. `clientDataJSON.origin` est exactement `origin` ;
6. `clientDataJSON.crossOrigin` est absent ou `false`, et `topOrigin` est absent ;
7. `rpIdHash` est égal à SHA-256 de `rp_id` ;
8. les indicateurs UP (présence) **et** UV (vérification de l'utilisateur) sont à 1 ;
9. l'algorithme est ES256 (−7) ou EdDSA (−8) ;
10. la signature est valide ;
11. si le compteur reçu ou stocké n'est pas nul, le compteur reçu est strictement supérieur ;
12. la demande est `pending`, non expirée, et son payload a la même empreinte.

**R-SIG-6.** La consommation du challenge, la mise à jour du compteur, l'enregistrement de la preuve et le passage à `approved` sont dans **une seule** transaction.

**R-SIG-7.** Conserver de quoi revérifier plus tard : identifiant de clé, clé publique, `authenticatorData`, `clientDataJSON`, signature, nonce, payload.

**R-SIG-8.** Les points 6 et 9 DOIVENT être vérifiés par notre code. `webauthn` 3.x lit `crossOrigin` sans le contrôler, ne lit pas `topOrigin` et accepte d'autres algorithmes. Lire `clientDataJSON` directement.

### 9.3 Connexion

La page montre du code interne : sa lecture exige une connexion par la même clé.

- **R-SES-1.** Challenge de connexion : `SHA-256("angel-login-v1" || 0x00 || nonce)`. Une signature de connexion ne peut donc jamais servir d'approbation.
- **R-SES-2.** Une session permet de **lire** et de **refuser**. Approuver demande toujours une nouvelle signature.
- **R-SES-3.** Cookie `__Host-angel_session` : 32 octets aléatoires, `Secure`, `HttpOnly`, `SameSite=Strict`, `Path=/`. Seule son empreinte SHA-256 est stockée.
- **R-SES-4.** Toute requête `POST` humaine exige `Content-Type: application/json` et un en-tête `Origin` égal à `origin`.
- **R-SES-5.** Plus de 10 échecs en 60 s : réponse 429 pendant 60 s. Le compteur est **par adresse cliente** pour la connexion, et par session pour l'approbation. Jamais de compteur commun à tous : l'agent peut joindre la page, et bloquerait ainsi toute signature.
- **R-SES-6.** L'adresse cliente vient de l'en-tête `X-Real-IP`, que le proxy DOIT fixer lui-même en écrasant celui du client. Absent ou invalide : 400. Elle sert seulement aux limites et au journal, jamais à autoriser.
- **R-SES-7.** Au plus 20 challenges de connexion valides par adresse. Au-delà, le plus ancien **de cette adresse** est supprimé.

### 9.4 Enregistrement d'une clé

- **R-ENR-1.** `/enroll` n'existe que si `enrollment_enabled = true`, sinon 404.
- **R-ENR-2.** La page crée une clé avec `attestation: "none"`, `userVerification: "required"`, algorithmes −7 et −8, puis affiche le bloc TOML à copier. Le service **n'enregistre rien**.
- **R-ENR-3.** La page indique si la clé est synchronisable (indicateur BE), par exemple par un trousseau en ligne.

## 10. API du service

JSON en UTF-8. Corps limité à 64 Kio. Erreur :

```json
{"error": {"code": "merge_conflict", "message": "Conflit dans 1 fichier", "details": {"paths": ["roles/web/vhost.conf"]}}}
```

### 10.1 Sur `agent.sock`

| Route | Effet | Réponse |
|---|---|---|
| `POST /v1/requests` | déposer | 201 si `pending`, 202 si `preparing`, 200 si `duplicate` |
| `GET /v1/requests?agent=A` | liste des demandes de l'agent | 200 |
| `GET /v1/requests/{id}?agent=A&wait=S` | état ; attend un changement jusqu'à `S` secondes (0 à 50) | 200 |
| `GET /v1/requests/{id}/output?agent=A&offset=N` | journal de la tâche | 200 |
| `POST /v1/requests/{id}/cancel` | annuler, corps `{"agent": "agent-a"}` | 200, 409 si ni `preparing` ni `pending` |
| `GET /v1/health` | santé | 200 ou 503 |

Dépôt :

```json
{
  "kind": "run",
  "agent": "agent-a",
  "task": "1400",
  "reason": "Vérifier le nouveau vhost avant de l'appliquer",
  "run": {"template": "deploy-web", "limit": ["web1.example.org"], "check": true, "diff": true}
}
```

Pour un merge, `kind` vaut `merge` et `run` est remplacé par `"merge": {"message": "...", "merges": [{"repo": "playbooks", "revision": 1204}]}`.

État :

```json
{
  "id": "018f3c1e-7b2a-7c4d-9e5f-0123456789ab",
  "kind": "run",
  "task": "1400",
  "summary": "deploy-web, web1.example.org, simulation",
  "status": "done",
  "duplicate": false,
  "url": "https://approve.example.org/requests/018f3c1e-7b2a-7c4d-9e5f-0123456789ab",
  "created_at": "2026-01-15T10:00:00Z",
  "expires_at": "2026-01-15T10:30:00Z",
  "approved_by": "alice",
  "result": {"task_id": 7712, "semaphore_status": "success", "warnings": []},
  "error": null
}
```

- **R-API-1.** Un agent ne voit que ses demandes. Celle d'un autre répond 404, comme une demande inexistante.
- **R-API-2.** `output` renvoie `{"text", "next_offset", "complete"}`, 64 Kio au plus par appel, séquences ANSI retirées. Run pas encore lancé : texte vide, `complete` à `false` ; terminé sans avoir été lancé : texte vide, `complete` à `true`. Merge : 409 avec `no_output`, car son résultat complet est dans `result`.
- **R-API-3.** `summary` est construit par le service à partir du payload, jamais à partir de `reason` : 200 caractères au plus, sans saut de ligne, caractères de R-UI-3 remplacés.
- **R-API-4.** La liste répond `{"requests": [état, ...]}` : toutes les demandes non terminées, puis les 50 dernières terminées, les plus récentes en tête.

### 10.2 Sur `human.sock`

| Route | Effet | Session |
|---|---|---|
| `GET /login`, `POST /api/login/options`, `POST /api/login` | connexion | non |
| `POST /api/logout` | déconnexion | oui |
| `GET /` | liste | oui |
| `GET /requests/{id}` | détail | oui |
| `POST /api/requests/{id}/challenge` | obtenir un challenge, corps `{"payload_sha256": "..."}` | oui |
| `POST /api/requests/{id}/approve` | envoyer la signature | oui |
| `POST /api/requests/{id}/reject` | refuser, commentaire facultatif de 500 caractères | oui |
| `GET /enroll`, `POST /api/enroll/options` | enregistrement | non |
| `GET /static/{fichier}` | CSS et JavaScript | non |

### 10.3 Codes d'erreur

| HTTP | Codes |
|---|---|
| 400 | `invalid_request`, `invalid_extra_vars` |
| 401 | `not_authenticated`, `signature_invalid` |
| 403 | `origin_invalid`, `unknown_agent`, `template_denied` |
| 404 | `not_found`, `template_not_found`, `repository_not_found`, `branch_not_found` |
| 409 | `branch_moved`, `not_pending`, `payload_mismatch`, `merge_conflict`, `nothing_to_merge`, `override_not_allowed`, `template_ambiguous`, `template_unsupported`, `no_output` |
| 413 | `body_too_large`, `diff_too_large` |
| 429 | `too_many_pending`, `too_many_attempts` |
| 502 | `svn_error`, `semaphore_error` |

### 10.4 Codes de résultat

Ils apparaissent dans `error.code` ou `result.warnings` d'une demande, jamais comme réponse HTTP.

| État | Codes |
|---|---|
| `refused` | tout code de 10.3 levé par la préparation, `prepare_timeout`, `interrupted`, `duplicate_pending` |
| `stale` | `source_changed`, avec dans `details` la liste des champs du payload qui diffèrent |
| `failed`, avant l'exécution | `svn_error`, `semaphore_error`, `interrupted` |
| `failed`, run | `task_rejected` (refus de Semaphore), `params_mismatch`, `task_failed`, `task_stopped` |
| `failed`, merge | `trunk_moved`, `svn_error` |
| `unknown` | `dispatch_unconfirmed`, `commit_unconfirmed`, `follow_timeout` |
| avertissement | `revision_mismatch` |

- **R-API-6.** Le service n'utilise aucun code hors de 10.3 et 10.4. Un test compare ces listes au code source.

**R-API-5.** Un message d'erreur ne contient ni secret, ni chemin local, ni trace Python.

## 11. Page de signature

Interface en français, utilisable sur ordinateur et sur téléphone. Une demande `preparing` ou `refused` apparaît dans la liste, sans bouton.

### 11.1 Liste

Demandes `pending` d'abord, la plus ancienne en tête, puis les 100 dernières terminées. Colonnes : type, agent, tâche, résumé, état, temps restant. Mise à jour toutes les 5 s.

### 11.2 Détail d'un run, dans cet ordre

1. Phrase de résumé : « Exécuter **deploy-web** sur **web1.example.org** en **simulation** ».
2. Cible, d'après `effective`. Sans `limit`, ou si `limit` contient `all` ou `*` : encadré d'alerte « **Tout l'inventaire** ».
3. Mode : « Simulation » ou « **Modification réelle** ».
4. Tags, variables, playbook, révision du code. Une valeur qui vient du template et non de la demande porte la mention « défaut du template ». `arguments` du template, s'il n'est pas `[]`, est affiché en alerte : il peut contenir n'importe quelle option. Environnements et inventaire sont affichés par leur nom, avec la mention « contenu non affiché, contrôlé par empreinte ».
5. Agent, tâche, dates.
6. Motif, sous le titre « Texte de l'agent, non vérifié ».
7. Boutons « Refuser » et « Signer et exécuter ».

### 11.3 Détail d'un merge, dans cet ordre

1. Phrase de résumé : « Fusionner **1 branche** dans **playbooks** : 3 fichiers modifiés, 1 ajouté ».
2. Points d'attention : fichiers binaires avec taille et empreinte, suppressions, propriétés `svn:externals`, `svn:executable` et `svn:special`, caractères invisibles.
3. Par dépôt : révisions, liste des fichiers, diff complet. `svn:mergeinfo` est replié, mais consultable.
4. Message de commit, agent, tâche, motif, boutons, comme pour un run.

### 11.4 Règles d'affichage

- **R-UI-1.** Tout ce qui est affiché comme action vient du payload stocké et du diff dont l'empreinte est dans le payload.
- **R-UI-2.** Toute donnée est affichée comme du texte. Pas de Markdown, pas de lien créé à partir d'une donnée. En JavaScript : `textContent`, jamais `innerHTML`.
- **R-UI-3.** Les caractères de contrôle (sauf tabulation et saut de ligne), bidirectionnels ou invisibles (U+200B à U+200F, U+202A à U+202E, U+2060 à U+2069, U+FEFF) sont remplacés par leur code visible, par exemple `⟨U+202E⟩`, et déclenchent une alerte.
- **R-UI-4.** Un diff n'est jamais abrégé sans le dire. Une partie repliée indique son nombre de lignes.
- **R-UI-5.** « Signer » est inactif tant que la page n'est pas entièrement chargée, et dès que la demande n'est plus `pending`.
- **R-UI-6.** À l'ouverture du détail, le service refait le contrôle de fraîcheur. S'il échoue : `stale`.
- **R-UI-7.** Aucune ressource externe : ni police, ni script, ni image.

**R-UI-8.** En-têtes sur toutes les réponses de `human.sock` :

```text
Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'
X-Frame-Options: DENY
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Cache-Control: no-store
Cross-Origin-Opener-Policy: same-origin
Cross-Origin-Resource-Policy: same-origin
Permissions-Policy: publickey-credentials-get=(self), publickey-credentials-create=(self)
```

## 12. Stockage et journal

- **R-DB-1.** SQLite dans `state_dir`, mode `0600`, `journal_mode=WAL`, `synchronous=FULL`, `foreign_keys=ON`.
- **R-DB-2.** Tables `requests`, `approvals`, `challenges`, `sessions`, `credential_counters`, `events`. Schéma versionné par `PRAGMA user_version`. Une base plus récente que le programme empêche le démarrage.
- **R-DB-3.** Demandes, approbations et événements ne sont jamais supprimés. Challenges et sessions expirés le sont.
- **R-LOG-1.** Journal sur la sortie standard, une ligne JSON par événement : `ts`, `level`, `event`, `request_id`, `agent`, `user`, `details`.
- **R-LOG-2.** Événements obligatoires : `service.started`, `service.stopped`, `request.created`, `request.refused`, `request.state_changed`, `approval.verified`, `approval.refused` (avec la raison), `login.succeeded`, `login.failed`, `execution.dispatched`, `execution.finished`, `recovery.action`.
- **R-LOG-3.** Jamais dans le journal : jetons, cookies, contenu des diffs, valeurs d'`extra_vars`.

## 13. Exploitation

- **R-OPS-1.** `angel-service --config FICHIER`, au premier plan. `--check-config` valide et sort. `--version` affiche la version.
- **R-OPS-2.** Codes de sortie : 0 arrêt normal, 2 configuration invalide, 3 verrou déjà pris, 1 autre erreur.
- **R-OPS-3.** `/v1/health` vérifie la base en écriture. Il donne la version du service et l'état de svn et de Semaphore, testés au plus une fois par minute, sans passer à 503 s'ils sont en panne.
- **R-OPS-4.** Aucune mise à jour automatique, aucune télémétrie, aucune connexion autre que svn et Semaphore.
- **R-OPS-5.** TLS toujours vérifié. Aucune option pour le désactiver.

## 14. Qualité

Même niveau que [kenboard](https://github.com/lduchosal/kenboard). Les contrôles, les seuils et la méthode sont dans [quality.md](quality.md), qui fait partie de cette spécification.

- **R-QUA-1.** `./scripts/publish.sh --quality` lance tous les contrôles de quality.md et s'arrête au premier échec. Tous ses seuils sont bloquants.
- **R-QUA-2.** Un niveau atteint ne redescend pas. Aucun seuil ni aucune exception n'est modifié sans l'accord du mainteneur, donné comme l'explique quality.md.
- **R-QUA-3.** Chaque `noqa` ou `type: ignore` porte sa raison.
- **R-QUA-4.** GitHub Actions lance les contrôles sur chaque PR, avec Python 3.12 et 3.13 sous Linux, et les tests sous FreeBSD 15, avec les paquets du système pour les dépendances d'exécution. Les tests de bout en bout dans Chromium sont obligatoires sous Linux seulement. La CI ne lance rien sous macOS (décision du mainteneur, 21 décembre 2026 : les runners macOS de GitHub ne sont pas attribués).
- **R-QUA-5.** Actions tierces fixées par empreinte de commit. Jeton en lecture seule par défaut. Pas de `pull_request_target`.
- **R-QUA-6.** Release créée à partir d'une étiquette posée par un humain. Elle contient un wheel par programme, le `.vsix` de l'extension, `SHA256SUMS` et une attestation de provenance. Aucune publication planifiée.

## 15. Tests obligatoires

Le nom de chaque test contient son identifiant. Utiliser de **vrais** dépôts svn temporaires avec `svnserve` et des droits par chemin, un faux serveur Semaphore qui reproduit l'annexe B, et l'authentificateur virtuel de Chromium pour les tests de bout en bout.

| Id | Cas | Attendu |
|---|---|---|
| T-SIG-1 | signature renvoyée deux fois | seconde refusée, une seule exécution |
| T-SIG-2 | signature de la demande A envoyée pour B | refus |
| T-SIG-3 | signature de connexion envoyée comme approbation | refus |
| T-SIG-4 | origine différente, `crossOrigin: true`, `topOrigin` présent | refus, un test par cas |
| T-SIG-5 | UV à 0 ; UP à 0 | refus |
| T-SIG-6 | clé inconnue ; clé d'un autre utilisateur ; clé retirée de la configuration | refus |
| T-SIG-7 | compteur égal ou inférieur | refus |
| T-SIG-8 | challenge expiré ; demande expirée entre challenge et signature | refus |
| T-SIG-9 | deux approbations simultanées | une seule exécution |
| T-SIG-10 | vecteurs de l'annexe A | valeurs identiques |
| T-STA-1 | toutes les transitions non prévues | refusées, test exhaustif |
| T-RUN-1 | template modifié entre dépôt et signature ; `trunk` modifié | `stale`, aucun `POST` |
| T-RUN-2 | chaque forme interdite d'`extra_vars`, imbriquée | refus |
| T-RUN-3 | `limit` avec `@fichier`, `~regex`, espace, virgule | refus |
| T-RUN-4 | `limit` demandé, template qui l'interdit | `override_not_allowed` |
| T-RUN-5 | tâche créée avec d'autres `params` | arrêt, `params_mismatch` |
| T-RUN-6 | coupure pendant le `POST`, tâche créée ; non créée | suivie ; `unknown` ; **un seul** `POST` |
| T-RUN-7 | `check` avec `hide_dry_run`, `diff` avec `hide_diff` | `override_not_allowed`, aucun `POST` |
| T-RUN-8 | demande sans `limit` ni `tags`, template qui en a | `effective` et page montrent ceux du template |
| T-RUN-9 | chaque champ de `task_params` modifié après le dépôt, y compris un champ inconnu | `stale` |
| T-RUN-10 | template d'une autre `app` | `template_unsupported` |
| T-RUN-11 | contenu d'un environnement, d'un inventaire ou d'un dépôt modifié sans changer son numéro ; ordre des environnements inversé | `stale`, aucun `POST` |
| T-RUN-12 | template ou inventaire d'un autre dépôt | `template_unsupported` |
| T-MRG-1 | conflit de texte, de propriété, d'arborescence | `merge_conflict` |
| T-MRG-2 | branche modifiée après le dépôt ; `trunk` modifié | `stale` |
| T-MRG-3 | `trunk` modifié entre le contrôle et le commit | `trunk_moved`, rien n'est committé |
| T-MRG-4 | fichier binaire remplacé par un autre | empreinte différente, `stale` |
| T-MRG-5 | deux dépôts, échec du second | premier `committed`, second `failed` |
| T-MRG-6 | noms avec espace, accent, `@`, `-` en tête | traités correctement |
| T-MRG-7 | ajout de `svn:externals`, de `svn:executable`, d'un lien symbolique | signalés sur la page |
| T-MRG-8 | second merge de la même branche après correction | seuls les nouveaux changements |
| T-REQ-1 | préparation de plus de 45 s, réussie ; en échec ; trop longue | 202, puis `pending` ; `refused` avec le code |
| T-REQ-2 | même dépôt pendant la préparation | même demande, `duplicate` |
| T-REQ-3 | arrêt pendant la préparation | `refused` avec `interrupted`, dossier réutilisable |
| T-REC-1 | arrêt brutal (`SIGKILL`) à **chaque** étape de 6.3 et 7.4 | jamais deux exécutions |
| T-API-1 | chaque route humaine sur `agent.sock`, et inversement | 404 |
| T-API-2 | agent A lit ou annule une demande de B | 404 |
| T-API-3 | `POST` humain sans `Origin`, ou avec un autre | 403 |
| T-API-4 | `output` d'un merge ; d'un run non lancé, en cours, expiré | 409 ; 200 avec le bon `complete` |
| T-SES-1 | 50 échecs de connexion depuis une adresse | cette adresse reçoit 429, une autre se connecte et signe |
| T-ARC-1 | droits et groupe des sockets, dès leur création ; arrêt propre ; redémarrage après `SIGKILL` | `0660`, bon groupe ; sockets supprimés ; redémarrage réussi |
| T-API-5 | codes levés par le service comparés à 10.3 et 10.4 | aucun code absent des listes |
| T-UI-1 | `<script>`, HTML et attributs dans motif, chemin, diff, variables | affichés comme du texte |
| T-UI-2 | caractères bidirectionnels et invisibles | visibles, avec alerte |
| T-UI-3 | en-têtes de R-UI-8 sur chaque réponse, erreurs comprises | présents |
| T-LOG-1 | secrets de test recherchés dans journal, erreurs et réponses | absents |
| T-E2E-1 | parcours complet run et merge : dépôt, connexion, signature, résultat | `done` |

## 16. Livraison

Une PR par lot, dans cet ordre. Chaque lot passe tous les contrôles.

| Lot | Contenu | Terminé quand |
|---|---|---|
| 0 | vérifications de l'annexe C, sans code définitif | réponses écrites dans une issue |
| 1 | dépôt, CI, contrôles qualité, configuration | un commit fautif est bloqué |
| 2 | demandes, forme canonique, états, stockage | T-STA-1, T-SIG-10 |
| 3 | connexion, signature, pages, enregistrement | T-SIG, T-UI |
| 4 | run et reprise | T-RUN, T-REC-1 pour les runs |
| 5 | MCP | [specification-mcp.md](specification-mcp.md), T-MCP, T-E2E-1 pour un run. **Première release utilisable** |
| 6 | merge et reprise | T-MRG, T-REC-1 complet. Version 1.0.0 |
| 7 | extension | [specification-extension.md](specification-extension.md), section 10. Peut commencer après le lot 5 |
| CLI-1, CLI-2 | CLI | [specification-cli.md](specification-cli.md), section 10. Peuvent commencer après le lot 1 |

La version 1.0.0 est acceptée si chaque exigence `R-` renvoie à au moins un test dans un tableau du dépôt, si tous les tests de la section 15 et ceux du MCP passent, et si la documentation explique l'installation, la configuration et l'enregistrement d'une clé.

## Annexe A. Vecteurs de test

Payload canonique, 1145 octets, sur une seule ligne :

```text
{"agent":"agent-a","code":{"repo":"playbooks","revision":1200},"effective":{"limit":["web1.example.org"],"skip_tags":[],"tags":["vhost"]},"extra_vars":{"motd":"été"},"kind":"run","params":{"check":true,"diff":true,"limit":["web1.example.org"],"skip_tags":[],"tags":[]},"project_id":1,"sources":{"environments":[{"id":5,"name":"web","sha256":"dd470bedf3a00c801f812336e14d7ddcb899f558aa4a097f74726a8d7bb7cb3d"}],"inventory":{"id":3,"name":"production","sha256":"d3b1bf887222a7ad537188a7f838cb121f0c36a1b9d388ba986dd3c9ff0f7e6a"},"repository":{"id":4,"name":"playbooks","sha256":"666a8ff5ae78b525db35cde387d781f8b97ece56ce393d8726bee1d444135617"}},"task":"1400","template":{"allow_override_args_in_task":false,"app":"ansible","arguments":"[]","environment_ids":[5],"git_branch":null,"id":42,"inventory_id":3,"name":"deploy-web","playbook":"deploy-web.yml","repository_id":4,"runner_tag":null,"task_params":{"allow_debug":false,"allow_override_inventory":false,"allow_override_limit":true,"allow_override_skip_tags":true,"allow_override_tags":true,"limit":["web"],"skip_tags":[],"tags":["vhost"]},"type":null,"working_directory":null},"version":1}
```

| Donnée | Valeur hexadécimale |
|---|---|
| `payload_sha256` | `b41ecbd5c349cb57b95b82e2d7a1bf699d29e270dec5c0b30b8996d3d6b7d29f` |
| `id` | `018f3c1e7b2a7c4d9e5f0123456789ab` |
| `nonce` | `000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f` |
| Challenge d'approbation | `1d2070da133987eb146c54139fb40fbed6c48ee23a06394cbd247ac827bfda1b` |
| Challenge de connexion, même nonce | `89ef462a1dbe6dbbbc1b9ee7edd5233dfb9ddec0e5eb1bec8e6e3d915df8af39` |

Empreintes de `sources`, calculées sur ces lignes :

```text
{"env":null,"id":5,"json":"{\"motd\":\"bonjour\"}","name":"web","secret_storage_id":null,"secret_storage_key_prefix":null,"secrets":[{"name":"api_key","type":"var"}],"sync_paths":[]}
{"become_key_id":null,"id":3,"inventory":"hosts","name":"production","repository_id":null,"runner_tag":null,"ssh_key_id":7,"type":"file","variables":null}
{"git_branch":"trunk","git_url":"svn+ssh://svn@svn.example.org/playbooks","id":4,"name":"playbooks","ssh_key_id":7}
```

| Source | SHA-256 |
|---|---|
| environnement | `dd470bedf3a00c801f812336e14d7ddcb899f558aa4a097f74726a8d7bb7cb3d` |
| inventaire | `d3b1bf887222a7ad537188a7f838cb121f0c36a1b9d388ba986dd3c9ff0f7e6a` |
| dépôt | `666a8ff5ae78b525db35cde387d781f8b97ece56ce393d8726bee1d444135617` |

## Annexe B. Comportements constatés

Constatés le 20 décembre 2026, avec Semaphore 2.21 et Subversion 1.15.

**Semaphore**

- Un template renvoie `id`, `name`, `app`, `playbook`, `arguments` (chaîne), `inventory_id`, `repository_id`, `environment_id`, `environment_ids`, `allow_override_args_in_task` et `task_params`.
- `task_params` peut contenir `allow_debug`, `allow_override_inventory`, `allow_override_limit`, `allow_override_tags`, `allow_override_skip_tags`, `limit`, `tags`, `skip_tags`, `hide_dry_run`, `hide_diff` et des réglages Galaxy.
- Un paramètre non autorisé est accepté par l'API, conservé dans la tâche, puis ignoré au lancement. La relecture de l'étape 5 (section 6.3) ne le détecte donc pas : seul R-RUN-4 protège.
- `environment_id` est une copie du premier élément d'`environment_ids`, calculée à la lecture. Le lancement n'utilise que la liste.
- L'API renvoie le nom et le type des secrets d'un environnement, jamais leur valeur.
- Le rôle *Task Runner* peut lire les templates, les environnements, les inventaires, les dépôts, les tâches et leur journal, lancer et arrêter une tâche. Il ne peut modifier ni template, ni inventaire, ni environnement.
- Une tâche renvoie `id`, `template_id`, `status`, `user_id`, `created`, `start`, `end`, `commit_hash`, `message` et `params`, par exemple `{"limit": ["web1"]}`.
- États non terminaux : `waiting`, `starting`, `waiting_confirmation`, `confirmed`, `rejected`, `running`, `stopping`. Terminaux : `success`, `error`, `stopped`.
- `GET .../tasks/{id}/output` renvoie une liste de `{id, task_id, time, output, stage_id}`.

**Subversion**

- Deux préparations indépendantes du même merge donnent un diff identique à l'octet près, même si le dépôt a avancé ailleurs, et aussi après réutilisation du dossier.
- Un fichier binaire modifié n'apparaît que par « Cannot display: file marked as a binary type ».
- Si un autre commit a touché `trunk` après la préparation, même sur un autre fichier, le commit du merge est refusé (`E155011`, `E160028`), car il modifie `svn:mergeinfo` à la racine.

## Annexe C. Vérifications du lot 0

Faites le 20 décembre 2026, par lecture du code de Semaphore 2.21 et de `webauthn` 3.1, et par essai avec `uvicorn` 0.56 sous FreeBSD 15.

| Question | Réponse | Effet |
|---|---|---|
| `message` d'une tâche conservé et renvoyé ? | oui | R-REC-2 |
| *Task Runner* suffisant ? | oui | annexe B |
| Paramètre non autorisé ignoré ou refusé ? | **ignoré en silence**, `--check` compris | R-RUN-4, R-RUN-12 |
| `crossOrigin` et `topOrigin` exposés ? | le premier seulement, sans contrôle | R-SIG-8 |
| Deux `uvicorn` dans un processus ? | oui, arrêt propre, requêtes en cours terminées | R-ARC-3 pour les droits |

**Reste ouvert :** la suite complète sous FreeBSD 15. Toutes les dépendances d'exécution y ont un paquet ; à confirmer par la CI dès le lot 1.
