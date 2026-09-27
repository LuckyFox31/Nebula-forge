# Le mot de passe de code-server est dans le Vault, seule son empreinte est sur le serveur

code-server protège `code.<domaine>` par un mot de passe, en plus du VPN. Le mot de passe est rangé dans le Vault du dépôt de configuration privé ; le serveur n'en reçoit que l'empreinte SHA-256 (`hashed-password` de code-server), dans la configuration de code-server, lisible par `dev` seul. C'est un nouveau secret sur le serveur (règle 6 de `CLAUDE.md`) : nous l'acceptons parce que code-server doit pouvoir vérifier le mot de passe, que l'empreinte ne donne accès qu'à code-server, c'est-à-dire à ce que `dev` possède déjà (ADR 0003), et que `code.<domaine>` n'est joignable que par WireGuard.

## Considered Options

- Mot de passe en clair dans la configuration : écarté, une copie de la configuration révélerait un mot de passe peut-être réutilisé ailleurs.
- Empreinte argon2, que code-server accepte aussi : écartée pour l'instant, Ansible ne sait pas la calculer sans bibliothèque supplémentaire sur le Mac. Un mot de passe long et aléatoire, que l'assistant propose de générer, rend l'empreinte SHA-256 non salée impraticable à inverser par force brute.
- Aucun mot de passe, le VPN suffisant : écarté, un Device perdu ou prêté ouvrirait un terminal sur le serveur.

## Consequences

- code-server met l'empreinte dans son cookie de session : quiconque lit la configuration peut se connecter sans connaître le mot de passe. Seul `dev` la lit, et `dev` a déjà tout.
- code-server écoute du côté serveur du réseau `proxy`, que le pare-feu lui ouvre : Traefik l'atteint, mais les Previews aussi. Un conteneur d'un Proto ne rencontre alors que le mot de passe et la limite de tentatives de code-server ; c'est une raison de plus pour un mot de passe long et aléatoire.
- Changer le mot de passe se fait dans le Vault, puis `site.yml --tags code_server`.
