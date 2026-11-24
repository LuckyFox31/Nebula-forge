# Le Privileged Proto : la levée, en tout ou rien, de la politique de création d'un Proto

Depuis les enceintes (ADR 0026, ADR 0027), le Docker d'un Proto refuse ce qui donnerait root sur le serveur ou sortirait du Proto : conteneur `privileged`, `cap_add`, périphériques, réseau ou processus du serveur, montage de `docker.sock` ou d'un chemin hors du Proto, `security_opt` qui désactive une protection. Le garde-fou de la CLI fait de même avant de lancer un compose (ADR 0025). C'est juste pour presque tous les Protos, mais certains en ont vraiment besoin : Docker dans Docker, un outil qui écoute le réseau du serveur, un conteneur qui pilote un périphérique.

**Un Proto qui en a vraiment besoin peut devenir un Privileged Proto** : la politique de création est levée sur son projet, en tout ou rien. Le gardien laisse passer toute requête de son projet sans politique de création (conteneurs, `exec --privileged`, réseaux et volumes de n'importe quel pilote, builds sur le réseau du serveur, images importées) et le garde-fou de la CLI ne refuse plus ses services. Restent la **portée** : son socket n'atteint que les objets de son projet Compose, un objet créé doit en porter le label, un réseau ou un volume doit être nommé `<proto>_…`, et le compose ne peut pas prendre le nom du projet d'un autre Proto. Restent aussi **les routes de Traefik** (ADR 0031, #170) : un conteneur d'un Privileged Proto ne porte, comme tout autre, que les labels `traefik.*` de sa Preview ; ce sont les noms d'hôtes de la plateforme, pas son projet. Reste enfin **l'adresse par défaut des ports publiés** (ADR 0006, #236) : le gardien met sur `127.0.0.1` un port sans adresse, et seule une adresse explicite hors loopback, refusée aux autres Protos, lui est permise.

Docker refuse dans les utilisateurs de `userns-remap` un conteneur `privileged`, le réseau ou les processus du serveur, et le root des conteneurs ne peut pas ouvrir `docker.sock`. Pour qu'un Privileged Proto retrouve les droits d'avant les enceintes, **le gardien lance ces conteneurs-là dans les utilisateurs du serveur** (`UsernsMode: host`), sauf si le compose choisit lui-même son `userns_mode`. Ses autres conteneurs restent dans `userns-remap`, pour que ses volumes et ses fichiers gardent leurs propriétaires, et qu'une levée puis une révocation ne cassent pas ses données.

**La demande** porte le Proto, la raison donnée (une ligne, 500 caractères au plus) et l'origine. Elle se fait :

- depuis la session d'un Proto, pour son Proto seul : `nebula privileged request <proto> --reason '<why>'`, que le gardien relaie avec l'origine `session` (ADR 0027) ;
- depuis la Nursery, pour n'importe quel Proto, avec l'origine `nursery` (ADR 0029) ;
- depuis un terminal, côté plateforme (`cli`).

Une nouvelle demande remplace la précédente ; un Proto déjà privilégié n'en fait pas. Les refus du gardien et du garde-fou disent comment demander.

**La décision n'appartient qu'au propriétaire** : approuver ou refuser une demande, rendre un Proto privilégié sans demande, révoquer le statut. Elle se prend :

- dans l'Observatory, **toujours après ressaisie du mot de passe**, en plus de la session : un Device resté ouvert ou une session volée ne lèvent jamais les restrictions d'un Proto. Un mauvais mot de passe compte avec les échecs de connexion, par adresse (cinq en quinze minutes bloquent l'adresse) ;
- ou par la CLI côté plateforme, en SSH : `nebula privileged approve|deny|grant|revoke <proto>`.

Le gardien refuse ces quatre commandes à toutes les enceintes, avec le code de sortie 6 : seule la demande passe par le canal de commandes.

**La révocation** retire le statut, puis supprime les conteneurs du projet, créés avec ses droits : redémarrés tels quels, ils les garderaient. Ses volumes et ses réseaux restent ; il faut le redémarrer, et son compose retrouve la politique de création.

L'état et les demandes sont rangés **côté plateforme**, dans `~/.config/nebula/privileged.json` de `dev`, écrit par la CLI seule, sous verrou, monté dans aucune enceinte et sauvegardé. Le gardien le relit à chaque création : une approbation ou une révocation compte aussitôt, sans redémarrer ni le gardien ni l'enceinte. Un état illisible ne rend aucun Proto privilégié. La suppression d'un Proto efface son statut et sa demande, et la création d'un Proto efface ce qu'un Proto du même nom aurait laissé : un nom ne se transmet jamais.

**Le badge est partout** : la liste des Protos de l'Observatory, sa page, la liste rapide de la vue d'ensemble, `nebula proto list` et `nebula proto show` (`privileged` et `privileged_request` dans leur JSON, ce que l'Eyepiece lit). Une demande en attente apparaît dans les alertes de la vue d'ensemble et sur la page du Proto, avec sa raison, son origine et sa date. La demande, l'approbation, le refus, l'octroi et la révocation sont inscrits dans l'Activity (`privileged-request`, `-approve`, `-deny`, `-grant`, `-revoke`), avec la raison de la demande concernée : par le gardien pour une enceinte, par l'Observatory pour ses décisions, par la CLI pour un terminal.

## Considered Options

- Des levées à la carte (autoriser `privileged` mais pas le réseau du serveur, ou un montage précis) : écarté. Chacune suffit déjà à devenir root sur le serveur ; les distinguer donnerait l'illusion d'un Proto à moitié sûr, et une interface que l'on finirait par tout cocher.
- Laisser la session ou la Nursery approuver elle-même, ou après confirmation sur le téléphone sans mot de passe : écarté, c'est exactement ce qu'une injection de prompt chercherait à obtenir.
- Approuver sur la seule session de l'Observatory : écarté, une session ouverte sur un Device non verrouillé ou volée suffirait à donner root sur le serveur.
- Rester dans `userns-remap` et ne lever que la politique du gardien : écarté, Docker y refuse `privileged`, le réseau et les processus du serveur, et le root des conteneurs n'ouvre pas `docker.sock` ; Docker dans Docker et le réseau du serveur, les besoins mêmes d'un Privileged Proto, ne marcheraient pas.
- Sysbox (`sysbox-runc`) pour les seuls Privileged Protos, qui ferait tourner Docker dans Docker sans root réel : écarté pour l'instant, comme dans l'ADR 0027 (support d'Ubuntu 26.04 non confirmé, un composant de plus), à essayer plus tard ; il ne donnerait de toute façon ni le réseau ni les processus du serveur.
- Une micro-VM par Privileged Proto (Kata, Firecracker) : écartée comme dans l'ADR 0027, elle exige KVM et coûte cher en mémoire.
- Lancer tous les conteneurs d'un Privileged Proto hors de `userns-remap` : écarté, ses volumes et les fichiers de son dossier appartiennent au root des conteneurs ; ils deviendraient illisibles à une base de données, puis le redeviendraient à la révocation.
- Ranger le statut dans le dossier du Proto ou dans les labels de son compose : écarté, l'enceinte et le code du Proto pourraient l'écrire.
- Garder les conteneurs à la révocation : écarté, un conteneur créé `privileged` le reste à chaque démarrage, et le gardien ne regarde que leur création.

## Consequences

- La règle de sécurité n° 1 (« aucun conteneur root sur le serveur ») compte désormais cette exception, la seule qui dépende d'une décision du propriétaire.
- Un Privileged Proto **affaiblit l'isolation de Nebula** : un conteneur de son projet, donc sa session Claude, son code ou une dépendance piégée, peut être root sur le serveur, lire les secrets de la plateforme et atteindre les autres Protos. C'est le prix assumé de la levée, d'où le mot de passe, le badge et l'Activity.
- Les Pulses d'un Privileged Proto, qui lancent son compose dans leur enceinte jetable, ont la même levée sur le projet de chaque Pulse (`pulse_<proto>_<pulsar>`), et sur lui seul (ADR 0018, #149) : un Pulsar, qui tourne sans surveillance, peut donc lui aussi être root sur le serveur ; la révocation vaut aussitôt pour eux.
- Les builds de BuildKit portent leurs options là où le gardien ne les lit pas : le refus du réseau du serveur et des droits étendus par `daemon.json` (ADR 0026) vaut pour tout le serveur, donc aussi pour un Privileged Proto.
- Un conteneur d'un Privileged Proto lancé dans les utilisateurs du serveur écrit en root réel dans le dossier du Proto : l'enceinte ne peut plus supprimer elle-même ces fichiers ; un conteneur du Proto le peut, et la suppression du Proto passe par un conteneur éphémère de la CLI.
- Les Pulses et code-server tournaient sous `dev` et pouvaient écrire le fichier d'état, comme ils lisaient la clé de la GitHub App (ADR 0028) : cette limite est tombée avec leur enceinte (ADR 0018, ADR 0031). Le code-server d'un Proto demande un Privileged Proto par le gardien, avec l'origine `code-server`, comme sa session.
- La décision ne se prend que dans l'Observatory ou en SSH : depuis le téléphone, la demande faite dans une conversation se décide sur la page du Proto, mot de passe ressaisi.
