# Ansible initialise le serveur mais ne gère pas les Protos

Ansible (`nebula-forge`) construit uniquement le socle du serveur : utilisateurs, sécurité, WireGuard, Docker, Traefik, tunnel Cloudflare, outils, Claude Code. Il ne déclare, ne clone ni n'active aucun Proto. Les Protos sont créés sur le serveur lui-même (à terme depuis l'Observatory), et leur source de vérité est leur dossier sur le serveur plus leur dépôt GitHub. Nous avons choisi cela pour que créer un Proto ne demande ni commit dans `nebula-forge` ni passage d'Ansible depuis le Mac.

## Conséquences

- Le tunnel Cloudflare et le DNS sont configurés en wildcard (`*.<domaine>` → tunnel → Traefik), pour qu'un nouveau sous-domaine de Preview ne demande aucun appel à l'API Cloudflare : Traefik route selon les labels Docker du Proto.
- Ansible installe seulement le modèle d'unité `claude-rc@.service`. L'activation d'une instance par Proto se fait hors d'Ansible.
- Il en va de même pour les Pulsars : la CLI `nebula` crée, modifie, suspend et supprime leurs timers. Ansible installe seulement les modèles `nebula-pulse@` et `nebula-pulse-start@`, et appelle `nebula pulsar sync`, qui recrée à partir des fichiers des Pulsars les timers absents (après une restauration). Cette commande ne modifie jamais un Pulsar et ne change rien quand tout est en place.
- Reconstruire Nebula (phase 6) = appliquer Ansible **puis** restaurer le dossier des Protos depuis la sauvegarde. Un passage d'Ansible seul donne un serveur sans Protos.

## Exception : First Light

Ansible crée un seul Proto, `first-light`, une seule fois à la première installation (fichier témoin sur le serveur). Il n'est jamais recréé s'il a été supprimé. C'est un exemple pour le nouvel utilisateur et une vérification de la chaîne complète, pas un Proto géré par Ansible.
