# Le serveur ne conserve jamais la clé privée d'un Device

La règle 8 disait que les clés privées WireGuard des Devices ne quittent jamais les Devices : chaque Device générait sa paire dans son application, le propriétaire collait la clé publique dans l'assistant, puis complétait à la main le bloc `[Peer]` de son tunnel. C'est l'étape la plus pénible de l'installation, surtout sur un téléphone, et la Forge doit rester simple (ADR 0038).

**La Forge génère la paire d'un Device en mémoire, l'affiche une fois, et ne garde que la clé publique.** Le téléphone reçoit un QR code, l'ordinateur un fichier de configuration complet. La clé privée n'est jamais écrite sur disque, dans un journal ni dans l'état de reprise de l'assistant, qui efface l'écran après confirmation. La règle 8 devient : « le serveur ne conserve jamais la clé privée d'un Device ».

Nous l'acceptons parce que la clé privée d'un Device ne donne que l'entrée dans le réseau WireGuard de ce serveur. Derrière, il reste la clé SSH, le mot de passe de l'Observatory et celui de code-server. Qui est déjà root sur le serveur au moment de la génération n'y gagne rien : il a déjà plus.

Coller une clé publique générée sur le Device reste possible : la clé privée ne passe alors jamais par le serveur.

## Considered Options

- **Garder la règle telle quelle** : plus stricte, mais elle protège contre un attaquant qui n'a rien à gagner, au prix de l'étape la plus pénible.
- **Générer la paire sur le serveur et la garder**, pour la réafficher plus tard : une lecture du serveur ou d'une sauvegarde livrerait l'entrée du réseau privé. Écarté.

## Consequences

- Les risques réels sont hors du serveur : l'historique du terminal, une capture d'écran, un regard par-dessus l'épaule. L'affichage unique et l'effacement de l'écran les réduisent sans les supprimer.
- Une configuration perdue ne se réaffiche pas : le Device est retiré, puis ajouté de nouveau avec une nouvelle paire.
- Un Device se retire en une commande, ce qui borne les dégâts d'une clé vue par un tiers.
- Quand l'Observatory ajoutera des Devices, la paire devra être générée dans le navigateur, le serveur ne recevant que la clé publique.
