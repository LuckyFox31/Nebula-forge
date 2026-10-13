# Les Charts sont des fichiers Excalidraw du Proto, édités dans l'Observatory par la CLI

Rien dans Nebula ne permettait de dessiner l'architecture ou les maquettes d'un Proto : un schéma vivait sur un service extérieur, hors du dépôt, invisible de la session Claude. Le propriétaire veut des dessins rattachés à chaque Proto, versionnés avec son code et poussés sur GitHub, que Claude lise pour implémenter ce qu'ils décrivent et qu'il puisse lui-même dessiner.

**Un Chart est un fichier Excalidraw du dépôt du Proto**, `.nebula/charts/<nom>.excalidraw` (JSON d'Excalidraw), dont le nom suit les règles d'un nom de Proto. `.nebula/` est le dossier, versionné, des fichiers du Proto que Nebula gère pour lui : rien n'y est exclu de git, et rien ne doit y être secret. Le Blueprint reste à la racine (ADR 0033). Nebula écrit les Charts **sans jamais commiter** : git en est l'historique et le dépôt sa sauvegarde, comme pour les Skills et le Blueprint.

Trois décisions l'encadrent.

**L'éditeur est servi par l'Observatory, et écrit par la CLI, pas par un conteneur à la demande.** Contrairement à code-server (ADR 0031), un Chart n'a ni conteneur, ni route Traefik, ni réseau, ni sockets du gardien : Excalidraw s'exécute entièrement dans le navigateur, et seuls la lecture et l'écriture du fichier passent par le serveur. L'Observatory, déjà réservé aux Devices, sert l'éditeur sur `nebula.<domaine>/protos/<proto>/charts/<nom>` (un îlot React chargé à la demande dans l'application Vue) et lit et écrit par `nebula chart list|show|write|rename|remove`, dans le conteneur éphémère sans réseau, avec `--expect` comme le `.env` et le Blueprint. Un Guest n'ouvre jamais un Chart. Les commandes `nebula chart` sont refusées (code de sortie 6) depuis une enceinte, la Nursery, un code-server et un Pulse : la session lit et écrit les fichiers de son dossier elle-même.

**Claude et le propriétaire écrivent le même fichier, sans fusion.** L'éditeur enregistre de lui-même peu après la dernière modification, seulement si le fichier est encore celui qu'il a lu ; sinon l'écriture est refusée (code de sortie 3) et le propriétaire choisit entre recharger, en perdant ses modifications, et écraser. Sans modification en attente, l'éditeur relit le fichier à intervalle court et se recharge quand Claude l'a changé. Un Chart illisible (JSON invalide, marqueurs de conflit de git) n'est jamais ouvert ni écrasé : l'erreur est affichée, la réparation revient au propriétaire ou à Claude. La taille d'un Chart est plafonnée à l'écriture, parce qu'Excalidraw garde les images dans le fichier. Pour que Claude sache où sont les Charts et comment en écrire un qui s'ouvre, une instruction de la plateforme, en lecture seule, est présente dans chaque enceinte, à côté des réglages gérés, comme celle de la Nursery (ADR 0029) : ce n'est pas un Skill, qui reste une donnée de l'utilisateur (ADR 0021).

**Aucun Chart ne quitte le serveur par Excalidraw.** Polices et ressources sont servies par l'Observatory ; la collaboration en direct, le lien de partage, les bibliothèques en ligne et l'IA d'Excalidraw, qui passent par les serveurs d'excalidraw.com, sont désactivés. Une bibliothèque de formes s'importe depuis un fichier du Device. Un Chart ne sort que par le `git push` du propriétaire, ou par un export PNG ou SVG téléchargé sur le Device.

## Considered Options

- Quickdraw (tryquickdraw.com), proposé au départ : écarté. Licence MIT et entièrement côté client, mais publié depuis quelques semaines (0.x), sans format de fichier à lui, sans version de schéma ni migration, sans ouverture ni enregistrement d'un fichier : il aurait fallu écrire l'application autour du SDK et porter seul un format susceptible de changer, dans des fichiers commités dans les dépôts des Protos.
- tldraw : écarté, il n'est pas open source et exige une clé de licence. draw.io : écarté, son format est en XML, moins lisible dans un diff et pour Claude, et le projet n'accepte pas de contributions.
- Un conteneur par Proto, démarré à la demande comme code-server : écarté. Il aurait ajouté une route, un réseau, une paire de sockets du gardien et un délai d'inactivité pour servir des fichiers statiques et écrire un fichier, ce que l'Observatory et la CLI font déjà, avec la détection des écritures concurrentes (`--expect`) et l'Activity.
- Une page à part servie par l'Observatory (iframe) plutôt qu'un îlot React : écarté. Le thème, la langue et la session auraient dû traverser l'iframe ; l'îlot chargé à la demande garde l'Observatory aussi léger tant qu'on n'ouvre pas de Chart.
- Fusionner automatiquement deux versions d'un Chart : écarté pour une première version, trop fragile ; le refus explicite suffit à ne rien perdre en silence.
- Écrire un SVG à côté de chaque Chart pour qu'il s'affiche sur GitHub : écarté. Chaque diff doublerait, et le SVG serait périmé dès que Claude modifie le fichier sans passer par l'éditeur.
- Stocker les images à part du Chart : écarté pour l'instant, il faudrait réécrire la persistance d'Excalidraw ; le plafond de taille limite le poids dans git.

## Consequences

- Le format des Charts est celui d'Excalidraw : changer d'outil plus tard demandera de convertir les fichiers déjà commités dans les dépôts des Protos. Le nom de domaine, Chart, ne dépend pas de l'outil.
- L'Observatory embarque React et Excalidraw, téléchargés seulement à l'ouverture d'un Chart ; leurs versions sont épinglées comme le reste de ses dépendances.
- L'Activity garde la création, le renommage, la suppression d'un Chart et les écritures refusées, pas chaque enregistrement : git en garde la trace.
- Un Pulse voit les Charts dans son clone et peut les modifier : ce qu'il en change sort, comme le reste, dans sa PR brouillon (ADR 0018).
