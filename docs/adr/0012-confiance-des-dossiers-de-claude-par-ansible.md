# Ansible accepte la confiance des dossiers de Claude dans `~/.claude.json`

Les sessions Remote Control de Nebula tournent en services systemd, sans terminal. Or Claude Code pose deux questions au premier lancement dans un dossier : la confiance du dossier, et la confirmation unique de Remote Control (`Enable Remote Control? (y/n)`). Sans réponse, `claude remote-control` s'arrête (`Workspace not trusted`). Personne n'étant là pour répondre, Ansible écrit les deux réponses dans la configuration globale de Claude de `dev`, `~/.claude.json` : `projects["<chemin réel>"].hasTrustDialogAccepted: true` pour le dossier des Protos (la Nursery), et `remoteDialogSeen: true`. `nebula proto create` fera de même pour chaque Proto.

C'est le seul mécanisme qui existe : Claude Code n'a ni option ni réglage pour accorder la confiance, et ses propres messages d'erreur proposent de poser cette clé. Vérifié dans le code de Claude Code 2.1.283 :

- la clé est le chemin réel du dossier (liens symboliques résolus, sans `/` final) ;
- la confiance d'un dossier couvre ses sous-dossiers, mais pas au-delà de leur racine git : celle du dossier des Protos ne couvre donc pas les Protos, qui sont des dépôts git, chacun à faire confiance séparément ;
- la confiance n'est jamais enregistrée pour le dossier personnel : la Nursery s'ouvre sur `~/protos`, jamais sur `~`.

## Considered Options

- Lancer `claude` une fois à la main dans chaque dossier : écartée, c'est une étape humaine par Proto, incompatible avec la création d'un Proto depuis le téléphone.
- Écraser `~/.claude.json` avec un modèle : écartée, Claude y range aussi son propre état (compte, historique des projets) et le réécrit sans cesse. Ansible fusionne seulement ses clés, et n'écrit le fichier que si l'une d'elles manque.

## Consequences

- Le mécanisme repose sur une clé interne de Claude Code, pas sur un réglage documenté : une mise à jour peut la changer. Le playbook de vérification contrôle que la Nursery tourne, ce qui révèle une confiance perdue.
- Des sessions concurrentes peuvent réécrire la clé à `false` (anthropics/claude-code#70501) : un passage de `site.yml --tags claude` la remet.
- Accepter la confiance sans la lire revient à faire confiance à tout ce que contient le dossier (réglages, hooks, serveurs MCP du projet). Acceptable parce que les Protos sont les nôtres, et qu'il n'y a aucun secret de production sur le serveur (ADR 0003).
- Les réglages de Claude (`~/.claude/settings.json`, avec le mode auto) sont fusionnés de la même façon : ce que Claude y écrit lui-même (plugins, `/config`) est conservé.
