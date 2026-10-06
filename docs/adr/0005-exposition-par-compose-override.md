# Les Previews sont exposées par un `compose.override.yml` généré, sans toucher aux fichiers de l'utilisateur

Un Proto est un projet Docker ordinaire dont l'utilisateur écrit lui-même le `docker-compose.yml`. Pour exposer un de ses conteneurs en Preview, la commande `nebula proto expose` (puis l'Observatory) écrit dans le dossier du Proto un `compose.override.yml`, ignoré par git, qui ajoute les labels Traefik et le réseau `proxy` (révisé par l'ADR 0024 : le réseau du Proto, partagé avec Traefik seul). Docker Compose fusionne ce fichier automatiquement à chaque `docker compose up` : l'exposition tient quel que soit celui qui démarre le Proto (Observatory, Claude, terminal), et le code de l'utilisateur n'est jamais modifié.

## Considered Options

- Modifier le compose de l'utilisateur : écarté, Nebula écrirait dans le code du Proto.
- Routes Traefik par fichier + `docker network connect` : écarté, les connexions réseau sont perdues à chaque recréation des conteneurs.

## Consequences

- Un Proto qui utilise déjà son propre `compose.override.yml` entre en conflit avec ce mécanisme ; la CLI doit le détecter et le signaler.
