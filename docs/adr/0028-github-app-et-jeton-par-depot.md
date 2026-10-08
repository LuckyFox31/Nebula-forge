# Une GitHub App sur l'organisation des Protos, et un jeton d'une heure limité au dépôt de chaque Proto

Jusqu'ici, `dev` se connectait à GitHub avec un token fine-grained valable sur toute l'organisation des Protos (ADR 0011), et l'enceinte de chaque Proto montait la connexion de `gh` de `dev` (ADR 0027). Une session détournée par une injection de prompt pouvait donc pousser sur le dépôt d'un autre Proto, ou le supprimer.

**L'accès à GitHub passe par une GitHub App de Nebula**, créée une seule fois par `scripts/wizard-github.sh` sur l'organisation des Protos, en un clic, par le flux de manifeste de GitHub : une page du Mac envoie le manifeste à GitHub, qui revient vers elle avec un code échangé contre l'identifiant et la clé privée de l'App. L'App est installée sur l'organisation, sur tous ses dépôts ; ses permissions portent sur les dépôts seuls : Administration, Contents, Issues, Pull requests et Workflows en écriture, Metadata en lecture ; aucun webhook. Son identifiant est dans `nebula_github_app_id`, sa clé privée dans le Vault (`vault_github_app_private_key`), puis sur le serveur dans `/etc/nebula/github-app.pem`, à root, lisible par le groupe `dev`, la plateforme : jamais montée dans une enceinte, jamais sauvegardée, puisqu'elle revient du Vault. C'est un nouveau secret sur le serveur au sens de la règle 6 de `CLAUDE.md` ; il remplace le token de l'organisation, que l'assistant retire du Vault et Ansible du serveur (connexion de `gh` de `dev`).

La CLI `nebula` signe avec cette clé un JWT de l'App (RS256, par `openssl` : la bibliothèque standard de Python ne signe pas), puis demande à GitHub un jeton de son installation, valable une heure :

- **le jeton d'un Proto** (`nebula github token <proto>`) ne vaut que pour le dépôt `<organisation>/<proto>`, nommé d'après le Proto, jamais d'après l'`origin` de son dossier, que son enceinte écrit. Ses permissions sont celles de `git push`, `git pull` et `gh` sur ce dépôt : Contents, Pull requests, Issues et Workflows en écriture, jamais Administration. Aucune enceinte ne reçoit donc un jeton qui crée ou supprime un dépôt ;
- **dans l'enceinte**, le gardien répond à `nebula github token`, et à lui seul, sur le socket de commandes du Proto : il fait faire le jeton par la CLI, pour le Proto qu'il reconnaît au socket, et le garde jusqu'à dix minutes de sa fin. Le credential helper de git de l'image (`git-credential-nebula`, réglé par l'environnement de l'enceinte, après tout fichier de réglages de git, dont il vide d'abord les helpers) et un `gh` placé devant celui de l'image le lui demandent : `git push`, `git pull` et `gh` marchent comme avant, sur le dépôt du Proto seul. Une lecture n'est pas inscrite dans l'Activity, un refus l'est ;
- **côté plateforme**, la CLI demande le jeton qu'il lui faut, avec les seules permissions nécessaires, et le donne à `gh` et à git par l'environnement de la commande, jamais sur une ligne de commande : `nebula proto create` crée le dépôt par l'API REST (`POST /orgs/<organisation>/repos`, Administration en écriture, Contents en lecture sur l'organisation) puis le clone ; le runner des Pulses clone le dépôt du Proto et y pousse la branche du Pulsar avec un jeton limité à ce dépôt, demandé à nouveau au moment de pousser, un Pulse pouvant durer plus d'une heure, et que la commande du Pulse ne reçoit jamais (ADR 0018) ; `nebula skill` et `nebula config plugin` lisent GitHub avec un jeton de l'organisation en lecture seule (Contents), qui lit aussi les dépôts publics.

`dev` n'est plus connecté à GitHub nulle part. Son git demande ses identifiants à `gh`, qui donne le jeton de `GH_TOKEN` quand il y en a un : un script de la plateforme, sous `dev`, lance `token="$(nebula github token)" && GH_TOKEN="$token" gh …` ou `git push`. `verify.yml` et les assistants de validation le font ainsi.

**L'ADR 0011 est remplacé.**

## Considered Options

- Garder le token fine-grained de l'organisation : écarté, il atteint tous les dépôts des Protos depuis chaque enceinte, et la permission Administration permet d'en supprimer.
- Un token fine-grained par Proto : écarté, GitHub ne permet pas de les créer par l'API ; chaque création de Proto demanderait une étape humaine.
- Une clé de déploiement par dépôt : écartée, une clé SSH de plus par Proto, que la plateforme devrait créer avec un token de toute façon, et qui n'ouvre ni issue ni PR par `gh`.
- Nommer le dépôt d'après l'`origin` du dossier du Proto : écarté, l'enceinte écrit son dossier ; il suffirait d'y nommer le dépôt d'un autre Proto pour en recevoir le jeton.
- Donner le jeton à l'enceinte dans son environnement, à son démarrage : écarté, il expire au bout d'une heure, alors qu'une session dure des jours.
- Garder les jetons dans un fichier de la CLI : écarté, un fichier de secrets de plus ; le gardien, qui tourne en continu, les garde en mémoire.
- Signer le JWT en Python pur : écarté, la bibliothèque standard n'a pas RSA, et une implémentation à la main de la signature n'a pas sa place ici ; `openssl` est sur tout serveur Ubuntu (rôle `base`).
- Laisser le gardien signer lui-même : écarté, la CLI a aussi besoin de jetons (création d'un Proto, runner, Skills, plugins) ; la clé n'a qu'un utilisateur.

## Consequences

- La clé de l'App ne périme pas et donne, sur l'organisation, ce que donnait le token d'avant : créer et supprimer des dépôts. Elle n'atteint ni les dépôts personnels du mainteneur ni `nebula-forge`. Qui l'obtient fabrique des jetons jusqu'à ce que l'App soit supprimée ou sa clé remplacée : l'assistant crée alors une nouvelle App et rappelle de supprimer l'ancienne.
- **Transitoire** : la Nursery, les Pulses et code-server tournent encore sous `dev` (#147, #149, #150) et peuvent lire la clé, comme ils pouvaient lire le token d'avant. Les sessions des Protos, dans leurs enceintes, ne le peuvent pas.
- L'enceinte lit le jeton de son Proto : détourné, il ne vaut que pour ce dépôt, au plus une heure. Le gardien garde un jeton par Proto ; chaque nouveau jeton coûte deux requêtes à l'API de GitHub.
- Le dépôt d'un Proto est `<organisation>/<proto>`. Un Proto dont le dépôt a un autre nom n'a pas de jeton, et ses Pulsars ne peuvent pas modifier. Un dépôt reste sur GitHub après la suppression de son Proto : un Proto local créé plus tard sous le même nom reçoit le jeton de ce dépôt.
- L'App doit être installée sur tous les dépôts de l'organisation, sinon les Protos à venir lui échappent : l'assistant le vérifie, et `verify.yml` contrôle qu'elle n'atteint que des dépôts de l'organisation, qu'elle ne voit pas le dépôt de configuration, et que, depuis l'enceinte d'un Proto de test, pousser sur son dépôt passe, sur celui d'un autre Proto de test échoue, comme créer ou supprimer un dépôt.
- Un outil de l'enceinte qui appelle `/usr/bin/gh` directement, ou qui efface l'environnement de git, n'a pas de jeton.
- Un Proto sans dépôt d'un nom de Proto, ou une App mal installée, fait échouer `git push` avec la raison que donne la CLI, et `gh` tourne sans jeton après l'avoir affichée.
