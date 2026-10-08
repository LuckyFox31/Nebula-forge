# Un token GitHub fine-grained, limité à l'organisation des Protos, est présent sur le serveur

Claude doit pouvoir créer les dépôts des Protos, y pousser, et y ouvrir des issues et des PR depuis le serveur. `dev` se connecte donc à GitHub par `gh`, avec un token fine-grained dont le propriétaire de ressources est l'organisation GitHub dédiée aux Protos, sur tous ses dépôts, avec les permissions Administration, Contents, Issues, Pull requests et Workflows en écriture. Le token est rangé dans le Vault, puis déposé par Ansible dans `~/.config/gh/hosts.yml` de `dev` (aucun trousseau sur le serveur), lisible par `dev` seul ; git utilise `gh` pour ses identifiants HTTPS. C'est un nouveau secret sur le serveur (règle 6 de `CLAUDE.md`) : nous l'acceptons parce que ce token n'atteint que l'organisation des Protos, où rien n'est un secret de production, et jamais les dépôts personnels du mainteneur ni `nebula-forge`.

**Remplacé par l'ADR 0028** : une GitHub App sur l'organisation des Protos, et un jeton d'une heure limité au dépôt de chaque Proto. Le token de l'organisation est retiré du serveur et de la configuration.

## Considered Options

- Clé SSH personnelle ou clé de déploiement sur le serveur : écartée, une clé personnelle donne accès à tous les dépôts du mainteneur (règle 5), et une clé de déploiement ne vaut que pour un dépôt et ne crée rien.
- Token classique (`ghp_…`) : écarté, il atteint tous les dépôts de son propriétaire. Le rôle `devtools` refuse tout token qui ne commence pas par `github_pat_`.
- GitHub App installée sur l'organisation : écartée pour l'instant, plus lourde à créer et à renouveler (clé privée de l'App, tokens d'installation d'une heure) pour le même périmètre.

## Consequences

- La permission Administration, nécessaire pour créer un dépôt, permet aussi d'en supprimer : un Proto effacé depuis le serveur n'existe plus que dans les sauvegardes et les clones.
- Le token donne, comme tout token GitHub, la lecture des dépôts publics ; il ne peut écrire que dans l'organisation des Protos. Le playbook de vérification contrôle que `dev` ne voit ni le dépôt de configuration privé ni aucun dépôt privé hors de l'organisation.
- Un token fine-grained expire : `scripts/wizard-github.sh` le remplace dans le Vault, puis `site.yml --tags devtools` le redépose.
