# Nebula — Vue d'ensemble du projet

> ⚠️ **Document historique.** Rédigé avant l'atelier de conception du 2026-09-25. Il est remplacé par `CONTEXT.md`, les ADR de `docs/adr/`, le `CLAUDE.md` et les tickets GitHub, qui font foi en cas de contradiction.

> Document de contexte destiné à l'agent de développement.
> Il résume l'objectif, les décisions prises, les questions ouvertes, les idées écartées et l'avancement.
> Les règles opérationnelles détaillées (conventions Ansible, règles de sécurité) sont dans le `CLAUDE.md` du repo `Nebula-core`.

---

## 1. Objectif

Construire **Nebula**, un environnement de développement complet hébergé sur un VPS, utilisable **depuis n'importe quel appareil** (Mac, PC fixe, téléphone, poste tiers).

> Une nébuleuse est un nuage de matière brute qui s'effondre pour former des étoiles. Nebula est l'atelier où le code brut, les dépendances, les tests et les prompts de Claude s'assemblent pour donner vie à des projets, avant leur départ vers la production.

Fonctionnalités attendues :

- **Claude Code tourne sur le serveur** et se pilote à distance : depuis l'app Claude (mobile), claude.ai/code (n'importe quel navigateur) ou Claude Desktop.
- **Plusieurs projets en parallèle**, chacun dans ses conteneurs **Docker**.
- **Previews en temps réel** de chaque projet sur `<projet>.310703.xyz`, consultables sur ordinateur et téléphone (hot reload inclus).
- **git / GitHub** : push, PR, issues depuis le serveur.
- **VS Code dans le navigateur** (code-server), ouvrable directement sur le dossier d'un projet.
- **Un dashboard maison** : conteneurs, URL des projets, lien vers VS Code, performances du VPS.
- **Des tâches planifiées de nuit** exécutées par Claude sur les projets (audits de sécurité, mises à jour de dépendances…).
- **Une sécurité forte** : serveur invisible sur Internet.
- **Reproductibilité** : tout le serveur est construit par **Ansible**, pour pouvoir le reconstruire ou le dupliquer.

---

## 2. Décisions prises

### 2.1 Infrastructure

| Élément | Décision |
|---|---|
| Fournisseur | **OVHcloud** (hébergement en France, bon rapport qualité-prix) |
| Offre | **VPS-3** : 6 vCores, 12 Go RAM, 100 Go NVMe. Upgrade possible en un clic si besoin. |
| Type de datacenter | Datacenter classique, **pas de Local Zone** (les Local Zones ne supportent pas Docker) |
| Distribution | **Ubuntu 26.04 LTS** (noyau 7.x, cgroup v2 uniquement, containerd 2.x) |
| Hostname | `nebula` (inventaire Ansible : `nebula-01`) |
| Domaine | **`310703.xyz`**, acheté chez Cloudflare Registrar, DNS gérés par Cloudflare. Domaine **dédié** à Nebula. |
| Plan Claude | **Max 5x** (abonnement personnel) |
| Repo d'infrastructure | **`Nebula-core`** (GitHub, privé) |
| Outil de provisionnement | **Ansible** (rôles maison, pas de rôles communautaires sauf nécessité) |

### 2.2 Architecture d'accès

| Service | Accès | Exposition publique |
|---|---|---|
| SSH, administration, Ansible | **WireGuard** uniquement | Aucune |
| code-server (`code.310703.xyz`) | **WireGuard** uniquement (DNS → IP privée `10.8.0.1`) | Aucune |
| Dashboard (`nebula.310703.xyz`) | **WireGuard** uniquement (DNS → IP privée `10.8.0.1`) | Aucune |
| Previews des projets (`<projet>.310703.xyz`) | **Cloudflare Tunnel + Cloudflare Access** (email + MFA, wildcard) | Via Cloudflare uniquement |
| Claude (mode principal) | **Remote Control** (connexion sortante vers Anthropic) | Aucune |
| Claude (mode complémentaire) | **SSH depuis Claude Desktop**, via WireGuard | Aucune |

- Seul port ouvert sur l'IP publique : **le port UDP de WireGuard** (silencieux face aux paquets non authentifiés). **Aucun port TCP.**
- Réseau WireGuard : `10.8.0.0/24`, serveur en `10.8.0.1`. Appareils prévus : Mac, PC fixe, téléphone (secours).
- Sous-domaines réservés : `code`, `nebula`, `dash`, `vpn`, `admin`.
- Certificats HTTPS pour les services WireGuard : wildcard Let's Encrypt via le challenge DNS de Cloudflare (Traefik).

### 2.3 Accès SSH

- **Une clé ed25519 dédiée par appareil** (`noah-mac@devbox`, `noah-pc@devbox`), avec passphrase, stockée dans le trousseau macOS sur le Mac.
- Raccourci dans `~/.ssh/config` (à renommer `nebula` au lieu de `devbox`).
- **Jamais de clé privée personnelle sur le serveur** (en particulier la clé GitHub).
- SSH : clés uniquement, `PermitRootLogin no`, `PasswordAuthentication no`, écoute **uniquement sur l'interface WireGuard** (à partir de la phase 2).
- Filet de sécurité : console KVM de l'espace client OVH.

### 2.4 Utilisateurs du serveur

- **`dev`** : fait tourner Claude Code, code-server et les projets. **Non-root, sans sudo**, membre du groupe `docker`.
  - Accepté en connaissance de cause : le groupe `docker` équivaut à des droits root. D'où l'interdiction de tout secret de production sur le serveur.
- **`ops`** : administration et Ansible, avec sudo. *(Proposé, voir questions ouvertes.)*
- `root` : connexion SSH interdite.

### 2.5 Claude Code

- Installation via l'**installeur natif** : `curl -fsSL https://claude.ai/install.sh | bash` (sous l'utilisateur `dev`).
- Authentification avec **`claude auth login`** en choisissant l'option claude.ai (abonnement). Un token `setup-token` ne suffit pas pour Remote Control.
- **Claude ne doit jamais tourner en root** (Remote Control et le mode SSH de Desktop le refusent).
- **Remote Control en mode serveur** (`claude remote-control --name <projet>`), lancé depuis le dossier du projet après avoir accepté une fois la confiance du dossier (`claude`).
- **Cible : un service systemd par projet** (`claude-rc@<projet>`), qui démarre avec le serveur et redémarre en cas de plantage. tmux n'est utilisé que pour le prototype.
- Option `--spawn worktree` envisagée pour faire travailler plusieurs sessions en parallèle sur un même projet.
- Configuration (`~/.claude/settings.json`) gérée par Ansible, car les flags passés avant `remote-control` ne sont pas transmis aux sessions.
- **Permissions** :
  - travail interactif : **mode auto** (validé depuis le téléphone pendant le prototype) ;
  - tâches de nuit : **listes blanches d'outils explicites** (lecture seule pour les audits, branche + PR brouillon pour les modifications).
- La gestion de Claude Code (`/plugin`, installation de skills, etc.) se fait depuis un terminal sur le serveur ou via Ansible. L'usage (skills, plugins, MCP, hooks, subagents) fonctionne depuis tous les appareils.

### 2.6 Outils à installer

| Rôle Ansible | Contenu |
|---|---|
| `base` | Paquets de base, fuseau Europe/Paris, swap, `unattended-upgrades` |
| `users` | Utilisateurs `ops` et `dev`, clés SSH |
| `security` | UFW (deny incoming, backend iptables-nft), `sshd_config` durci, sysctl |
| `wireguard` | Serveur WireGuard, configs + QR codes par appareil |
| `docker` | Docker CE depuis le **dépôt officiel** (support natif d'Ubuntu 26.04), plugin compose, réseau `proxy` |
| `traefik` | Reverse proxy piloté par labels Docker, wildcard via DNS Cloudflare |
| `cloudflared` | Tunnel nommé Cloudflare pour les previews |
| `devtools` | git, `gh`, **mise** (Node, Python…), tmux, dépendances **Playwright** |
| `code-server` | VS Code dans le navigateur, ouvrable avec `?folder=<chemin>` |
| `claude` | Claude Code, `settings.json`, services `claude-rc@<projet>` |
| `dashboard` | Dashboard Nebula (phase 7) |
| `backup` | **restic** → Object Storage OVH |
| `monitoring` | **ntfy** (notifications), alertes disque (> 80 %), ping de santé |

### 2.7 Sécurité

1. **Aucun port publié par Docker sur l'IP publique** (Docker contourne UFW). Tout passe par Traefik sur le réseau `proxy`.
2. **SSH, code-server et le dashboard accessibles uniquement via WireGuard.**
3. **Pare-feu en deny incoming**, doublé du firewall réseau OVH. Pas de règles `nft` directes (non supportées par Docker).
4. **Secrets dans Ansible Vault**, jamais en clair dans le repo.
5. **Aucune clé personnelle ni aucun secret de production sur le serveur.**
6. **Accès GitHub du serveur via `gh auth`** avec des droits limités (token fine-grained limité aux repos concernés) + **protection de branche sur `main`** (Claude passe par des PR).
7. **2FA** sur OVH, Cloudflare, GitHub. DNSSEC activé sur le domaine.
8. **Cloudflare Access** sur `*.310703.xyz` : tout sous-domaine exposé est protégé par défaut.
9. **Sauvegardes** : sauvegarde quotidienne OVH incluse + restic vers Object Storage. Une sauvegarde n'est validée qu'après une restauration réussie.
10. **Risque d'injection de prompt** assumé et limité par l'isolation du serveur, l'absence de secrets et les listes blanches d'outils pour les tâches autonomes.

### 2.8 Dashboard Nebula (maison)

- **Développé sur mesure**, comme premier projet construit sur Nebula.
- Tourne **sur l'hôte** (service systemd de l'utilisateur `dev`), pas dans un conteneur : accès direct à Docker, aux services systemd `--user` et aux métriques.
- Écoute uniquement en local / sur WireGuard.
- **Découverte automatique des projets** : chaque dossier de `~/projets/` est un projet, les URL sont lues dans le compose et les labels Docker.
- **Temps réel via SSE** (métriques, statuts, logs).
- **Sécurité** : actions en **liste blanche** (start, stop, restart, logs d'un projet connu), jamais de commande libre ni de `docker exec`, validation des noms de projets, protection CSRF, journal des actions.
- **V1** : métriques du VPS ; une carte par projet (statut, start/stop/restart, lien preview, lien VS Code, statut de la session Claude, lien GitHub, logs).
- **V2** : création de projet depuis un template, activation/désactivation des sessions Claude, historique des métriques, nettoyage Docker, interface des tâches de nuit.

### 2.9 Tâches de nuit

- Deux types : **commande shell** ou **prompt Claude** en mode non interactif (`claude -p`) dans le dossier du projet.
- **Moteur : systemd timers** (générés par le dashboard) + **un script runner unique** (verrou, timeout, exécution, rapport, notification). Les tâches tournent même si le dashboard est arrêté, et les exécutions manquées sont rattrapées (`Persistent=true`).
- **Garde-fous** : lecture seule par défaut ; modifications uniquement sur une branche dédiée avec PR brouillon ; timeout et nombre de tours maximum ; **une seule tâche à la fois** sur le serveur ; verrou par projet ; interrupteur global « Pause toutes les tâches » ; suivi de la consommation du quota Claude.
- **Audits de sécurité** : outils déterministes d'abord (`npm audit` / `osv-scanner`, `gitleaks`, `semgrep`, `trivy`), puis Claude trie, priorise et propose des corrections.
- **Bibliothèque de modèles de tâches** : audit de sécurité, mise à jour des dépendances, tests et lint, qualité, accessibilité / performance.
- **Notifications** du matin via ntfy.
- Planification en fuseau Europe/Paris.

---

## 3. Questions encore ouvertes

| # | Question | Remarques |
|---|---|---|
| 1 | **Utilisateur `ops` séparé de `dev`** : validé ? | Proposé dans le `CLAUDE.md`, pas encore confirmé explicitement. |
| 2 | **Stack du dashboard** | Options : SvelteKit/Next.js + `dockerode` + `systeminformation` ; Hono + Vite ; Go avec front embarqué. Objectif : < 100 Mo de RAM. |
| 3 | **Gestion des sessions Claude dans le dashboard** : dès la V1 ou en V2 ? | |
| 4 | **Sortie des tâches de nuit** : rapports dans le dashboard, issues GitHub, ou les deux ? | Change la conception du runner. |
| 5 | **Le mode SSH de Claude Desktop survit-il à la fermeture de l'app** pendant une longue tâche ? | Test facultatif. Détermine si le mode SSH sert aussi aux longues tâches. |
| 6 | **Mode `--spawn`** de Remote Control : `same-dir` (défaut) ou `worktree` ? | `worktree` nécessite un repo git et évite les conflits entre sessions parallèles. |
| 7 | **Port UDP de WireGuard** : 51820 par défaut ou un autre ? | |
| 8 | **Datacenter OVH** choisi | À renseigner dans l'inventaire. |
| 9 | **Prix de renouvellement** du `.xyz` et **filtrage d'entreprise** | Le `.xyz` est parfois bloqué par les réseaux d'entreprise. Si un client ne peut pas ouvrir une preview, prévoir un domaine `.fr` / `.dev` dédié aux previews client. |
| 10 | **Previews client vs internes** | Possibilité de garder certaines previews uniquement derrière WireGuard. Réglage par projet dans Traefik. |
| 11 | **Bucket Object Storage OVH** pour restic | À créer (phase 5). |
| 12 | **Test des demandes d'autorisation sur mobile** | Le mode auto a résolu le blocage, mais l'affichage des demandes d'autorisation sur mobile n'a pas été confirmé formellement (bug connu côté app). |

---

## 4. Idées écartées ou reportées

| Idée | Statut | Raison |
|---|---|---|
| **Tailscale** | Écartée | Serveur de coordination géré par une entreprise tierce : confiance non souhaitée. |
| **Headscale** | Écartée | Nécessite d'héberger et d'exposer un serveur de coordination ; aucun gain par rapport à WireGuard pur pour un seul serveur. |
| **NetBird** | Écartée | Trop lourd pour un seul serveur ; pensé pour des équipes. |
| **SSH exposé publiquement** (même durci) | Écartée | Port visible, attaques permanentes des bots. |
| **SSH via Cloudflare Access** (`cloudflared` en ProxyCommand) | Écartée | Claude Desktop utilise sa propre implémentation SSH (ssh2), compatibilité avec ProxyCommand non garantie ; confiance supplémentaire envers Cloudflare. |
| **Port 443 auto-hébergé** (Traefik + Let's Encrypt + Authelia + CrowdSec) | Écartée | Port visible sur Internet, exposé aux bots et aux attaques. |
| **Pangolin sur un VPS « portier »** (~5 €/mois) | **Reportée** | Alternative souveraine à Cloudflare, envisageable plus tard. Traefik étant le point de routage, seule la couche d'exposition changerait. |
| **Utiliser `luckyfox.dev`** | Écartée | Domaine déjà utilisé en production : migration DNS à risque, pas de wildcard Access possible, collisions de noms, risque d'impacter d'autres projets. |
| **Enregistrement A vers le VPS** | Écartée | Incompatible avec un serveur sans port web ouvert ; le tunnel Cloudflare impose une zone gérée par Cloudflare. |
| **Sous-domaines à deux niveaux** (`projet.dev.domaine`) | Écartée | Non couverts par le certificat gratuit de Cloudflare (option payante). |
| **Homepage, Portainer, Dockge, Beszel, Netdata** | Écartées | Préférence pour un dashboard maison, plus simple et limité aux besoins réels. |
| **Dashboard dans un conteneur** | Écartée | Accès compliqué aux services systemd de l'hôte et aux métriques, sans gain de sécurité réel. |
| **Planificateur cron dans l'application** | Écartée | Les tâches seraient perdues si le dashboard plante ; les systemd timers sont plus robustes. |
| **Audit de sécurité par Claude seul** (« lire tout le code ») | Écartée | Moins fiable, peu reproductible, coûteux en quota. Remplacé par outils déterministes + analyse par Claude. |
| **VPS-2** | Écartée | VPS-3 retenu pour plus de marge (RAM, disque). |
| **Local Zone OVH** | Écartée | Pas de support de Docker. |
| **Environnements self-hosted de Claude Code** | Écartée | Réservés aux plans Team/Enterprise, pensés pour des équipes. Remote Control couvre le besoin. |
| **Claude en root** | Écartée | Refusé par Claude Code, et mauvaise pratique. |
| **Terraform pour Cloudflare** | Reportée | Utile pour tout dupliquer, mais pas prioritaire. |
| **Forgejo / Codeberg à la place de GitHub** | Reportée | GitHub reste le standard pour les clients. |

---

## 5. Ce qui a déjà été fait

### Phase 0 — Décisions et comptes ✅

- VPS-3 commandé chez OVH, sous Ubuntu 26.04 LTS.
- Domaine `310703.xyz` acheté chez Cloudflare (0,85 € la première année).
- Plan Claude Max 5x conservé.
- Nom du projet : **Nebula**, repo **`Nebula-core`**.
- Premier jet du `CLAUDE.md` du repo rédigé.

Restant à vérifier : 2FA activée sur OVH, Cloudflare et GitHub ; DNSSEC activé sur le domaine.

### Phase 1 — Prototype manuel ✅

Actions réalisées à la main sur le VPS :

- Création de l'utilisateur `dev` (non-root, sans sudo), copie des clés SSH.
- Création et installation d'une clé SSH dédiée au serveur.
- Installation de Claude Code (installeur natif) et connexion avec `claude auth login`.
- Dossier de test `~/projets/test` (repo git), confiance acceptée.
- `claude remote-control --name "vps-test"` lancé **dans tmux** (session `rc`).

Constat pendant le prototype : lancé hors de tmux, le serveur Remote Control s'arrête dès que le terminal SSH est fermé. D'où l'usage de tmux pour le prototype et de systemd pour la cible.

Résultats des tests :

| Test | Résultat |
|---|---|
| Remote Control depuis l'app Claude sur le téléphone | ✅ |
| Remote Control depuis un navigateur | ✅ |
| Fermeture complète de Claude Desktop + Mac fermé : la session reste active | ✅ |
| Déconnexion complète de Claude sur le téléphone, reconnexion : la session est toujours là | ✅ |
| Passage en **mode auto** des permissions depuis le téléphone | ✅ |
| Connexion SSH depuis Claude Desktop avec la clé dédiée, utilisateur `dev` | ✅ |
| Survie d'une tâche longue en mode SSH après fermeture de Claude Desktop | ⬜ non testé (facultatif) |

**Conclusion : l'architecture est validée.** La session vit sur le VPS, indépendamment des appareils, et les deux modes d'accès (Remote Control et SSH) fonctionnent.

### État actuel du serveur

⚠️ Le VPS est encore dans son **état de prototype** : SSH ouvert sur l'IP publique (clé uniquement), aucun pare-feu configuré, Claude Code installé à la main. **Il ne doit contenir rien d'important** et sera **réinstallé à zéro** au début de la phase 2, avant d'appliquer les premiers rôles Ansible.

---

## 6. Prochaines étapes

1. Créer le repo privé **`Nebula-core`** sur GitHub et y déposer le `CLAUDE.md`.
2. Poser l'arborescence du repo (inventaire, `playbooks/bootstrap.yml`, `playbooks/site.yml`, rôles).
3. **Phase 2 — Socle sécurisé** : rôles `users`, `base`, `security`, `wireguard`. Proposer un plan avant d'écrire les rôles.
   - Validé si : un scan de l'IP publique ne montre **aucun port TCP ouvert** et le SSH fonctionne via WireGuard.
4. Réinstaller le VPS depuis l'espace client OVH, puis appliquer le playbook.
5. Phases suivantes : Docker + Traefik + Cloudflare Tunnel (3), outils de dev + Claude (4), sauvegardes et alertes (5), preuve de reproductibilité (6), dashboard V1 (7), tâches de nuit (8).
