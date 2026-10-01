# L'Observatory fait partie du socle, pas des Protos

Le code de l'Observatory vit dans `nebula-forge` et un rôle Ansible l'installe, comme service systemd utilisateur de `dev` sur l'hôte. La note de conception en faisait le « premier projet construit sur Nebula », c'est-à-dire un Proto. Nous l'avons écarté : un Proto n'est pas géré par Ansible (ADR 0001), et une reconstruction depuis zéro (phase 6) doit redonner l'Observatory sans dépendre d'une sauvegarde.

## Considered Options

- Un Proto développé sur Nebula : fidèle à l'esprit du projet, mais l'Observatory disparaîtrait d'une reconstruction et pourrait casser au gré du travail en cours.
- Un dépôt séparé dont Ansible installe une version épinglée : découple les cycles de vie, au prix d'une chaîne de publication pour un seul utilisateur.

## Consequences

- Toute modification de l'Observatory passe par une PR sur `nebula-forge` et un passage d'Ansible depuis le Mac.
- L'Observatory n'est pas un conteneur : il appelle la CLI `nebula`, Docker et `systemctl --user` en tant que `dev`, sans monter le socket Docker ni le bus systemd dans un conteneur.
