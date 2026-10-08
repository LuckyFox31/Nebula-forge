# Un Pulse travaille dans un clone jetable, et seul le runner décide de ce qui en sort

Un Pulsar tourne sans surveillance, à n'importe quelle heure : un prompt `claude -p` ou une commande shell, sur un Proto. Le token GitHub de `dev` (ADR 0011) permet de pousser sur toutes les branches de l'organisation des Protos, branche par défaut comprise (révisé par l'ADR 0028 : le runner pousse avec un jeton de la GitHub App limité au dépôt du Proto, que la commande du Pulse ne reçoit jamais). Si Claude poussait lui-même, la règle « jamais la branche par défaut, au plus une PR brouillon » ne tiendrait que par la consigne donnée au modèle. Chaque Pulse travaille donc dans un `git clone` neuf, rangé hors du dossier des Protos ; Claude n'a droit ni à `git push` ni à `gh`. À la fin, c'est le runner (`nebula pulse run`) qui décide : si le Pulsar a le droit de modifier, il commite ce qui reste, pousse la branche fixe `pulsar/<nom>` en force et ouvre ou met à jour une seule PR brouillon ; sinon, rien ne sort. Le clone est ensuite supprimé, avec les conteneurs et volumes que le Pulse a lancés.

## Considered Options

- Travailler dans le dossier du Proto : écarté, un Pulse pourrait écraser du travail non commité, changer de branche sous une Preview ou heurter la session Remote Control ouverte au même endroit.
- `git worktree` du dépôt du Proto : écarté, il partage le `.git` du dossier du Proto, et les branches créées par un Pulse y apparaîtraient.
- Laisser Claude pousser et ouvrir la PR, sous consigne : écarté, le garde-fou dépendrait du modèle, pas de la construction.

## Consequences

- La lecture seule d'un Pulsar est garantie par le runner, quoi que fasse le prompt : sans droit de modifier, rien ne quitte le clone.
- Un Pulse ne voit que l'état poussé de la branche par défaut (ou, pour un Proto `--local`, l'état commité de la branche courante), jamais le travail non commité. Seul le `.env` à la racine du Proto est copié.
- Le `.env` copié reste hors des commits, et le runner ne pousse rien dont les commits le changent. Le runner commite et pousse avec la configuration git du clone neuf, jamais celle que le Pulse a pu y écrire (filtres, signature, aide d'identification, hooks).
- Un Proto `--local` n'a pas de PR possible : un Pulsar qui modifie y est refusé.
- Un Pulse remplace par force-push les commits du précédent sur `pulsar/<nom>` tant que sa PR n'est pas traitée.
- La stack lancée depuis le clone porte son propre nom de projet compose et n'a aucune route Traefik ; un `ports:` ou un `container_name:` fixe déjà pris par la stack de jour fait échouer le Pulse.
