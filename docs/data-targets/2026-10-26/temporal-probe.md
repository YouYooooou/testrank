# Recherche complémentaire de disponibilité temporelle — 26 octobre 2026

**Aucune date de fin CI ni de disponibilité des résultats de classe n'a été récupérée.** Ce rapport consigne six GET publics réellement exécutés entre **16:59:03 et 16:59:10 UTC**. Il a été rédigé à partir de leurs sorties conservées, sans nouvelle interrogation et sans reprendre les douze accès Travis du 24 octobre.

## Échantillon et sources locales

Les correspondances ci-dessous proviennent de `data/processed/ci-metadata.sqlite`, ouverte en lecture seule. Le champ de fin est absent pour les trois builds.

| Build | SHA original complet | Jobs représentés |
|---|---|---|
| 1053608 | `e8f1b0f7334229a4cbf91131e3757f10bb43ce24` | 1053609 |
| 11687985 | `8d3c9780f5ad4d147451b7f2908f8a68feb7fe80` | 11687986 |
| 150456525 | `6c4e2b4fffccaee5b178d44ec1253ddda3f9ae0e` | 150456526, 150456527, 150456528 |

## Six requêtes exécutées

Toutes les heures du tableau sont en UTC, le 26 octobre 2026. Chaque lien est l'URL exacte demandée.

| Source / build | Requête | Départ | Fin | Réponse synthétique |
|---|---|---|---|---|
| GitHub / 1053608 | [Statuts du SHA original](https://api.github.com/repos/adamfisk/LittleProxy/commits/e8f1b0f7334229a4cbf91131e3757f10bb43ce24/statuses?per_page=10) | 16:59:03.831858 | 16:59:05.998493 | HTTP 200, `[]`, sans en-tête de pagination Link |
| Wayback / 1053608 | [Index de l'ancienne URL API](https://archive.org/wayback/available?url=https%3A%2F%2Fapi.travis-ci.org%2Fbuilds%2F1053608&timestamp=20170208) | 16:59:03.837876 | 16:59:10.384666 | HTTP 200, `archived_snapshots: {}` |
| GitHub / 11687985 | [Statuts du SHA original](https://api.github.com/repos/adamfisk/LittleProxy/commits/8d3c9780f5ad4d147451b7f2908f8a68feb7fe80/statuses?per_page=10) | 16:59:03.838887 | 16:59:06.053152 | HTTP 200, `[]`, sans Link |
| Wayback / 11687985 | [Index de l'ancienne URL API](https://archive.org/wayback/available?url=https%3A%2F%2Fapi.travis-ci.org%2Fbuilds%2F11687985&timestamp=20170208) | 16:59:05.998493 | 16:59:07.372241 | HTTP 200, `archived_snapshots: {}` |
| GitHub / 150456525 | [Statuts du SHA original](https://api.github.com/repos/adamfisk/LittleProxy/commits/6c4e2b4fffccaee5b178d44ec1253ddda3f9ae0e/statuses?per_page=10) | 16:59:06.053152 | 16:59:06.748853 | HTTP 200, `[]`, sans Link |
| Wayback / 150456525 | [Index de l'ancienne URL API](https://archive.org/wayback/available?url=https%3A%2F%2Fapi.travis-ci.org%2Fbuilds%2F150456525&timestamp=20170208) | 16:59:06.748853 | 16:59:08.613108 | HTTP 200, `archived_snapshots: {}` |

Les requêtes ont été autorisées hors sandbox : la restriction réseau de celui-ci avait déjà été observée. Elles n'utilisaient aucune authentification. Les bornes étaient trois requêtes simultanées, 15 secondes par opération réseau, dix statuts au maximum par page GitHub et 65 537 octets lus au maximum. Aucun corps n'a été tronqué, aucune pagination n'a été suivie.

Le [JSON associé](temporal-probe.json) conserve les heures précises, les URL, les SHA, les réponses JSON synthétiques, les tailles et les empreintes SHA-256 des corps effectivement reçus.

## Interprétation des résultats

La [documentation GitHub](https://docs.github.com/en/rest/commits/statuses#list-commit-statuses-for-a-reference) permet d'interroger sans authentification les statuts d'une référence publique. Ici, chaque requête sur le SHA original renvoie une liste vide. Cela ne prouve pas qu'aucun statut n'existait autrefois, ni qu'un autre SHA associé au même changement n'en porte pas. Le [format TravisTorrent](https://testroots.github.io/travistorrent-site/page_dataformat/) précise notamment qu'un commit original peut être un commit d'intégration virtuel.

Selon la [documentation Wayback](https://archive.org/help/wayback_api.php), une réponse vide signifie qu'aucune copie accessible n'est proposée pour cette recherche. L'ancre `20170208` est un paramètre demandé, pas une date d'archive retournée. Le sondage n'épuise pas les variantes d'URL, les autres archives ou les autres versions de réponses.

La [page officielle d'accès TravisTorrent](https://testroots.github.io/travistorrent-site/page_access/) annonce l'arrêt de l'accès aux logs bruts le 7 mars 2022. Les [collections MongoDB documentées de GHTorrent](https://github.com/ghtorrent/ghtorrent.org/blob/master/mongo.md) ne listent pas de collection dédiée aux statuts CI, et le [schéma relationnel](https://github.com/ghtorrent/ghtorrent.org/blob/master/relational.md) ne fournit pas ici de correspondance vérifiée vers une fin Travis. Le [dépôt officiel](https://github.com/ghtorrent/ghtorrent.org) annonce aussi l'arrêt de l'accès shell en juillet 2019. Ces constats limitent les pistes établies ; ils ne prouvent pas l'absence universelle d'archives.

## Quatre instants distincts

| Instant | Ce qu'il établit |
|---|---|
| Fin CI explicite | Fin d'une tentative de build ou de job identifiée et vérifiée. Elle n'est calculée ni depuis la durée ni depuis Git. |
| Publication d'un statut GitHub | Publication d'un état CI lié au build, si le statut est retrouvé. Cet événement n'est pas automatiquement la fin CI. |
| Disponibilité des résultats de classe | Disponibilité démontrée des observations de chaque classe, avec les identités et versions correspondantes. Un statut de build terminal ne suffit pas seul. |
| Capture locale | Moment où le pipeline local possède les observations. Il ne justifie leur utilisation que pour des décisions ultérieures à cette capture. |

Aucune de ces preuves historiques manquantes n'est remplacée par une date de capture récente. `historical_available_at` reste inchangé ; la capture locale ne permet pas de rejouer artificiellement les décisions de 2012–2016.

Ce sondage a seulement créé les deux fichiers `temporal-probe.*` ; il n'a importé aucune date. Les [rapports du 24 octobre](../../data-normalization/ci-end-probe.md) et les anciennes bases sont préservés. Les modifications du programme de préparation, du README et du journal appartiennent au travail de restauration et sont décrites dans le [bilan de cette étape](verification.md).
