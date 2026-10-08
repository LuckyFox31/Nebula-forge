# Une enceinte par Proto : la session Claude dans un conteneur durci

Jusqu'ici, la session Claude de chaque Proto tournait sous `dev`, directement sur le serveur : elle lisait et modifiait tous les Protos, lisait tous les secrets de `dev` et pilotait Docker sans limite, donc devenait root (ADR 0003). Le danger est l'injection de prompt : une page, une issue ou un README piégé lu en travaillant sur un Proto peut pousser Claude à agir sur les autres.

**La session Claude d'un Proto tourne dans son enceinte** : un conteneur durci, lancé par `claude-rc@<proto>` (même nom Remote Control, même redémarrage automatique) au travers de `nebula session run <proto>`, à partir de l'image d'enceinte que le rôle `enclosure` construit (git, gh, Node LTS, bibliothèques de Chromium pour Playwright, clients Docker et Docker Compose, code-server). L'image est épinglée : sa base par son empreinte, code-server par sa version et sa somme de contrôle, et son tag est l'empreinte de son Dockerfile, reconstruite seulement quand il change ; les sessions redémarrent alors sur la nouvelle.

L'enceinte :

- est **root seulement dans son espace d'utilisateurs** : `userns-remap` (rôle `docker`) en fait `400000` sur le serveur, le propriétaire des dossiers des Protos ;
- n'a que les capacités qui gèrent les fichiers de son Proto, quel que soit le conteneur qui les a écrits (`CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `FSETID`, `KILL`), `no-new-privileges`, le profil seccomp par défaut, sa racine en lecture seule, `/tmp` et `/run` en mémoire ;
- est sur son propre réseau, `nebula-enclosure-<proto>`, qui ne mène qu'à Internet ; le gardien la branche sur les réseaux du projet du Proto quand l'un de ses conteneurs démarre, et l'en retire avant que Docker ne supprime l'un d'eux (`docker compose down`) : Claude atteint son serveur de dev par le nom du service ;
- a pour Docker **le socket du gardien de son Proto** (ADR 0026), monté comme `DOCKER_HOST` : `docker compose` y marche comme avant, sur son Proto seul ;
- monte :
  - le dossier du Proto, au **même chemin absolu** que sur le serveur, pour que les montages envoyés par `docker compose` soient valables sur l'hôte ;
  - son **dossier personnel**, `~/.local/share/nebula/enclosures/<proto>` de `dev`, monté comme `/home/dev` : l'historique des conversations, l'état de Claude et son propre `~/.claude.json`, gardés d'un démarrage à l'autre et sauvegardés ;
  - en lecture seule : Claude Code et les navigateurs de la plateforme (`/opt/nebula-tools`), la configuration globale de Claude (`settings.json`, `CLAUDE.md`, Skills, plugins, agents, commandes), aux mêmes chemins que dans le dossier de `dev`, et des **réglages gérés** de Claude Code (`/etc/claude-code/managed-settings.json`) qui verrouillent `defaultMode` et interdisent de contourner les permissions ;
  - en écriture, le fichier d'identifiants de Claude, partagé par toutes les sessions, que chacune renouvelle.

À chaque démarrage, `nebula session run` écrit dans le `~/.claude.json` de l'enceinte ce que la plateforme impose : la confiance du dossier du Proto (ADR 0012), la confirmation de Remote Control, les serveurs MCP globaux de `dev` (ADR 0022) et le compte connecté ; le reste est à Claude. Au premier démarrage, il y reprend ce que les sessions du Proto avaient laissé chez `dev` : ses conversations, leurs fichiers, ses lignes de l'historique des invites et ce que `~/.claude.json` savait du Proto, rien des autres Protos. `nebula proto migrate` le fait pour chaque Proto et relance dans leur enceinte les sessions qui tournaient encore sous `dev`.

**L'ADR 0003 est révisé** : `dev` reste dans le groupe `docker`, parce que c'est la plateforme, sous `dev`, qui lance les enceintes, le gardien et les conteneurs éphémères de la CLI ; mais la session d'un Proto ne tourne plus sous `dev`, et n'atteint ni Docker sans filtre, ni les autres Protos, ni les secrets de `dev` qu'elle ne monte pas.

## Considered Options

- Le bac à sable de Claude Code : écarté, il ne couvre ni les hooks, ni les serveurs MCP, ni les Mods.
- Un utilisateur Linux et un Docker rootless par Proto : écarté, un démon et des images en double par Proto.
- Sysbox : écarté, son support d'Ubuntu 26.04 n'est pas confirmé.
- Une micro-VM (Kata, Firecracker) ou gVisor : écartés, ils exigent KVM ou coûtent cher en mémoire ; c'est une évolution possible sans changer le modèle (l'enceinte devient une VM).
- Monter tout `~/.claude` de `dev` : écarté, l'historique et l'état de tous les Protos y sont.
- Une copie des identifiants par enceinte : écartée, un jeton renouvelé dans une enceinte ne le serait pas ailleurs, et le jeton de renouvellement d'une copie pourrait ne plus valoir.
- Écrire `~/.claude.json` par un script de l'image au démarrage de l'enceinte : écarté, la CLI le fait avant de la lancer, par un conteneur éphémère comme pour les dossiers des Protos (ADR 0025), et le teste avec le reste.

## Consequences

- **Une seule plage d'utilisateurs** pour tout Docker : tous les Protos appartiennent à `400000`. Une évasion par une faille du noyau toucherait les fichiers des autres Protos, et ce que la plateforme ouvre à ce root (le login de Claude, la configuration globale de Claude, git et gh de `dev`), mais jamais root sur le serveur ni les autres secrets de la plateforme. C'est une limite assumée.
- L'image est épinglée par sa base, Node par sa version majeure et code-server par sa version ; gh, Node et les clients Docker sont ceux de leurs dépôts le jour de sa construction : deux serveurs peuvent avoir, sous le même tag, des versions mineures différentes, jusqu'à la prochaine modification du Dockerfile.
- `/tmp` est en mémoire mais exécutable : Claude Code, `npx` et les outils qu'ils lancent y écrivent et y exécutent des fichiers ; `noexec` n'y protégerait rien, la session pouvant écrire et exécuter dans le dossier du Proto.
- Le Docker de l'enceinte est donné par `DOCKER_HOST` (`/run/nebula-warden/docker.sock`), pas à `/var/run/docker.sock` : le gardien recrée son socket à chaque redémarrage, dans un dossier que l'enceinte monte. Un outil qui ignore `DOCKER_HOST` ne trouve pas Docker.
- **Les sorties vers Internet ne sont pas filtrées** : une enceinte compromise peut envoyer ce qu'elle lit. Chaque enceinte ne détient donc que le strict nécessaire.
- `userns-remap` exige le pilote de stockage classique `overlay2`, Docker le refusant avec le magasin d'images containerd (essai #139) : si Docker retire `overlay2` ou rend `userns-remap` incompatible, ce modèle est à revoir.
- **Le verrou de `defaultMode`** tient pour la session de Remote Control et contre les réglages d'un Proto ; les arguments de la ligne de commande passent outre : un processus de l'enceinte peut lancer un `claude` enfant sans restriction de permissions, mais seulement dans son enceinte.
- **Le login de Claude** est un seul fichier, monté dans chaque enceinte. Claude le réécrit pour `dev` seul : une unité de chemin de `dev` (`nebula-claude-login.path`) le rouvre au root des conteneurs à chaque changement, et `nebula session run` à chaque démarrage. Si Claude le remplaçait un jour par un nouveau fichier plutôt que de le réécrire, une enceinte garderait l'ancien jusqu'à son redémarrage. Chaque enceinte peut lire le login de Claude : un login distinct par enceinte est hors de portée de cette version.
- La configuration globale de Claude, en lecture seule, ne change dans une session qu'à son redémarrage, comme l'Observatory le signale déjà (ADR 0021) ; la session ne peut plus l'écrire elle-même (`/config`). Elle garde dans l'enceinte les chemins du dossier de `dev`, où les plugins sont installés : l'enceinte a `/home/dev` pour dossier personnel.
- L'historique des sessions reste aussi dans le dossier de `dev`, d'où il a été repris ; la suppression d'un Proto efface son dossier personnel, avec l'historique qui y est.
- **Transitoire**, jusqu'aux tickets suivants de la phase 14 :
  - git et gh de `dev` sont montés en lecture seule : `git push` et `gh` marchent comme avant, avec le token de l'organisation, que l'enceinte peut lire comme les sessions sous `dev` le pouvaient (jusqu'à la GitHub App, #145) ;
  - chaque enceinte reçoit tous les tokens MCP, par leur nom, jamais sur la ligne de commande (jusqu'à #146) ;
  - la Nursery tourne encore sous `dev`, sur le dossier des Protos (jusqu'à #147) ;
  - la CLI `nebula` n'est pas dans l'enceinte : la session n'expose plus elle-même ses Previews, jusqu'au canal de commandes (#144) ;
  - les Pulses et code-server tournent encore sous `dev` (#149, #150), qui garde l'accès aux Protos par des ACL.
