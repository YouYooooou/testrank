# Manifestes des 20 HEAD Git archivés

Examen local du 24/10/2026. Les fichiers Git ont été lus sans checkout, compilation ou modification des données.

**HEAD archivé ≠ historique RTPTorrent. Présence d’un POM ≠ build reproductible.**

Ce rapport fournit des indices à croiser avec l’audit des résultats de tests. Il ne sélectionne aucun projet définitif.

## Vue comparative

| Projet | HEAD, préfixe | POM racine | Autres POM | Modules directs | Profils déclarant des modules | Gradle racine | Bilan indicatif |
|---|---|---|---:|---:|---:|---|---|
| adamfisk@LittleProxy | `70edbe1c502d` | Oui | 0 | 0 | 0 | Aucun | Indice Maven mono-module |
| apache@sling | `0ba22b0c0d8b` | Non | 0 | 0 | 0 | Aucun | Aucun manifeste Maven/Gradle racine |
| brettwooldridge@HikariCP | `0d2531a93988` | Oui | 0 | 0 | 0 | Aucun | Indice Maven mono-module |
| CloudifySource@cloudify | `8d9ccc4196f3` | Non | 17 | 0 | 0 | Aucun | POM imbriqués à examiner |
| deeplearning4j@deeplearning4j | `49955eaafc73` | Oui | 131 | 12 | 0 | Aucun | Modules Maven déclarés |
| doanduyhai@Achilles | `b85a7f9b5e64` | Oui | 16 | 14 | 1 | Aucun | Modules Maven déclarés |
| DSpace@DSpace | `6c864d678c95` | Oui | 13 | 0 | 10 | Aucun | Modules Maven déclarés |
| dynjs@dynjs | `4bc6715eff87` | Oui | 0 | 0 | 0 | Aucun | Indice Maven mono-module |
| eclipse@jetty.project | `86e33339166a` | Oui | 173 | 50 | 2 | Aucun | Modules Maven déclarés |
| facebook@buck | `70ea3111863c` | Non | 0 | 0 | 0 | Aucun | Aucun manifeste Maven/Gradle racine |
| Graylog2@graylog2-server | `cb33786987e8` | Oui | 7 | 3 | 0 | Aucun | Modules Maven déclarés |
| jcabi@jcabi-github | `8ab3fa408526` | Oui | 3 | 0 | 0 | Aucun | POM racine à examiner |
| jOOQ@jOOQ | `6bdaee9d4285` | Oui | 24 | 8 | 1 | Aucun | Modules Maven déclarés |
| jsprit@jsprit | `74c3c6839bf6` | Oui | 5 | 5 | 1 | Aucun | Modules Maven déclarés |
| julianhyde@optiq | `d44bdfb45256` | Oui | 7 | 7 | 0 | Aucun | Modules Maven déclarés |
| l0rdn1kk0n@wicket-bootstrap | `bf03385e4335` | Oui | 6 | 6 | 0 | Aucun | Modules Maven déclarés |
| neuland@jade4j | `5ce00de9e59b` | Oui | 0 | 0 | 0 | Aucun | Indice Maven mono-module |
| SonarSource@sonarqube | `f7ff7387c543` | Non | 18 | 0 | 0 | build.gradle, gradlew, gradlew.bat, settings.gradle | Gradle à la racine |
| square@okhttp | `8511ee127f97` | Non | 0 | 0 | 0 | build.gradle, gradlew, gradlew.bat, settings.gradle | Gradle à la racine |
| thinkaurelius@titan | `ee226e52415b` | Oui | 25 | 12 | 0 | Aucun | Modules Maven déclarés |

Les colonnes de modules concernent le POM racine seulement. DSpace n’a aucun module direct, mais ses profils en déclarent : il ne peut pas être assimilé à un projet mono-module. Cloudify déclare quinze modules depuis `cloudify/pom.xml`. Les détails suivent.

## Pistes provisoires à croiser avec la qualité

Les quatre pistes suivantes ont un seul POM et aucun module déclaré dans le HEAD inspecté. Cela ne préjuge pas de leur historique, de leur licence ou de la reproductibilité des builds.

- `brettwooldridge@HikariCP` : Indice Maven mono-module au HEAD ; croiser volume, qualité et historique.
- `adamfisk@LittleProxy` : Indice Maven mono-module au HEAD ; conserver les répétitions divergentes et examiner les noms atypiques.
- `dynjs@dynjs` : Indice Maven mono-module au HEAD ; croiser qualité et nombre de builds contenant des échecs de tests.
- `neuland@jade4j` : Indice Maven mono-module au HEAD ; nombreuses durées nulles à examiner avant les métriques de temps.

`jsprit@jsprit` a également été examiné comme piste : ses cinq modules racine et son profil `selected-build` constituent un contre-indice au périmètre mono-module au HEAD. Les données historiques restent à vérifier.

Les noms présents dans `examples/`, `src/it/` ou des ressources ne suffisent pas à prouver un build multi-module. Pour jcabi-github, les trois POM supplémentaires sont `examples/search-repos/pom.xml`, `src/it/basic-usage/pom.xml` et `src/it/fat-jar/pom.xml` ; la structure racine reste à examiner avant classement.

## Preuves par dépôt

### adamfisk@LittleProxy

HEAD complet : `70edbe1c502d79449fb5ceb9d00cca6a0759d56f`.

- POM racine : `pom.xml` ; artifactId `littleproxy` ; packaging `jar`.
- Modules directs : aucun déclaré.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 0.
- Manifestes Gradle racine : aucun.
- Bilan : Un seul pom.xml, sans module déclaré : indice favorable à Maven mono-module à ce HEAD, à confirmer sur les commits étudiés.

### apache@sling

HEAD complet : `0ba22b0c0d8b2b8701bc0906eaad53b349765f8b`.

- POM racine : absent.
- POM imbriqués : 0.
- Manifestes Gradle racine : aucun.
- Fichiers de build racine recensés : aucun parmi les noms recherchés.
- Le HEAD inspecté contient uniquement `README.md` ; cela ne dit rien des manifestes présents dans ses anciens commits.
- Bilan : Aucun pom.xml ni manifeste Gradle racine trouvé ; ce constat au HEAD ne renseigne pas les anciens builds.

### brettwooldridge@HikariCP

HEAD complet : `0d2531a93988449d08010c45d8f84410805b142c`.

- POM racine : `pom.xml` ; artifactId `HikariCP` ; packaging `bundle`.
- Modules directs : aucun déclaré.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 0.
- Manifestes Gradle racine : aucun.
- Bilan : Un seul pom.xml, sans module déclaré : indice favorable à Maven mono-module à ce HEAD, à confirmer sur les commits étudiés.

### CloudifySource@cloudify

HEAD complet : `8d9ccc4196f3f90e58d3b0e028c571b6c3c5c4ed`.

- POM racine : absent.
- POM imbriqués : 17 ; exemples : `CLI/pom.xml`, `USM/pom.xml`, `cloudify/pom.xml`, `cloudify/tools/maven-plugins/s3client-maven-plugin/pom.xml`, `domain/pom.xml`, `dsl-backwards/pom.xml`.
- Agrégateur imbriqué `cloudify/pom.xml` : `../CLI`, `../esc`, `../esc-commands`, `../USM`, `../security`, `../security-ldap`, `../restful`, `../dsl`, `../domain`, `../utility-domain`, `../rest-client`, `../management-space`, `../version`, `../esc-config`, `../dsl-backwards`.
- Manifestes Gradle racine : aucun.
- Bilan : POM absent de la racine mais présent dans des sous-répertoires ; examiner les agrégateurs et l’unité réellement construite.

### deeplearning4j@deeplearning4j

HEAD complet : `49955eaafc735d3ce4c9daee182c565ae6f78e49`.

- POM racine : `pom.xml` ; artifactId `deeplearning4j` ; packaging `pom`.
- Modules directs : `libnd4j`, `nd4j`, `datavec`, `deeplearning4j`, `arbiter`, `nd4s`, `gym-java-client`, `rl4j`, `scalnet`, `jumpy`, `pydatavec`, `pydl4j`.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 131 ; exemples : `arbiter/arbiter-core/pom.xml`, `arbiter/arbiter-deeplearning4j/pom.xml`, `arbiter/arbiter-server/pom.xml`, `arbiter/arbiter-ui/pom.xml`, `arbiter/pom.xml`, `datavec/datavec-api/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### doanduyhai@Achilles

HEAD complet : `b85a7f9b5e6415000787b833cdb3aa85c01ff660`.

- POM racine : `pom.xml` ; artifactId `achilles` ; packaging `pom`.
- Modules directs : `achilles-model`, `achilles-common`, `achilles-core`, `achilles-embedded`, `achilles-junit`, `achilles-schema-generator`, `integration-test-2_1`, `integration-test-2_2`, `integration-test-3_0`, `integration-test-3_2`, `integration-test-3_6`, `integration-test-3_7`, `integration-test-3_8`, `integration-test-3_10`.
- Profil `DSE` : `integration-test-DSE_4-8`, `integration-test-DSE_5-0-0`.
- POM imbriqués : 16 ; exemples : `achilles-common/pom.xml`, `achilles-core/pom.xml`, `achilles-embedded/pom.xml`, `achilles-junit/pom.xml`, `achilles-model/pom.xml`, `achilles-schema-generator/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### DSpace@DSpace

HEAD complet : `6c864d678c95141013214c0248141eca371c17bf`.

- POM racine : `pom.xml` ; artifactId `dspace-parent` ; packaging `pom`.
- Modules directs : aucun déclaré.
- Profil `dspace` : `dspace`.
- Profil `dspace-api` : `dspace-api`.
- Profil `dspace-services` : `dspace-services`.
- Profil `dspace-oai` : `dspace-oai`.
- Profil `dspace-rdf` : `dspace-rdf`.
- Profil `dspace-rest` : `dspace-rest`.
- Profil `dspace-sword` : `dspace-sword`.
- Profil `dspace-swordv2` : `dspace-swordv2`.
- Profil `dspace-server-webapp` : `dspace-server-webapp`.
- Profil `release` : `dspace-api`, `dspace-oai`, `dspace-rdf`, `dspace-rest`, `dspace-services`, `dspace-sword`, `dspace-swordv2`, `dspace-server-webapp`.
- POM imbriqués : 13 ; exemples : `dspace-api/pom.xml`, `dspace-oai/pom.xml`, `dspace-rdf/pom.xml`, `dspace-rest/pom.xml`, `dspace-server-webapp/pom.xml`, `dspace-services/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### dynjs@dynjs

HEAD complet : `4bc6715eff8768f8cd92c6a167d621bbfc1e1a91`.

- POM racine : `pom.xml` ; artifactId `dynjs` ; packaging `jar (implicit)`.
- Modules directs : aucun déclaré.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 0.
- Manifestes Gradle racine : aucun.
- Bilan : Un seul pom.xml, sans module déclaré : indice favorable à Maven mono-module à ce HEAD, à confirmer sur les commits étudiés.

### eclipse@jetty.project

HEAD complet : `86e33339166a47f1925af410f9919f93bdaeae23`.

- POM racine : `pom.xml` ; artifactId `jetty-project` ; packaging `pom`.
- Modules directs : `build-resources`, `jetty-ant`, `jetty-util`, `jetty-jmx`, `jetty-io`, `jetty-http`, `jetty-http2`, `jetty-server`, `jetty-xml`, `jetty-security`, `jetty-openid`, `jetty-servlet`, `jetty-webapp`, `jetty-fcgi`, `jetty-websocket`, `jetty-servlets`, `jetty-util-ajax`, `apache-jsp`, `apache-jstl`, `jetty-maven-plugin`, `jetty-jspc-maven-plugin`, `jetty-deploy`, `jetty-start`, `jetty-plus`, `jetty-annotations`, `jetty-jndi`, `jetty-jaas`, `jetty-cdi`, `jetty-spring`, `jetty-client`, `jetty-proxy`, `jetty-jaspi`, `jetty-rewrite`, `jetty-nosql`, `jetty-infinispan`, `jetty-gcloud`, `jetty-memcached`, `jetty-hazelcast`, `jetty-unixsocket`, `tests`, `examples`, `jetty-quickstart`, `jetty-distribution`, `jetty-runner`, `jetty-http-spi`, `jetty-osgi`, `jetty-alpn`, `jetty-home`, `jetty-bom`, `jetty-documentation`.
- Profil `eclipse-release` : `aggregates/jetty-all`.
- Profil `ci` : `aggregates/jetty-all`.
- POM imbriqués : 173 ; exemples : `aggregates/jetty-all/pom.xml`, `aggregates/jetty-websocket-all/pom.xml`, `apache-jsp/pom.xml`, `apache-jstl/pom.xml`, `build-resources/pom.xml`, `examples/async-rest/async-rest-jar/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### facebook@buck

HEAD complet : `70ea3111863ca35b5b44ba12645c88d1be6f6ee8`.

- POM racine : absent.
- POM imbriqués : 0.
- Manifestes Gradle racine : aucun.
- Fichiers de build racine recensés : `.buckconfig`, `BUCK`, `build.xml`.
- Bilan : Aucun pom.xml ni manifeste Gradle racine trouvé ; ce constat au HEAD ne renseigne pas les anciens builds.

### Graylog2@graylog2-server

HEAD complet : `cb33786987e845aed42956bed67a335c2b91471c`.

- POM racine : `pom.xml` ; artifactId `graylog-parent` ; packaging `pom`.
- Modules directs : `graylog-project-parent`, `graylog-plugin-parent`, `graylog-plugin-archetype`.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 7 ; exemples : `graylog-plugin-archetype/pom.xml`, `graylog-plugin-archetype/src/main/resources/archetype-resources/pom.xml`, `graylog-plugin-parent/graylog-plugin-web-parent/pom.xml`, `graylog-plugin-parent/pom.xml`, `graylog-project-parent/pom.xml`, `graylog2-server/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### jcabi@jcabi-github

HEAD complet : `8ab3fa408526fcfc2acaf36b19ab020cad57ac25`.

- POM racine : `pom.xml` ; artifactId `jcabi-github` ; packaging `jar`.
- Modules directs : aucun déclaré.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 3 ; exemples : `examples/search-repos/pom.xml`, `src/it/basic-usage/pom.xml`, `src/it/fat-jar/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : POM racine sans module déclaré mais autres manifestes présents ; distinguer exemples, tests d’intégration et véritables modules avant de conclure.

### jOOQ@jOOQ

HEAD complet : `6bdaee9d4285c3f14ad4336138f8d73a968fcafa`.

- POM racine : `pom.xml` ; artifactId `jooq-parent` ; packaging `pom`.
- Modules directs : `jOOQ`, `jOOQ-checker`, `jOOQ-meta`, `jOOQ-meta-extensions`, `jOOQ-codegen`, `jOOQ-codegen-maven`, `jOOQ-scala_2.13`, `jOOQ-xtend`.
- Profil `all-modules` : `jOOQ-examples`.
- POM imbriqués : 24 ; exemples : `jOOQ-checker/pom.xml`, `jOOQ-codegen-maven/pom.xml`, `jOOQ-codegen/pom.xml`, `jOOQ-examples/jOOQ-academy/pom.xml`, `jOOQ-examples/jOOQ-checker-framework-example/pom.xml`, `jOOQ-examples/jOOQ-flyway-ddl-example/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### jsprit@jsprit

HEAD complet : `74c3c6839bf64b6bbd73814397b06137be386a79`.

- POM racine : `pom.xml` ; artifactId `jsprit` ; packaging `pom`.
- Modules directs : `jsprit-core`, `jsprit-analysis`, `jsprit-io`, `jsprit-examples`, `jsprit-instances`.
- Profil `selected-build` : `jsprit-core`, `jsprit-io`, `jsprit-analysis`.
- POM imbriqués : 5 ; exemples : `jsprit-analysis/pom.xml`, `jsprit-core/pom.xml`, `jsprit-examples/pom.xml`, `jsprit-instances/pom.xml`, `jsprit-io/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### julianhyde@optiq

HEAD complet : `d44bdfb4525646027006aba95d05a6f8100afd2a`.

- POM racine : `pom.xml` ; artifactId `optiq-parent` ; packaging `pom`.
- Modules directs : `avatica`, `core`, `mongodb`, `plus`, `spark`, `splunk`, `ubenchmark`.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 7 ; exemples : `avatica/pom.xml`, `core/pom.xml`, `mongodb/pom.xml`, `plus/pom.xml`, `spark/pom.xml`, `splunk/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### l0rdn1kk0n@wicket-bootstrap

HEAD complet : `bf03385e4335109ea04a8f524a6d89382c6ee5fd`.

- POM racine : `pom.xml` ; artifactId `bootstrap-parent` ; packaging `pom`.
- Modules directs : `bootstrap-core`, `bootstrap-extensions`, `bootstrap-themes`, `bootstrap-less`, `bootstrap-samples`, `bootstrap-common-tests`.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 6 ; exemples : `bootstrap-common-tests/pom.xml`, `bootstrap-core/pom.xml`, `bootstrap-extensions/pom.xml`, `bootstrap-less/pom.xml`, `bootstrap-samples/pom.xml`, `bootstrap-themes/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

### neuland@jade4j

HEAD complet : `5ce00de9e59bfad83feb90ceba88a6939f8373c5`.

- POM racine : `pom.xml` ; artifactId `jade4j` ; packaging `jar`.
- Modules directs : aucun déclaré.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 0.
- Manifestes Gradle racine : aucun.
- Bilan : Un seul pom.xml, sans module déclaré : indice favorable à Maven mono-module à ce HEAD, à confirmer sur les commits étudiés.

### SonarSource@sonarqube

HEAD complet : `f7ff7387c54343e3d817edd70b51752b59a17038`.

- POM racine : absent.
- POM imbriqués : 18 ; exemples : `server/sonar-ce/src/test/plugins/pom.xml`, `server/sonar-ce/src/test/plugins/sonar-test-plugin/pom.xml`, `server/sonar-ce/src/test/plugins/sonar-test2-plugin/pom.xml`, `server/sonar-webserver-api/src/test/projects/fake-report-plugin/pom.xml`, `server/sonar-webserver-api/src/test/projects/fake-sqale-plugin/pom.xml`, `server/sonar-webserver-api/src/test/projects/fake-views-plugin/pom.xml`.
- Agrégateur imbriqué `server/sonar-ce/src/test/plugins/pom.xml` : `test-base-plugin`.
- Agrégateur imbriqué `server/sonar-webserver-api/src/test/projects/pom.xml` : `test-base-plugin`, `test-base-plugin-v2`, `test-core-plugin`, `test-extend-plugin`, `test-libs-plugin`, `test-require-plugin`, `test-requirenew-plugin`, `fake-report-plugin`, `fake-sqale-plugin`, `fake-views-plugin`.
- Agrégateur imbriqué `sonar-core/src/test/projects/pom.xml` : `base-plugin`, `dependent-plugin`.
- Manifestes Gradle racine : `build.gradle`, `gradlew`, `gradlew.bat`, `settings.gradle`.
- Déclarations dans `settings.gradle` : `include 'plugins:sonar-xoo-plugin'`; `include 'server:sonar-auth-common'`; `include 'server:sonar-auth-github'`; `include 'server:sonar-auth-gitlab'`; `include 'server:sonar-auth-ldap'`; `include 'server:sonar-auth-saml'`; `include 'server:sonar-ce'`; `include 'server:sonar-ce-common'`; `include 'server:sonar-ce-task'`; `include 'server:sonar-ce-task-projectanalysis'`; `include 'server:sonar-db-core'`; `include 'server:sonar-db-dao'`; `include 'server:sonar-db-migration'`; `include 'server:sonar-main'`; `include 'server:sonar-process'`; `include 'server:sonar-server-common'`; `include 'server:sonar-web'`; `include 'server:sonar-webserver'`; `include 'server:sonar-webserver-api'`; `include 'server:sonar-webserver-auth'`; `include 'server:sonar-webserver-core'`; `include 'server:sonar-webserver-es'`; `include 'server:sonar-webserver-webapi'`; `include 'server:sonar-webserver-ws'`; `include 'sonar-application'`; `include 'sonar-check-api'`; `include 'sonar-core'`; `include 'sonar-duplications'`; `include 'sonar-markdown'`; `include 'sonar-plugin-api'`; `include 'sonar-plugin-api-impl'`; `include 'sonar-scanner-engine'`; `include 'sonar-scanner-engine-shaded'`; `include 'sonar-scanner-protocol'`; `include 'sonar-shutdowner'`; `include 'sonar-testing-harness'`; `include 'sonar-testing-ldap'`; `include 'sonar-ws'`; `include 'sonar-ws-generator'`.
- Bilan : Manifestes Gradle à la racine ; compatibilité avec le périmètre Maven non établie à ce HEAD.

### square@okhttp

HEAD complet : `8511ee127f97f8cef2c382740b9cb6675d6ccae7`.

- POM racine : absent.
- POM imbriqués : 0.
- Manifestes Gradle racine : `build.gradle`, `gradlew`, `gradlew.bat`, `settings.gradle`.
- Déclarations dans `settings.gradle` : `include ':mockwebserver'`; `include ':android-test'`; `include ':okcurl'`; `include ':okhttp'`; `include ':okhttp-brotli'`; `include ':okhttp-dnsoverhttps'`; `include ':okhttp-hpacktests'`; `include ':okhttp-logging-interceptor'`; `include ':okhttp-sse'`; `include ':okhttp-testing-support'`; `include ':okhttp-tls'`; `include ':okhttp-urlconnection'`; `include ':samples:crawler'`; `include ':samples:guide'`; `include ':samples:simple-client'`; `include ':samples:slack'`; `include ':samples:static-server'`; `include ':samples:unixdomainsockets'`.
- Bilan : Manifestes Gradle à la racine ; compatibilité avec le périmètre Maven non établie à ce HEAD.

### thinkaurelius@titan

HEAD complet : `ee226e52415b8bf43b700afac75fa5b9767993a5`.

- POM racine : `pom.xml` ; artifactId `titan` ; packaging `pom`.
- Modules directs : `titan-core`, `titan-test`, `titan-berkeleyje`, `titan-cassandra`, `titan-hadoop-parent`, `titan-hbase-parent`, `titan-es`, `titan-lucene`, `titan-all`, `titan-dist`, `titan-doc`, `titan-solr`.
- Modules dans les profils : aucun déclaré.
- POM imbriqués : 25 ; exemples : `titan-all/pom.xml`, `titan-berkeleyje/pom.xml`, `titan-cassandra/pom.xml`, `titan-core/pom.xml`, `titan-dist/pom.xml`, `titan-dist/titan-dist-hadoop-1/pom.xml`.
- Manifestes Gradle racine : aucun.
- Bilan : Maven avec modules déclarés dans le POM racine ou ses profils ; contre-indice au périmètre mono-module à ce HEAD.

## Méthode et limites

- HEAD archivé ≠ historique RTPTorrent : la présence ou l’absence d’un manifeste ici ne certifie aucun ancien commit du dataset.
- Présence d’un pom.xml ≠ build reproductible : aucun checkout, compilation, téléchargement de dépendances ni exécution de tests n’a été effectué.
- Les modules recensés sont les déclarations XML directes et celles des profils du POM inspecté ; aucun effective-pom ni profil Maven n’a été évalué.
- Les POM imbriqués peuvent être des exemples, ressources, archétypes ou fixtures de tests ; leur nombre n’est pas un nombre de modules actifs.
- Les lignes include de Gradle sont des indices textuels ; aucune configuration Gradle n’a été évaluée.
- Ces indices doivent être croisés avec les labels, répétitions, couverture CI, dates et compatibilité des commits étudiés ; aucune sélection définitive de projets n’est effectuée.

Les arbres ont été listés avec `git ls-tree -r --name-only <SHA>`, puis les POM et paramètres Gradle pertinents lus avec `git show <SHA>:<chemin>`. Le SHA complet fige la preuve même si une référence HEAD change ensuite.

La liste exhaustive des chemins de POM, les manifestes Gradle imbriqués et les déclarations XML recueillies figurent dans [repository-heads.json](repository-heads.json). Les indicateurs de qualité se trouvent dans [inspection.md](../data-inspection/inspection.md) et les correspondances CI dans [recovery.md](../data-recovery/recovery.md).
