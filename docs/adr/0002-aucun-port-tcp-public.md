# Aucun port TCP public : WireGuard pour l'administration, Cloudflare Tunnel pour les Previews

Le seul port ouvert sur l'IP publique du serveur est le port UDP de WireGuard (443/udp par défaut, pour traverser les réseaux restrictifs). SSH, code-server et l'Observatory ne sont joignables que par WireGuard ; les Previews passent par un tunnel Cloudflare sortant, protégé par Cloudflare Access. Nous voulions un serveur invisible aux scans et aux bots, ce qu'aucune option à port TCP ouvert ne donne, même durcie.

## Considered Options

- SSH public durci, ou SSH via Cloudflare Access (`cloudflared` en ProxyCommand) : écarté, port visible, ou compatibilité incertaine avec l'implémentation SSH de Claude Desktop.
- Port 443 auto-hébergé (Traefik + Let's Encrypt + Authelia + CrowdSec) : écarté, port visible et exposé aux attaques.
- Tailscale, Headscale, NetBird : écartés (confiance envers un tiers, ou lourdeur sans gain pour un seul serveur).
- Pangolin sur un VPS « portier » : reporté ; comme Traefik est le point de routage, seule la couche d'exposition changerait.

## Consequences

- Cloudflare est obligatoire pour installer Nebula (domaine et DNS chez Cloudflare).
- Le tunnel WireGuard est partiel (`AllowedIPs` limité au réseau de Nebula) : Nebula sert à accéder au serveur, pas à anonymiser la navigation.
