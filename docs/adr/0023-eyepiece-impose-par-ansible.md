# L'Eyepiece est imposé par Ansible, mis en veille et jamais retiré

L'Eyepiece (voir `CONTEXT.md`), le Mod de Nebula, est versionné dans `nebula-forge`, déposé par Ansible dans un dossier système et chargé dans chaque session Claude de `dev` par `CLAUDE_CODE_PLUGIN_DIRS`, posé dans le bloc `env` de `~/.claude/settings.json` par fusion, comme `permissions.defaultMode` (ADR 0021). La CLI réapplique cette clé comme les autres réglages imposés. L'utilisateur ne le désinstalle pas : il le met en veille depuis l'Observatory, qui écrit un fichier de Nebula que l'Eyepiece lit au démarrage de la session ; en veille, il ne dessine rien et ne réagit à rien. Les Pulsars ne le chargent pas : `claude -p` n'exécute pas les Mods sans `CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1`, que Nebula ne pose pas.

Nous avons choisi cela parce que l'Eyepiece parle à la CLI `nebula` (`nebula proto show --json`, `nebula proto start|stop|restart`, `nebula activity record`) : livré avec elle par le même passage d'Ansible, il ne peut pas se désaccorder d'elle.

## Considered Options

- Une marketplace « nebula » installée en portée `user` par la CLI, comme un plugin de l'utilisateur : écartée. Elle se mettrait à jour indépendamment de la CLI, et l'utilisateur pourrait la retirer, puis garder une version que la CLI ne comprend plus.
- Ne poser la clé que si l'utilisateur n'a pas désactivé l'Eyepiece : écartée. La clé imposée deviendrait conditionnelle, et Ansible comme la CLI devraient lire une préférence de l'utilisateur avant d'écrire ; une seule clé inconditionnelle et un interrupteur dans un fichier de Nebula sont plus simples.

## Consequences

- Ce qu'Ansible impose à la configuration de Claude s'étend à `env.CLAUDE_CODE_PLUGIN_DIRS` ; le reste de `settings.json` reste à l'utilisateur. Cette clé désigne le dossier de l'Eyepiece seul : un dossier que l'utilisateur y ajouterait serait écrasé au passage suivant, ses propres Mods s'installant comme plugins.
- Une nouvelle version de l'Eyepiece n'est chargée qu'au démarrage d'une session. Ansible ne redémarre que la Nursery ; une session de Proto qui tourne avec une version périmée affiche « redémarrage nécessaire » dans l'Observatory, sans jamais être redémarrée d'office.
- L'Eyepiece s'exécute avec les droits de `dev`, comme tout Mod : il n'apporte aucun accès que `dev` n'a pas déjà (ADR 0003).
