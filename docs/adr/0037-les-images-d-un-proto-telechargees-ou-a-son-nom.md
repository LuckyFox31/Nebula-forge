# Un Proto ne lance que des images téléchargées sous leur nom, ou construites à son nom

Docker partage ses images entre tous les Protos, et un build BuildKit, que le gardien ne lit pas, leur donne l'étiquette qu'il veut (ADR 0026). L'ADR 0036 protège les images de la plateforme ; restait une sortie entre Protos : un Proto pouvait construire `postgres:17` ou `blog-web`, que le compose du Proto `blog` aurait lancé dans ses conteneurs, avec ses fichiers, son `.env` et sa base (#239).

**À la création d'un conteneur dont l'image est désignée par un nom, le gardien vérifie d'où elle vient.** Une image téléchargée garde l'empreinte de son registre sous le nom de son dépôt (`RepoDigests`), qu'aucun build ne peut fabriquer, et le gardien refuse déjà `tag`, `load` et l'import : elle est acceptée sous ce nom. Une image construite sur le serveur n'est acceptée que si son nom commence par le projet du Proto (`<proto>-`, le nom par défaut de `docker compose`). Le refus dit quoi faire : `docker compose pull`, ou nommer l'image `<proto>-…`. Une image désignée par empreinte ou par identifiant ne change pas : ce qu'elle désigne ne se réécrit pas.

Le garde-fou de la CLI (ADR 0025) refuse plus tôt un service qui a `build:` et un `image:` hors de ce préfixe, et `nebula proto migrate` liste ces compose.

Un Privileged Proto n'est pas vérifié : sa politique de création est levée en tout ou rien (ADR 0030).

## Considered Options

- **Un Docker séparé par Proto** : ferme tout, mais Traefik ne joindrait plus les Previews par les réseaux de Docker, et il faudrait refaire le gardien, les tranches et la migration, chaque image étant téléchargée en double. Écarté pour une installation à un seul utilisateur.
- **Se fier au label de projet de l'image** : un Dockerfile ou `docker build --label` le falsifie.
- **Ne rien changer et le documenter** : laissait ouvert le cas des images de registre, le plus probable.

## Consequences

- **Reste une limite** : un Proto peut toujours construire une image nommée `<autre proto>-…`, rien ne disant au gardien qui l'a construite. `docker compose up --build` dans l'autre Proto la remplace.
- Un compose qui construit une image sous un nom de registre (`image: ghcr.io/moi/app` avec `build:`) doit la renommer `<proto>-…`, ou retirer `image:`.
- Une image construite sous un nom de registre et lancée par son propre Proto est refusée de même : `docker compose pull` ou un nouveau nom.
