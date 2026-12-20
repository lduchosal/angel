# Installation, configuration et enregistrement d'une clé

Ce guide installe `angel-service` et `angel-mcp` sur un hôte FreeBSD 15. Les règles
citées (`R-…`) sont celles de [specification-service.md](specification-service.md)
et de [specification-mcp.md](specification-mcp.md). Les noms d'hôtes sont des
exemples : remplacez `example.org` par les vôtres.

## 1. Prérequis

- Python 3.12 ou plus récent, Subversion 1.14 ou plus récent ;
- les dépendances d'exécution, prises dans les paquets du système (§3.1) :
  `webauthn` 3.x, `starlette`, `uvicorn`, `httpx`, `jinja2` pour le service ;
  `mcp` 2.x, `httpx`, `starlette`, `uvicorn` pour le MCP ;
- Semaphore UI, avec un projet, un jeton d'API et le dépôt de playbooks ;
- nginx en HTTPS devant le service, sur un nom réservé à la signature, par exemple
  `approve.example.org` ;
- une clé FIDO2 ou une passkey par personne qui signe.

## 2. Comptes et dossiers

Deux comptes système distincts (R-ARC-1, R-MCP-1) : `angel-service` et `angel-mcp`.
Le compte du MCP appartient au groupe qui ouvre `agent.sock` ; celui de nginx au
groupe qui ouvre `human.sock`.

```sh
pw groupadd angelmcp
pw useradd angel-service -d /nonexistent -s /usr/sbin/nologin
pw useradd angel-mcp -g angelmcp -d /nonexistent -s /usr/sbin/nologin

install -d -o angel-service -m 0700 /var/db/angel-service
install -d -o angel-service -g wheel -m 0755 /var/run/angel-service
install -d -o root -g angel-service -m 0750 /usr/local/etc/angel-service
```

Le service refuse de démarrer si `state_dir` n'est pas un vrai dossier, à lui, fermé
au groupe et aux autres. Le dossier des sockets ne doit être modifiable que par le
service (R-ARC-3) : il y crée lui-même `agent.sock` et `human.sock` en mode `0660`,
avec le groupe configuré.

## 3. Installation des programmes

Depuis une release, installez le wheel de chaque programme. Vérifiez d'abord les
empreintes avec `SHA256SUMS`. La publication des releases (R-QUA-6) n'existe pas
encore : en attendant, construisez les wheels depuis le dépôt avec
`python -m build service` et `python -m build mcp`.

```sh
sha256 -c SHA256SUMS
pip install --no-deps angel_service-1.0.0-py3-none-any.whl
pip install --no-deps angel_mcp-1.0.0-py3-none-any.whl
```

`--no-deps` garde les dépendances des paquets du système. `angel-service --version`
et `angel-mcp --version` affichent la version installée.

## 4. Secrets

Chaque secret est dans son propre fichier, lisible par son seul propriétaire. Un
fichier ouvert au groupe ou aux autres empêche le démarrage (R-CFG-2).

```sh
install -o angel-service -m 0600 /dev/null /usr/local/etc/angel-service/semaphore.token
# Collez-y le jeton d'API de Semaphore, puis :
install -o angel-service -m 0600 svn.key /usr/local/etc/angel-service/svn.key
```

Le compte svn de cette clé doit pouvoir écrire dans `trunk`. C'est le seul compte qui
le peut (voir la section 7).

## 5. Configuration du service

Le fichier `/usr/local/etc/angel-service/angel.toml` suit le modèle du §4 de la
spécification. Une clé inconnue, absente ou hors bornes empêche le démarrage, avec un
message qui la nomme (R-CFG-1). Points à surveiller :

- `approval.origin` est l'URL publique de la page, en `https`, sans chemin ;
  `approval.rp_id` est **exactement** son hôte (R-CFG-3). Une clé enregistrée pour un
  `rp_id` ne fonctionne pas pour un autre : ne le changez plus ensuite ;
- `users.user_handle` est un identifiant aléatoire et fixe de 16 à 64 octets, en
  hexadécimal minuscule. Générez-le une fois par personne :
  `python3 -c "import secrets; print(secrets.token_hex(16))"` ;
- `agents.branch_prefix` est le seul endroit où l'agent peut écrire, par exemple
  `branches/agent-a/` ;
- `semaphore.code_repository` nomme, dans `[[repositories]]`, le dépôt dont Semaphore
  exécute le `trunk`, et `code_repository_id` est son numéro dans Semaphore (R-CFG-5) ;
- `svn.ssh_command` désigne la clé de la section 4, avec `-o BatchMode=yes`.

Vérifiez le fichier sans démarrer :

```sh
su -m angel-service -c 'angel-service --config /usr/local/etc/angel-service/angel.toml --check-config'
```

Codes de sortie (R-OPS-2) : 0 arrêt normal, 2 configuration invalide, 3 verrou déjà
pris par une autre instance, 1 autre erreur. Le service tourne au premier plan : un
superviseur (`daemon(8)` dans un script rc.d) le relance et collecte son journal,
une ligne JSON par événement sur la sortie standard.

## 6. nginx

nginx termine TLS et transmet tout au socket humain. Le service exige l'en-tête
`X-Real-IP` sur chaque requête (R-SES-6) et vérifie `Origin` sur chaque écriture.

```nginx
server {
    listen 443 ssl;
    server_name approve.example.org;
    # ssl_certificate et ssl_certificate_key de votre autorité

    location / {
        proxy_pass http://unix:/var/run/angel-service/human.sock:;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

Le service ajoute lui-même les en-têtes de sécurité, dont la CSP (R-UI-8) :
n'en ajoutez pas d'autres qui la contrediraient.

## 7. Droits svn de l'agent (R-CFG-6)

L'agent ne doit pouvoir écrire dans le `trunk` d'**aucun** dépôt de
`[[repositories]]`, méta-dépôt compris. Le service ne peut pas l'imposer : ce sont les
droits du serveur svn qui le font. Par exemple, dans le fichier `authz` :

```ini
[groups]
agents = agent-a

[playbooks:/]
@agents = r
angel = rw

[playbooks:/branches/agent-a]
agent-a = rw
```

Vérifiez-le avec les identifiants de l'agent, depuis l'hôte de l'agent, pour chaque
dépôt : la commande doit échouer.

```sh
svn mkdir -m "test des droits" svn+ssh://svn@svn.example.org/playbooks/trunk/angel-droits
```

Si elle réussit, corrigez les droits avant d'aller plus loin. Supprimez ensuite le
dossier créé avec le compte du service.

## 8. MCP

Créez un jeton par agent. La commande affiche le jeton et son empreinte, sans rien
écrire (R-MCP-7) :

```sh
angel-mcp --new-token
```

Donnez le jeton à l'agent, et seulement son empreinte au MCP, dans
`/usr/local/etc/angel-mcp/angel-mcp.toml` :

```toml
[mcp]
listen = "127.0.0.1:8750"
allowed_hosts = ["127.0.0.1:8750"]
service_socket = "/var/run/angel-service/agent.sock"
request_timeout_seconds = 55

[[agents]]
name = "agent-a"
token_sha256 = "empreinte affichée par --new-token"
```

Le nom de l'agent est le même que dans `[[agents]]` du service. Démarrez le MCP sous
le compte `angel-mcp` avec `angel-mcp --config …` ; `GET /health` répond 200 quand le
service répond.

## 9. Enregistrement d'une clé

Les clés publiques viennent uniquement du fichier de configuration (R-CFG-4). La page
`/enroll` aide à les créer, mais n'enregistre rien (R-ENR-2).

1. Ajoutez la personne dans `[[users]]` (nom et `user_handle`), sans clé.
2. Mettez `approval.enrollment_enabled = true` et redémarrez le service.
3. La personne ouvre `https://approve.example.org/enroll`, saisit son nom tel qu'il est
   dans la configuration et le nom de la clé, puis touche sa clé.
4. La page affiche un bloc `[[users.credentials]]`. Elle dit aussi si la clé est
   synchronisable (R-ENR-3), c'est-à-dire copiée par un trousseau en ligne. Décidez si
   vous acceptez ce type de clé.
5. Recevez le bloc par un canal où il ne peut pas être modifié, et vérifiez-le avec la
   personne. Copiez-le dans la configuration, sous son `[[users]]`.
6. Remettez `enrollment_enabled = false`, vérifiez avec `--check-config`, et
   redémarrez. `/enroll` répond alors 404 (R-ENR-1).

Une personne peut avoir plusieurs clés : un bloc `[[users.credentials]]` par clé.
Pour retirer une clé, supprimez son bloc et redémarrez : elle ne peut plus signer.

## 10. Premier essai

1. `angel-service --check-config` puis `angel-mcp --check-config` passent.
2. Depuis l'hôte de l'agent, la section 7 échoue bien.
3. L'agent demande un run en simulation (`sema_run`). La page de la demande s'ouvre,
   la connexion se fait avec la clé, la signature lance la tâche, et `angel_status`
   donne `done`.
4. L'agent pousse un commit sur sa branche et demande son merge (`svn_merge`). La
   page montre le diff complet. Après la signature, le `trunk` contient un commit dont
   le message se termine par `Angel-Request: <id>`.

## 11. Arrêt, reprise et résultats inconnus

Au démarrage, le service reprend les demandes laissées en cours (§8). Il ne refait
jamais une action dont il ne sait pas si elle a eu lieu : la demande passe à `unknown`,
et sa page dit comment le vérifier :

- pour un run, chercher dans Semaphore la tâche dont le message est `angel <id>` ;
- pour un merge, chercher dans `svn log` du `trunk` la ligne `Angel-Request: <id>`.
