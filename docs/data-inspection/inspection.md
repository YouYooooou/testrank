# Inspection locale de RTPTorrent

Projets inspectés : 20 / 20 détectés.

Lignes brutes : 23112540. Lignes invalides exclues : 17.

Une exécution de classe est en échec si `failures > 0` ou `errors > 0`. Les méthodes ignorées ne sont pas des échecs. Les taux sont calculés sur les lignes valides.

## Résultats par projet

| Projet | Exécutions valides | Classes distinctes | Jobs | Jobs en échec | Taux de classes en échec | Builds mappés | Builds en échec | Lignes invalides |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CloudifySource@cloudify | 295132 | 118 | 5206 | 563 | 0.24 % | 496 | 496 | 9 |
| DSpace@DSpace | 210091 | 106 | 3338 | 223 | 1.79 % | 82 | 82 | 0 |
| Graylog2@graylog2-server | 1373749 | 324 | 10622 | 263 | 0.03 % | 165 | 165 | 0 |
| SonarSource@sonarqube | 17134772 | 3365 | 53307 | 3138 | 0.06 % | 489 | 489 | 1 |
| adamfisk@LittleProxy | 15799 | 52 | 581 | 77 | 1.18 % | 62 | 62 | 0 |
| apache@sling | 1555645 | 673 | 8552 | 4815 | 0.49 % | 812 | 812 | 0 |
| brettwooldridge@HikariCP | 46995 | 23 | 1662 | 132 | 0.89 % | 125 | 125 | 0 |
| deeplearning4j@deeplearning4j | 15511 | 174 | 1038 | 587 | 6.01 % | 566 | 566 | 0 |
| doanduyhai@Achilles | 177366 | 636 | 997 | 70 | 0.44 % | 23 | 23 | 0 |
| dynjs@dynjs | 74741 | 85 | 1020 | 55 | 0.68 % | 25 | 25 | 0 |
| eclipse@jetty.project | 64113 | 787 | 383 | 329 | 0.65 % | 174 | 174 | 0 |
| facebook@buck | 783990 | 894 | 1148 | 479 | 0.29 % | 341 | 341 | 0 |
| jOOQ@jOOQ | 83374 | 51 | 3245 | 534 | 0.70 % | 403 | 403 | 0 |
| jcabi@jcabi-github | 555139 | 201 | 3241 | 470 | 0.20 % | 205 | 205 | 0 |
| jsprit@jsprit | 94253 | 110 | 1089 | 59 | 0.14 % | 14 | 14 | 0 |
| julianhyde@optiq | 79843 | 64 | 1808 | 132 | 0.22 % | 38 | 38 | 0 |
| l0rdn1kk0n@wicket-bootstrap | 51169 | 97 | 1110 | 414 | 21.22 % | 342 | 342 | 0 |
| neuland@jade4j | 35887 | 46 | 932 | 96 | 3.69 % | 59 | 59 | 0 |
| square@okhttp | 414963 | 292 | 9772 | 1947 | 0.65 % | 749 | 749 | 0 |
| thinkaurelius@titan | 49991 | 121 | 1075 | 295 | 1.36 % | 157 | 156 | 7 |

## Couverture des correspondances

Les dénominateurs sont les jobs présents dans les lignes brutes valides. Les nombres de builds excluent les jobs associés à plusieurs builds.

| Projet | Jobs avec build | Jobs avec commit | Jobs avec plusieurs commits |
|---|---:|---:|---:|
| CloudifySource@cloudify | 496/5206 | 4973/5206 | 467 |
| DSpace@DSpace | 82/3338 | 1929/3338 | 234 |
| Graylog2@graylog2-server | 247/10622 | 8384/10622 | 1186 |
| SonarSource@sonarqube | 620/53307 | 20986/53307 | 5977 |
| adamfisk@LittleProxy | 62/581 | 431/581 | 51 |
| apache@sling | 812/8552 | 1403/8552 | 93 |
| brettwooldridge@HikariCP | 125/1662 | 1577/1662 | 116 |
| deeplearning4j@deeplearning4j | 566/1038 | 982/1038 | 66 |
| doanduyhai@Achilles | 27/997 | 773/997 | 162 |
| dynjs@dynjs | 41/1020 | 935/1020 | 145 |
| eclipse@jetty.project | 327/383 | 381/383 | 68 |
| facebook@buck | 341/1148 | 855/1148 | 231 |
| jOOQ@jOOQ | 523/3245 | 3166/3245 | 259 |
| jcabi@jcabi-github | 337/3241 | 2310/3241 | 331 |
| jsprit@jsprit | 51/1089 | 1061/1089 | 141 |
| julianhyde@optiq | 70/1808 | 1306/1808 | 207 |
| l0rdn1kk0n@wicket-bootstrap | 342/1110 | 907/1110 | 138 |
| neuland@jade4j | 96/932 | 931/932 | 39 |
| square@okhttp | 779/9772 | 5497/9772 | 115 |
| thinkaurelius@titan | 254/1075 | 941/1075 | 198 |

**Point de vigilance :** pour 19 projet(s), tous les builds identifiés via `untreated` ont un échec. Cette correspondance peut couvrir un sous-ensemble très différent de l'historique complet. Ne pas constituer le jeu d'entraînement uniquement à partir des jobs couverts par cette table sans examiner ce biais de couverture.

## Candidats à examiner

Ordre par nombre de builds mappés avec échec, limité à cinq projets. Ce classement sert à explorer le volume disponible ; il ne valide ni la qualité des données, ni leur chronologie, ni leur compatibilité Maven.

- `apache@sling` : 812 builds avec échec.
- `square@okhttp` : 749 builds avec échec.
- `deeplearning4j@deeplearning4j` : 566 builds avec échec.
- `CloudifySource@cloudify` : 496 builds avec échec.
- `SonarSource@sonarqube` : 489 builds avec échec.

## Limites et points à résoudre

- No build start/end timestamps were verified. CSV row order and numeric IDs do not establish a leakage-free temporal split.
- Keep all jobs from the same build together; use only results available before the next prediction.
- Statistics count valid raw rows as class executions. Duplicate (job, test) rows and duplicate positions have not been checked.
- Maven compatibility, multi-module scope and dataset license have not been verified by this script.
- The optimal-* baselines use known outcomes and must never become model features.

### CloudifySource@cloudify

- Invalid result rows were excluded from statistics; inspect the examples.
- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### DSpace@DSpace

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### Graylog2@graylog2-server

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### SonarSource@sonarqube

- Invalid result rows were excluded from statistics; inspect the examples.
- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### adamfisk@LittleProxy

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### apache@sling

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### brettwooldridge@HikariCP

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### deeplearning4j@deeplearning4j

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### doanduyhai@Achilles

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### dynjs@dynjs

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### eclipse@jetty.project

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### facebook@buck

- Some valid raw jobs have no build mapping.
- Some test names start with //; verify compatibility with Java/Maven.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### jOOQ@jOOQ

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### jcabi@jcabi-github

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### jsprit@jsprit

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### julianhyde@optiq

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### l0rdn1kk0n@wicket-bootstrap

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### neuland@jade4j

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### square@okhttp

- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

### thinkaurelius@titan

- Invalid result rows were excluded from statistics; inspect the examples.
- Some valid raw jobs have no build mapping.
- Some executions have zero duration; assess timing quality before evaluating time savings.
- Some valid raw jobs have no commit mapping.
- Some jobs map to several commits; the complete relationship must be preserved.

Les durées cumulées décrivent le travail total des tests, pas la durée murale de CI : des jobs peuvent s'exécuter en parallèle. Les détails et les exemples de lignes invalides figurent dans `inspection.json`.
