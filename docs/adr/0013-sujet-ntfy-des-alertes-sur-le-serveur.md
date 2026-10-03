# Le sujet ntfy.sh des alertes est présent sur le serveur, lisible par root seul

Le serveur prévient le téléphone du mainteneur (disque plein au-delà de 80 %, ping de santé quotidien) par ntfy.sh, sans compte. Sur ntfy.sh, le sujet est la seule protection : qui le connaît lit les notifications et peut en envoyer. Le sujet est donc une chaîne aléatoire de 32 caractères, rangée dans le Vault, puis déposée par Ansible dans `/etc/nebula/monitoring.conf`, lisible par root seul, que lisent les services `nebula-disk-alert` et `nebula-health-ping`. C'est un nouveau secret sur le serveur (règle 6 de `CLAUDE.md`) : nous l'acceptons parce que le sujet ne donne accès qu'aux alertes, que les messages ne contiennent aucune donnée sensible (ni domaine, ni adresse, ni sujet), et que le serveur doit pouvoir envoyer une alerte sans le Mac.

## Considered Options

- Compte ntfy.sh avec un token d'accès : écarté pour l'instant, un compte et un token de plus à créer et à renouveler, pour protéger des messages qui ne disent rien de sensible.
- Serveur ntfy auto-hébergé sur Nebula : écarté, une alerte doit arriver justement quand Nebula va mal ; `monitoring_ntfy_server` permet d'en désigner un autre, hors de Nebula.
- Alertes par email : écartées, il faudrait un relais SMTP et ses identifiants sur le serveur, pour une notification moins immédiate.

## Consequences

- Root seul lit le sujet, mais `dev` peut devenir root (ADR 0003) : un Proto compromis pourrait lire les alertes ou en envoyer de fausses. Le pire est un faux message sur le téléphone, ou des alertes vues par un tiers.
- Un Pulse qui échoue, ou qui ouvre ou met à jour sa PR brouillon, prévient le téléphone (phase 8) : `dev` démarre l'unité système root `nebula-pulse-notify@<proto>.<pulsar>.<statut>.service`, et une règle polkit ne lui permet de démarrer qu'elle. `dev` ne lit toujours pas le sujet ; `nebula-monitor` refuse toute instance qui n'est pas un Proto, un Pulsar et un statut connu, si bien que le message ne dit que cela. `dev` peut ainsi envoyer de fausses notifications de Pulse, ce qu'il pouvait déjà faire en devenant root.
- Le sujet ne doit apparaître en clair dans aucun dépôt : le playbook de vérification le cherche dans `nebula-forge` et dans le dépôt de configuration, historique compris.
- Changer de sujet se fait dans le Vault (`scripts/wizard-monitoring.sh`), puis `site.yml --tags monitoring`, puis un nouvel abonnement dans l'app ntfy.
- ntfy.sh compte le quota des envois anonymes (250 messages par 12 h) par adresse IPv4, mais par bloc `/64` en IPv6. Certains hébergeurs (OVH, par exemple) placent plusieurs clients dans le même `/64` : leur trafic épuise ce quota, et ntfy.sh répond `HTTP 429`. `nebula-monitor` envoie donc par IPv4 dès que le serveur en a une.
