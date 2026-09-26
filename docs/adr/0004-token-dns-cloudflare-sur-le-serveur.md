# Un token Cloudflare de modification du DNS est présent sur le serveur, pour Traefik

Traefik obtient le certificat wildcard des services WireGuard (code-server, Observatory) par le challenge DNS de Let's Encrypt, ce qui exige un token Cloudflare capable de modifier le DNS. Ce token vit sur le serveur et y est lisible par `dev` (ADR 0003) : c'est une exception consciente à la règle « aucun secret sensible sur le serveur ». Nous l'acceptons parce qu'il est limité à « Zone → DNS → Edit » sur le seul domaine dédié à Nebula, et que l'alternative (générer le certificat depuis le Mac) obligerait à relancer Ansible tous les 90 jours.

## Consequences

- Les ressources Cloudflare initiales (tunnel, DNS wildcard, Access) sont créées par Ansible depuis le Mac avec un token administrateur qui ne quitte jamais le Mac. Le serveur ne reçoit que des tokens limités.
- Un futur token Access pour l'Observatory (phase 7) élargirait fortement ce risque et devra faire l'objet de son propre ADR.
