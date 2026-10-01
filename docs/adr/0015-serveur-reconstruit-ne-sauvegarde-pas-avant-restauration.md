# Un serveur reconstruit ne sauvegarde rien avant d'être restauré

Lors de la reconstruction depuis zéro (#20), l'assistant a sauvegardé le serveur neuf, encore vide, avant la restauration. Cette sauvegarde est devenue `latest`, la restauration a donc ramené un dossier des Protos vide, et la rétention (`forget --keep-daily`, qui ne garde que la plus récente sauvegarde de chaque jour) a effacé une des sauvegardes de l'ancien serveur, faite le même jour. Désormais, `nebula-backup run` refuse de sauvegarder tant que le serveur n'est pas marqué « en service » (`/var/lib/nebula-backup/in-service`) et que le dépôt contient des sauvegardes : il ne sauvegarde rien, n'oublie rien et échoue, ce qui prévient le téléphone. Le serveur est marqué par `nebula-backup restore <sauvegarde>`, par `nebula-backup start-fresh` (abandon volontaire des anciennes sauvegardes), ou par la première sauvegarde quand le dépôt est vide. `scripts/wizard-backup.sh` propose la restauration avant la première sauvegarde.

## Considered Options

- Documenter seulement le choix d'une sauvegarde précise au lieu de `latest` : écarté, la rétention peut effacer les bonnes sauvegardes avant même que l'humain restaure.
- Désactiver la rétention tant que le serveur n'est pas restauré, mais sauvegarder quand même : écarté, `latest` désignerait toujours un serveur vide, et le piège de la restauration resterait.
- Créer la marque depuis Ansible quand le dépôt existe déjà : écarté, Ansible ne sait pas si le serveur a été restauré ; il ne crée jamais la marque, l'humain décide.
- Distinguer les serveurs par leur nom d'hôte (`--host` de restic) : écarté, un serveur réinstallé chez le même hébergeur garde souvent le même nom.

## Consequences

- Sur un serveur reconstruit et pas encore restauré, la sauvegarde de la nuit échoue et le téléphone est prévenu chaque nuit, jusqu'à la restauration ou à `start-fresh`.
- Le playbook de vérification échoue au même endroit tant que le serveur attend sa restauration.
- Un serveur en service avant cette décision n'a pas la marque : sa sauvegarde refuse de tourner tant qu'on n'y a pas lancé une fois `sudo nebula-backup start-fresh`.
- L'installation recrée First Light avant la restauration, faute de savoir qu'il avait été supprimé (ADR 0001) : le fichier témoin de First Light est donc sauvegardé, et l'assistant propose de supprimer à nouveau First Light quand la sauvegarde restaurée contient ce fichier sans le dossier `first-light`.
- Les volumes Docker ne sont pas restaurés par `nebula-backup restore` : un volume doit exister dans Docker avant d'y remettre ses données (`docs/backup-and-restore.md`).
