# Deux verrous empêchent les conteneurs des Protos d'ouvrir un port sur l'IP publique

Les compose des Protos sont écrits par l'utilisateur ou par Claude, et Docker contourne UFW : un simple `ports: "5432:5432"` publierait une base de données sur Internet. Le rôle `docker` pose donc deux verrous indépendants de la bonne volonté des Protos : `daemon.json` avec `"ip": "127.0.0.1"` et `default-network-opts` (un port publié sans adresse explicite reste local ; voir la révision plus bas) et des règles dans la chaîne `DOCKER-USER` qui rejettent tout trafic entrant par l'interface publique vers un conteneur (y compris un `0.0.0.0:…` explicite). Ces règles sont écrites en iptables et non en nft, que Docker ne supporte pas.

## Mise en œuvre

Les règles de `DOCKER-USER` sont chargées par une unité systemd dédiée (`nebula-docker-lock.service`), avant Docker et requise par lui : si elles ne se chargent pas, Docker ne démarre pas. Nous n'avons pas choisi `/etc/ufw/after.rules`, car c'est un fichier de configuration du paquet `ufw` : le modifier ferait sauter ses mises à jour de sécurité par unattended-upgrades. Le trafic est abandonné (`DROP`) plutôt que refusé, comme le fait UFW : le port paraît fermé au scan dans les deux cas.

## Révision : le premier verrou sur les réseaux Compose (#236)

`"ip": "127.0.0.1"` ne vaut que pour le réseau `bridge` par défaut de Docker. Sur un réseau créé par Docker Compose, le cas de tous les Protos, `ports: "5173:5173"` était publié sur `0.0.0.0` et `[::]` : `DOCKER-USER` fermait l'interface publique, mais le port restait joignable par WireGuard et, dans un essai sur Docker 29.8.2 (hors du serveur), par un conteneur d'un autre réseau, par la passerelle, ce qui contourne le cloisonnement de l'ADR 0024. Le premier verrou a désormais trois parties :

- `"ip"`, pour le réseau `bridge` par défaut ;
- `default-network-opts`, avec `com.docker.network.bridge.host_binding_ipv4: 127.0.0.1` pour le pilote `bridge`, pour les autres réseaux. Malgré son nom, l'option ne laisse pas non plus de port sur `[::]`. Docker copie l'option dans le réseau à sa création : un réseau créé avant garde son état, même après un redémarrage, et un conteneur sur plusieurs réseaux suit celui de sa passerelle. Docker ne la relit qu'à son redémarrage, que fait le handler du rôle ;
- le **gardien**, qui met sur `127.0.0.1` chaque port publié sans adresse par un conteneur d'un Proto ou d'un Pulse, comme il impose la tranche de ressources, et remplace `PublishAllPorts` par ses ports, un à un, sur `127.0.0.1` ; l'adresse ne dépend donc plus du réseau, et les réseaux créés avant n'ont pas à être recréés. Il **refuse** une adresse explicite hors loopback (`0.0.0.0`, `::`, `10.8.0.1`…), avec l'explication et une entrée dans l'Activity, et le garde-fou de la CLI (ADR 0025) la refuse de même.

Décision du mainteneur : un **Privileged Proto** peut choisir une adresse explicite (ADR 0030), mais ses ports sans adresse vont sur loopback comme ceux des autres. Un port qu'il publie sur toutes les adresses reste joignable par WireGuard et par les autres Protos, jamais par l'interface publique, que `DOCKER-USER` rejette, et la vérification le signale.

Un compose ordinaire (`ports: "5173:5173"`) démarre comme avant ; un compose qui écrit une adresse hors loopback est refusé à sa prochaine création. Un port publié ne se joint plus que depuis le serveur : on le voit par une Preview, ou depuis l'enceinte par le réseau du projet.

Un conteneur créé avant garde ses ports jusqu'à ce qu'il soit recréé : `nebula proto migrate` le signale, avec la commande à lancer depuis la session ou le code-server du Proto, et ne le recrée pas lui-même, un conteneur perdant ce qu'il a écrit hors de ses volumes.

Options écartées : mettre aussi sur loopback une adresse explicite, sans la refuser (le compose dirait le contraire de ce qui tourne) ; recréer les réseaux existants (il faut arrêter et supprimer tous les conteneurs de chaque Proto, sans rien gagner une fois l'adresse imposée par le gardien) ; `default-network-opts` seul (il laisse les réseaux existants et les `0.0.0.0` explicites).
