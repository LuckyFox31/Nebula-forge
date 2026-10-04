# Un token Cloudflare d'écriture d'Access est sur le serveur, pour que l'Observatory gère les Guests

Le propriétaire veut inviter des Guests depuis l'Observatory, donc depuis le téléphone, sans passer par le Mac. Chaque Guest reçoit l'accès aux Previews de certains Protos, pour une durée choisie, avec le MFA si le Proto l'exige. Pour cela, le serveur crée et modifie lui-même des applications et des politiques Access. Il lui faut un token `Access: Apps and Policies Write`, avec la permission de révoquer les sessions et les sièges. Cloudflare ne propose ce token qu'au niveau du **compte** : aucune permission Access ne se limite à une application ou à une politique. C'est l'élargissement annoncé par l'ADR 0004, accepté en connaissance de cause. Ce secret est rangé dans le Vault et lisible par `dev` (ADR 0003).

## Considered Options

- Liste des Guests dans l'inventaire, appliquée par `cloudflare.yml` depuis le Mac : aucun nouveau secret, mais pas d'invitation depuis le téléphone, et l'expiration exigerait de relancer Ansible.
- Liste d'emails Zero Trust (`email_list`) : elle demande probablement `Zero Trust Write`, encore plus large.
- Groupe Access : la référence API exige `Access: Organizations, Identity Providers, and Groups Write`, qui touche aussi aux méthodes de connexion.

## Consequences

- Qui obtient ce token (le serveur compromis, ou une session Claude ou un Pulsar détourné par un prompt injecté, puisque tous tournent sous `dev`) peut ouvrir toutes les Previews à n'importe quelle adresse, retirer Access du wildcard et modifier toute autre application Access du compte. Nous le recommandons donc d'avoir un compte Cloudflare réservé à Nebula. `verify.yml` contrôle que l'application wildcard et la politique du propriétaire sont intactes, et `cloudflare.yml` les remet en état.
- L'Observatory ne touche jamais à la politique du propriétaire ni à l'application wildcard. Il ne gère que des objets à son nom : une application par Proto partagé, qui regroupe ses Previews et porte la politique du propriétaire et celle des Guests de ce Proto.
- La source de vérité est un fichier d'état sur le serveur, sauvegardé par restic. Une seule synchronisation idempotente parle à Cloudflare : après chaque action de l'Observatory, après chaque `expose`/`unexpose`, et sur un timer. La CLI `nebula` n'appelle jamais Cloudflare.
- Cloudflare ne connaît pas d'expiration par email. À l'échéance ou au retrait d'un Guest, la synchronisation le retire des politiques, révoque ses sessions et le retire de l'organisation Zero Trust, pour libérer son siège (50 sur le plan gratuit). Un échec de synchronisation déclenche une alerte ntfy.sh.
- Le token est créé à la main dans le tableau de bord, pendant `scripts/wizard-cloudflare.sh`, et rangé dans `vault_cloudflare_access_token`.
