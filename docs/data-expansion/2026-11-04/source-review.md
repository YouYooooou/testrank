# Jade4j : revue statique des sources avant une collecte élargie

Revue du 4 novembre 2026. Ce document accompagne [les preuves JSON](source-review.json).
**Aucun Maven, checkout ou test Java n'a été lancé pour cette revue.** Il ne
constitue pas le protocole final ni une certification de build.

## Périmètre exact et origine

Le dépôt lu est `data/raw/rtptorrent/MSR2/repo/neuland@jade4j`. Les lectures portent sur les trois SHA
complets ci-dessous, jamais sur un HEAD de remplacement. Les identités Git des
objets commit, arbre racine et blob sélectionné ont été recalculées avec leur en-tête Git ; leurs octets
bruts portent aussi une empreinte SHA-256 dans le JSON. Un SHA Git identifie un
objet ; son SHA-256 de contenu décrit les octets lus sans cet en-tête.

| Commit cible | Premier parent exact | Version déclarée | Blob du POM |
|---|---|---|---|
| `12a7ee75382229da9019c878e821189a73c56a3f` | `b1b95a403c12d41ead35e9c050d1336f313d6dbc` | 1.2.8-SNAPSHOT | `873a157e22fc8b2c3877fe151c38d6877bd71196` |
| `5ec464dce5a6850cce9d764d65a463a42ca90be2` | `12a7ee75382229da9019c878e821189a73c56a3f` | 1.2.8-SNAPSHOT | `873a157e22fc8b2c3877fe151c38d6877bd71196` |
| `bb914e57b23e0fd5485f5b971a711fe103839335` | `5ec464dce5a6850cce9d764d65a463a42ca90be2` | 1.3.0-SNAPSHOT | `7abd4dc4b04a433f14546e476ecec79f90d6d114` |

La chaîne de premiers parents est consécutive. Les deux premiers POM sont
identiques octet par octet ; le troisième change la version du projet de
1.2.8-SNAPSHOT à 1.3.0-SNAPSHOT. Les trois décrivent un seul POM racine, sans
module, sous-module Git ni configuration .mvn présente dans ces arbres.
La revue des chemins n'établit pas une configuration Maven effective.

## Cohorte proposée : trois classes, sept méthodes déclarées

| Nom qualifié vérifié par package et déclaration | @Test directs | Blob commun aux trois versions |
|---|---:|---|
| de.neuland.jade4j.util.ArgumentSplitterTest | 5 | `cdad8ae81e153f11d5e38345934dd9122bf81333` |
| de.neuland.jade4j.util.JadeEscapeTest | 1 | `bb4e5746ee5a735b406c1273cba222bd33a83951` |
| de.neuland.jade4j.parser.expression.BooleanUtilTest | 1 | `b7ee7d8ab22382e6b91305eda10c7370486e003b` |

Les chemins exacts, lignes de déclaration, noms des sept méthodes, tailles et
SHA-256 sont conservés pour chaque commit. Ces trois classes ne déclarent ni
héritage, ni préparation/nettoyage JUnit, ni test paramétré dans leurs sources.
Leurs tests portent sur des chaînes et des conversions de valeurs en mémoire.
Les implémentations ArgumentSplitter, JadeEscape et BooleanUtil, ainsi que les
helpers StringReplacer et StringReplacerCallback, ont aussi été lues : pas de démarrage de serveur, réseau, fichier ou sleep visible dans les
chemins examinés. Cela ne certifie pas tous les effets des bibliothèques ou du
processus Maven. JadeEscape appelle aussi les helpers locaux StringReplacer ;
BooleanUtil utilise commons-lang3.

**Les trois fichiers de tests sont identiques dans les trois commits.** Cette
cohorte peut vérifier la collecte sur un second projet, pas apporter à elle seule
une diversité prédictive. Sept annotations ne sont pas sept résultats acquis :
les futurs XML devront établir méthodes exécutées, ignorées, échecs et erreurs.

## Java et Maven déclarés

Les trois POM déclarent `source=1.6` et `target=1.6` via
maven-compiler-plugin **3.7.0**, JUnit **4.12**, Surefire **2.20.1** et
maven-resources-plugin **3.0.2**. Un JDK 8 est une piste cohérente avec cette
ancienne cible ; aucune compilation n'est faite ici. Maven 3.9.10 a déjà servi
pour LittleProxy, mais sa compatibilité avec Jade4j reste à vérifier.
La valeur Maven **2.2.1** apparaît dans prerequisites : ce n'est pas une version
minimale validée par cette revue.

Le fichier .travis.yml, lui aussi identifié par blob et SHA-256, annonce
oraclejdk9, oraclejdk8, openjdk8 et openjdk7. C'est une configuration déclarée,
pas une preuve de réussite des jobs ni de reproductibilité de leurs environnements.
Le parent commun est **org.sonatype.oss:oss-parent:7**.

## Ce que la commande test devrait déclencher

Pour le cycle standard d'un packaging jar, les liaisons attendues sont :

| Phase | Goal attendu avec les versions déclarées |
|---|---|
| validate | enforcer:1.0:enforce, hérité du parent local ; phase implicite attendue |
| process-resources | resources:3.0.2:resources |
| compile | compiler:3.7.0:compile |
| process-test-resources | resources:3.0.2:testResources |
| test-compile | compiler:3.7.0:testCompile |
| test | surefire:2.20.1:test |

Le POM racine ne lie aucune exécution supplémentaire explicitement à une phase
avant test. **Le parent oss-parent:7 présent en cache ajoute toutefois
maven-enforcer-plugin 1.0, exécution enforce-maven, goal enforce**, sans phase
écrite : sa phase par défaut attendue est validate, avant la compilation. Sa
règle exige `(,2.1.0),(2.1.0,2.2.0),(2.2.0,)`, excluant Maven 2.1.0 et 2.2.0.
Cette vieille version du plugin peut devoir être téléchargée et sa compatibilité
avec le Maven choisi reste à observer ; aucun contournement ni POM modifié
n'est appliqué ici. Le descripteur Enforcer n'a pas été résolu par cette revue.

Source-plugin jar-no-fork et javadoc-plugin jar possèdent des
exécutions sans phase écrite dans le POM ; leur phase implicite habituelle est
package, après test. Leurs descripteurs ne sont pas présents dans le cache lu :
ce relevé n'est donc **pas** une résolution du plan Maven effectif. Maven peut
aussi devoir obtenir des descripteurs lors de la préparation du cycle.
Deploy est lié explicitement à deploy. Le profil release-sign-artifacts active
GPG sign à verify lorsque performRelease=true. Le plugin release est dans
pluginManagement ; sa présence n'en fait pas une tâche du lancement test.
Les profils hérités, settings et miroirs restent à examiner au build réel.

Sélectionner ces trois classes n'empêche pas Maven de compiler **toutes** les
sources principales et toutes les sources de tests. Une dépendance ou une autre
source de test peut donc bloquer avant toute exécution de cette cohorte.

## Dépendances et état limité du cache

État relevé pendant cette revue ; « Oui » signifie seulement que le JAR déclaré
existe au chemin attendu dans le cache local, pas que sa fermeture transitive
ou son contenu ont été validés.

| Coordonnée | Version | Portée | JAR déclaré présent |
|---|---|---|---|
| org.apache.commons:commons-jexl | 2.1.1 | compile | Non |
| commons-collections:commons-collections | 3.2.2 | compile | Oui |
| commons-io:commons-io | 2.4 | compile | Non |
| org.apache.commons:commons-lang3 | 3.4 | compile | Oui |
| com.googlecode.concurrentlinkedhashmap:concurrentlinkedhashmap-lru | 1.4.2 | compile | Non |
| com.vladsch.flexmark:flexmark-all | 0.28.2 | compile | Non |
| org.hamcrest:hamcrest-all | 1.3 | test | Non |
| org.assertj:assertj-core | 1.7.1 | test | Non |
| com.google.code.gson:gson | 2.5 | test | Non |
| junit:junit | 4.12 | test | Oui |

Sept des dix JAR déclarés manquent. Compiler 3.7.0, Surefire 2.20.1, Source 3.0.1
et Javadoc 2.10.4 manquent aussi dans le cache inspecté. **Un lancement offline
n'est pas déclaré prêt.** La liste complète des plugins, y compris Enforcer hérité du parent, et leur
présence dans le cache est dans le JSON ; elle ne remplace pas la résolution réelle.

Le POM racine ne déclare aucun repository ni pluginRepository. Le parent 7
présent dans le cache contient sonatype-nexus-snapshots à l'adresse
https://oss.sonatype.org/content/repositories/snapshots : releases=false,
snapshots=true. Son SHA-256 est `b51f8867c92b6a722499557fc3a1fdea77bdf9ef574722fe90ce436a29559454`.
Ce parent lu localement n'est pas un POM effectif résolu. Le super-POM Maven,
les miroirs et les settings peuvent ajouter ou rediriger des dépôts. Tous les
numéros de dépendances directs ici sont des releases : la version SNAPSHOT du
projet n'impose pas à elle seule des dépendances snapshots.

La disponibilité actuelle de ces serveurs n'a pas été testée. Les téléchargements
futurs peuvent rencontrer des endpoints anciens, redirections ou dépendances
transitives absentes. Les URL de SCM décrivent aussi le dépôt source ; ce ne
sont pas automatiquement des tâches réseau exécutées pendant Maven test.

## Lectures neutralisées et limites

Toutes les commandes sont des lectures `cat-file`, `ls-tree` ou `--version`,
avec --no-optional-locks, --no-replace-objects et protocol.allow=never. Leurs
arguments exacts sont conservés dans le JSON. L'environnement **enfant** force
GIT_NO_REPLACE_OBJECTS=1, GIT_NO_LAZY_FETCH=1, GIT_ALLOW_PROTOCOL vide et
GIT_TERMINAL_PROMPT=0, sans modifier l'environnement parent. Aucun fetch,
checkout ou contact réseau n'est effectué par cette revue.

Le POM annonce « MIT License ». C'est un relevé de déclaration, **pas une
certification juridique** des fichiers, dépendances ou conditions de l'archive
RTPTorrent. La revue ne certifie ni ancien job CI, ni résultats futurs, ni
licence complète, ni données d'entraînement. Les dates Git ne seront jamais
utilisées comme réception des futurs résultats. Aucun modèle n'est entraîné.
