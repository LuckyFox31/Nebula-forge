# La Forge installe Nebula depuis le serveur, sans Mac, sans Vault et sans dépôt de configuration

Installer Nebula demandait un Mac, Ansible, un dépôt privé `nebula-config`, un Vault ouvert par le trousseau macOS et une vingtaine d'étapes sur onze assistants (ADR 0007). Le Mac portait une partie de la logique : ressources Cloudflare, empreintes, sondes SSH avant chaque fermeture d'accès. C'était trop long et pas portable (#242).

**La Forge installe et met à jour le socle depuis le serveur lui-même.** Le propriétaire colle une ligne de commande dans une session SSH : elle télécharge une version publiée (ADR 0040) et ouvre un assistant dans le terminal. Ansible reste, à une version épinglée, dans un environnement isolé du dossier de la plateforme, lancé en connexion locale ; le propriétaire ne le voit jamais. Il n'y a plus qu'un chemin d'installation : celui depuis le Mac est supprimé.

**La configuration d'une installation vit sur le serveur**, dans un fichier lisible par root seul, écrit par la Forge seule. Elle remplace l'inventaire et le Vault. Aucun secret nouveau n'arrive sur le serveur : ceux de la configuration y étaient déjà, sous leur forme déployée (ADR 0004, 0009, 0013, 0014, 0020, 0028). La règle 9 (« le Vault ne s'ouvre jamais depuis le serveur ») disparaît avec le Vault.

**Le Recovery Kit remplace le dépôt de configuration** comme moyen de reconstruire : un fichier chiffré qui contient toute la configuration et ses secrets, dont la clé de la GitHub App de l'organisation des Protos. Sa phrase de passe est générée, affichée une fois, jamais gardée sur le serveur. Il n'entre pas dans les sauvegardes, puisqu'il contient leur mot de passe.

**Le token administrateur de Cloudflare passe par le serveur, sans y rester.** L'assistant le lit sans écho, le garde en mémoire le temps de créer le tunnel, le DNS et Access, ne l'écrit ni ne le journalise jamais, et ne le passe à aucun processus en argument. Le propriétaire le révoque à la fin. Tout changement qui l'exige le redemande.

**L'installation refuse un serveur faible.** Sont bloquants : un autre système qu'Ubuntu 26.04 LTS, l'absence de droits root, une session SSH qui n'est pas ouverte par clé, aucune clé autorisée, un serveur qui n'est pas neuf. La connexion par mot de passe, la connexion de root et l'absence de pare-feu sont corrigées après accord ; refuser l'une de ces corrections arrête l'installation.

**La bascule de SSH se prouve sur le serveur.** La Forge ne ferme l'accès public qu'après avoir vu elle-même une connexion SSH arriver par WireGuard depuis un Device, et le rouvre seule si aucune n'arrive ensuite dans un délai borné. Elle tourne dans une session qui survit à la coupure et se reprend étape par étape.

**L'organisation des Protos se connecte dans l'Observatory**, à son premier lancement, par le parcours des GitHub Connections (ADR 0035) : un serveur sans port TCP public ne peut pas recevoir le retour de GitHub dans un terminal.

**Le Checkup remplace la vérification depuis le Mac pour le propriétaire.** `nebula doctor` lit l'état du serveur sans rien modifier, dit ce qu'il ne peut pas voir de l'intérieur et donne la commande à lancer depuis un Device pour scanner l'IP publique. `verify.yml` reste la preuve du mainteneur, lancée depuis un poste de développement par WireGuard, hors de ce que reçoit l'utilisateur.

Cet ADR remplace l'ADR 0007 et amende les ADR 0004, 0009, 0017, 0028 et 0035.

## Considered Options

- **Réécrire les rôles hors d'Ansible** (un binaire ou des scripts) : supprime une dépendance, mais jette une idempotence et un durcissement déjà prouvés. Le problème était le Mac et la complexité vue par l'utilisateur, pas Ansible. Reste possible plus tard, rôle par rôle.
- **Livrer la plateforme en paquets ou en images** : ne règle pas la configuration du socle (SSH, pare-feu, WireGuard), qui est la partie difficile.
- **Garder un dépôt privé de configuration, cloné sur le serveur** : demande une identité GitHub sur le serveur avant même l'installation, pour un fichier que root protège aussi bien.
- **Faire créer les ressources Cloudflare à la main par le propriétaire** : aucun token administrateur sur le serveur, mais une dizaine d'écrans à suivre, à l'opposé du but.
- **Garder les deux chemins** : double chaque test, pour une vérification déjà très lourde.

## Consequences

- **Le token administrateur de Cloudflare est exposé au serveur pendant l'installation.** Un serveur déjà compromis à ce moment le lirait. C'est accepté parce que le serveur est neuf, que le token est révoqué aussitôt, et que ses permissions sont affichées avant sa création.
- La vérification de la dérive d'Access, faite avec ce token, passe au token Access limité, ou ne se fait que lorsque le token administrateur est redonné.
- Perdre le Recovery Kit ou sa phrase de passe oblige à refaire la configuration à la main ; les sauvegardes restent lisibles avec leur seul mot de passe.
- Le serveur ne peut pas prouver seul qu'aucun port TCP ne répond sur son IP publique : cette preuve demande un geste du propriétaire depuis un Device.
- Les calculs du contrôleur (empreintes des mots de passe de l'Observatory et de code-server, des sources de l'Observatory, étiquette de l'image d'enceinte) se font sur le serveur ; les mots de passe en clair y passent donc le temps du calcul.
- Une installation faite depuis le Mac ne se convertit pas sur place : elle se réinstalle, puis se restaure.
- Ajouter un Device ou changer un réglage du socle passe par `sudo nebula configure`, en SSH. Le faire depuis l'Observatory demandera un ADR : l'Observatory tourne sous `dev`, sans droits sur le socle.
