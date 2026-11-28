# L'Observatory a son propre mot de passe, dont seule l'empreinte scrypt est sur le serveur

L'Observatory (`nebula.<domaine>`) pilote tout Nebula : Protos, Previews, sessions Claude, volumes. WireGuard ne suffit pas à le protéger : un Device perdu ou prêté donnerait l'accès (même raisonnement que l'ADR 0010), et un conteneur de Preview joint Traefik sur son réseau. Nous protégeons donc l'Observatory par un mot de passe qui lui est propre, rangé dans le Vault ; le serveur n'en reçoit que l'empreinte scrypt, calculée sur le Mac par un filtre Ansible et lisible par `dev` seul. C'est un nouveau secret sur le serveur (règle 6 de `CLAUDE.md`), accepté parce que l'empreinte ne donne accès qu'à ce que `dev` possède déjà (ADR 0003).

**Amendé par l'ADR 0038** : l'empreinte est calculée sur le serveur par la Forge, le mot de passe n'y passant que le temps du calcul. Il se change par `sudo nebula configure`, plus par le Vault.

## Considered Options

- WireGuard seul : écarté, pour les deux raisons ci-dessus.
- Le mot de passe de code-server : écarté, il lierait deux services aux droits différents et leurs empreintes n'ont pas le même format.
- Une empreinte SHA-256 comme pour code-server : inutile ici, l'Observatory vérifie lui-même le mot de passe et peut utiliser scrypt, que Python calcule sans bibliothèque supplémentaire.

## Consequences

- La route Traefik de l'Observatory n'accepte que les adresses WireGuard des Devices (`10.8.0.0/24` sauf `10.8.0.1`, celle du serveur, d'où viennent ses processus et les conteneurs sur le réseau de l'hôte) : un conteneur de Preview qui passe par Traefik est refusé avant même le mot de passe. La route de code-server reçoit la même restriction.
- Comme code-server (ADR 0010), l'Observatory écoutait du côté serveur du réseau `proxy`, que le pare-feu ouvrait à tout ce réseau : un conteneur de Preview pouvait le joindre directement, sans Traefik, et n'y rencontrait que le mot de passe et la limite de tentatives. Révisé par l'ADR 0024 : l'Observatory écoute désormais du côté serveur du réseau `devices`, sur lequel seul Traefik est branché, et le pare-feu n'accepte que ce réseau ; aucun conteneur de Proto ne l'atteint, ni en direct ni par Traefik. La limite de tentatives compte toujours les échecs par adresse de connexion, jamais par un en-tête : un processus du serveur qui l'atteint en direct ne bloque que lui-même, et jamais les Devices, qui arrivent tous par Traefik.
- Session par cookie `HttpOnly`, `Secure`, `SameSite=Strict`, valable 7 jours glissants, protection CSRF, limite de tentatives, déconnexion de toutes les sessions.
- Changer le mot de passe se fait dans le Vault, puis `site.yml --tags observatory`.
