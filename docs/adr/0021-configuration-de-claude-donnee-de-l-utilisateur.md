# Les Skills et la configuration de Claude sont des données de l'utilisateur

Les Skills (voir `CONTEXT.md`) et la configuration de Claude de `dev` (`~/.claude/settings.json`, `~/.claude/CLAUDE.md`, les serveurs MCP, les plugins), en global comme dans un Proto, appartiennent à l'utilisateur, comme les Protos (ADR 0001). Ils sont installés et modifiés sur le serveur, par la CLI `nebula` (`nebula skill`, puis `nebula config`) appelée depuis l'Observatory, jamais déclarés dans `nebula-forge` ni dans le dépôt de configuration privé. Ansible n'impose que quelques clés, par fusion, sans toucher au reste : aujourd'hui `permissions.defaultMode: auto` dans `~/.claude/settings.json` (rôle `claude`). Le reste survit à une reconstruction par la sauvegarde et la restauration (rôle `backup`), qui couvrent déjà `~/.claude` et `~/.claude.json`.

Nous avons choisi cela pour que donner un Skill ou un réglage à toutes les sessions se fasse depuis le téléphone, sans commit ni passage d'Ansible depuis le Mac, et pour que Nebula reste installable par d'autres sans y imposer nos propres Skills.

## Considered Options

- Déclarer les Skills et la configuration dans l'inventaire de `nebula-config`, appliqués par Ansible : écartée. Chaque ajout demanderait un commit et un passage d'Ansible depuis le Mac (règle 9 : le Vault ne s'ouvre jamais depuis le serveur), et Claude écrit lui-même dans ces fichiers (`/config`, plugins, Skills qu'il rédige), qu'Ansible écraserait ou verrait sans cesse changer.
- Installer les Skills avec `npx skills` : écartée. C'est un outil non épinglé, téléchargé à chaque action, qui pose des liens symboliques vers un autre dossier. La CLI copie les dossiers avec `gh` et `git`, déjà présents et authentifiés (ADR 0011, puis la GitHub App, ADR 0028).

## Consequences

- Un Skill global est copié dans `~/.claude/skills/<nom>/`, jamais en lien symbolique, figé sur le commit de sa source jusqu'à une mise à jour explicite : Claude ne change pas de comportement sans qu'on le sache.
- Ce que Nebula sait de chaque Skill (niveau, nom, source, chemin dans la source, commit, empreinte du dossier, date) est dans un fichier d'état de Nebula, écrit par la CLI seule et sauvegardé. Le même fichier accueille les Skills de chaque Proto.
- Les sources sont des dépôts GitHub : publics, ou privés de l'organisation des Protos. Aucun nouveau token : un dépôt privé ailleurs demanderait un ADR (depuis l'ADR 0035, ceux qu'une GitHub Connection accorde).
- Un passage d'Ansible seul donne un serveur sans Skills ni configuration de l'utilisateur : la restauration les ramène, comme les Protos.
- La configuration globale (permissions et hooks compris) et les Skills globaux s'appliquent aussi aux Pulsars, qui tournent sans surveillance : l'Observatory le rappelle.
