# Une version unique, publiée et attestée, jamais mise à jour seule

Nebula n'avait pas de version : le serveur recevait la branche que le mainteneur appliquait depuis son Mac. Avec la Forge (ADR 0038), chaque serveur télécharge lui-même ce qu'il installe, avec les droits de root. Il faut dire ce qu'il télécharge, comment il le vérifie, et quand.

**Nebula a une seule version, `1.x.y`**, pour l'installateur, les rôles, la CLI, le gardien et l'Observatory, portée par un tag git. Le dernier chiffre est une correction sans action ; celui du milieu apporte des nouveautés, dont les migrations se font pendant la mise à jour ; le premier annonce une action humaine ou un changement de système. On saute des versions à l'intérieur d'un même majeur : les migrations sont idempotentes et reprenables. La `1.0.0` est la première version livrée avec la Forge.

**Un tag publie une archive et son attestation de provenance**, produite par l'intégration continue de GitHub, sans clé à garder. Le script d'amorçage et `sudo nebula update` vérifient l'attestation avant d'exécuter quoi que ce soit : elle prouve que l'archive vient de ce dépôt et de ce tag. Les pré-versions (`-rc.n`) suivent le même chemin et ne sont jamais proposées à un serveur en version stable.

**Rien ne se met à jour seul.** Le propriétaire lance `sudo nebula update`, lit les notes de la version, confirme ; la mise à jour applique, migre, puis lance le Checkup. L'Observatory signale seulement qu'une version existe. Une mise à jour automatique donnerait au dépôt public un accès root permanent à chaque serveur.

**Le mainteneur teste par le chemin de l'utilisateur** : une pré-version sur un serveur neuf avant chaque version, et `sudo nebula update --from <archive>` pour une archive locale, sans vérification, avec un avertissement visible. Aucune installation depuis une branche.

## Considered Options

- **Une version par composant** : plus fin, mais il faudrait dire quelles versions vont ensemble, pour des composants qui ne sont jamais installés séparément.
- **Une somme de contrôle seule** : repose sur GitHub et HTTPS, comme l'attestation, sans dire d'où vient l'archive.
- **Une signature par une clé gardée hors ligne** : protège même si le compte GitHub du mainteneur est pris, mais ajoute une étape manuelle à chaque version et une clé à ne jamais perdre. Reportée : pour un seul mainteneur, une clé matérielle sur le compte GitHub apporte presque autant.
- **Installer depuis une branche pour le développement** (`--ref`) : un second chemin, non vérifié, à portée de tout utilisateur.

## Consequences

- **La confiance repose sur le compte GitHub du mainteneur.** Qui le prend peut publier une version attestée. Elle n'atteint un serveur que si son propriétaire lance la mise à jour.
- Un serveur que personne ne met à jour garde ses défauts. Les mises à jour de sécurité du système et celles des outils de la plateforme restent automatiques, comme avant.
- Chaque essai sur un serveur neuf demande une pré-version publiée.
- Une migration doit rester rejouable depuis n'importe quelle version du même majeur, aussi longtemps que ce majeur vit.
