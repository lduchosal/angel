# angel pour code-server

Signale les demandes angel à signer, ouvre leur page de signature dans un onglet du
navigateur, puis montre le résultat et le journal. Spécification :
`doc/specification-extension.md` du dépôt angel.

## Ce n'est pas une barrière de sécurité

L'extension tourne sous le **même compte que l'agent**. L'agent peut la modifier,
lire son jeton et falsifier ce qu'elle affiche. Elle ne signe rien, n'affiche ni le
motif ni le diff, et n'a aucun bouton « Signer » ou « Refuser » : vous jugez et signez
uniquement sur la page de signature.

## Vérifiez l'adresse avant de signer

Avant de signer, vérifiez dans la barre d'adresse du navigateur que la page est bien
celle de votre service, par exemple `https://approve.example.org/requests/…`.

L'extension n'étant pas digne de confiance, elle pourrait ouvrir une fausse page. Une
fausse page ne peut pas obtenir de signature valable, car votre clé FIDO2 est liée au
vrai nom d'hôte. Elle peut en revanche vous tromper sur le reste : ce qui est demandé,
l'état d'une demande, ou vous inciter à agir ailleurs.

## Prérequis

- code-server 4.150 ou plus récent (VS Code 1.90 ou plus récent), sous FreeBSD ou Linux ;
- angel-mcp 1.0.0 ou plus récent, qui répond sur `127.0.0.1` ;
- le jeton de l'agent, dans un fichier lisible par son seul propriétaire.

## Installation

Téléchargez le `.vsix` de la release GitHub et vérifiez-le (`doc/release.md`), puis :

```sh
code-server --install-extension angel-code-server-<version>.vsix
```

## Réglages

Dans les réglages de l'utilisateur, sous « angel ». Ils ont la portée `machine` : un
fichier `.vscode/settings.json` du projet ne peut pas les changer.

| Réglage | Défaut | Rôle |
|---|---|---|
| `angel.url` | `http://127.0.0.1:8750` | adresse d'angel-mcp, `http` vers `127.0.0.1` ou `[::1]` seulement |
| `angel.tokenFile` | vide | chemin absolu du fichier du jeton (`chmod 600`) |
| `angel.approveOrigin` | vide | origine de la page de signature, par exemple `https://approve.example.org` |
| `angel.refreshSeconds` | 10 | intervalle d'interrogation, de 5 à 300 secondes |
| `angel.notifications` | vrai | notifications des demandes à signer et des résultats à vérifier |

Si un réglage manque ou est invalide, la vue « Demandes » le dit, avec un bouton vers
les réglages, et l'extension ne fait aucun appel.

## Éviter la confirmation de code-server

code-server demande une confirmation avant d'ouvrir un site inconnu. Pour ne plus la
voir, choisissez « Configurer les domaines approuvés » dans ce dialogue, ou lancez
code-server avec l'option `link-protection-trusted-domains` et l'origine exacte de la
page, par exemple :

```sh
code-server --link-protection-trusted-domains https://approve.example.org
```

## Utilisation

- L'icône « angel » de la barre d'activités ouvre la vue « Demandes » : À signer, En
  cours, Terminées. Un badge donne le nombre de demandes à signer.
- Un clic sur une demande à signer ouvre sa page dans le navigateur. La barre d'état
  ouvre celle qui expire en premier.
- Menu d'une demande : ouvrir la page, afficher le journal (run), annuler (en
  préparation ou à signer, après confirmation), copier l'identifiant.
- Pendant une panne d'angel-mcp, la vue garde la dernière liste et dit de quand elle
  date ; l'extension réessaie de plus en plus rarement, jusqu'à toutes les 5 minutes.
  « Actualiser » relance tout de suite.
