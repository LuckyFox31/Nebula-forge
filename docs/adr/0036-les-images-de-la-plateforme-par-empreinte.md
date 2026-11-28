# Les images de la plateforme sont lancées par leur empreinte, jamais par leur étiquette

Docker partage ses images entre tous les Protos, et un build donne à son image l'étiquette qu'il veut. Le gardien (ADR 0026) ne lit pas les builds de BuildKit : un Proto pouvait donc construire sa propre image sous l'étiquette d'une image de la plateforme, qui l'aurait lancée à la place de la vraie. Par `busybox:1.37`, celle des conteneurs éphémères de la CLI, il tournait en root du serveur sur les dossiers qu'ils montent ; par celle des enceintes, dans la session d'un autre Proto.

**La plateforme ne lance une image que par ce qu'un Proto ne peut pas réécrire** : l'empreinte du registre pour les images téléchargées (Traefik, cloudflared, `busybox`, l'image de build de l'Observatory), que Docker vérifie et refuse de donner à un build ; l'identifiant que Docker a rendu au build pour l'image des enceintes, gardé par le rôle `enclosure` dans un fichier de root que la CLI lit. Une image déjà là sous cette étiquette n'est jamais reprise : sans l'identifiant, le rôle la reconstruit, sans le cache des builds, que les Protos partagent.

Le gardien refuse en plus ces noms à un build classique. Ce n'est qu'un message plus clair : l'empreinte seule protège.

## Considered Options

- **Faire refuser ces étiquettes par le gardien seul** : il ne voit pas celles des builds de BuildKit, que `docker compose` utilise.
- **Interdire BuildKit aux Protos** : `docker compose` et les Dockerfiles courants en dépendent.

## Consequences

- Une mise à jour change la version et l'empreinte ensemble, à la main.
- **Reste une limite, entre Protos** : un Proto peut encore donner à son image l'étiquette d'une image qu'un autre Proto utilise (`postgres:17`, `blog-web`), que le compose de celui-ci lancerait dans ses conteneurs. L'ADR 0037 la referme, sauf pour un nom au préfixe de l'autre Proto.
