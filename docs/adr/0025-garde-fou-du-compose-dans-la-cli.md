# La CLI refuse les compose dangereux et inscrit elle-même ses refus dans l'Activity

`nebula proto expose`, `unexpose` (quand il recrée le service), `start` et `restart` lançaient le compose de l'utilisateur sans le regarder : `privileged`, `cap_add`, un montage de `docker.sock` ou de `/` donnaient root sur le serveur à n'importe quel conteneur d'un Proto, et un réseau `external` le branchait sur `proxy`, `devices` ou le réseau d'un autre Proto, défaisant le cloisonnement de l'ADR 0024. Un compose écrit par Claude sous injection de prompt suffit.

Avant chacun de ces lancements, la CLI lit le compose effectif (`docker compose config`, l'override de nebula compris, chemins absolus et formes longues) et le refuse service par service. Elle refuse `privileged`, `cap_add`, `devices`, `device_cgroup_rules`, un `network_mode` autre que `none` ou `service:<service du compose>`, et un `pid`, `ipc`, `uts`, `userns_mode` ou `cgroup` de l'hôte ou d'un autre conteneur. Elle refuse aussi les `security_opt` qui désactivent seccomp, AppArmor, `no-new-privileges` ou le masquage de `/proc` et `/sys`, ainsi que tout montage de `docker.sock`. Elle refuse enfin tout chemin du serveur monté hors du dossier du Proto, liens symboliques résolus : montage lié, volume nommé `local` monté en `bind`, `secrets` et `configs` lus d'un fichier, `volumes_from` d'un conteneur. Il en va de même pour tout réseau qui n'est ni un réseau du projet ni `proto-<nom>` du Proto, et pour un nom de projet qui est celui d'un autre Proto. Le message, en anglais, donne une ligne par refus (service, clé, raison, correction) ; le code de sortie 5 est réservé à ce refus.

Chaque refus est inscrit dans l'Activity avec son origine (`cli`, `eyepiece`, `observatory`). La phase 12, qui devait apporter `nebula activity record`, étant en pause, la CLI écrit directement dans la base de l'Activity de l'Observatory (`activity.db`, dans son `StateDirectory`, `dev` des deux côtés). Le schéma reste défini par l'Observatory seul : il crée la base et ses colonnes, dont `origin`, et la CLI n'y insère qu'une ligne, sans jamais créer ni migrer. Quand l'Observatory demande lui-même l'action (`--origin=observatory`), la CLI n'écrit rien, et l'Observatory inscrit son action échouée avec le message de la CLI, comme pour tout échec : une seule entrée par refus.

## Considered Options

- Une commande `nebula activity record` publique dès maintenant : écartée pour cette phase. Le garde-fou n'en a pas besoin, et la phase 12 la définira avec l'Eyepiece, son seul autre appelant ; elle reprendra l'écriture faite ici.
- Faire écrire l'Activity par l'Observatory, appelé par la CLI : écartée. La CLI devrait joindre l'Observatory par HTTP, avec son mot de passe, et un refus serait perdu chaque fois que l'Observatory est arrêté.
- Liste blanche des clés du compose : écartée. Elle refuserait des compose ordinaires à chaque nouvelle clé de Docker Compose ; la liste noire vise ce qui donne root ou sort du Proto, le reste est sans danger pour le serveur.
- Garder la seule vérification de `network_mode` de l'exposition : écartée, elle ne couvrait ni `start` ni `restart`, ni aucune autre clé.

## Consequences

- Les compose ordinaires passent sans changement : montages dans le Proto, volumes nommés, ports publiés (liés au loopback, ADR 0006), `build`, `user`, `env_file`, `healthcheck`, `depends_on`.
- La CLI et l'Observatory partagent la table `activity` : un changement de ses colonnes touche les deux. Si la base ou sa colonne `origin` n'existe pas encore, l'Observatory n'ayant pas démarré depuis sa mise à jour, le refus tient mais n'est pas inscrit, et la CLI le dit sur sa sortie d'erreur.
- Les liens symboliques sont résolus au moment du contrôle : un lien changé entre le contrôle et le `up` n'est pas vu. Comme un `docker` lancé à la main par `dev` (ADR 0003), cela relève du proxy Docker de la phase 14.
