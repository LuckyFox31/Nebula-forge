# Une tranche systemd par Proto, et une réserve pour la plateforme

Un Proto emballé (une fuite de mémoire, un build qui s'emballe, une boucle de Claude) prenait toute la mémoire du serveur : le noyau tuait alors au hasard, l'Observatory, Traefik, cloudflared ou le gardien compris, et le propriétaire perdait la main depuis son téléphone au moment où il en avait besoin pour arrêter le Proto.

**Chaque Proto a sa tranche systemd**, `nebula-protos-<proto>.slice` (les tirets de son nom en soulignés : un tiret, dans le nom d'une tranche, en fait une sous-tranche ; aucun nom de Proto n'a de souligné), fille de `nebula-protos.slice`, elle-même dans `nebula.slice`, à côté de `system.slice` et `user.slice`. Elle regroupe :

- **son enceinte** : `nebula session run` la lance avec `--cgroup-parent` (la Nursery a la sienne, `nebula-protos-nursery.slice`, `nursery` n'étant jamais un nom de Proto) ;
- **ses conteneurs** : le gardien remplace le `CgroupParent` de chaque conteneur qu'il crée pour le projet du Proto, Privileged Proto compris ; un compose ne peut nommer aucun autre groupe de contrôle ;
- **ses Pulses** : l'enceinte jetable et les conteneurs du projet `pulse_<proto>_<pulsar>` vont dans la tranche de leur Proto, et comptent dans son plafond ;
- ses autres conteneurs, code-server par enceinte compris (ADR 0031) : la tranche se déduit du nom du Proto avant `.` (un Pulse) ou `+` (un rôle, `<proto>+code-server`), dans la CLI comme dans le gardien ; un conteneur que la CLI lance elle-même pour un Proto prend `--cgroup-parent` et `--oom-score-adj` comme l'enceinte.

Pour que les conteneurs lancés depuis l'Observatory ou un terminal y entrent aussi, **la CLI lance désormais le compose d'un Proto par le socket Docker du gardien, quelle que soit l'origine** (`start`, `restart`, `expose`, `unexpose`), comme elle le faisait déjà pour une enceinte et un Privileged Proto : le compose passe donc aussi par la politique du gardien, plus stricte que le garde-fou de la CLI (ADR 0026). `stop`, `delete`, la révocation d'un Privileged Proto et les conteneurs éphémères de la CLI restent sur le Docker du serveur : ils ne créent aucun conteneur de Proto.

**Le plafond de mémoire** (`MemoryMax=`) est généreux par défaut : la moitié de la mémoire du serveur (`nebula_proto_memory_max`, une part ou une taille), posé par Ansible dans un drop-in commun à toutes les tranches de Protos, `nebula-protos-.slice.d/50-nebula-default.conf`, avec `MemorySwapMax=0` : un Proto qui l'atteint perd un processus, tué par le noyau dans ce Proto seul, plutôt que de ramper dans le swap. Un conteneur de Compose redémarre alors selon sa politique.

**Il se règle Proto par Proto depuis l'Observatory** : `nebula proto limit <proto> --memory <taille>|--default`, que l'Observatory appelle, écrit le plafond dans `~/.config/nebula/limits.json` de `dev` (sauvegardé). `dev` ne peut modifier aucune unité systemd : une unité de chemin de root, `nebula-proto-limits.path`, lance à chaque changement du fichier `nebula-proto-limits` (rôle `resources`), qui écrit un drop-in par Proto ayant son propre plafond (`60-nebula-limit.conf`, après celui par défaut), retire les autres, recharge systemd et applique aussitôt le nouveau plafond aux tranches actives (`systemctl set-property --runtime`). Root lit un fichier écrit par `dev` : chaque entrée est vérifiée (un nom de Proto, une taille entre 512 Mio et la mémoire du serveur), le reste est écarté, et un fichier illisible ne change rien.

**L'Observatory signale un Proto qui atteint son plafond** : `nebula proto list --json` donne pour chaque Proto son plafond, sa mémoire utilisée (`memory.current` de sa tranche) et le nombre de processus tués par le noyau pour l'avoir dépassé (`oom_kill` de `memory.events`, depuis le démarrage de la tranche). L'Observatory affiche l'usage sur la page du Proto, et une alerte dès qu'un processus a été tué ou que l'usage passe 90 % du plafond.

**La plateforme garde toujours de la mémoire et la priorité** :

- `nebula-protos.slice` plafonne **tous les Protos ensemble** à la mémoire du serveur moins une réserve (`nebula_platform_memory_reserve_mb`, 20 % et au moins 1 Gio), et pèse deux fois moins sur le processeur qu'une tranche ordinaire (`CPUWeight=50`) : quoi que fassent les Protos, la réserve reste à la plateforme ;
- Traefik et cloudflared tournent dans `nebula-platform.slice`, dont la mémoire est protégée (`MemoryLow=`, posé aussi sur `nebula.slice`, sans quoi le noyau l'ignore) et le poids processeur élevé ;
- l'Observatory et le gardien, unités utilisateur de `dev`, protègent leur mémoire (`MemoryLow=`, posé aussi sur `user.slice`, `user-<uid>.slice` et `user@<uid>.service`) et ont un poids processeur élevé ;
- **les conteneurs des Protos sont tués en premier** quand le serveur manque de mémoire : leur score pour le tueur du noyau est relevé (`oom_score_adj` à 500 au moins, posé par le gardien et pour les enceintes), quand celui de la plateforme reste proche de 0.

## Considered Options

- Une limite par conteneur (`mem_limit` du compose, ou imposée par le gardien) : écartée. Elle ne borne pas un Proto qui lance beaucoup de conteneurs, ni son enceinte, et chaque service devrait deviner sa part.
- Faire écrire les plafonds par `dev` lui-même (délégation du groupe de contrôle, ou `systemctl set-property` par une règle polkit) : écarté. systemd ne délègue pas une tranche, et une règle polkit qui laisse `dev` régler une unité système ouvre plus que les tranches des Protos ; une unité de root qui ne lit qu'un fichier de nombres vérifiés en ouvre moins.
- `systemctl set-property` persistant seul, sans drop-in : écarté. Ses fichiers de `system.control` passent devant ceux d'Ansible, et revenir au plafond par défaut demanderait un `revert` dont l'effet immédiat n'est pas garanti ; les drop-ins font foi, `set-property --runtime` ne fait qu'appliquer tout de suite.
- systemd-oomd : écarté comme mécanisme principal. Il agit sur la pression mémoire et le swap, sans plafond par Proto, et tue des tranches entières ; le plafond et le score du noyau suffisent.
- Un score négatif pour la plateforme : écarté. Une unité utilisateur de `dev` ne peut pas abaisser son score, et un conteneur sous `userns-remap` non plus ; relever celui des Protos donne le même ordre.
- Garder la CLI sur le Docker du serveur pour l'Observatory, en ajoutant `cgroup_parent` au compose généré : écarté. L'override n'existe qu'avec une Preview (ADR 0005), et un conteneur créé sans lui échapperait à la tranche.

## Consequences

- Le gardien devient nécessaire pour démarrer un Proto, quelle que soit l'origine : gardien arrêté, `nebula proto start` échoue en le disant (`systemctl --user status nebula-warden`). Un compose lancé depuis l'Observatory rencontre la politique du gardien (noms des réseaux et volumes, `name:`), comme depuis l'enceinte.
- Un conteneur créé avant ce changement garde son groupe de contrôle jusqu'à sa prochaine création (`docker compose up --force-recreate`, ou un `down` puis `up`) ; `nebula proto migrate` ne le recrée pas, et un conteneur qui redémarre avec le serveur garde le groupe de contrôle de sa création. Une enceinte, recréée à chaque démarrage de sa session, entre dans sa tranche dès que sa session redémarre.
- Traefik et cloudflared sont recréés une fois par Ansible pour entrer dans `nebula-platform.slice`.
- Le compteur des processus tués vit avec la tranche : il repart de zéro quand plus rien du Proto ne tourne et que systemd retire sa tranche.
- Avec `MemorySwapMax=0`, un Proto n'utilise jamais le swap : un Proto qui en avait besoin pour tenir doit recevoir un plafond plus haut.
- La réserve se calcule à partir de la mémoire lue par Ansible : un serveur agrandi la recalcule au passage suivant de `site.yml`.
- La protection (`MemoryLow`) de l'Observatory et du gardien couvre aussi tout `user@<uid>.service` de `dev`, donc le client `docker start --attach` des sessions et le runner des Pulses : quelques mégaoctets, sans effet sur les Protos, dont les enceintes sont dans leurs tranches.
