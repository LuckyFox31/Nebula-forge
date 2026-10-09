# Nebula — nebula-forge

Ce dépôt (`nebula-forge`) décrit et construit entièrement un serveur Nebula avec Ansible. **Il est la source de vérité du socle du serveur** : toute modification de configuration passe par ce dépôt, jamais à la main sur le serveur. Il ne gère pas les Protos (ADR 0001).

Avant d'explorer : lire `CONTEXT.md` (vocabulaire : Nebula, Proto, Stellar, Preview, Observatory, Nursery, Device, First Light) et les ADR de `docs/adr/`. `docs/notes/conception-initiale.md` est historique : en cas de contradiction, `CONTEXT.md`, les ADR et les tickets font foi.

## Langue

- **En anglais** : tout ce qui est livré aux utilisateurs (code, noms de variables, commentaires, modèles, README, messages, interface).
- **Exception, l'interface de l'Observatory** : écrite d'abord en anglais, puis traduite en français, espagnol et allemand (vue-i18n), les quatre fichiers de langue ayant les mêmes clés (ADR 0019).
- **En français** : les documents de travail (`CLAUDE.md`, définitions de `CONTEXT.md`, ADR, tickets GitHub) et les échanges avec le mainteneur.

## Cible

| Élément | Valeur |
|---|---|
| OS | **Ubuntu 26.04 LTS** uniquement (noyau 7.x, cgroup v2, containerd 2.x) |
| Hébergeur | N'importe lequel (accès SSH initial avec un utilisateur configurable) |
| DNS | **Cloudflare obligatoire** (tunnel + Access) |
| Utilisateurs | **Une seule personne par installation** |
| Réseau WireGuard | `10.8.0.0/24`, serveur en `10.8.0.1`, port **443/udp**, tunnel **partiel** |

Aucune valeur propre à une installation (domaine, email, clés, organisation GitHub) n'est écrite dans ce dépôt : tout passe par des variables. La configuration de chaque installation vit dans un dépôt privé séparé (ADR 0007) ; le dépôt fournit `inventory.example/`.

## Architecture d'accès (décidée, ne pas modifier sans validation explicite)

| Service | Accès | Exposition publique |
|---|---|---|
| SSH, administration, Ansible | WireGuard uniquement | Aucune |
| code-server d'un Proto (`code.<domaine>/<proto>/`, avec mot de passe, dans un conteneur du Proto démarré à la demande par l'Observatory), Observatory (`nebula.<domaine>`) | WireGuard uniquement (DNS pointant vers `10.8.0.1`) | Aucune |
| Previews (`<sous-domaine>.<domaine>`) | Cloudflare Tunnel + Cloudflare Access (wildcard) | Via Cloudflare uniquement |
| Claude | Remote Control (connexion sortante) + SSH via WireGuard | Aucune |

Seul port ouvert sur l'IP publique : **le port UDP de WireGuard**. Aucun port TCP (ADR 0002).

Sous-domaines réservés (jamais utilisés pour une Preview) : `code`, `nebula`, `dash`, `vpn`, `admin`.

## Utilisateurs du serveur

- **`ops`** : administration, clé SSH uniquement, sudo. Utilisé par Ansible.
- **`dev`** : la plateforme des Protos (CLI `nebula`, gardien, enceintes, runner des Pulses). **Pas de sudo.** Membre du groupe `docker`, ce qui équivaut à root : accepté parce qu'il n'y a **aucun secret de production** sur le serveur (ADR 0003) ; la session Claude d'un Proto, son code-server, la Nursery et la commande d'un Pulse ne tournent plus sous `dev`, mais chacun dans son enceinte (ADR 0027, ADR 0031, ADR 0029, ADR 0018).
- `root` : connexion SSH interdite.
- `nebula-tools` : sans connexion, propriétaire de `/opt/nebula-tools` (Claude Code et navigateurs Playwright), qu'il met à jour par le timer `nebula-tools-update` ; les sessions les lisent sans pouvoir les modifier.
- `nebula-userns` : sans connexion, porte la plage `400000-465535` de `userns-remap`. Le root des conteneurs est `400000` sur le serveur, propriétaire des dossiers des Protos et root des enceintes ; `dev` y garde l'accès par des ACL, pour la CLI de la plateforme qui lit leurs compose et leurs dépôts.

## Protos

- Un Proto est un projet Docker ordinaire dans `/home/dev/protos/<nom>`, avec son propre `docker-compose.yml`. Tout ce qui lui appartient (dépendances, serveur de dev, tests, base de données) tourne dans ses conteneurs. Le système ne fournit que des outils génériques (git, gh, Docker, Claude Code, code-server, Node LTS pour l'outillage de Claude, dépendances Playwright). Claude Code et les navigateurs Playwright sont dans un dossier de la plateforme, `/opt/nebula-tools`, à `nebula-tools` : les sessions les lancent sans pouvoir les modifier, et le timer système `nebula-tools-update` les met à jour (rôle `platform_tools`). Le MCP Playwright, par lequel Claude vérifie la Preview d'un Proto, prend le Chromium de la plateforme par le lien `/opt/nebula-tools/playwright/chromium`, sans fenêtre, quelle que soit la version de son Playwright (réglages imposés par le rôle `claude`).
- Ansible ne crée, ne déclare ni n'active aucun Proto, sauf `first-light`, créé une seule fois à l'installation (ADR 0001).
- Les Protos se gèrent avec la CLI `nebula` installée sur le serveur (`nebula proto create/expose/list`), appelée par l'Observatory, et par le gardien pour les enceintes. Dans l'enceinte d'un Proto, `nebula` est une CLI légère (rôle `enclosure`) qui n'envoie que des demandes au socket de commandes du gardien, `$XDG_RUNTIME_DIR/nebula-warden/<proto>/commands.sock` ; le gardien reconnaît le Proto et le rôle par le socket, et n'exécute avec la vraie CLI que `proto show`, `start`, `stop`, `restart`, `expose` et `unexpose` de ce Proto, `privileged request` pour ce Proto (ADR 0030), et `github token`, le jeton de la GitHub App limité au dépôt `<organisation>/<proto>`, que le gardien garde jusqu'à dix minutes de sa fin et que git (`git-credential-nebula`) et `gh` de l'enceinte lui demandent (ADR 0028). Le reste est refusé (code de sortie 6) et, comme chaque action, inscrit dans l'Activity avec l'origine `session` (ADR 0027).
- Une Preview est exposée par un `compose.override.yml` généré, jamais en modifiant le compose de l'utilisateur (ADR 0005).
- La CLI écrit dans les dossiers des Protos (override, création, suppression) par un conteneur éphémère, sans réseau, qui ne monte que le dossier concerné.
- Avant chaque lancement d'un compose (`expose`, `unexpose`, `start`, `restart`), la CLI refuse ce qui donnerait root sur le serveur ou sortirait du Proto, avec le code de sortie 5 et une entrée dans l'Activity (ADR 0025). `nebula proto migrate`, idempotente et reprenable, déplace les volumes d'avant `userns-remap` dans son stockage (propriétaires décalés), donne les dossiers des Protos au root des conteneurs, sépare les tokens MCP des Protos du fichier global (ADR 0022), fait passer sur leur réseau de Proto les Protos exposés quand ils partageaient tous `proxy` (ADR 0024) et liste les compose que le garde-fou refuserait.
- Un **Privileged Proto** (ADR 0030) n'a plus de politique de création, en tout ou rien, sur son propre projet : le gardien laisse tout passer de son projet (et lance hors de `userns-remap` les conteneurs que Docker y refuse : `privileged`, réseau ou processus du serveur, `docker.sock`), le garde-fou de la CLI ne refuse plus ses services. La demande (Proto, raison, origine) vient de sa session, de la Nursery ou de la CLI (`nebula privileged request`) ; l'approbation, le refus, l'octroi et la révocation (`nebula privileged approve|deny|grant|revoke`) ne se font que dans l'Observatory, après ressaisie du mot de passe, ou par la CLI en SSH, jamais depuis une enceinte. L'état est dans `~/.config/nebula/privileged.json` de `dev`, écrit par la CLI seule, lu par le gardien à chaque création, sauvegardé ; la révocation supprime les conteneurs du Proto. Le badge est partout, chaque étape est dans l'Activity.
- Le gardien (`nebula-warden`, rôle `warden`, service utilisateur de `dev`) ouvre un socket Docker par Proto, `$XDG_RUNTIME_DIR/nebula-warden/<proto>/docker.sock`, et reconnaît le Proto par le socket : `docker compose` y fonctionne normalement sur le projet du Proto, et seulement sur lui ; le gardien refuse ce qui donnerait root sur le serveur ou sortirait du Proto, comme le garde-fou de la CLI, en erreur de l'API Docker et dans l'Activity. Les builds BuildKit, qu'il ne lit pas, sont privés du réseau de l'hôte et des droits étendus par `daemon.json` (ADR 0026).
- Les sessions Claude par Proto tournent via le modèle d'unité `claude-rc@.service`, en mode `same-dir`, chacune **dans son enceinte** (ADR 0027) : `nebula session run` lance un conteneur durci de l'image du rôle `enclosure` (root seulement dans son espace d'utilisateurs, capacités minimales, `no-new-privileges`, racine en lecture seule), qui ne voit que le dossier de son Proto, au même chemin, et a pour Docker le socket du gardien ; le gardien la branche sur les réseaux du projet. Son dossier personnel, `~/.local/share/nebula/enclosures/<proto>` de `dev`, garde son historique et est sauvegardé ; Claude Code de la plateforme, la configuration globale de Claude et les réglages gérés qui verrouillent `defaultMode` y sont en lecture seule, le login de Claude en écriture (ouvert au root des conteneurs par `nebula-claude-login.path`). L'instance `claude-rc@nursery` est la Nursery, un guichet dans sa propre enceinte (ADR 0029) : aucun dossier de Proto monté, un dossier de travail vide où ses instructions (`/etc/nebula/nursery/CLAUDE.md`) sont en lecture seule, ni Docker ni capacité, les seuls tokens MCP globaux ; le gardien lui ouvre un socket de commandes seul, `$XDG_RUNTIME_DIR/nebula-warden/nursery/commands.sock`, rôle `nursery`, qui n'exécute que `proto create` (le Proto complet : dépôt, dossier, enceinte, session), `proto list` et `privileged request`, et refuse le reste (code de sortie 6, origine `nursery` dans l'Activity). `nursery` n'est donc jamais un nom de Proto.
- Le **code-server d'un Proto** tourne dans un conteneur à lui, `nebula-code-<proto>`, de l'image d'enceinte, avec le durcissement et les montages de l'enceinte de la session (ADR 0031) : `nebula code-server start <proto>`, appelée par l'Observatory, le démarre à la demande et attend qu'il réponde ; code-server s'arrête de lui-même après `code_server_idle_timeout` secondes sans Device (30 minutes par défaut), et `nebula code-server stop` l'arrête. Le gardien lui ouvre sa paire de sockets, `$XDG_RUNTIME_DIR/nebula-warden/<proto>+code-server/`, rôle `code-server`, aux droits de la session (même Docker, mêmes commandes de `nebula`, origine `code-server` dans l'Activity), et le branche sur les réseaux du projet. Traefik le sert sur `code.<domaine>/<proto>/` par les labels du conteneur, middleware des Devices compris, par un réseau `nebula-code-<proto>` qu'il partage seul avec lui ; hors d'un code-server qui tourne, `code.<domaine>` renvoie un Device à l'Observatory. Un seul mot de passe, dont l'empreinte est dans `/etc/nebula/code-server/config.yaml`, montée en lecture seule dans chaque code-server.
- Un Pulse tourne dans une **enceinte jetable** de son Proto (ADR 0018, ADR 0027) : `nebula pulse run` clone le Proto hors du dossier des Protos, puis lance l'enceinte (image du rôle `enclosure`, même durcissement, dossier personnel neuf, réseau `nebula-enclosure-<proto>.<pulsar>`) avec le clone monté au même chemin, `claude -p` ou la commande shell, sans Eyepiece. Le gardien ouvre au clone `<proto>.<pulsar>` sa paire de sockets : le Docker du Pulse n'atteint que son projet `pulse_<proto>_<pulsar>`, avec la politique de création de son Proto, et sa CLI `nebula` (rôle `pulse`) se voit tout refuser (code de sortie 6, origine `pulse` dans l'Activity), le jeton du dépôt compris. Le runner, côté plateforme, pousse et ouvre la PR brouillon avec le jeton limité au dépôt, puis détruit l'enceinte, sa pile, ses volumes, son réseau et son dossier personnel, en succès comme en échec.
- **Ressources** (ADR 0032, rôle `resources`) : chaque Proto a sa tranche systemd, `nebula-protos-<proto>.slice` (tirets du nom en soulignés), qui regroupe son enceinte (`--cgroup-parent` de `nebula session run`), son code-server (de même, par `nebula code-server start`), ses conteneurs, ceux que crée son code-server et ceux de ses Pulses (le gardien impose le `CgroupParent` et relève `oom_score_adj` à 500 au moins). Le plafond de mémoire par défaut (`nebula_proto_memory_max`, 50 %, sans swap) se règle Proto par Proto depuis l'Observatory (`nebula proto limit`, écrit dans `~/.config/nebula/limits.json` de `dev`, sauvegardé) ; une unité de root, `nebula-proto-limits.path`, le donne à systemd. La CLI lance donc le compose d'un Proto par le socket du gardien, quelle que soit l'origine. `nebula-protos.slice` garde une réserve à la plateforme (`nebula_platform_memory_reserve_mb`) ; Traefik et cloudflared sont dans `nebula-platform.slice`, l'Observatory et le gardien protègent leur mémoire (`MemoryLow`) ; l'Observatory signale un Proto qui atteint son plafond.
- Après `nebula proto expose`, `unexpose` et la suppression d'un Proto, la CLI démarre l'unité `nebula-guests-sync.service`, qui synchronise les Guests avec Cloudflare Access : la CLI n'appelle jamais Cloudflare (ADR 0020).
- Les Skills et la configuration de Claude de `dev` sont des données de l'utilisateur, comme les Protos (ADR 0021) : la CLI les installe (`nebula skill`, en global ou sur un Proto, dans son dépôt et sans jamais committer), appelée par l'Observatory ; Ansible n'impose que `permissions.defaultMode`, par fusion. Ce que Nebula sait des Skills est dans `~/.config/nebula/skills.json`, sauvegardé. `CLAUDE.md` et `settings.json`, en global ou sur un Proto, s'écrivent par `nebula config`, avec `--expect` comme `nebula guests write` ; la CLI refuse de changer `defaultMode`, et l'Observatory affiche « redémarrage nécessaire » sur chaque session concernée, sans jamais la redémarrer. Les serveurs MCP s'écrivent par `nebula config mcp` (clé `mcpServers` de `~/.claude.json` seule, ou `.mcp.json` du Proto, dont chaque serveur est approuvé dans `.claude/settings.local.json` du Proto, exclu de git par `.git/info/exclude`, la session ne pouvant pas le demander), leurs tokens à part, dans un fichier par portée (ADR 0022). Les marketplaces et plugins passent par `nebula config plugin`, qui lance la CLI officielle `claude plugin` (portée `user` depuis le home de `dev`, `project` dans le dossier du Proto, dans son `.claude/settings.json`), les noms en arguments après `--`, jamais par un shell, et le clonage de GitHub en HTTPS.
- GitHub passe par la GitHub App de la plateforme (ADR 0028), dont la CLI signe le JWT par `openssl` avec la clé de `/etc/nebula/github-app.pem` (rôle `nebula_cli`) : `nebula proto create` crée le dépôt `<organisation>/<proto>` côté plateforme, par l'API REST, avec un jeton qui peut créer un dépôt, qu'aucune enceinte ne reçoit ; le runner des Pulses clone et pousse avec un jeton limité au dépôt du Proto ; `nebula skill` et `nebula config plugin` lisent GitHub avec un jeton de l'organisation en lecture seule (Contents) ; `nebula github token` sans Proto lit aussi les pull requests et les issues ; seul `nebula github token --admin` donne toutes les permissions de l'App, pour `verify.yml` et les assistants. Aucun secret d'Actions au niveau de l'organisation des Protos : le jeton d'un Proto peut pousser un workflow. Le dépôt d'un Proto est toujours nommé d'après lui, jamais d'après l'`origin` de son dossier. Un script de la plateforme, sous `dev`, lance `token="$(nebula github token)" && GH_TOKEN="$token" gh …` : git de `dev` demande ses identifiants à `gh`, qui lit `GH_TOKEN`.
- Claude ne s'ouvre sans interaction que dans un dossier dont la confiance est acceptée (ADR 0012) : `nebula proto create` l'accepte dans `~/.claude.json` de `dev`, et `nebula session run` dans celui de l'enceinte du Proto, à chaque démarrage (ADR 0027).

## Règles de sécurité NON NÉGOCIABLES

1. **Aucun port de conteneur joignable depuis l'IP publique, et aucun conteneur root sur le serveur.** Docker tourne avec `userns-remap` (pilote `overlay2`, le magasin d'images containerd le refuse) ; seuls Traefik, qui lit `docker.sock`, le build de l'Observatory, les conteneurs éphémères de la CLI et, sur un Privileged Proto approuvé par le propriétaire avec le mot de passe, les conteneurs que Docker refuse dans `userns-remap` (`privileged`, réseau ou processus du serveur, `docker.sock` ; ADR 0030) en sortent (`userns_mode: host`). Docker contourne UFW : le rôle `docker` pose `"ip": "127.0.0.1"` dans `daemon.json` et des règles `DOCKER-USER` qui rejettent le trafic entrant par l'interface publique (ADR 0006). Tout le trafic web passe par Traefik : chaque Proto exposé est sur son propre réseau, partagé avec Traefik seul, l'entrée `web` de Traefik n'accepte que cloudflared, à son adresse fixe sur le réseau `proxy`, l'Observatory n'écoute que sur le réseau `devices`, réservé à Traefik (ADR 0024), et le code-server de chaque Proto sur son propre réseau, partagé avec Traefik seul (ADR 0031).
2. **SSH n'écoute que sur l'interface WireGuard** (après la bascule de fin de `site.yml`). Clés uniquement, `PermitRootLogin no`, `PasswordAuthentication no`.
3. **Pare-feu en « deny incoming »** (UFW, backend iptables-nft). Jamais de règles `nft` directes : Docker ne les supporte pas.
4. **Aucun secret en clair dans un dépôt.** Les secrets sont dans Ansible Vault, dans le dépôt de configuration privé, jamais dans `nebula-forge`.
5. **Aucune clé personnelle sur le serveur.** L'accès GitHub du serveur passe par une GitHub App installée sur l'organisation GitHub dédiée aux Protos, créée par l'assistant : chaque enceinte reçoit un jeton d'une heure limité au dépôt de son Proto, et seule la plateforme crée un dépôt (ADR 0028). `dev` n'est connecté à GitHub nulle part.
6. **Aucun secret de production sur le serveur.** Les seuls secrets présents sont des tokens limités (tunnel Cloudflare, DNS pour Traefik : ADR 0004, clé privée de la GitHub App de l'organisation des Protos, dans `/etc/nebula/github-app.pem`, lisible par la plateforme seule, jamais par une enceinte ni par un code-server : ADR 0028, sujet ntfy.sh des alertes : ADR 0013, mot de passe restic et clés du bucket des sauvegardes : ADR 0014, Access de Cloudflare pour les Guests, valable sur tout le compte : ADR 0020, tokens des serveurs MCP saisis par l'utilisateur depuis l'Observatory, dans `~/.config/nebula/mcp.env` de `dev` pour les globaux, reçus par la Nursery, chaque enceinte, chaque code-server et chaque Pulse, et dans `~/.config/nebula/mcp/<proto>.env` pour ceux d'un Proto, reçus par son enceinte, son code-server et ses Pulses seuls, hors des sauvegardes, appelés par `${NEBULA_MCP_…}` : ADR 0022). Tout nouveau secret sur le serveur exige un ADR.
7. **Tout ce qui passe par Cloudflare est protégé par Access** (wildcard). Aucune exception sans validation explicite.
8. **Les clés privées WireGuard des Devices ne quittent jamais les Devices** : seules les clés publiques entrent dans l'inventaire. La clé privée du serveur est dans Vault.
9. **Le Vault ne s'ouvre jamais depuis le serveur** : Ansible tourne uniquement depuis le Mac.

### Règles anti-blocage (modifications SSH / pare-feu / WireGuard)

Une erreur sur ces rôles peut couper l'accès au serveur. Toujours :
- valider la config SSH avec `sshd -t` avant tout rechargement ;
- ne jamais retirer un accès avant d'avoir vérifié que le nouveau fonctionne ;
- `bootstrap.yml` durcit SSH mais ne ferme rien ; la bascule de SSH sur WireGuard et la suppression de l'utilisateur initial se font à la fin de `site.yml`, après vérification que la connexion passe par WireGuard ;
- rappeler à l'utilisateur de garder une session SSH ouverte pendant l'application.

Filet de sécurité : la console KVM / de secours de l'hébergeur.

## Conventions Ansible

- **Idempotence obligatoire** : un second passage affiche `changed=0`.
- Un rôle = une responsabilité. Pas de rôles Galaxy ; les collections officielles ou largement maintenues (`ansible.posix`, `community.general`, `community.docker`) sont autorisées, épinglées dans `requirements.yml`.
- Modules natifs plutôt que `shell`/`command`. Si `command` est inévitable : `creates`, `removes` ou `changed_when`.
- Variables par défaut dans `roles/<rôle>/defaults/main.yml` ; valeurs d'une installation dans l'inventaire du dépôt de configuration.
- Inventaire : groupe `nebula`, hôte `server`. Variables préfixées `nebula_` dans `group_vars/nebula/main.yml` ; chaque secret est une variable `vault_*` de `group_vars/nebula/vault.yml`, référencée depuis `main.yml` (`nebula_x: "{{ vault_x }}"`). Toute nouvelle variable est documentée dans `inventory.example/`.
- Handlers pour les redémarrages de services.
- Templates Jinja2 pour les fichiers de configuration, avec l'en-tête `# Managed by Ansible (nebula-forge) — do not edit by hand`.
- Ubuntu 26.04 : `sudo` et une partie des coreutils sont réécrits en Rust ; piste à garder en tête face à un comportement inattendu.
- Les ressources Cloudflare (tunnel, DNS wildcard, Access) sont créées par l'API depuis le Mac, avec un token administrateur qui ne quitte jamais le Mac.
- Tests : `ansible-lint` et `--check --diff` en local, puis la vraie preuve sur le VPS réinstallé. Pas de Molecule.

## Commandes

Toujours depuis la racine de `nebula-forge`, avec l'inventaire du dépôt privé `nebula-config` passé par `-i` (jamais d'inventaire par défaut). Le mot de passe du Vault est lu dans le trousseau macOS (service `nebula-vault`) par `scripts/vault-password-from-keychain.sh`, déclaré dans `ansible.cfg` : sans cette entrée, même `ansible-lint` échoue.

```bash
ansible-galaxy collection install -r requirements.yml                    # collections épinglées, dans .ansible/collections
security add-generic-password -a "$USER" -s nebula-vault -w              # une seule fois : range le mot de passe du Vault
ansible-vault edit ../nebula-config/inventory/group_vars/nebula/vault.yml
ansible-playbook -i ../nebula-config/inventory playbooks/verify.yml      # vérification ; ne modifie rien, hors conteneurs, dépôt GitHub et Protos de test, supprimés à la fin, la session Claude de First Light arrêtée puis redémarrée, un Proto de test créé puis supprimé par l'Observatory avec son dépôt GitHub, un nettoyage Docker (images inutilisées, conteneurs arrêtés, cache de build ; jamais de volume) et des volumes de test supprimés par l'Observatory, un Proto de test, un Pulsar `shell` de test lancé par son timer et un Pulsar `claude` de test lancé aussitôt (un vrai `claude -p` sur haiku), chaque Pulse dans une enceinte jetable supprimée à sa fin, deux Pulsars `shell` de test lancés ensemble (un seul Pulse à la fois), supprimés avec leurs rapports, un Pulsar `shell` de test en échec, dont la notification arrive sur le téléphone, un Pulsar `shell` de test qui modifie, sur un dépôt GitHub de test, avec sa PR brouillon fermée, sa branche et son dépôt supprimés, et ses notifications envoyées sur le téléphone, tous les Pulsars suspendus puis repris par l'Observatory (un Pulse d'un autre Proto dû entre-temps est sauté), un Skill de test installé en global depuis un dépôt GitHub de test, mis à jour vers un nouveau commit de ce dépôt, refusé à la mise à jour après une modification sur place puis écrasé avec `--force`, puis retiré, puis installé sur un seul de deux Protos de test, sans commit, refusé en global tant qu'il y est, et le Proto supprimé avec ce que Nebula savait de ses Skills, le dépôt supprimé, un passage de la synchronisation des Guests avec Cloudflare Access (qui ne change rien si Access est déjà à jour), un Guest de test invité par l'Observatory sur un Proto de test exposé, avec le MFA exigé et une échéance custom de quelques minutes, retiré d'Access par le timer de la synchronisation, puis supprimé avec le Proto, un réglage de test écrit par `nebula config` dans les réglages globaux de Claude puis le fichier remis comme avant, un Proto de test dont l'Observatory écrit la configuration, supprimé, un serveur MCP global de test et son faux token, retirés à la fin, deux Protos de test locaux avec leurs sessions Claude, sur l'un desquels l'Observatory ajoute un serveur MCP de test et son faux token, présent dans son enceinte avec le token global, absent de celle de l'autre, les sessions redémarrées, puis supprimés avec le token, une marketplace de test épinglée sur un tag dans un dépôt GitHub de test, ajoutée en global par `nebula config plugin` avec son plugin installé, désactivé, désinstallé, puis retirée, les réglages globaux de Claude remis comme avant et le dépôt supprimé, deux Protos de test exposés, chacun sur son réseau, supprimés avec leurs réseaux, un Proto de test dont `nebula proto expose` refuse le compose `privileged`, supprimé, un conteneur de test dont le root est `400000` sur le serveur, un Proto de test avec un volume d'avant `userns-remap` déplacé par `nebula proto migrate` (la vraie migration, sur tous les Protos, sans effet une fois faite), puis supprimé avec lui, un volume de test sauvegardé, restauré à part, puis supprimé, un Proto de test lancé par le socket du gardien, dont le compose `privileged` et les actions sur un conteneur de test d'un autre projet sont refusés, puis supprimés, deux sauvegardes et des entrées d'Activity de plus, deux Protos de test locaux dans leurs enceintes (`docker compose up`, la suppression de `node_modules` écrit par un conteneur et une Preview exposée puis retirée par `nebula` depuis l'une, l'autre Proto, ses conteneurs, les commandes de `nebula` sur lui ou sur les Guests et le token Cloudflare des Guests hors d'atteinte), supprimés avec leurs enceintes, deux Protos de test de GitHub créés par la GitHub App (depuis l'enceinte de l'un, un push sur son dépôt passe, sur celui de l'autre échoue, comme créer ou supprimer un dépôt), supprimés avec leurs enceintes et leurs dépôts, un Proto de test local créé puis listé depuis l'enceinte de la Nursery, qui ne peut ni le lire ni agir dessus, supprimé avec son enceinte, un Proto de test dont le compose `privileged` est refusé par le gardien, accepté après l'approbation de sa demande par l'Observatory avec le mot de passe (refusée avec un mauvais), puis refusé après la révocation par l'Observatory, supprimé avec ce que Nebula savait de son statut, deux Protos de test locaux, le code-server de l'un démarré par l'Observatory, ouvert depuis le Mac avec le mot de passe, arrêté par l'Observatory, puis redémarré avec un court délai jusqu'à son arrêt après inactivité, supprimés avec son réseau, un Proto de test au plus petit plafond de mémoire dont le conteneur qui remplit la mémoire est tué dans sa tranche seule, signalé par l'Observatory, supprimé avec son plafond
ansible-playbook -i ../nebula-config/inventory playbooks/bootstrap.yml   # premier passage, serveur fraîchement installé
scripts/wizard.sh                                                        # assistant d'installation : toutes les étapes humaines dans l'ordre (dépôt de configuration, 2FA, DNSSEC, réinstallation, puis chaque assistant ci-dessous), puis passage complet et vérification
scripts/wizard-wireguard.sh                                              # étapes humaines de WireGuard (clés, tunnels), puis amorçage et vérification
scripts/wizard-cloudflare.sh                                             # étapes humaines de Cloudflare (Zero Trust, tokens), puis configuration Cloudflare
scripts/wizard-code-server.sh                                            # étapes humaines de code-server (token DNS, mot de passe), puis application et vérification
scripts/wizard-github.sh                                                 # étapes humaines de GitHub (organisation des Protos, GitHub App créée par son manifeste et installée, retrait de l'ancien token), puis application et vérification
scripts/wizard-claude.sh                                                 # étape humaine de Claude (claude auth login sous dev), puis Nursery et vérification
scripts/wizard-phone.sh                                                  # la promesse depuis le téléphone : Proto par la Nursery, Preview, rechargement à chaud, demande d'autorisation
scripts/wizard-observatory.sh                                            # étape humaine de l'Observatory (mot de passe), puis build, application et vérification
scripts/wizard-phone-observatory.sh                                      # validation de la phase 7 depuis le téléphone : métriques, Proto et session Claude, Preview, logs, nettoyage et Activity par l'Observatory, puis second passage d'Ansible et vérification
scripts/wizard-phone-pulsars.sh                                          # validation de la phase 8 depuis le téléphone, sur First Light, avec un dépôt GitHub temporaire : Pulsar `claude` lancé maintenant avec PR brouillon et notification, Pulsar `shell` lancé par son timer, suspension globale, nettoyage, puis second passage d'Ansible et vérification
scripts/wizard-phone-guests.sh                                           # validation de la phase 10 depuis le téléphone, avec une seconde adresse email comme Guest sur deux Protos de test : Preview avec le seul code par email, refus sur l'autre Proto, MFA exigé, perte de l'accès à la fin d'un accès de 24 h sans action humaine (attente sur le Mac, ou reprise par un second lancement), nettoyage, puis second passage d'Ansible et vérification
scripts/wizard-phone-configurations.sh                                   # validation de la phase 11 depuis le téléphone, avec deux Protos locaux de test, un dépôt GitHub temporaire d'un Skill de test et un serveur MCP de test : skills de Matt Pocock en global, Skill d'un autre dépôt sur un seul Proto utilisé dans sa session, Skill modifié sur place mis à jour après l'avertissement, `CLAUDE.md` global modifié, MCP avec token utilisé après le redémarrage proposé, `defaultMode` verrouillé, nettoyage (les skills de Matt Pocock restent), puis second passage d'Ansible et vérification
scripts/wizard-phone-isolation.sh                                        # validation de la phase 13, depuis le Mac puis le téléphone, avec une seconde adresse email comme Guest et un Proto de test : site.yml, `nebula proto migrate` et son rapport, second passage d'Ansible (`changed=0`) et vérification, puis Preview sur son réseau, rechargement à chaud et Guest comme avant, nettoyage
scripts/wizard-monitoring.sh                                             # étape humaine des alertes (sujet ntfy.sh, abonnement), puis application, alerte de test et vérification
scripts/wizard-backup.sh                                                 # étapes humaines des sauvegardes (bucket S3, clés), puis application, première sauvegarde, restauration réelle et vérification
ansible-playbook -i ../nebula-config/inventory playbooks/cloudflare.yml  # tunnel, DNS wildcard et Access, par l'API depuis le Mac ; avant site.yml
ansible-playbook -i ../nebula-config/inventory playbooks/site.yml        # configuration complète
ansible-playbook -i ../nebula-config/inventory playbooks/site.yml --check --diff
ansible-playbook -i ../nebula-config/inventory playbooks/site.yml --tags docker
ansible-lint
python3 -m unittest discover tests                                       # tests des filtres et scripts Python (bibliothèque standard)
scripts/observatory-npm.sh run check                                     # types, tests Vitest et build de l'Observatory, dans un conteneur node épinglé (jamais npm sur le Mac)
scripts/observatory-npm.sh run demo                                      # mode démo de l'Observatory sur http://localhost:5173 (mot de passe nebula-demo) : vrai serveur, CLI nebula et métriques de démo, données d'exemple modifiées par les actions
```

## Méthode de travail

- **Commits au format [gitmoji](https://gitmoji.dev)** : chaque message commence par l'emoji gitmoji correspondant (en Unicode, pas en `:code:`), suivi d'un résumé en français. Exemples : `🎉 Initialise le dépôt`, `✨ Ajoute le rôle wireguard`, `🐛 Corrige l'ordre de bascule SSH`, `🔒️ Durcit sshd_config`, `📝 Ajoute l'ADR 0009`.
- **Un ticket = une branche = une PR.** Les tickets d'une phase sont regroupés dans un milestone GitHub ; le critère de validation de la phase est le ticket final du milestone.
- Le ticket est le plan validé. En cas d'ambiguïté ou de doute sur une règle de sécurité : **demander**, ne jamais contourner.
- Après chaque rôle : appliquer, vérifier le critère de validation, relancer pour vérifier l'idempotence.
- Toute nouvelle décision d'architecture qui remplit les critères fait l'objet d'un ADR dans `docs/adr/`.
- Les étapes que seul un humain peut faire (connexion Claude, clés WireGuard des Devices, comptes et tokens, réinstallation du VPS) passent par l'assistant d'installation (`/wizard`).

## Phases

- [x] Phase 0 — Décisions et comptes
- [x] Phase 1 — Essai manuel (Remote Control et SSH Desktop validés)
- [x] Phase 2 — Socle sécurisé : `nebula-config`, `bootstrap.yml`, `site.yml`, rôles `base`, `users`, `security`, `wireguard`
  - Validé si : aucun port TCP visible sur l'IP publique ; SSH via WireGuard
- [x] Phase 3 — Docker et exposition : `docker` (deux verrous), `traefik`, `cloudflared`, tunnel + DNS wildcard + Access
  - Validé si : un conteneur de test servi derrière Access ; un `0.0.0.0:8080` volontaire reste invisible
- [x] Phase 4 — Outils et Claude : `devtools`, `code-server`, `claude`, CLI `nebula`, Nursery, `first-light`
  - Validé si : un Proto créé depuis le téléphone via la Nursery, avec une Preview exposée et le hot reload
- [x] Phase 5 — Sauvegardes et alertes : `backup` (restic), `monitoring` (ntfy.sh)
  - Validé si : une restauration réelle réussie
- [x] Phase 6 — Installable par d'autres : assistant d'installation, README, `inventory.example/`, reconstruction depuis zéro
  - Validé si : réinstallation, puis assistant, puis Ansible, puis restauration = environnement complet ; dépôt rendu public
- [x] Phase 7 — Observatory V1
- [x] Phase 8 — Pulsars
  - Validé si : depuis le téléphone, un Pulsar `claude` ouvre une PR brouillon et notifie, un Pulsar `shell` planifié tourne seul, la suspension globale empêche un Pulse
- [x] Phase 9 — Refonte de l'Observatory : tableau de bord avec barre latérale, identité visuelle Nebula, Planning des Pulsars sans syntaxe, quatre langues, mode démo
  - Validé si : depuis le téléphone, chaque page est utilisable en clair comme en sombre ; `run check` passe ; `site.yml` donne `changed=0` au second passage ; `verify.yml` passe
- [x] Phase 10 — Guests : invitation depuis l'Observatory sur des Protos choisis, durée limitée ou permanente, MFA par Proto, synchronisation avec Cloudflare Access (ADR 0020)
  - Validé si : depuis le téléphone, un Guest ouvre la Preview d'un Proto partagé avec le seul code par email, pas celle d'un autre Proto, passe le MFA sur un Proto qui l'exige et perd l'accès à l'échéance d'un preset de 24 h sans action humaine
- [x] Phase 11 — Configurations : Skills et configuration de Claude (`settings.json`, `CLAUDE.md`, serveurs MCP et leurs tokens, plugins), en global ou sur un Proto, depuis l'Observatory (ADR 0021, ADR 0022)
  - Validé si : depuis le téléphone, les skills de Matt installés en global ; un Skill d'un autre dépôt installé sur un seul Proto, utilisé dans sa session et absent d'un autre ; un Skill modifié sur place mis à jour après l'avertissement ; un MCP avec token utilisé après le redémarrage proposé ; le `CLAUDE.md` global modifié ; `defaultMode` verrouillé ; `site.yml` donne `changed=0` et `verify.yml` passe
- [x] Phase 13 — Cloisonnement réseau : un réseau par Proto, l'entrée `web` de Traefik réservée à cloudflared, l'Observatory et code-server sur un réseau réservé à Traefik, garde-fou du compose dans la CLI, `nebula proto migrate` (ADR 0024, ADR 0025)
  - Validé si : depuis un conteneur d'un Proto exposé, le conteneur d'un autre Proto est injoignable ; `http://traefik:80` avec l'hôte d'une autre Preview est refusé ; l'Observatory et code-server sont injoignables depuis un conteneur de Proto ; `nebula proto expose` refuse un compose `privileged` en expliquant pourquoi ; les Previews, le rechargement à chaud et les Guests fonctionnent comme avant ; `site.yml` donne `changed=0` au second passage et `verify.yml` passe

## Compétences des agents

### Suivi des tickets

Les tickets sont suivis dans les GitHub Issues de LuckyFox31/Nebula-forge, via la CLI `gh`. Voir `docs/agents/issue-tracker.md`.

### Labels de triage

Les cinq labels par défaut : `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. Voir `docs/agents/triage-labels.md`.

### Documentation du domaine

Contexte unique : un seul `CONTEXT.md` et un dossier `docs/adr/` à la racine du dépôt. Voir `docs/agents/domain.md`.
