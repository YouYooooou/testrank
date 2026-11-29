# Trois versions LittleProxy : versions et périmètre du premier lot

Vérification statique du 31 octobre 2026, à partir de l'archive Git locale.
Ce document explique le lot prévu ; les résultats effectivement obtenus
seront consignés séparément dans `report.md`. La présence de huit méthodes
dans les sources ne prouve pas encore la réussite de trois exécutions.

## Les mots utilisés

Un **commit** identifie une version du code avec son SHA Git complet. Un commit
de fusion peut avoir plusieurs parents ; le premier parent permet ici de
suivre une seule chaîne de versions.

Le **JDK** contient les outils Java : `javac` compile les sources et `java`
exécute les programmes. **Maven** organise le build, récupère les dépendances,
compile le projet et déclenche ses tests.

**Surefire** est le plugin Maven qui lance les tests JUnit et écrit notamment
des rapports **XML**, un format structuré lisible par notre collecteur. Les
éléments `testcase` décrivent les méthodes rapportées et leurs résultats.
Le message de console ou le seul code de sortie Maven ne remplace pas la
vérification de ces rapports.

## Les trois versions vérifiées

| Ordre prévu | Commit complet | Premier parent |
|---|---|---|
| 1 | `47bee7b5e44b9ec514cd55be919aa3512abb74dc` | `f1ce0b6428bc86f1137a82ea6f9dae93a393f3c9` |
| 2 | `ac8a466f6ca9db64efecbc72972502cfe6ec19d5` | `47bee7b5e44b9ec514cd55be919aa3512abb74dc` |
| 3 | `70edbe1c502d79449fb5ceb9d00cca6a0759d56f` | `ac8a466f6ca9db64efecbc72972502cfe6ec19d5` |

La chaîne est donc bien une succession de premiers parents. Les deux derniers
commits sont des fusions ; cette observation ne prétend pas couvrir toutes
les branches du dépôt.

Entre la première et la deuxième version, **seul `README.md` change** :
l'exemple de dépendance passe de 1.1.1 à 1.1.2 et des liens sur les extensions
MITM sont ajoutés. Le POM et le code Java restent identiques. Le passage de
version dans ce README n'est pas une modification de la version construite.

Entre la deuxième et la troisième version :

- `pom.xml` fait passer **Guava de 20.0 à 23.0**.
- `src/main/java/org/littleshoot/proxy/impl/ProxyToServerConnection.java`
  remplace deux appels `getHostText()` par `getHost()` : un dans la préparation
  TLS et un dans `addressFor`.

Le test `testParseAddresses` appelle précisément `addressFor`. Cela rend le
lot pertinent pour contrôler la collecte autour d'une modification réelle,
sans supposer qu'un bug ou un échec doit exister.

## Deux classes, huit méthodes attendues

| Classe | Méthodes JUnit dans chaque version | Ce qu'elle examine |
|---|---:|---|
| `org.littleshoot.proxy.impl.ProxyUtilsTest` | 7 | Parsing d'URI et manipulation d'en-têtes HTTP en mémoire. |
| `org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest` | 1 | Parsing d'adresses, avec un résolveur simulé par Mockito. |

Ces deux fichiers sont strictement identiques dans les trois versions. Leurs
identifiants de contenu Git, appelés blobs, sont :

- `src/test/java/org/littleshoot/proxy/impl/ProxyUtilsTest.java` :
  `867e7d9e5f5dfac35fb749e6ff716344c0ba24fa`.
- `src/test/java/org/littleshoot/proxy/impl/ProxyToServerConnectionUtilsTest.java` :
  `f9187fdb008fff294afa7e393999a276f8b04642`.

Les classes ne comportent pas de fixture `@Before` ou `@After` démarrant un
serveur. Une fixture est une préparation ou un nettoyage autour d'un test.
Dans ces tests, les noms comme `www.google.com` et `httpbin.org` sont des
valeurs à parser ; le résolveur de la deuxième classe est simulé. Leur contenu
ne prévoit pas de requête HTTP réelle, d'ouverture de serveur ou de délai
d'attente réseau.

Les huit méthodes sont des tests du dépôt LittleProxy. TestRank n'ajoute
aucune faute artificielle et ne change pas leurs assertions pour provoquer
un échec. Une simulation Mockito déjà présente dans le test n'est pas une
faute injectée par TestRank.

Si les trois captures aboutissent avec la sélection prévue, on attend six
exécutions de classes et vingt-quatre exécutions de méthodes. Ces nombres
devront être confirmés dans les XML, et ne sont pas un bilan déjà acquis.

## Pourquoi JDK 8 et une sélection Maven

Les trois POM construisent `littleproxy:1.1.3-SNAPSHOT`. Ils ciblent Java 1.7,
avec JUnit 4.12, Surefire 2.19.1 et Compiler 3.6.0. Leur configuration Surefire
contient `-Xmx1g -XX:MaxPermSize=256m`. Le fichier `.travis.yml` de ces versions
prévoit Java 7 et Java 8.

Le JDK 8 local permet donc de conserver ces POM sans adaptation destinée à
Java 21. Java 21 présente des incompatibilités avec la cible Java 7 et l'ancienne
option `MaxPermSize`. Le choix du JDK fait partie de la provenance à conserver ;
il ne certifie pas à lui seul la reproductibilité du build.

La commande Maven retenue, lancée dans la copie de travail avec ce JDK, est :

```powershell
& 'mvn' --batch-mode --no-transfer-progress '-Dtest=ProxyUtilsTest,ProxyToServerConnectionUtilsTest' '-DfailIfNoTests=true' test
```

Les deux noms simples sont uniques dans ces versions. Le profil `release`
n'est pas activé : il configure la suppression de l'exécution des tests.

La sélection `-Dtest` porte sur **l'exécution**. Maven compile néanmoins les
sources du projet et les autres sources de tests avant cette phase ; il peut
donc devoir récupérer Jetty, Selenium, Mockito et les autres dépendances de
test. Les classes non sélectionnées ne sont pas pour autant exécutées. Un test
sans accès réseau peut ainsi nécessiter un téléchargement Maven au premier
build.

## Où se trouvent les entrées et les preuves

Les chemins ci-dessous sont relatifs à la racine TestRank :

| Chemin | Rôle |
|---|---|
| `data/raw/rtptorrent/MSR2/repo/adamfisk@LittleProxy` | Archive Git bare, lue pour examiner les versions ; aucune compilation dedans. |
| `data/processed/workspaces/2026-10-31/LittleProxy` | Clone de travail séparé, où Maven peut écrire `target/` et `log.txt`. |
| `data/processed/tools/temurin8/jdk8u504-b01` | JDK 8 local choisi pour les processus Maven. |
| `data/processed/tools/temurin8/runtime.json` | Version et provenance enregistrées du JDK. |
| `data/processed/prospective.sqlite` | Registre local des collectes ; un identifiant neuf est utilisé pour chaque tentative. |
| `data/processed/prospective.sqlite.reports/` | Copies des XML conservées par le collecteur. |
| `data/processed/maven-runs/2026-10-31/` | Journaux Maven et métadonnées d'exécution. |

Le [collecteur](../../../ml/scripts/collect_prospective.py) encadre le cycle
`begin → Maven → finish`. Le
[superviseur local](../../../ml/scripts/run_maven_capture.py) peut lancer le
processus Maven avec un `--java-home` explicite et relever sa fin avant
collecte. Le [guide de collecte](../prospective.md) détaille les contrôles des
rapports. Ces outils ont des rôles distincts ; il ne faut pas effectuer deux
collectes concurrentes pour un même lancement ni réinitialiser le registre
existant.

Les changements de version et les sorties de build concernent la copie de
travail. Les données brutes et leurs anciennes observations restent séparées.
Chaque tentative doit garder le commit exact, le POM, la sélection, les versions
Java/Maven, les heures locales, le code de sortie et les rapports réellement lus.

## Ce que ce petit lot peut démontrer

Le but est de vérifier une chaîne d'intégration : choisir une version,
exécuter de vrais tests, identifier les nouveaux rapports, conserver leurs
octets et enregistrer leur réception locale.

Le premier téléchargement peut remplir le cache Maven ; les lancements suivants
peuvent réutiliser ce cache et les fichiers déjà compilés. Le changement Guava
peut aussi nécessiter un téléchargement supplémentaire. Les durées mélangent
donc téléchargement, compilation, lancement JVM, tests et charge de la machine.
Elles ne constituent pas un benchmark de gain de CI.

Les commits datent de 2017, mais leurs nouvelles exécutions sont locales en
2026. Les dates Git ne deviennent pas des dates de fin Travis. La collecte ne
reconstitue aucun ancien job et ne remplit pas les fins historiques manquantes
de RTPTorrent.

Trois versions et deux classes sélectionnées ne forment ni une suite complète
évaluée ni un jeu prédictif validé. Aucun modèle ne choisit ici les tests, aucune
prédiction préalable n'est évaluée et aucun gain de classement n'est mesuré.
Si aucun échec n'apparaît, ce lot ne permet pas de mesurer la détection d'échecs.
Des résultats identiques ou différents sur ce petit lot ne démontrent pas à
eux seuls qu'un test est instable.
