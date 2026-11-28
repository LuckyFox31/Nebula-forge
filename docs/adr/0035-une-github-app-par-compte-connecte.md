# Une GitHub App par compte connecté, et un dépôt lié à chaque Proto par la plateforme

Nebula n'atteignait que l'organisation des Protos, par l'App de l'installation, et le dépôt d'un Proto était toujours `<organisation>/<proto>` (ADR 0028). Le propriétaire veut travailler sur des dépôts d'autres comptes, organisations ou comptes personnels, sans refaire l'installation et en choisissant les dépôts sur GitHub.

**Chaque GitHub Connection a sa propre GitHub App, privée**, créée depuis l'Observatory par le flux de manifeste. Une App privée ne s'installe que sur le compte qui la possède : Nebula ignore l'`installation_id` du retour, falsifiable, et interroge GitHub avec la clé. Une lecture anonyme de l'App doit répondre 404, preuve qu'elle est privée. L'App de l'organisation des Protos reste gérée par Ansible, sans changement ni déconnexion possible depuis l'Observatory.

**Les clés sont de nouveaux secrets sur le serveur** (règle 6), écrits par la CLI dans l'état de `dev`, lisibles par la plateforme seule, jamais montés dans une enceinte, hors des sauvegardes. La liste des connexions et les liens des Protos sont sauvegardés : après une restauration, chaque connexion est « à reconnecter ».

**GitHub est le maximum, Nebula le réduit.** Le propriétaire choisit les dépôts sur GitHub, et à la connexion un niveau : Lecture, Contribution (défaut : contenus, PR et issues en écriture) ou Complet (Workflows en plus, avec avertissement). « Créer des dépôts » (Administration) est une case séparée, décochée, réservée aux organisations : essayé en réel, GitHub refuse la création à un jeton d'installation sur un compte personnel, malgré sa documentation. Le propriétaire y crée le dépôt lui-même, puis l'accorde. Ces permissions se modifient ensuite sur l'App, puis s'approuvent sur l'installation ; Nebula relit les permissions réelles. Le jeton d'une enceinte ne dépasse jamais celles de l'ADR 0028 et n'a jamais Administration.

**La plateforme lie chaque Proto à son dépôt par l'identifiant numérique de GitHub**, à la création ou à l'installation, hors de portée des enceintes, jamais d'après l'`origin`. Les jetons sont limités par `repository_ids`. Un dépôt sert au plus un Proto ; le lien disparaît avec le Proto ; un Proto sans lien n'a pas de jeton. `nebula proto migrate` lie les Protos existants quand le dépôt existe et que l'`origin` concorde, une fois : un Proto créé local, ou trouvé sans ce dépôt, est noté local par la plateforme, et seul `--relink` le lie ensuite, l'`origin` étant écrit par son enceinte. Le nom du Proto d'un compte connecté se choisit à la revue (celui du dépôt par défaut) ; dans l'organisation des Protos, il reste celui du dépôt.

**Seul le propriétaire gère les connexions**, dans l'Observatory avec le mot de passe ou par la CLI en SSH ; toute enceinte se le voit refuser (code 6). En revanche, **la Nursery peut créer un Proto dans toute organisation connectée qui permet la création**, comme dans l'organisation des Protos, qui reste le défaut.

**Déconnecter** désinstalle l'App par l'API, puis efface la clé ; si GitHub est injoignable, « Oublier quand même » se demande explicitement. L'App elle-même se supprime sur GitHub. Un Proto qui perd l'accès à son dépôt continue de tourner : seuls `git push` et ses Pulses échouent, avec la raison ; le lien est gardé, et rendre l'accès rétablit tout.

**Amendé par l'ADR 0038** : l'App de l'organisation des Protos n'est plus gérée par Ansible. Le propriétaire la connecte dans l'Observatory, à son premier lancement, par le même parcours que les autres ; elle reste unique, et ne se déconnecte pas.

Cet ADR complète l'ADR 0028 et y remplace le dépôt nommé d'après le Proto ; il remplace dans l'ADR 0033 le nom imposé, pour les comptes connectés seulement.

## Considered Options

- Rendre publique l'App de l'installation : écarté. N'importe qui peut l'installer, une seule clé ouvrirait tous les comptes avec les mêmes permissions, et elle ne redevient pas privée tant qu'elle est installée ailleurs.
- Plusieurs dépôts par Proto : écarté, l'isolation repose sur « un Proto, un dépôt ».
- Lier par le nom du dépôt : écarté, un dépôt recréé sous un ancien nom hériterait de l'accès.
- Interdire à la Nursery les comptes connectés : écarté par le propriétaire, qui garde le même comportement partout.
- Créer sur un compte personnel par une autorisation OAuth : écarté, un jeton au nom du propriétaire sur le serveur, contre la règle 5.
- Garder les clés dans le Vault ou les sauvegardes : écarté. Le Vault ne s'ouvre jamais depuis le serveur ; une clé perdue se remplace en reconnectant.

## Consequences

- **Un compte connecté peut avoir des secrets de production sur GitHub**, contrairement à l'organisation des Protos. Aucun n'est sur le serveur, mais une session détournée peut, par un push, déclencher un déploiement ou modifier un script qu'un workflow exécute, même sans la permission Workflows. Protéger `main` et les environnements de déploiement est recommandé à la connexion, sans que Nebula l'impose.
- Avec « Créer des dépôts », la clé permet de supprimer les dépôts accessibles et d'en lever les protections : qui obtient la plateforme obtient ce pouvoir.
- Une Nursery détournée peut créer des dépôts privés dans une organisation connectée qui le permet, et apprend le nom de ces organisations, mais rien des autres comptes : le refus est le même pour tous.
- Nebula refuse `nebula-forge` et le dépôt de configuration, même accordés sur GitHub, et signale une connexion ouverte à tous les dépôts.
- Les Skills et plugins privés se lisent avec un jeton en lecture seule, limité au dépôt demandé. Pour un plugin, il n'est donné que sur une commande du propriétaire et dans le compte de la marketplace qu'il a ajoutée : ce qu'une marketplace désigne est écrit par qui y pousse, et un Proto déclare les siennes.
- Une connexion à reconnecter, une installation perdue ou un compte déconnecté dont un Proto dépend, et un Proto sans accès entrent dans l'Inbox. L'état est relu à GitHub, sans webhook ni port.
- Créer une App demande un clic humain : la preuve réelle passe par un assistant, `verify.yml` ne couvrant que l'organisation des Protos.
