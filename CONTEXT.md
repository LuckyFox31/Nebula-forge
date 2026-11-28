# Nebula

Nebula est un environnement de développement distant, piloté par Claude et utilisable depuis n'importe quel appareil, où des Protos sont développés avant de devenir des Stellars en production. Les noms de la plateforme sont en anglais.

## Langage

### Le système

**Nebula** :
L'environnement de développement complet d'une seule personne : le serveur, ses services et l'ensemble des Protos qu'il héberge.
_À éviter_ : devbox, le VPS (pour désigner le système entier)

**Observatory** :
L'application maison de supervision et de pilotage de Nebula, servie sur `nebula.<domaine>`.
_À éviter_ : Dashboard, Observatoire, Nebula (pour désigner l'application), panneau d'admin

**Nursery** (de *stellar nursery*, pouponnière d'étoiles) :
La session Claude permanente depuis laquelle on fait naître de nouveaux Protos : un guichet, dans sa propre enceinte, qui crée les Protos (dépôt, dossier, enceinte et session) et les liste, sans jamais voir leur contenu (ADR 0029). Ils naissent dans l'organisation des Protos, ou dans une organisation connectée qui permet la création, dont elle n'apprend que le nom (ADR 0035).
_À éviter_ : Pouponnière, Atelier, session d'accueil

**Activity** :
Le journal des actions faites sur Nebula depuis l'Observatory, l'Eyepiece ou la session Claude d'un Proto depuis son enceinte, des compose que la CLI a refusé de lancer, d'où que vienne la demande, des requêtes qu'un Proto a faites à Docker et des commandes qu'une enceinte a demandées, que le gardien a refusées, des demandes de Privileged Proto et des décisions du propriétaire (quoi, d'où, sur quel Proto, quand, résultat, message d'erreur), gardé 90 jours. Contrairement aux autres termes, c'est un mot courant : l'interface le traduit (Activité, Actividad, Aktivität, ADR 0019).
_À éviter_ : historique, logs, journal d'audit

**Inbox** :
Ce qui, dans l'Observatory, attend une décision ou une action du propriétaire : une demande de Privileged Proto, un Proto proche de son plafond de mémoire ou dont un conteneur a été tué pour l'avoir dépassé, une GitHub Connection à reconnecter, ou suspendue, retirée ou déconnectée alors qu'un Proto en dépend, un Proto qui a perdu l'accès à son propre dépôt, un Pulsar en échec répété, un Guest dont l'accès a pris fin, l'organisation des Protos pas encore connectée, des sauvegardes ou des alertes non configurées, une nouvelle version de Nebula. Un incident qui se résout de lui-même n'y entre pas ; ce qui y entre en sort quand le propriétaire a agi ou que la cause a disparu. Les sauvegardes et les alertes non configurées, que le propriétaire a pu passer à l'installation, sont de simples rappels : elles comptent dans l'Inbox, mais ne changent jamais la phrase-titre.
_À éviter_ : Needs you, notifications, alertes, tâches

**Eyepiece** (oculaire) :
Le Mod de Nebula, présent d'office dans chaque session Claude ouverte sur Nebula (Nursery, Protos), sauf dans les Pulsars : une vue réduite de l'Observatory depuis la session (état et Previews du Proto, métriques du serveur, actions sur le Proto). Il peut être mis en veille depuis l'Observatory, jamais retiré.
_À éviter_ : mod Nebula, widget, barre Nebula

**Guest** :
Une adresse email, autre que celle du propriétaire, autorisée par l'Observatory à ouvrir les Previews de Protos choisis un à un, pour une durée limitée ou sans limite. Un Proto créé plus tard n'est jamais partagé d'office. Un Guest ne voit que des Previews : jamais l'Observatory, code-server ni le serveur ; Nebula reste celui d'une seule personne. Comme Activity, c'est un mot courant que l'interface traduit (Invité, Invitado, Gast).
_À éviter_ : utilisateur, membre, collaborateur, visiteur

**GitHub Connection** :
L'accès que le propriétaire a donné à Nebula sur des dépôts choisis d'un compte GitHub (organisation ou compte personnel). Toutes se font depuis l'Observatory, avec le mot de passe, ou par la CLI en SSH : celle de l'organisation des Protos au premier lancement, par le même parcours que les autres ; les autres se font et se défont de même. Comme Activity, c'est un mot courant que l'interface traduit (Connexion GitHub, Conexión de GitHub, GitHub-Verbindung).
_À éviter_ : groupe, compte lié, intégration

**Organisation des Protos** :
L'organisation GitHub dédiée aux Protos, connectée par le propriétaire dans l'Observatory au premier lancement, comme toute GitHub Connection : la maison par défaut de leurs dépôts. Elle est unique et ne se déconnecte pas ; elle se reconnecte si sa clé est perdue. Tant qu'elle manque, un nouveau Proto est local, ou a son dépôt dans une autre organisation connectée qui le permet. Un Proto peut aussi avoir le sien dans un autre compte, par une GitHub Connection.
_À éviter_ : groupe GitHub, compte principal

**Forge** :
Ce qui installe et met à jour le socle d'un serveur Nebula, depuis le serveur lui-même (ADR 0038). Nom de la plateforme, gardé en anglais.
_À éviter_ : installateur, setup, bootstrap, Ansible (pour désigner l'installation)

**Recovery Kit** :
Le fichier chiffré et sa phrase de passe, que le propriétaire garde hors du serveur pour le reconstruire : toute la configuration d'une installation et ses secrets. Nom de la plateforme, gardé en anglais.
_À éviter_ : export, sauvegarde (qui désigne les données des Protos), Vault, kit de secours

**Checkup** :
Le contrôle de la sécurité du serveur, lancé à la fin de l'installation et de chaque mise à jour, puis à la demande. Il ne modifie rien.
_À éviter_ : audit, vérification (qui désigne la preuve du mainteneur), doctor (le nom de la commande, pas du concept)

**Device** :
Un appareil personnel autorisé à rejoindre le réseau WireGuard de Nebula (Mac, PC fixe, téléphone), avec sa propre paire de clés.
_À éviter_ : Appareil, client, machine, poste

### Le cycle de vie du travail

**Proto** (de *protostar*, protoétoile) :
Une application, un site ou un script en cours de développement sur Nebula avec Claude. Un Proto est sa propre frontière : il n'atteint jamais un autre Proto en interne, seulement par son URL publique, par Cloudflare et Access, comme n'importe qui (ADR 0024). Sa session Claude tourne dans son enceinte, un conteneur durci qui ne voit que son dossier et n'a pour Docker que son propre projet (ADR 0027).
_À éviter_ : projet, prototype, app

**Privileged Proto** :
Un Proto dont le Docker n'a plus de politique de création, en tout ou rien, sur son propre projet : conteneurs privilégiés, réseau du serveur, Docker dans Docker, comme avant les enceintes. Demandé depuis sa session, la Nursery ou la CLI, avec une raison ; approuvé, refusé ou révoqué par le propriétaire seul, dans l'Observatory après ressaisie du mot de passe, ou en SSH. Signalé partout, parce qu'il affaiblit l'isolation de Nebula (ADR 0030). Nom de la plateforme, gardé en anglais.
_À éviter_ : Proto privilégié, mode root, Proto non cloisonné

**Stellar** :
Le déploiement en production d'un Proto, hors de Nebula. Le Proto continue d'exister et d'évoluer sur Nebula ; un même dépôt peut être à la fois Proto et Stellar.
_À éviter_ : projet en prod, release

**Preview** :
Un conteneur d'un Proto que l'utilisateur a choisi d'exposer sur un sous-domaine du domaine de Nebula, servi en direct (hot reload inclus). Un Proto a zéro, une ou plusieurs Previews.
_À éviter_ : démo, staging, URL du projet

**Chart** (carte du ciel) :
Un dessin nommé d'un Proto (architecture, maquette, schéma), versionné dans son dépôt avec son code, que le propriétaire dessine depuis un Device et que la session Claude du Proto lit et modifie. Un Proto a zéro, un ou plusieurs Charts. Nebula les enregistre sans jamais les commiter ; git en est l'historique. Jamais ouvert par un Guest. Nom de la plateforme, gardé en anglais, quel que soit l'outil de dessin.
_À éviter_ : tableau blanc, tableau, board, whiteboard, maquette, Quickdraw

**Pulsar** :
Une tâche récurrente, planifiée à heure fixe sur un Proto, qui tourne sans surveillance : un prompt Claude ou une commande shell. Elle ne touche jamais le dossier du Proto ; ce qu'elle produit sort au plus sous forme de PR brouillon.
_À éviter_ : tâche de nuit, cron, job, routine

**Blueprint** :
Le fichier `nebula.blueprint.yml` à la racine du dépôt d'un Proto, qui décrit ce qu'il faut pour l'installer sur un autre Nebula à partir d'un dépôt qu'une GitHub Connection atteint : variables d'environnement à fournir, tokens MCP, Previews, Pulsars, plafond de mémoire. Il n'est lu qu'à l'installation, après une revue unique par le propriétaire, et ne décide jamais seul : ensuite, le Proto vit comme les autres, et l'Observatory reste la source de vérité. Il n'accorde jamais de Guest ni de Privileged Proto. Nom de la plateforme, gardé en anglais.
_À éviter_ : manifeste, recette, template, nebula.config.yml

**Planning** :
Les moments où un Pulsar se répète (toutes les heures, chaque jour, certains jours de la semaine, chaque mois), dans le fuseau horaire de Nebula.
_À éviter_ : cron, schedule, horaire, récurrence

**Pulse** :
Une exécution d'un Pulsar, avec son statut et son rapport, dans une enceinte jetable de son Proto qui ne voit que le clone du Pulsar (ADR 0018).
_À éviter_ : run, exécution, lancement

**Skill** :
Un skill de Claude Code (un dossier d'instructions que Claude suit à la demande), installé sur Nebula soit **global**, visible de tous les Protos, y compris ceux créés plus tard, de la Nursery et des Pulsars, soit sur **un Proto**, versionné dans son dépôt. Il reste figé sur la version installée jusqu'à une mise à jour explicite. Terme de Claude Code, gardé tel quel et jamais traduit.
_À éviter_ : compétence, extension, plugin (un plugin est autre chose dans Claude Code)

**Mod** :
Un plugin de Claude Code qui exécute du code dans les sessions Claude : il dessine dans leur interface (sur le téléphone comme dans le terminal) et peut intercepter ce que fait Claude. Il s'installe comme tout plugin, en global ou sur un Proto, et s'exécute avec les droits de l'utilisateur du serveur. Terme de Claude Code, gardé tel quel et jamais traduit.
_À éviter_ : extension, addon, module

**First Light** (`first-light`) :
Le Proto d'exemple créé une seule fois à l'installation de Nebula, pour montrer et vérifier la chaîne complète ; supprimable.
_À éviter_ : Proto de test, demo, hello-world
