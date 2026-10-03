# L'Observatory est multilingue, l'anglais en langue source

La règle du dépôt veut que tout ce qui est livré aux utilisateurs soit en anglais. Nous y faisons une exception pour l'interface de l'Observatory, traduite en anglais, français, espagnol et allemand avec vue-i18n : c'est la seule partie de Nebula qu'on regarde tous les jours, et Nebula s'installe désormais chez d'autres personnes (phase 6). L'anglais reste la langue source : chaque texte est d'abord écrit en anglais, puis traduit, et sert de repli pour une clé ou une langue manquante.

## Consequences

- Seule l'interface de l'Observatory est traduite. Ce qui vient du serveur ou de la CLI `nebula` reste tel quel : messages d'erreur détaillés, logs, rapports de Pulse, prompts, noms de Protos et de Pulsars. Le code, les commentaires, le README, les rôles Ansible et la CLI restent en anglais.
- La langue suit celle du navigateur au premier chargement, puis le choix fait dans l'Observatory, gardé sur le Device ; aucun réglage côté serveur.
- Les dates, les nombres et les durées sont formatés selon la langue choisie (`Intl`).
- Les quatre fichiers de langue ont exactement les mêmes clés, ce qu'un test vérifie : ajouter un texte à l'interface, c'est l'écrire dans les quatre langues.
- Les termes de `CONTEXT.md` sont des noms propres de la plateforme (Proto, Preview, Pulsar, Pulse, Nursery, First Light) : ils ne se traduisent dans aucune langue.
- Activity fait exception : c'est un mot courant, pas un nom propre de la plateforme. L'interface le traduit (Activité, Actividad, Aktivität) ; il reste `activity` dans le code, l'API et la CLI.
