# Récupération des métadonnées CI

Les mêmes identifiants de job relient les résultats RTPTorrent aux métadonnées TravisTorrent. Le nom du projet doit également correspondre. Les conflits sont conservés en quarantaine.

Nombre de sources rapprochées : **2**. Les valeurs contradictoires sont signalées, sans choisir silencieusement une version.

Jobs inventoriés : **110126**. Avec build utilisable : **66447**, contre **6198** couverts initialement par untreated.

Avec date de début renseignée : **66447**. Avec date de fin explicite : **0**. Conflits : **0**.

| Projet | Jobs | Avant : baseline | Après : build sans conflit | Début renseigné | Fin explicite | Avec commit | Conflits | Builds réussis | Builds échoués |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CloudifySource@cloudify | 5206 | 496 | 4974 | 4974 | 0 | 4974 | 0 | 4271 | 669 |
| DSpace@DSpace | 3338 | 82 | 1949 | 1949 | 0 | 1949 | 0 | 1809 | 139 |
| Graylog2@graylog2-server | 10622 | 247 | 8387 | 8387 | 0 | 8387 | 0 | 4650 | 247 |
| SonarSource@sonarqube | 53307 | 620 | 20986 | 20986 | 0 | 20986 | 0 | 3410 | 695 |
| adamfisk@LittleProxy | 581 | 62 | 431 | 431 | 0 | 431 | 0 | 205 | 64 |
| apache@sling | 8552 | 812 | 8098 | 8098 | 0 | 8098 | 0 | 0 | 3149 |
| brettwooldridge@HikariCP | 1662 | 125 | 1577 | 1577 | 0 | 1577 | 0 | 1445 | 107 |
| deeplearning4j@deeplearning4j | 1038 | 566 | 982 | 982 | 0 | 982 | 0 | 130 | 669 |
| doanduyhai@Achilles | 997 | 27 | 773 | 773 | 0 | 773 | 0 | 617 | 19 |
| dynjs@dynjs | 1020 | 41 | 935 | 935 | 0 | 935 | 0 | 346 | 26 |
| eclipse@jetty.project | 383 | 327 | 381 | 381 | 0 | 381 | 0 | 7 | 156 |
| facebook@buck | 1148 | 341 | 855 | 855 | 0 | 855 | 0 | 509 | 340 |
| jOOQ@jOOQ | 3245 | 523 | 3166 | 3166 | 0 | 3166 | 0 | 1164 | 89 |
| jcabi@jcabi-github | 3241 | 337 | 2310 | 2310 | 0 | 2310 | 0 | 494 | 241 |
| jsprit@jsprit | 1089 | 51 | 1061 | 1061 | 0 | 1061 | 0 | 248 | 15 |
| julianhyde@optiq | 1808 | 70 | 1306 | 1306 | 0 | 1306 | 0 | 397 | 38 |
| l0rdn1kk0n@wicket-bootstrap | 1110 | 342 | 907 | 907 | 0 | 907 | 0 | 565 | 342 |
| neuland@jade4j | 932 | 96 | 931 | 931 | 0 | 931 | 0 | 297 | 21 |
| square@okhttp | 9772 | 779 | 5497 | 5497 | 0 | 5497 | 0 | 2131 | 662 |
| thinkaurelius@titan | 1075 | 254 | 941 | 941 | 0 | 941 | 0 | 101 | 135 |

## Sources vérifiées

- `travistorrent_8_2_2017.csv.gz` ; SHA-256 : `cde855a0d9573b11b1d5f4a0e0b3805cca13db00eabd9441cba410087ad32c69`.
- `final-2017-01-25.csv.gz` ; SHA-256 : `d04ad99ddfb2220ca8d7e7fdae63820a853d2b4a022705d46550691471fee0dc`.

## Peut-on entraîner sans fuite temporelle ?

**0 jobs** possèdent les dates de début et fin explicites, un build et aucune contradiction. Ce contrôle porte uniquement sur les métadonnées ; la validation des labels, les doublons et le découpage restent à réaliser.

Champ de début lu : `gh_build_started_at`. Champ de fin lu : `absent`.

Le champ `gh_build_started_at` est alimenté par `build[:started_at]` dans le code de l'extracteur officiel TravisTorrent : c'est le début du build. Il ne suffit pas à établir quand les résultats sont devenus disponibles.

Les relations job/commit multiples sont conservées dans SQLite, avec leur source. Le commit original de CI reste distinct de la liste des commits inclus dans le build.

## Limites

- L'inventaire des jobs ne valide pas les résultats de tests : les lignes invalides restent à exclure lors de la normalisation.
- Une date de commit n'est jamais utilisée comme date de CI. La durée ne sert jamais à inventer une date de fin.
- Les jobs en conflit restent en quarantaine. Les correspondances observées restent consultables avec leurs motifs.
- Les dates de fin explicites manquantes empêchent de certifier la disponibilité passée des résultats.
- Le statut passed/failed de TravisTorrent est un statut de build, distinct du label d'une classe de test.

Les statuts de builds peuvent inclure des erreurs d'infrastructure et des annulations. Ils ne remplacent pas les labels issus des résultats de tests.

Sources : [snapshot exact archivé](https://archive.org/details/travistorrent_8_2_2017.csv), [autre archive TravisTorrent](https://figshare.com/articles/dataset/TravisTorrent/19314170), [format officiel](https://testroots.github.io/travistorrent-site/page_dataformat/), [extracteur officiel](https://github.com/TestRoots/travistorrent-tools/blob/master/lib/ghtorrent_extractor/ghtorrent_extractor.rb), [article RTPTorrent](https://www.mattis.berlin/files/2020-preprint-mattis-rtptorrent-msr20.pdf).
