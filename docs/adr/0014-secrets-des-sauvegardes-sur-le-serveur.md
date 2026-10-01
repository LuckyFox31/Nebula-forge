# Le mot de passe restic et les clés du bucket des sauvegardes sont sur le serveur, lisibles par root seul

Le serveur se sauvegarde chaque nuit, seul, avec restic, vers un bucket d'un stockage objet compatible S3 : le dossier des Protos (sans dépendances ni caches de build), les données des volumes Docker nommés et la configuration de Claude. Pour cela, il lui faut le mot de passe du dépôt restic, qui chiffre les sauvegardes, et une paire de clés du bucket. Ces trois valeurs sont rangées dans le Vault, puis déposées par Ansible dans `/etc/nebula/backup.conf`, lisible par root seul, que lit le service `nebula-backup`. Ce sont de nouveaux secrets sur le serveur (règle 6 de `CLAUDE.md`) : nous les acceptons parce que la sauvegarde doit tourner sans le Mac, que les clés sont limitées à un seul bucket dédié, et que tout ce qui part dans ce bucket est chiffré avant de quitter le serveur.

## Considered Options

- Sauvegarde lancée depuis le Mac (Ansible ou script local) : écartée, elle ne tourne que si le Mac est allumé et connecté au VPN ; une sauvegarde quotidienne doit être automatique.
- Sauvegarde poussée vers le Mac ou un disque à la maison : écartée, une machine de plus à garder allumée et joignable, et une copie hors site absente.
- Stockage chez un fournisseur précis, codé en dur : écarté, le rôle accepte tout stockage compatible S3 (dépôt et région dans l'inventaire). L'assistant d'installation guide sur OVHcloud Object Storage, choisi par le mainteneur, où une politique JSON limite un utilisateur S3 à un seul bucket.
- Clés en écriture seule (sans suppression), pour qu'un serveur compromis ne puisse pas effacer les sauvegardes : écartée pour l'instant, restic doit supprimer ses verrous et appliquer la rétention (`forget --prune`). Un bucket avec versionnement ou verrouillage d'objets, réglé chez l'hébergeur du stockage, donne cette protection sans rien changer ici.

## Consequences

- Root seul lit les secrets, mais `dev` peut devenir root (ADR 0003) : un Proto compromis pourrait lire les sauvegardes, en écrire ou les effacer. Il n'y trouverait rien de plus que ce que le serveur contient déjà : aucun secret de production n'y est (ADR 0003).
- La connexion claude.ai de `dev` (`~/.claude/.credentials.json`) est exclue de la sauvegarde : un serveur reconstruit se reconnecte par `scripts/wizard-claude.sh`.
- Sans le mot de passe restic, les sauvegardes sont illisibles : il vit dans le Vault, dont le mot de passe doit aussi être gardé ailleurs que sur le Mac.
- Les secrets ne doivent apparaître en clair dans aucun dépôt : le playbook de vérification les cherche dans `nebula-forge` et dans le dépôt de configuration, historique compris.
- Un échec de la sauvegarde prévient le téléphone par ntfy.sh (ADR 0013), par `OnFailure=` du service.
- Une base de données copiée pendant qu'elle tourne peut se restaurer incohérente : un Proto dont les données comptent les exporte lui-même dans un fichier, que la sauvegarde emporte.
