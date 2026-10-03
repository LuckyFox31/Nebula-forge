# L'utilisateur `dev` est dans le groupe `docker`, en contrepartie de l'absence de tout secret de production

`dev` fait tourner Claude Code, code-server et les Protos, sans sudo, mais il est membre du groupe `docker`, ce qui équivaut en pratique à des droits root. Nous l'acceptons parce que Claude doit pouvoir piloter les conteneurs de ses Protos, et nous compensons par une règle stricte : aucun secret de production ni aucune clé personnelle sur le serveur, qui reste reconstructible et jetable. L'administration passe par un utilisateur `ops` séparé, dont la clé n'est jamais dans le chemin de Claude.

## Consequences

- Tout secret déposé sur le serveur doit être considéré comme lisible par Claude (voir ADR 0004).
- Le risque d'injection de prompt est assumé et borné par l'isolation du serveur et l'absence de secrets.
- Seule exception à « pas de sudo » : une règle polkit permet à `dev` de démarrer l'unité root qui notifie la fin d'un Pulse, et rien d'autre (ADR 0013).
