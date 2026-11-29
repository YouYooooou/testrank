# Audit de qualité de RTPTorrent

Exécution UTC : `2026-10-24T17:15:03.665157+00:00`. Projets audités : 20/20.

**23,112,540 lignes lues**, dont **23,112,523 valides** et **17 invalides**.

Le label classe vaut échec si `failures > 0` ou `errors > 0`. Les groupes sont calculés uniquement sur les lignes valides. Les données brutes sont ouvertes en lecture seule et aucune observation n'est supprimée ou fusionnée.

## Répétitions et positions

Les copies identiques comparent les huit valeurs textuelles CSV. Les répétitions de classe regroupent `(job, classe)` ; les collisions regroupent `(job, index)` et exigent plusieurs classes différentes. Les trois colonnes de labels portent uniquement sur les couples répétés.

| Projet | Lignes valides | Invalides | Couples répétés | Copies excédentaires identiques | Répétés sans échec | Répétés en échec | Labels opposés | Collisions de positions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CloudifySource@cloudify | 295132 | 9 | 9313 | 0 | 9313 | 0 | 0 | 0 |
| DSpace@DSpace | 210091 | 0 | 1613 | 0 | 1580 | 28 | 5 | 0 |
| Graylog2@graylog2-server | 1373749 | 0 | 452308 | 0 | 452234 | 1 | 73 | 0 |
| SonarSource@sonarqube | 17134772 | 1 | 19160 | 0 | 18959 | 0 | 201 | 0 |
| adamfisk@LittleProxy | 15799 | 0 | 27 | 0 | 27 | 0 | 0 | 0 |
| apache@sling | 1555645 | 0 | 22341 | 0 | 22303 | 23 | 15 | 0 |
| brettwooldridge@HikariCP | 46995 | 0 | 16251 | 0 | 16130 | 58 | 63 | 0 |
| deeplearning4j@deeplearning4j | 15511 | 0 | 2 | 0 | 0 | 0 | 2 | 0 |
| doanduyhai@Achilles | 177366 | 0 | 7370 | 0 | 6988 | 1 | 381 | 0 |
| dynjs@dynjs | 74741 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| eclipse@jetty.project | 64113 | 0 | 1312 | 0 | 1281 | 0 | 31 | 0 |
| facebook@buck | 783990 | 0 | 2860 | 0 | 2841 | 19 | 0 | 0 |
| jOOQ@jOOQ | 83374 | 0 | 1067 | 0 | 1058 | 0 | 9 | 0 |
| jcabi@jcabi-github | 555139 | 0 | 2818 | 0 | 2599 | 149 | 70 | 0 |
| jsprit@jsprit | 94253 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| julianhyde@optiq | 79843 | 0 | 239 | 0 | 236 | 3 | 0 | 0 |
| l0rdn1kk0n@wicket-bootstrap | 51169 | 0 | 2941 | 0 | 2941 | 0 | 0 | 0 |
| neuland@jade4j | 35887 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| square@okhttp | 414963 | 0 | 2319 | 0 | 2283 | 36 | 0 | 0 |
| thinkaurelius@titan | 49991 | 7 | 4568 | 0 | 4548 | 2 | 18 | 0 |

## Volume et mesures à examiner

Les noms courts peuvent désigner une classe dans le package par défaut ; les noms atypiques relèvent d'une heuristique ASCII, pas d'une vérification du code Java. Les durées nulles limitent l'interprétation des métriques de temps.

| Projet | Jobs | Jobs avec échec | Noms distincts | Exécutions avec échec | Durées nulles | Lignes à nom atypique | Lignes à nom court | Méthodes count=0 | Tout ignoré |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| CloudifySource@cloudify | 5206 | 563 | 118 | 701 | 11989 | 0 | 3205 | 0 | 16665 |
| DSpace@DSpace | 3338 | 223 | 106 | 3762 | 936 | 0 | 0 | 0 | 0 |
| Graylog2@graylog2-server | 10622 | 263 | 324 | 431 | 18986 | 4 | 23342 | 0 | 20098 |
| SonarSource@sonarqube | 53307 | 3138 | 3365 | 10968 | 1317327 | 0 | 5974 | 0 | 25116 |
| adamfisk@LittleProxy | 581 | 77 | 52 | 187 | 806 | 0 | 10 | 0 | 1025 |
| apache@sling | 8552 | 4815 | 673 | 7686 | 31622 | 0 | 4736 | 0 | 11113 |
| brettwooldridge@HikariCP | 1662 | 132 | 23 | 417 | 2146 | 0 | 0 | 0 | 0 |
| deeplearning4j@deeplearning4j | 1038 | 587 | 174 | 932 | 1705 | 0 | 4 | 0 | 808 |
| doanduyhai@Achilles | 997 | 70 | 636 | 774 | 9178 | 0 | 0 | 0 | 54 |
| dynjs@dynjs | 1020 | 55 | 85 | 510 | 3586 | 0 | 0 | 0 | 2035 |
| eclipse@jetty.project | 383 | 329 | 787 | 417 | 568 | 0 | 103 | 0 | 3193 |
| facebook@buck | 1148 | 479 | 894 | 2293 | 620502 | 7769 | 1671 | 6663 | 21925 |
| jOOQ@jOOQ | 3245 | 534 | 51 | 584 | 6472 | 0 | 996 | 0 | 1752 |
| jcabi@jcabi-github | 3241 | 470 | 201 | 1110 | 58986 | 0 | 0 | 0 | 107404 |
| jsprit@jsprit | 1089 | 59 | 110 | 135 | 9408 | 0 | 0 | 0 | 488 |
| julianhyde@optiq | 1808 | 132 | 64 | 179 | 1849 | 0 | 0 | 0 | 1549 |
| l0rdn1kk0n@wicket-bootstrap | 1110 | 414 | 97 | 10860 | 588 | 0 | 0 | 0 | 774 |
| neuland@jade4j | 932 | 96 | 46 | 1323 | 11375 | 0 | 0 | 0 | 4965 |
| square@okhttp | 9772 | 1947 | 292 | 2706 | 35540 | 0 | 0 | 0 | 10393 |
| thinkaurelius@titan | 1075 | 295 | 121 | 678 | 1822 | 0 | 0 | 0 | 0 |

## Couverture des métadonnées CI

Les couvertures distinguent les jobs ayant au moins une classe en échec de ceux sans échec observé. Les correspondances en conflit sont exclues. Les builds avec échec de test sont déduits des classes observées, pas du statut global CI.

| Projet | Jobs avec build | Couverture totale | Couverture jobs avec échec | Couverture jobs sans échec | Avec commit | Builds avec échec de test | Fin explicite |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| CloudifySource@cloudify | 4974 | 95.54 % | 88.10 % | 96.45 % | 4974 | 496 | 0 |
| DSpace@DSpace | 1949 | 58.39 % | 36.77 % | 59.94 % | 1949 | 82 | 0 |
| Graylog2@graylog2-server | 8387 | 78.96 % | 93.92 % | 78.58 % | 8387 | 165 | 0 |
| SonarSource@sonarqube | 20986 | 39.37 % | 19.76 % | 40.59 % | 20986 | 489 | 0 |
| adamfisk@LittleProxy | 431 | 74.18 % | 80.52 % | 73.21 % | 431 | 62 | 0 |
| apache@sling | 8098 | 94.69 % | 95.49 % | 93.66 % | 8098 | 3563 | 0 |
| brettwooldridge@HikariCP | 1577 | 94.89 % | 94.70 % | 94.90 % | 1577 | 125 | 0 |
| deeplearning4j@deeplearning4j | 982 | 94.61 % | 96.42 % | 92.24 % | 982 | 566 | 0 |
| doanduyhai@Achilles | 773 | 77.53 % | 38.57 % | 80.47 % | 773 | 23 | 0 |
| dynjs@dynjs | 935 | 91.67 % | 74.55 % | 92.64 % | 935 | 25 | 0 |
| eclipse@jetty.project | 381 | 99.48 % | 99.39 % | 100.00 % | 381 | 174 | 0 |
| facebook@buck | 855 | 74.48 % | 71.19 % | 76.83 % | 855 | 341 | 0 |
| jOOQ@jOOQ | 3166 | 97.57 % | 97.94 % | 97.49 % | 3166 | 403 | 0 |
| jcabi@jcabi-github | 2310 | 71.27 % | 71.70 % | 71.20 % | 2310 | 205 | 0 |
| jsprit@jsprit | 1061 | 97.43 % | 86.44 % | 98.06 % | 1061 | 14 | 0 |
| julianhyde@optiq | 1306 | 72.23 % | 53.03 % | 73.75 % | 1306 | 38 | 0 |
| l0rdn1kk0n@wicket-bootstrap | 907 | 81.71 % | 82.61 % | 81.18 % | 907 | 342 | 0 |
| neuland@jade4j | 931 | 99.89 % | 100.00 % | 99.88 % | 931 | 59 | 0 |
| square@okhttp | 5497 | 56.25 % | 40.01 % | 60.29 % | 5497 | 749 | 0 |
| thinkaurelius@titan | 941 | 87.53 % | 85.76 % | 88.21 % | 941 | 156 | 0 |

## Choisir les projets et préparer la suite

Comparer le volume d'échecs, les répétitions, les labels opposés, les noms à examiner, les durées nulles et la couverture CI avant d'établir une liste de trois à cinq projets. Le rapport ne certifie pas le périmètre Maven ou mono-module.

Jobs avec build, début et fin explicites cohérents : **0**. Ce compteur ne constitue pas un jeu d'entraînement ni un découpage temporel. Les dates de fin manquantes doivent encore être traitées.

## Exemples et limites

Les exemples sont limités à cinq par catégorie et projet. Le JSON contient aussi les empreintes SHA-256 des CSV, les raisons d'invalidité, les noms à examiner et les tailles des partitions. L'ordre des exemples dépend du partitionnement.

### CloudifySource@cloudify

- Lignes invalides : `{"invalid_duration": 9}`.
- Noms courts, exemples : `["ManagementSpacePUTest"]`.
- `invalid_rows` : `[{"line": 17511, "reason": "invalid_duration"}, {"line": 32808, "reason": "invalid_duration"}]`.
- `repeated_classes` : `[{"job": "16546304", "test": "org.cloudifysource.dsl.ProcessingUnitClosureDuplicationTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [28533, 28631]}, {"job": "16546304", "test": "org.cloudifysource.dsl.download.ResourceDownloaderTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [28534, 28632]}]`.

### DSpace@DSpace

- `repeated_classes` : `[{"job": "32347520", "test": "org.dspace.utils.servicemanager.ProviderHolderTest", "rows": 3, "distinct_signatures": 3, "label_conflict": false, "lines": [138588, 138641, 138694]}, {"job": "32347520", "test": "org.dspace.utils.servicemanager.ProviderStackTest", "rows": 3, "distinct_signatures": 3, "label_conflict": false, "lines": [138589, 138642, 138695]}]`.
- `label_conflicts` : `[{"job": "43720618", "test": "org.dspace.content.MetadataSchemaTest", "lines": [28330, 28383]}, {"job": "32334398", "test": "org.dspace.identifier.DOIIdentifierProviderTest", "lines": [205188, 205241]}]`.

### Graylog2@graylog2-server

- Noms atypiques, exemples : `["org.Running org.graylog2.inputs.extractors.JsonExtractorTest", "org.graylog2.alarmcallbacks.AlarmCallbackFactoryTestTests run: 2, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 18.132 sec - in org.graylog2.indexer.ranges.EsIndexRangeTest", "org.graylog2.shared.security.tls.PemKeyStoreTestTests run: 10, Failures: 0, Errors: 0, Skipped: 0, Time elapsed: 6.151 sec - in org.graylog2.shared.security.tls.SelfSignedCertificateTest", "org.graylogRunning org.graylog2.plugin.inputs.IOStateTest"]`.
- Noms courts, exemples : `["TestSuite"]`.
- `repeated_classes` : `[{"job": "95532416", "test": "org.graylog2.plugin.configuration.fields.DropdownFieldTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [8080, 8223]}, {"job": "95532416", "test": "org.graylog2.plugin.configuration.fields.TextFieldTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [8081, 8220]}]`.
- `label_conflicts` : `[{"job": "19504260", "test": "TestSuite", "lines": [965940, 965941]}, {"job": "19504261", "test": "TestSuite", "lines": [365763, 365764]}]`.

### SonarSource@sonarqube

- Lignes invalides : `{"invalid_duration": 1}`.
- Noms courts, exemples : `["HelloTest", "org"]`.
- `invalid_rows` : `[{"line": 2104787, "reason": "invalid_duration"}]`.
- `repeated_classes` : `[{"job": "95402624", "test": "org.sonar.tests.AppTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [166855, 166856]}, {"job": "98484224", "test": "org.sonar.tests.AppTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [615199, 615200]}]`.
- `label_conflicts` : `[{"job": "78404912", "test": "org.sonar.db.purge.PurgeDaoTest", "lines": [9640317, 9640420]}, {"job": "78404912", "test": "org.sonar.db.component.ResourceDaoTest", "lines": [9640318, 9640411]}]`.

### adamfisk@LittleProxy

- Noms courts, exemples : `["proxy"]`.
- `repeated_classes` : `[{"job": "122135458", "test": "org.littleshoot.proxy.HttpStreamingFilterTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [3217, 3219]}, {"job": "122135458", "test": "org.littleshoot.proxy.MitmWithEncryptedUDTChainedProxyTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [3218, 3220]}]`.

### apache@sling

- Noms courts, exemples : `["LaunchpadReadyIT", "MultipleOsgiConsoleTest", "checkRuleWithMoreThanOneTest", "on", "testSomeConsolePaths"]`.
- `repeated_classes` : `[{"job": "30577920", "test": "testSomeConsolePaths", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [34328, 34329]}, {"job": "30577920", "test": "checkRuleWithMoreThanOneTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [34330, 34331]}]`.
- `label_conflicts` : `[{"job": "61043585", "test": "org.apache.sling.jcr.repository.it.OakRepositoryIT", "lines": [689371, 689372]}, {"job": "57005314", "test": "org.apache.sling.jcr.repository.it.OakRepositoryIT", "lines": [30303, 30304]}]`.

### brettwooldridge@HikariCP

- `repeated_classes` : `[{"job": "67352832", "test": "com.zaxxer.hikari.TestValidation", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [1300, 1320]}, {"job": "67352832", "test": "com.zaxxer.hikari.StatementTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [1301, 1321]}]`.
- `label_conflicts` : `[{"job": "42311939", "test": "com.zaxxer.hikari.StatementTest", "lines": [26434, 26454]}, {"job": "43323140", "test": "com.zaxxer.hikari.StatementTest", "lines": [11126, 11146]}]`.

### deeplearning4j@deeplearning4j

- Noms courts, exemples : `["change"]`.
- `repeated_classes` : `[{"job": "45121523", "test": "change", "rows": 2, "distinct_signatures": 2, "label_conflict": true, "lines": [5339, 5340]}, {"job": "45122036", "test": "change", "rows": 2, "distinct_signatures": 2, "label_conflict": true, "lines": [11443, 11444]}]`.
- `label_conflicts` : `[{"job": "45121523", "test": "change", "lines": [5339, 5340]}, {"job": "45122036", "test": "change", "lines": [11443, 11444]}]`.

### doanduyhai@Achilles

- `repeated_classes` : `[{"job": "10594433", "test": "info.archinnov.achilles.test.integration.tests.ClusteredEntityWithObjectPropertyIT", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [124915, 124986]}, {"job": "10594433", "test": "info.archinnov.achilles.test.integration.tests.UnwrapIT", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [124916, 124987]}]`.
- `label_conflicts` : `[{"job": "12343824", "test": "info.archinnov.achilles.test.integration.tests.ClusteredEntityWithCompositePartitionKeyIT", "lines": [96012, 96081]}, {"job": "12343824", "test": "info.archinnov.achilles.test.integration.tests.BatchModeIT", "lines": [96013, 96082]}]`.

### eclipse@jetty.project

- Noms courts, exemples : `["change"]`.
- `repeated_classes` : `[{"job": "6843776", "test": "org.eclipse.jetty.client.HttpClientLoadTest.testIterative", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [39010, 39011]}, {"job": "6843776", "test": "org.eclipse.jetty.client.HttpCookieTest.test_CookieIsSent", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [39013, 39016]}]`.
- `label_conflicts` : `[{"job": "6784655", "test": "org.eclipse.jetty.spdy.server.proxy.ProxyHTTPToSPDYTest.testClosingClientDoesNotCloseServer", "lines": [11018, 11026]}, {"job": "6784655", "test": "org.eclipse.jetty.spdy.server.proxy.ProxyHTTPToSPDYTest.testGETThenNoContentFromTwoClients", "lines": [11019, 11027]}]`.

### facebook@buck

- Noms atypiques, exemples : `["//:FailingSuiteTest", "//:spinning", "//:test-failure", "//:test-panic", "//:test-spinning"]`.
- Noms courts, exemples : `["MockTest", "SimpleTest"]`.
- `repeated_classes` : `[{"job": "107863554", "test": "//py/buck/zip:test", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [428407, 428489]}, {"job": "107863554", "test": "//src/com/facebook/buck/apple:fixuuid_test", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [428408, 428488]}]`.

### jOOQ@jOOQ

- Noms courts, exemples : `["AfterMigrationTest", "with"]`.
- `repeated_classes` : `[{"job": "64102656", "test": "org.jooq.example.QueryTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [7730, 7736]}, {"job": "42172544", "test": "org.jooq.example.QueryTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [43907, 43913]}]`.
- `label_conflicts` : `[{"job": "26942984", "test": "org.jooq.test.H2Test", "lines": [21649, 21661]}, {"job": "28312342", "test": "org.jooq.test.H2Test", "lines": [42572, 42584]}]`.

### jcabi@jcabi-github

- `repeated_classes` : `[{"job": "32607232", "test": "com.jcabi.foo.SampleTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [68095, 68263]}, {"job": "66140800", "test": "com.jcabi.foo.SampleTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [97631, 97816]}]`.
- `label_conflicts` : `[{"job": "48342656", "test": "com.jcabi.foo.SampleTest", "lines": [374528, 374529, 374707]}, {"job": "65441409", "test": "com.jcabi.foo.SampleTest", "lines": [121242, 121243, 121244, 121432]}]`.

### julianhyde@optiq

- `repeated_classes` : `[{"job": "16557440", "test": "net.hydromatic.avatica.test.ConnectStringParserTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [22385, 22387]}, {"job": "16557440", "test": "net.hydromatic.optiq.test.OptiqSuite", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [22386, 22388]}]`.

### l0rdn1kk0n@wicket-bootstrap

- `repeated_classes` : `[{"job": "51287558", "test": "de.agilecoders.wicket.core.util.ModelsTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [31696, 31753]}, {"job": "51287558", "test": "de.agilecoders.wicket.core.util.DatesTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [31697, 31754]}]`.

### square@okhttp

- `repeated_classes` : `[{"job": "16965504", "test": "com.squareup.okhttp.internal.spdy.SettingsTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [309625, 309650]}, {"job": "16965504", "test": "com.squareup.okhttp.internal.spdy.HuffmanTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [309626, 309651]}]`.

### thinkaurelius@titan

- Lignes invalides : `{"invalid_duration": 7}`.
- `invalid_rows` : `[{"line": 12456, "reason": "invalid_duration"}, {"line": 16288, "reason": "invalid_duration"}]`.
- `repeated_classes` : `[{"job": "15804800", "test": "com.thinkaurelius.titan.diskstorage.cassandra.thrift.InternalCassandraLockKeyColumnValueStoreTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [4988, 5009]}, {"job": "15804800", "test": "com.thinkaurelius.titan.graphdb.thrift.InternalCassandraGraphCacheTest", "rows": 2, "distinct_signatures": 2, "label_conflict": false, "lines": [4989, 5010]}]`.
- `label_conflicts` : `[{"job": "13667202", "test": "com.thinkaurelius.titan.diskstorage.cassandra.thrift.InternalCassandraThriftMultiWriteKeyColumnValueStoreTest", "lines": [11252, 11271]}, {"job": "14060423", "test": "com.thinkaurelius.titan.diskstorage.cassandra.embedded.InternalCassandraEmbeddedMultiWriteKeyColumnValueStoreTest", "lines": [28623, 28644]}]`.

- Aucune ligne source n'est supprimée ou fusionnée ; les invalides sont exclus uniquement des statistiques validées.
- Un label sans échec ne prouve pas que des méthodes ont effectivement été exécutées.
- Les répétitions à labels opposés ne prouvent pas à elles seules une instabilité du test.
- Les noms atypiques ou courts ne permettent pas de certifier une identité de classe Java.
- La couverture CI décrit les jobs présents dans les lignes valides ; les statuts de build ne remplacent pas les labels de classes.
- La couverture et les contrôles structurels ne certifient ni la disponibilité temporelle des résultats ni la compatibilité Maven.
- Les classes distinctes sont comptées par projet ; les nombres de jobs agrégés sont des couples (projet, job).
- La mémoire des regroupements dépend d'une partition ; les inventaires de jobs et de noms restent en mémoire par projet. Une partition dépassant 128 Mio est refusée avant chargement.
