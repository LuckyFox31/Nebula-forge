# Deux verrous empêchent les conteneurs des Protos d'ouvrir un port sur l'IP publique

Les compose des Protos sont écrits par l'utilisateur ou par Claude, et Docker contourne UFW : un simple `ports: "5432:5432"` publierait une base de données sur Internet. Le rôle `docker` pose donc deux verrous indépendants de la bonne volonté des Protos : `daemon.json` avec `"ip": "127.0.0.1"` (un port publié sans adresse explicite reste local) et des règles dans la chaîne `DOCKER-USER` qui rejettent tout trafic entrant par l'interface publique vers un conteneur (y compris un `0.0.0.0:…` explicite). Ces règles sont écrites en iptables et non en nft, que Docker ne supporte pas.

## Mise en œuvre

Les règles de `DOCKER-USER` sont chargées par une unité systemd dédiée (`nebula-docker-lock.service`), avant Docker et requise par lui : si elles ne se chargent pas, Docker ne démarre pas. Nous n'avons pas choisi `/etc/ufw/after.rules`, car c'est un fichier de configuration du paquet `ufw` : le modifier ferait sauter ses mises à jour de sécurité par unattended-upgrades. Le trafic est abandonné (`DROP`) plutôt que refusé, comme le fait UFW : le port paraît fermé au scan dans les deux cas.
