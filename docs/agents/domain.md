# Documentation du domaine

Comment les compétences d'ingénierie doivent exploiter la documentation du domaine de ce dépôt lorsqu'elles explorent le code.

## À lire avant d'explorer

- **`CONTEXT.md`** à la racine du dépôt, ou
- **`CONTEXT-MAP.md`** à la racine s'il existe : il pointe vers un `CONTEXT.md` par contexte. Lisez chacun de ceux qui concernent le sujet.
- **`docs/adr/`** : lisez les ADR qui touchent la zone sur laquelle vous allez travailler. Dans les dépôts multi-contextes, consultez aussi `src/<contexte>/docs/adr/` pour les décisions propres à un contexte.

Si l'un de ces fichiers n'existe pas, **continuez sans le signaler**. Ne relevez pas leur absence et ne proposez pas de les créer d'avance. La compétence `/domain-modeling` (accessible via `/grill-with-docs` et `/improve-codebase-architecture`) les crée au fur et à mesure, quand des termes ou des décisions sont effectivement tranchés.

## Structure des fichiers

Dépôt à contexte unique (la plupart des dépôts) :

```
/
├── CONTEXT.md
├── docs/adr/
│   ├── 0001-event-sourced-orders.md
│   └── 0002-postgres-for-write-model.md
└── src/
```

Dépôt multi-contextes (présence de `CONTEXT-MAP.md` à la racine) :

```
/
├── CONTEXT-MAP.md
├── docs/adr/                          ← décisions à l'échelle du système
└── src/
    ├── ordering/
    │   ├── CONTEXT.md
    │   └── docs/adr/                  ← décisions propres au contexte
    └── billing/
        ├── CONTEXT.md
        └── docs/adr/
```

## Utiliser le vocabulaire du glossaire

Quand votre production nomme un concept du domaine (dans un titre de ticket, une proposition de refactorisation, une hypothèse, un nom de test), employez le terme tel qu'il est défini dans `CONTEXT.md`. Ne glissez pas vers des synonymes que le glossaire écarte explicitement.

Si le concept dont vous avez besoin n'est pas encore dans le glossaire, c'est un signal : soit vous inventez un vocabulaire que le projet n'utilise pas (reconsidérez), soit il y a un vrai manque (notez-le pour `/domain-modeling`).

## Signaler les conflits avec les ADR

Si votre production contredit un ADR existant, signalez-le explicitement plutôt que de passer outre en silence :

> _Contredit l'ADR-0007 (commandes en event sourcing), mais mérite d'être rouvert parce que…_
