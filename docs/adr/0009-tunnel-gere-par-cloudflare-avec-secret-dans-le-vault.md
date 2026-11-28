# Le tunnel Cloudflare est géré à distance et créé avec un secret du Vault

La configuration Cloudflare (tunnel, enregistrement DNS wildcard, Access) est un playbook à part, `cloudflare.yml`, dont toutes les tâches tournent sur le Mac avec le token administrateur : ce token n'atteint jamais le serveur. Le tunnel est **géré à distance** (ses routes sont chez Cloudflare : tout le wildcard vers Traefik) et il est créé avec un **secret de tunnel généré sur le Mac et rangé dans le Vault**. Le serveur reconstruit le jeton du tunnel à partir de ce secret et des identifiants (compte, tunnel) que `cloudflare.yml` écrit dans `group_vars/nebula/cloudflare.yml`, à côté de l'inventaire privé. Nous voulions que `site.yml` n'appelle jamais l'API Cloudflare et qu'aucun jeton ne soit copié à la main depuis le tableau de bord.

Le jeton du tunnel est un secret présent sur le serveur, lisible par `dev` (ADR 0003) : il permet de faire tourner un connecteur de ce tunnel, pas de modifier Cloudflare, et tout ce qu'il sert reste derrière Access.

**Amendé par l'ADR 0038** : le tunnel est créé par la Forge, sur le serveur. Son secret et ses identifiants sont dans la configuration du serveur, lisible par root seul, et dans le Recovery Kit, plus dans le Vault ni dans le dépôt de configuration.

## Considered Options

- Lire le jeton par l'API à chaque passage de `site.yml` : écarté, le playbook principal dépendrait de l'API et du token administrateur.
- Copier le jeton depuis le tableau de bord dans le Vault : écarté, étape humaine de plus, entre deux playbooks.
- Tunnel géré localement (fichier de routes sur le serveur) : écarté, le serveur aurait besoin d'un fichier d'identifiants et ne suivrait plus le modèle d'un simple jeton.

## Consequences

- Un tunnel garde le secret avec lequel il a été créé : changer le secret du Vault impose de supprimer le tunnel puis de relancer `cloudflare.yml`.
- `group_vars/nebula/cloudflare.yml` est écrit par Ansible dans le dépôt de configuration privé et doit y être commité.
- Access exige le code envoyé par email puis le MFA indépendant d'Access (application d'authentification, passkey ou clé de sécurité), activé sur l'organisation Zero Trust par le même playbook. Le second facteur s'enrôle dans l'App Launcher de l'équipe, que Cloudflare impose joignable sans MFA : il a sa propre politique, limitée à l'email de base avec le seul code par email.
