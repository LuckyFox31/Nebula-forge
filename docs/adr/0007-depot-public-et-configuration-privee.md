# Le dépôt public `nebula-forge` est séparé de la configuration privée `nebula-config`

`nebula-forge` est destiné à être public : n'importe qui doit pouvoir installer Nebula sur son propre VPS. Il ne contient que les rôles, les playbooks, un `inventory.example/` et la documentation ; les rôles ne connaissent que des variables (domaine, email, Devices, organisation GitHub). La configuration de chaque installation (inventaire, clés publiques des Devices, `vault.yml`) vit dans un dépôt privé séparé, passé à Ansible avec `-i`. Même chiffré, un Vault n'a rien à faire dans un dépôt public, et le garder seulement sur le Mac exposerait à sa perte.

**Remplacé par l'ADR 0038** : la Forge installe Nebula depuis le serveur. La configuration vit dans un fichier du serveur, lisible par root seul ; le Recovery Kit remplace le dépôt de configuration et le Vault. `nebula-forge` reste public.

## Consequences

- Le mot de passe du Vault est conservé dans le trousseau macOS et dans un gestionnaire de mots de passe, jamais sur le serveur.
- La cible reste volontairement étroite : tout hébergeur, mais Ubuntu 26.04 LTS uniquement, Cloudflare obligatoire, une seule personne par installation.
- Le dépôt reste privé jusqu'à la fin de la phase 6.
