# Le mot de passe de code-server est dans le Vault, seule son empreinte est sur le serveur

code-server protège `code.<domaine>` par un mot de passe, en plus du VPN. Le mot de passe est rangé dans le Vault du dépôt de configuration privé ; le serveur n'en reçoit que l'empreinte SHA-256 (`hashed-password` de code-server), dans la configuration de code-server, lisible par `dev` seul. C'est un nouveau secret sur le serveur (règle 6 de `CLAUDE.md`) : nous l'acceptons parce que code-server doit pouvoir vérifier le mot de passe, que l'empreinte ne donne accès qu'à code-server, c'est-à-dire à ce que `dev` possède déjà (ADR 0003), et que `code.<domaine>` n'est joignable que par WireGuard.

## Considered Options

- Mot de passe en clair dans la configuration : écarté, une copie de la configuration révélerait un mot de passe peut-être réutilisé ailleurs.
- Empreinte argon2, que code-server accepte aussi : écartée pour l'instant, Ansible ne sait pas la calculer sans bibliothèque supplémentaire sur le Mac. Un mot de passe long et aléatoire, que l'assistant propose de générer, rend l'empreinte SHA-256 non salée impraticable à inverser par force brute.
- Aucun mot de passe, le VPN suffisant : écarté, un Device perdu ou prêté ouvrirait un terminal sur le serveur.

## Consequences

- code-server met l'empreinte dans son cookie de session : quiconque lit la configuration peut se connecter sans connaître le mot de passe. Seul `dev` la lit, et `dev` a déjà tout.
- code-server écoutait du côté serveur du réseau `proxy`, que le pare-feu lui ouvrait : un conteneur d'un Proto l'atteignait directement et n'y rencontrait que le mot de passe et la limite de tentatives. Révisé par l'ADR 0024 : code-server écoute désormais du côté serveur du réseau `devices`, sur lequel seul Traefik est branché, et le pare-feu n'accepte que ce réseau ; aucun conteneur de Proto ne l'atteint, ni en direct ni par Traefik, dont la route garde le middleware des Devices. Le mot de passe reste la barrière face à un Device perdu ou prêté.
- Révisé par l'ADR 0031 : code-server tourne dans un conteneur par Proto, démarré à la demande. L'empreinte n'est plus chez `dev` : elle est dans `/etc/nebula/code-server/config.yaml`, à `root` et au groupe du root des conteneurs, montée en lecture seule dans chaque code-server et dans aucune enceinte de session. Un code-server détourné peut la lire ; elle n'ouvre qu'un autre code-server, enfermé comme lui, et seulement depuis un Device.
- Changer le mot de passe se fait dans le Vault, puis `site.yml --tags code_server` ; un code-server qui tourne le relit à son prochain démarrage.
