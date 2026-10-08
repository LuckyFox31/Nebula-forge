# La Nursery en guichet : elle crée et liste les Protos, sans jamais voir leur contenu

Jusqu'ici, la Nursery tournait sous `dev`, directement sur le serveur, ouverte sur le dossier de tous les Protos (ADR 0027, transitoire). C'est la session la plus exposée : celle à qui l'on parle de tout, qui lit des pages, des README et des issues pour lancer un nouveau Proto. Détournée par une injection de prompt, elle lisait et modifiait tous les Protos, lisait les secrets de `dev` (la clé de la GitHub App, tous les tokens MCP, le token des Guests) et pilotait Docker sans filtre, donc devenait root.

**La Nursery devient un guichet** : elle crée et liste les Protos, et rien d'autre. Elle tourne, comme la session d'un Proto, dans **une enceinte** lancée par `claude-rc@nursery` au travers de `nebula session run nursery`, avec le même durcissement (root seulement dans son espace d'utilisateurs, `no-new-privileges`, racine en lecture seule, `/tmp` et `/run` en mémoire, son propre réseau `nebula-enclosure-nursery` qui ne mène qu'à Internet). Son enceinte :

- ne monte **aucun dossier de Proto**, ni le dossier des Protos : son dossier de travail est un dossier vide de son dossier personnel (`/home/dev/nursery`, `~/.local/share/nebula/enclosures/nursery/nursery` de `dev`), où seules ses instructions, écrites par Ansible dans `/etc/nebula/nursery/CLAUDE.md`, sont montées en lecture seule ;
- n'a **aucune capacité** : elle n'a pas de fichiers d'un Proto à gérer, seulement les siens, dont son root est propriétaire ;
- n'a **pas de Docker** : ni socket du gardien, ni `DOCKER_HOST` ;
- n'a pas de git de GitHub : ni credential helper, ni jeton ;
- reçoit les **seuls tokens MCP globaux** (ADR 0022), jamais ceux d'un Proto ;
- monte comme les autres Claude Code de la plateforme, la configuration globale de Claude et les réglages gérés en lecture seule, et le login de Claude.

Le gardien lui ouvre un **socket de commandes**, `<runtime de dev>/nebula-warden/nursery/commands.sock`, sans socket Docker, toujours ouvert : `nursery`, nom réservé par la CLI, n'est jamais celui d'un Proto, et un dossier `nursery` dans le dossier des Protos n'y ouvre aucun socket Docker. Il y reconnaît le rôle `nursery` **par le socket**, et n'exécute avec la vraie CLI que :

- `nebula proto create <name>` (et `--local`), que la CLI mène jusqu'au bout côté plateforme : le dépôt par la GitHub App (ADR 0028), le dossier, la confiance du dossier, l'enceinte et la session Remote Control du Proto ;
- `nebula proto list` (et `--json`).

Tout le reste est refusé avec le code de sortie 6 et la raison, y compris ce qu'une session de Proto peut demander sur le sien : `proto show`, `start`, `stop`, `restart`, `expose`, `unexpose`, `logs`, et le jeton GitHub. La Nursery ne voit donc jamais l'intérieur d'un Proto : ni ses fichiers, ni ses conteneurs, ni ses journaux, ni son dépôt. Le gardien inscrit dans l'Activity chaque création, réussie ou non, sur le Proto créé, et chaque refus, sur aucun Proto, avec l'origine `nursery` ; jamais la liste. L'Observatory affiche cette origine.

Ses instructions disent ce qu'elle fait et où se fait le reste : le travail sur un Proto dans sa propre session, la suppression d'un Proto, les Pulsars, les Guests, la configuration de Claude, les Skills et le disque de Docker dans l'Observatory.

## Considered Options

- Garder la Nursery sous `dev` avec un `CLAUDE.md` qui lui interdit de lire les Protos : écarté, une consigne n'arrête pas une injection de prompt.
- Monter le dossier des Protos en lecture seule : écarté, lire un Proto suffit à exfiltrer son code et ses fichiers `.env`, et l'enceinte n'a besoin que de leurs noms, que `nebula proto list` donne.
- Lui laisser `proto show`, `start`, `expose` sur tous les Protos, comme avant : écarté, ce serait rouvrir par le canal de commandes ce que l'enceinte ferme ; ces actions appartiennent à la session de chaque Proto, à l'Observatory et à l'Eyepiece.
- Lui laisser créer et gérer les Pulsars, comme son ancien `CLAUDE.md` le proposait : écarté, un Pulsar tourne sans surveillance ; il se gère depuis l'Observatory, comme pour une session de Proto (ADR 0027).
- Un dossier de travail en mémoire : écarté, ce que Claude y écrit entre deux messages se perdrait à chaque redémarrage, sans rien protéger de plus : le dossier personnel de l'enceinte est le sien seul.
- Reprendre dans son enceinte l'historique de la Nursery d'avant : écarté, ses conversations parlent de chemins et de Protos qu'elle ne voit plus ; elles restent dans le dossier de `dev`.

## Consequences

- Depuis le téléphone, demander un Proto à la Nursery crée toujours un Proto complet ; pour le démarrer, l'exposer ou y travailler, on ouvre sa propre session. La Nursery ne peut plus aider à déboguer un Proto.
- La création passe par le gardien, donc par son délai (15 minutes par défaut, `warden_command_timeout`) : une création plus longue est arrêtée.
- Une Nursery détournée peut encore créer des Protos (des dépôts privés dans l'organisation des Protos, des enceintes, des sessions) et lister leurs noms et leur état : c'est son rôle. Elle ne peut ni en supprimer, ni en lire un.
- Comme toute enceinte, elle lit le login de Claude, la configuration globale de Claude et les tokens MCP globaux, et ses sorties vers Internet ne sont pas filtrées (ADR 0027).
- La CLI côté plateforme, appelée par le gardien sous `dev`, garde tous les droits : la frontière est le canal de commandes, dont la liste blanche du rôle `nursery` ne contient que `proto create` et `proto list`.
- Un changement des instructions de la Nursery redémarre la Nursery : Ansible remplace le fichier, que l'enceinte ne voit qu'au démarrage suivant.
- Sans ses instructions, la Nursery ne démarre pas : `nebula session run nursery` s'arrête en le disant, et l'unité réessaie toutes les 10 secondes. Sur un serveur neuf, elle démarre ainsi d'elle-même dès que le rôle `nebula_cli` a posé la CLI, sa configuration et ses instructions, après le rôle `claude` qui l'active.
- L'ADR 0027 et l'ADR 0028 ne comptent plus la Nursery parmi ce qui tourne encore sous `dev` : restent les Pulses et code-server (#149, #150).
