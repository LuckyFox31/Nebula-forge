# Gestionnaire de tickets : GitHub

Les tickets et les spécifications de ce dépôt sont des GitHub Issues. Utilisez la CLI `gh` pour toutes les opérations.

## Conventions

- **Créer un ticket** : `gh issue create --title "..." --body "..."`. Utilisez un heredoc pour les corps sur plusieurs lignes.
- **Lire un ticket** : `gh issue view <numéro> --comments`, en filtrant les commentaires avec `jq` et en récupérant aussi les labels.
- **Lister les tickets** : `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` avec les filtres `--label` et `--state` appropriés.
- **Commenter un ticket** : `gh issue comment <numéro> --body "..."`
- **Ajouter / retirer des labels** : `gh issue edit <numéro> --add-label "..."` / `--remove-label "..."`
- **Fermer** : `gh issue close <numéro> --comment "..."`

Le dépôt se déduit de `git remote -v` ; `gh` le fait automatiquement lorsqu'il est lancé dans un clone.

## Les pull requests comme surface de triage

**PR comme surface de demandes : non.** _(Passez à `oui` si ce dépôt traite les PR externes comme des demandes de fonctionnalités ; `/triage` lit ce paramètre.)_

Quand il vaut `oui`, les PR suivent les mêmes labels et états que les tickets, avec les équivalents `gh pr` :

- **Lire une PR** : `gh pr view <numéro> --comments` et `gh pr diff <numéro>` pour le diff.
- **Lister les PR externes à trier** : `gh pr list --state open --json number,title,body,labels,author,authorAssociation,comments`, puis ne garder que les `authorAssociation` valant `CONTRIBUTOR`, `FIRST_TIME_CONTRIBUTOR` ou `NONE` (écarter `OWNER`/`MEMBER`/`COLLABORATOR`).
- **Commenter / labelliser / fermer** : `gh pr comment`, `gh pr edit --add-label`/`--remove-label`, `gh pr close`.

GitHub partage une seule numérotation entre tickets et PR, donc un `#42` seul peut désigner l'un ou l'autre : essayez `gh pr view 42`, puis `gh issue view 42` en repli.

## Quand une compétence dit « publier dans le gestionnaire de tickets »

Créez une GitHub Issue.

## Quand une compétence dit « récupérer le ticket concerné »

Lancez `gh issue view <numéro> --comments`.

## Opérations de wayfinding

Utilisées par `/wayfinder`. La **carte** est un ticket unique, dont les tickets **enfants** sont les tâches.

- **Carte** : un ticket unique portant le label `wayfinder:map`, dont le corps contient les sections Notes / Décisions à ce jour / Zones d'ombre. `gh issue create --label wayfinder:map`.
- **Ticket enfant** : un ticket rattaché à la carte comme sous-ticket GitHub (`gh api` sur l'endpoint des sub-issues). Si les sous-tickets ne sont pas activés, ajoutez l'enfant à une liste de tâches dans le corps de la carte et placez `Part of #<carte>` en tête du corps de l'enfant. Labels : `wayfinder:<type>` (`research`/`prototype`/`grilling`/`task`). Une fois pris en charge, le ticket est assigné au développeur qui pilote.
- **Blocages** : les **dépendances natives** de GitHub, la représentation canonique visible dans l'interface. Ajoutez une dépendance avec `gh api --method POST repos/<owner>/<repo>/issues/<enfant>/dependencies/blocked_by -F issue_id=<id-bdd-du-bloqueur>`, où `<id-bdd-du-bloqueur>` est l'**identifiant numérique en base** du bloqueur (`gh api repos/<owner>/<repo>/issues/<n> --jq .id`, _pas_ le `#numéro` ni le `node_id`). GitHub expose `issue_dependencies_summary.blocked_by` (bloqueurs ouverts uniquement, la condition effective). Si les dépendances ne sont pas disponibles, utilisez en repli une ligne `Blocked by: #<n>, #<n>` en tête du corps de l'enfant. Un ticket est débloqué quand tous ses bloqueurs sont fermés.
- **Requête de frontière** : listez les enfants ouverts de la carte (`gh issue list --state open`, limité aux sous-tickets / à la liste de tâches de la carte), écartez ceux qui ont un bloqueur ouvert (`issue_dependencies_summary.blocked_by > 0`, ou un ticket ouvert dans la ligne `Blocked by`) ou un assigné ; le premier dans l'ordre de la carte l'emporte.
- **Prise en charge** : `gh issue edit <n> --add-assignee @me`, première écriture de la session.
- **Résolution** : `gh issue comment <n> --body "<réponse>"`, puis `gh issue close <n>`, puis ajoutez un pointeur de contexte (résumé + lien) à la section Décisions à ce jour de la carte.
