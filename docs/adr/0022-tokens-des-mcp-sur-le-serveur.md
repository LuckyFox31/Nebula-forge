# Les tokens des serveurs MCP sont sur le serveur, à part de leur configuration et hors des sauvegardes

Un serveur MCP ajouté depuis l'Observatory (`nebula config mcp`, ADR 0021), en global ou sur un Proto, a souvent besoin d'un token : un token GitHub, une clé d'API, un en-tête `Authorization`. Les sessions Claude et les Pulsars `claude` ne peuvent s'en servir que si le token est sur le serveur. C'est un nouveau secret, et la règle 6 de `CLAUDE.md` exige un ADR. Ce token n'est pas un secret de Nebula : il est saisi par l'utilisateur, pour un service qu'il choisit, et reste de sa responsabilité (portée, durée, révocation).

Nous rangeons chaque token dans un fichier d'environnement de Nebula, `~/.config/nebula/mcp.env` de `dev` (mode 0600, dossier 0700), écrit par la CLI seule. La configuration MCP (`mcpServers` de `~/.claude.json`, `.mcp.json` d'un Proto) n'y fait référence que par `${NEBULA_MCP_…}`, que Claude Code remplace au démarrage du serveur MCP. Les unités `claude-rc@` et celles des Pulses chargent ce fichier (`EnvironmentFile=-`, facultatif). Il est exclu des sauvegardes.

## Considered Options

- Écrire le token tel quel dans la configuration MCP : écartée. Il finirait dans `~/.claude.json`, sauvegardé, et dans le `.mcp.json` d'un Proto, qu'on veut pouvoir committer sans risque.
- Ranger les tokens dans le Vault, appliqués par Ansible : écartée. L'ajout d'un MCP depuis le téléphone demanderait un passage d'Ansible depuis le Mac (règle 9), et ADR 0021 laisse la configuration de Claude à l'utilisateur.
- Sauvegarder les tokens avec le reste : écartée. Une sauvegarde volée donnerait des tokens de services tiers, que Nebula ne sait ni limiter ni révoquer. Après une reconstruction suivie d'une restauration, l'Observatory signale « token manquant » sur chaque MCP concerné, et on les saisit de nouveau.
- Laisser l'utilisateur nommer librement la variable : écartée. Le fichier est l'environnement de toutes les sessions : un token nommé `PATH`, `GH_TOKEN` ou `ANTHROPIC_API_KEY` casserait les sessions ou remplacerait le token GitHub limité des Protos (ADR 0011, puis le jeton du dépôt d'un Proto, ADR 0028). Un token de Nebula porte donc le préfixe `NEBULA_MCP_`, qui ne recouvre aucune variable de Claude Code ni des outils du serveur.

## Consequences

- Un token n'est jamais renvoyé, ni par la CLI ni par l'API de l'Observatory : seule sa présence se voit. On peut le remplacer ou le retirer. Il arrive à la CLI par son entrée standard, jamais en argument.
- Un token qu'aucun serveur MCP ne référence plus (serveur retiré, Proto supprimé, variable renommée) est retiré du fichier.
- Toutes les sessions et tous les Pulses, `shell` compris, ont tous les tokens dans leur environnement, comme `dev` a déjà le token GitHub des Protos. Une session ou un Pulsar détourné par un prompt injecté peut les lire : ne saisir que des tokens limités au strict nécessaire. Nous n'ajoutons pas de politique qui empêcherait les Pulsars d'utiliser les MCP à token (hors du périmètre du milestone).
- Une session lit un nouveau token à son redémarrage : l'Observatory affiche « redémarrage nécessaire », sans jamais redémarrer lui-même.
- Rien n'empêche d'écrire une valeur secrète en clair dans un champ de la configuration MCP : l'Observatory propose le token à la place, mais la CLI ne peut pas reconnaître un secret.
