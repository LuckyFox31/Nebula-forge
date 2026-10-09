# Les tokens des serveurs MCP sont sur le serveur, à part de leur configuration et hors des sauvegardes

Un serveur MCP ajouté depuis l'Observatory (`nebula config mcp`, ADR 0021), en global ou sur un Proto, a souvent besoin d'un token : un token GitHub, une clé d'API, un en-tête `Authorization`. Les sessions Claude et les Pulsars `claude` ne peuvent s'en servir que si le token est sur le serveur. C'est un nouveau secret, et la règle 6 de `CLAUDE.md` exige un ADR. Ce token n'est pas un secret de Nebula : il est saisi par l'utilisateur, pour un service qu'il choisit, et reste de sa responsabilité (portée, durée, révocation).

Nous rangeons chaque token dans un fichier d'environnement de Nebula de `dev` (mode 0600, dossier 0700), écrit par la CLI seule. La configuration MCP (`mcpServers` de `~/.claude.json`, `.mcp.json` d'un Proto) n'y fait référence que par `${NEBULA_MCP_…}`, que Claude Code remplace au démarrage du serveur MCP. Ces fichiers sont exclus des sauvegardes.

**Révisé avec les enceintes (ADR 0027)** : il y a un fichier par portée, celle du serveur MCP qui référence le token.

- Le token d'un serveur global va dans `~/.config/nebula/mcp.env`. La Nursery le charge (`EnvironmentFile=-`, facultatif), et chaque enceinte et chaque Pulse le reçoivent.
- Le token d'un serveur d'un Proto va dans `~/.config/nebula/mcp/<proto>.env`. Seuls l'enceinte de ce Proto et ses Pulses le reçoivent, jamais un autre Proto ni la Nursery.

`nebula session run` passe à l'enceinte les tokens globaux puis ceux de son Proto, par leur nom (`docker create --env NOM`), jamais leur valeur en argument ; à nom égal, le token du Proto l'emporte. Le runner d'un Pulse les passe de même à son enceinte jetable (ADR 0018) ; il ne les charge pas lui-même. Un serveur d'un Proto qui référence un token global le trouve donc, et `nebula config mcp show` le dit présent. L'inverse n'est jamais vrai.

`nebula config mcp` et l'Observatory écrivent le token dans le fichier de la portée du serveur. Un token qu'aucun serveur de sa portée ne référence plus est retiré de ce fichier. La suppression d'un Proto supprime son fichier, pour qu'un Proto créé plus tard sous le même nom ne le retrouve pas. `nebula proto migrate` sépare les tokens du fichier unique d'avant :

- un token référencé par `~/.claude.json` reste global ;
- un token référencé seulement par le `.mcp.json` d'un ou plusieurs Protos va dans le fichier de chacun, sans remplacer un token que le Proto a déjà sous ce nom ;
- un token que plus rien ne référence est retiré.

Tant qu'un de ces fichiers ne se lit pas, la migration ne déplace rien.

## Considered Options

- Écrire le token tel quel dans la configuration MCP : écartée. Il finirait dans `~/.claude.json`, sauvegardé, et dans le `.mcp.json` d'un Proto, qu'on veut pouvoir committer sans risque.
- Ranger les tokens dans le Vault, appliqués par Ansible : écartée. L'ajout d'un MCP depuis le téléphone demanderait un passage d'Ansible depuis le Mac (règle 9), et ADR 0021 laisse la configuration de Claude à l'utilisateur.
- Sauvegarder les tokens avec le reste : écartée. Une sauvegarde volée donnerait des tokens de services tiers, que Nebula ne sait ni limiter ni révoquer. Après une reconstruction suivie d'une restauration, l'Observatory signale « token manquant » sur chaque MCP concerné, et on les saisit de nouveau.
- Laisser l'utilisateur nommer librement la variable : écartée. Le fichier est l'environnement de toutes les sessions : un token nommé `PATH`, `GH_TOKEN` ou `ANTHROPIC_API_KEY` casserait les sessions ou remplacerait le token GitHub limité des Protos (ADR 0011, puis le jeton du dépôt d'un Proto, ADR 0028). Un token de Nebula porte donc le préfixe `NEBULA_MCP_`, qui ne recouvre aucune variable de Claude Code ni des outils du serveur.

## Consequences

- Un token n'est jamais renvoyé, ni par la CLI ni par l'API de l'Observatory : seule sa présence se voit. On peut le remplacer ou le retirer. Il arrive à la CLI par son entrée standard, jamais en argument.
- Un token qu'aucun serveur MCP ne référence plus (serveur retiré, Proto supprimé, variable renommée) est retiré du fichier.
- Toutes les sessions et tous les Pulses avaient tous les tokens dans leur environnement. Révisé avec les enceintes : chaque session et chaque Pulse d'un Proto, `shell` compris, ont les tokens globaux et ceux de leur Proto ; la Nursery, les globaux seulement. Une session ou un Pulsar détourné par un prompt injecté peut lire les tokens qu'il a : ne saisir que des tokens limités au strict nécessaire, et en global seulement ceux qui doivent servir partout. code-server tournait sous `dev`, et lisait les fichiers de tokens de tous les Protos, jusqu'à l'ADR 0031 : le code-server d'un Proto reçoit désormais, comme sa session, les tokens globaux et ceux de son Proto ; aucune enceinte ne monte les fichiers de tokens. Nous n'ajoutons pas de politique qui empêcherait les Pulsars d'utiliser les MCP à token (hors du périmètre du milestone).
- Un serveur global qui référence le même nom qu'un token d'un Proto ne le trouve jamais : l'Observatory affiche « token manquant » sur le serveur global. Si le serveur global qui portait un token est retiré, le token part avec lui, même quand un serveur d'un Proto le référençait aussi. Ce serveur affiche alors « token manquant », et on saisit le token sur le Proto.
- Une session lit un nouveau token à son redémarrage : l'Observatory affiche « redémarrage nécessaire », sans jamais redémarrer lui-même.
- Rien n'empêche d'écrire une valeur secrète en clair dans un champ de la configuration MCP : l'Observatory propose le token à la place, mais la CLI ne peut pas reconnaître un secret.
