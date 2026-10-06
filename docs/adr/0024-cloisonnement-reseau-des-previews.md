# Cloisonnement réseau des Previews : un réseau par Proto exposé

Jusqu'ici, chaque service exposé rejoignait `proxy`, le réseau de Traefik (ADR 0005) : tous les Protos exposés partageaient donc un réseau, et le conteneur d'un Proto joignait directement les services exposés des autres, ainsi que Traefik, l'Observatory et code-server. Un Proto n'est pas digne de confiance vis-à-vis des autres Protos ni de la plateforme : une dépendance piégée, une app exploitée par un visiteur ou un compose écrit par Claude sous injection de prompt suffisent.

Chaque Proto exposé a désormais **son propre réseau Docker**, `proto-<nom>`, partagé avec Traefik seul. L'override généré y branche chaque service exposé à la place de `proxy`, garde le réseau `default` du service s'il y était, et indique à Traefik, par le label `traefik.docker.network`, le réseau par lequel joindre le service, puisque Traefik est branché sur plusieurs réseaux. La CLI `nebula` crée ce réseau à la première exposition, y connecte Traefik, avec une priorité de passerelle négative pour que `proxy` reste sa passerelle par défaut (sinon Docker prendrait le premier réseau par ordre alphabétique, et Traefik ne pourrait plus répondre aux Devices pendant la suppression de ce réseau), vérifie ce branchement à chaque exposition et avant chaque démarrage ou redémarrage du Proto par la CLI (un Traefik recréé par Ansible n'est plus que sur `proxy`), puis déconnecte Traefik et supprime le réseau au retrait de la dernière Preview et à la suppression du Proto. Un Proto n'atteint donc un autre Proto que par son URL publique, par Cloudflare et Access, comme n'importe qui.

Le cloisonnement de la phase 13 se complète par deux autres verrous, décidés en même temps : l'entrée `web` de Traefik n'accepte que l'adresse fixe de cloudflared sur `proxy`, et l'Observatory et code-server écoutent sur un réseau réservé à Traefik, sur lequel aucun Proto n'est branché. Ce dernier révise les ADR 0010 et 0017 : le mot de passe n'y est plus la seule barrière face à un conteneur de Proto.

## Considered Options

- Garder `proxy` et isoler les conteneurs entre eux (`enable_icc: false`) : écarté. Traefik doit joindre les Previews sur ce même réseau, et un conteneur garderait Traefik, l'Observatory et code-server à portée.
- Un réseau par service exposé : écarté. Un Proto qui expose plusieurs services multiplierait les réseaux pour rien ; la frontière est le Proto.
- Brancher Traefik sur les réseaux des Protos par Ansible : écarté. Ansible ne gère pas les Protos (ADR 0001), et seule la CLI sait lesquels sont exposés.
- `docker network connect` des services eux-mêmes, sans override : écarté pour la raison de l'ADR 0005, les connexions se perdent à chaque recréation d'un conteneur. Seul Traefik, que la CLI vérifie à chaque exposition et à chaque démarrage, est connecté ainsi.
- Vérifier dans Traefik le jeton signé de Cloudflare Access : écarté pour cette phase ; à reprendre si Access est un jour remplacé par une authentification propre à Nebula.

## Consequences

- Deux services qui doivent se parler en interne vivent dans le même compose : aucune communication interne entre deux Protos, même déclarée.
- Le compose de l'utilisateur n'est toujours jamais modifié (ADR 0005) ; un override écrit avant ce changement, sur `proxy`, est réécrit entier à la prochaine exposition ou au prochain retrait d'une Preview de son Proto, et la commande de migration de la phase 13, `nebula proto migrate`, fait passer d'un coup les Protos exposés existants.
- Un Traefik recréé par Ansible (nouvelle image, nouvelle configuration) perd ses réseaux de Protos : leurs Previews ne répondent plus jusqu'au prochain démarrage de chacun par la CLI (`nebula proto start` ou `restart`, l'Observatory, l'Eyepiece) ou jusqu'à la migration. Un `docker compose up` lancé à la main ne le reconnecte pas.
- Le réseau d'un Proto n'est pas `internal` : un service exposé qui n'est que sur ce réseau garde l'accès à Internet. Le filtrage des sorties reste hors de cette phase.
- Ce cloisonnement ne couvre que la CLI et les conteneurs : un `docker` lancé à la main par `dev` peut toujours brancher un conteneur sur n'importe quel réseau (ADR 0003), jusqu'au proxy Docker de la phase 14.
