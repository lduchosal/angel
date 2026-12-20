# Spécification de l'extension angel pour code-server

Version 1.0-rc2, 20 décembre 2026. Destiné au développeur. Complète la [spécification d'angel-service](specification-service.md), dont elle reprend le vocabulaire, les états et les conventions (**DOIT**, identifiants `R-`, questions dans une issue avant de coder).

## 1. But

L'humain travaille dans code-server (VS Code dans le navigateur) pendant que l'agent dépose des demandes. L'extension lui évite de surveiller une autre page :

1. elle signale qu'une demande attend sa signature ;
2. elle ouvre la page de signature, dans un onglet du navigateur ;
3. elle montre ensuite le résultat et le journal.

## 2. Ce que l'extension ne fait pas

L'extension tourne sous le **même compte système que l'agent**. L'agent peut la modifier, lire son jeton et falsifier ce qu'elle affiche. C'est donc un confort, **pas une barrière de sécurité**. Si elle est absente, en panne ou compromise, les propriétés P1 à P3 du service tiennent toujours.

- **R-EXT-1.** Aucune signature, aucun appel WebAuthn, aucune session humaine, aucun accès à `human.sock`.
- **R-EXT-2.** Aucun bouton « Signer », « Approuver » ou « Refuser ». Ces actions n'existent que sur la page de signature.
- **R-EXT-3.** Aucune webview, et jamais la page de signature dans une iframe. L'agent pourrait en masquer une partie ; la page l'interdit d'ailleurs (`frame-ancestors 'none'`).
- **R-EXT-4.** Ne pas afficher le motif de l'agent ni le diff. L'humain juge sur la page de signature, pas sur un résumé.
- **R-EXT-5.** L'extension ne dépose pas de demande. C'est le rôle de l'agent, par le MCP.

## 3. Fonctionnement

```text
navigateur ─────────── onglet ──────────▶ page de signature (HTTPS)
    │
code-server
    └─ extension ──HTTP, jeton de l'agent──▶ angel-mcp, 127.0.0.1, /client/v1
```

**R-EXT-6.** L'extension appelle uniquement les routes `requests` de la [section 6 du MCP](specification-mcp.md#6-routes-pour-lextension-et-le-cli). Elle utilise le jeton de l'agent : elle ne voit donc que ses demandes, et n'a aucun droit de plus que lui.

**R-EXT-7.** Elle s'exécute côté serveur (`"extensionKind": ["workspace"]`), car `127.0.0.1` désigne la machine de code-server.

### 3.1 Technique

| Sujet | Choix imposé |
|---|---|
| Langage | JavaScript avec types JSDoc, vérifiés par `tsc --noEmit` en mode strict |
| Dépendances d'exécution | aucune ; `fetch` de Node |
| Étape de build | aucune ; les sources sont livrées telles quelles |
| Compatibilité | `engines.vscode` : `^1.90.0` ; Node ≥ 22 ; code-server 4.150 sous FreeBSD et Linux |
| Outils | `biome`, `typescript`, `node --test`, `@vscode/vsce` |
| Activation | `onStartupFinished` |
| Espace non approuvé | `"untrustedWorkspaces": {"supported": false}` |
| Espace virtuel | `"virtualWorkspaces": false` |

```text
extension/
  package.json  jsconfig.json  biome.json  README.md  LICENSE
  media/angel.svg
  src/extension.js   activation, commandes
  src/config.js      lecture et contrôle des réglages
  src/api.js         appels HTTP, erreurs
  src/store.js       demandes connues, changements d'état
  src/tree.js        vue en arbre
  src/notify.js      notifications, barre d'état
  src/output.js      journal en lecture seule
  test/
```

**R-EXT-8.** `config.js`, `api.js` et `store.js` n'importent pas `vscode`, pour être testés sans éditeur.

## 4. Réglages

| Réglage | Défaut | Règle |
|---|---|---|
| `angel.url` | `http://127.0.0.1:8750` | `http`, hôte `127.0.0.1` ou `[::1]` seulement |
| `angel.tokenFile` | vide | chemin absolu ; fichier refusé s'il est lisible par le groupe ou les autres |
| `angel.approveOrigin` | vide | origine `https`, sans chemin |
| `angel.refreshSeconds` | 10 | 5 à 300 |
| `angel.notifications` | `true` | active les notifications |

- **R-EXT-9.** Ces réglages ont la portée `machine` : un fichier `.vscode/settings.json` du projet ne peut pas les changer.
- **R-EXT-10.** Le jeton est lu dans le fichier à chaque démarrage et après une réponse 401. Il n'est jamais copié dans les réglages, le journal, un message ou une URL.
- **R-EXT-11.** Réglage manquant ou invalide : la vue affiche ce qui manque et un bouton vers les réglages. Pas de notification, pas d'appel réseau.

## 5. Interface

Textes en français. Icônes et couleurs du thème (`ThemeIcon`, `ThemeColor`) uniquement.

### 5.1 Vue « Demandes »

Une icône « angel » dans la barre d'activités ouvre un arbre à trois groupes :

| Groupe | États | Ouvert par défaut |
|---|---|---|
| À signer | `pending` | oui |
| En cours | `preparing`, `approved`, `running` | oui |
| Terminées | tous les autres | non |

Ligne : `#1400 deploy-web, web1.example.org, simulation`. Description à droite : temps restant pour `pending` (« 12 min »), sinon l'état en français.

| État | Libellé | Icône |
|---|---|---|
| `preparing` | en préparation | `loading~spin` |
| `refused` | dépôt impossible | `error` |
| `pending` | à signer | `key` |
| `approved` | signée | `check` |
| `running` | en cours | `sync~spin` |
| `done` | terminée | `pass` |
| `failed` | échec | `error` |
| `unknown` | **à vérifier** | `question` |
| `rejected` | refusée | `circle-slash` |
| `cancelled` | annulée | `circle-slash` |
| `expired` | expirée | `clock` |
| `stale` | périmée | `history` |

Infobulle, en texte simple : type, tâche, résumé, état, dates, signataire, erreur ou avertissements.

- **R-EXT-12.** Un badge sur l'icône donne le nombre de demandes à signer.
- **R-EXT-13.** Groupe vide : masqué. Aucune demande : « Aucune demande ».
- **R-EXT-14.** État inconnu de l'extension : affiché tel quel dans « Terminées », sans erreur.

### 5.2 Commandes

| Commande | Titre | Disponible |
|---|---|---|
| `angel.open` | Ouvrir la page de signature | toute demande ; clic sur une ligne « À signer » |
| `angel.output` | Afficher le journal | run `running`, `done`, `failed` ou `unknown` |
| `angel.cancel` | Annuler la demande | `preparing` ou `pending`, après confirmation |
| `angel.copyId` | Copier l'identifiant | toute demande |
| `angel.refresh` | Actualiser | toujours |
| `angel.openNext` | Ouvrir la prochaine demande à signer | au moins une `pending` |

**R-EXT-15.** Aucun raccourci clavier par défaut.

### 5.3 Barre d'état

Visible seulement s'il y a une demande à signer : `$(key) 2 à signer`. Un clic lance `angel.openNext`, qui ouvre la demande qui expire en premier. Si `angel-mcp` ne répond pas : `$(warning) angel injoignable`.

### 5.4 Notifications

| Événement | Niveau | Texte | Bouton |
|---|---|---|---|
| nouvelle demande | information | « Demande à signer, tâche #1400 » | Ouvrir |
| plusieurs nouvelles à la fois | information | « 3 demandes à signer » | Afficher |
| passage à `failed` | erreur | « Échec, tâche #1400 » | Journal (run) ou Ouvrir (merge) |
| passage à `unknown` | avertissement | « Résultat à vérifier, tâche #1400 » | Ouvrir |

- **R-EXT-16.** Une notification contient uniquement ces textes fixes, des nombres et le numéro de tâche. VS Code transforme `[texte](adresse)` en lien dans les notifications : y mettre une donnée libre permettrait un faux lien.
- **R-EXT-17.** Une notification par demande et par événement. Au démarrage, les demandes déjà `pending` donnent une seule notification groupée ; les autres états n'en donnent aucune.
- **R-EXT-18.** Pas de notification pour `preparing`, `refused`, `done`, `rejected`, `cancelled`, `expired` et `stale` : la vue suffit.

### 5.5 Journal

**R-EXT-19.** Le journal s'ouvre dans un document en lecture seule (`TextDocumentContentProvider`, schéma `angel-output`). Il se complète tant que la tâche tourne. Au-delà de 2 Mio, garder la fin et écrire en première ligne que le début manque.

## 6. Ouverture de la page de signature

- **R-EXT-20.** Uniquement par `vscode.env.openExternal`, après un clic de l'humain. Jamais d'ouverture automatique.
- **R-EXT-35.** code-server demande une confirmation avant d'ouvrir un site inconnu. Le README explique comment l'éviter : « Configurer les domaines approuvés » dans ce dialogue, ou l'option `link-protection-trusted-domains` de code-server avec l'origine exacte de la page.
- **R-EXT-21.** L'`url` reçue DOIT avoir exactement l'origine `angel.approveOrigin`, le chemin `/requests/` suivi de l'identifiant de la demande, et ni paramètre ni fragment. Sinon, ne pas ouvrir et afficher une erreur.
- **R-EXT-22.** Le README explique à l'humain de vérifier l'adresse dans le navigateur avant de signer, et pourquoi : l'extension n'est pas digne de confiance. Une fausse page ne peut pas obtenir de signature valable, car la clé FIDO2 est liée au vrai nom d'hôte, mais elle peut tromper sur le reste.

## 7. Réseau

- **R-EXT-23.** Interroger la liste toutes les `refreshSeconds`, même si la fenêtre n'a pas le focus. Un seul appel de liste à la fois.
- **R-EXT-24.** Délai de 10 s par appel. Après une erreur, doubler l'attente à chaque échec, jusqu'à 5 min. Retour au rythme normal après un succès ou `angel.refresh`.
- **R-EXT-25.** Pendant une panne, garder la dernière liste, avec la mention « données de 14:32 ». Pas de notification d'erreur répétée.
- **R-EXT-26.** Redirections refusées. Réponse limitée à 1 Mio. JSON contrôlé champ par champ avant usage ; une demande mal formée est ignorée et signalée dans le canal de sortie « angel ».
- **R-EXT-27.** `POST .../cancel` n'est jamais réessayé. Après une réponse 409, actualiser et afficher le nouvel état.
- **R-EXT-28.** Aucune télémétrie ni autre connexion. À la désactivation, tous les minuteurs et appels en cours sont arrêtés.

## 8. Affichage des données

- **R-EXT-29.** Toute donnée reçue est affichée comme du texte : jamais dans un `MarkdownString`, ni dans un texte de barre d'état ou de notification.
- **R-EXT-30.** Les caractères de la règle R-UI-3 sont remplacés de la même façon, même si le service l'a déjà fait.

## 9. Qualité et livraison

- **R-EXT-31.** Les règles de [quality.md](quality.md) et de la [section 14 du service](specification-service.md#14-qualité) s'appliquent : seuils de taille, de complexité et de couverture, SonarCloud, épinglage des actions, accord avant toute exception. `./scripts/publish.sh --quality` inclut l'extension.
- **R-EXT-32.** L'extension a son propre numéro de version. La documentation indique la version minimale d'angel-mcp.
- **R-EXT-33.** Livraison : un `.vsix` et son SHA-256 dans la release GitHub, installable par `code-server --install-extension fichier.vsix`. Pas de publication sur une place de marché. Le nom de `publisher` est fourni par le commanditaire.
- **R-EXT-34.** Le `.vsix` ne contient que les fichiers de la section 3.1, sans les tests ni les fichiers de configuration des outils. La CI en vérifie la liste.

## 10. Tests et acceptation

| Id | Cas | Attendu |
|---|---|---|
| T-EXT-1 | `url` avec autre origine, `http`, autre identifiant, paramètre, `javascript:` | rien n'est ouvert, erreur affichée |
| T-EXT-2 | `angel.url` vers un autre hôte ou en `https` | refus, aucun appel |
| T-EXT-3 | réglages `angel.*` dans le projet | ignorés |
| T-EXT-4 | fichier du jeton absent, vide, lisible par le groupe | message dans la vue, aucun appel |
| T-EXT-5 | jeton changé sur disque, puis réponse 401 | relu une fois, puis erreur si nouveau refus |
| T-EXT-6 | `summary` avec lien Markdown, `$(key)`, HTML, caractères bidirectionnels | affiché comme du texte |
| T-EXT-7 | nouvelle demande, trois nouvelles, démarrage avec deux `pending` | une seule notification à chaque fois, textes de 5.4 |
| T-EXT-8 | chaque état, et un état inventé | bon groupe, bon libellé |
| T-EXT-9 | panne puis retour d'angel-mcp | attentes de R-EXT-24, liste conservée, puis mise à jour |
| T-EXT-10 | JSON invalide, champ manquant, réponse de 2 Mio, redirection | aucune exception non gérée, anciennes données gardées |
| T-EXT-11 | annulation confirmée, abandonnée, réponse 409 | un seul appel, aucun, état actualisé |
| T-EXT-12 | journal de 3 Mio ; journal qui avance | début signalé absent ; suite ajoutée |
| T-EXT-13 | désactivation pendant un appel | appel annulé, aucun minuteur restant |
| T-EXT-14 | jeton de test recherché dans tous les affichages et journaux | absent |
| T-EXT-15 | recherche de `createWebviewPanel`, `registerWebviewViewProvider` et `navigator.credentials` dans les sources | absents |
| T-EXT-16 | bout en bout dans un vrai code-server, avec Chromium : notification, ouverture, signature, résultat | l'état « terminée » apparaît sans action |

T-EXT-1 à T-EXT-15 utilisent un faux serveur HTTP et un faux module `vscode`. T-EXT-16 réutilise l'environnement de T-E2E-1.

L'extension est acceptée quand chaque exigence `R-EXT` renvoie à un test ou, pour la documentation, à une section du README, et quand tous ces tests passent.

## 11. Vérifications

Lues le 20 décembre 2026 dans le code de code-server 4.150, sans essai dans un navigateur :

- `openExternal` passe par la confirmation des domaines approuvés (R-EXT-35).
- Un réglage de portée `machine` n'est pas lu dans les fichiers du projet. T-EXT-3 le confirme par un test.

**Reste ouvert, non bloquant :** badge de la vue et barre d'état dans un navigateur et sur tablette. À contrôler pendant le développement ; en cas de défaut, la liste des demandes reste la référence.
