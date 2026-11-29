# Plugin Maven TestRank

Le plugin propose trois objectifs pour préparer, classer et suivre les tests.

| Objectif | Moment d’utilisation | Résultat |
|---|---|---|
| `testrank:run` | Appel autonome | Prépare une décision pour le dépôt courant, obtient ses scores puis supervise un Maven enfant qui exécute les tests et collecte ses XML |
| `testrank:rank` | Avant `test` | Demande à l’API locale le classement d’une décision enregistrée et affiche les classes avec leur score |
| `testrank:report` | Après `test` | Lit les XML Surefire déjà présents et affiche le nombre de rapports, de tests, d’échecs, d’erreurs et de cas ignorés |

Le classement fonctionne par défaut en **mode observation**, appelé `shadow`.
Le mode `reorder` applique l’ordre proposé aux classes JUnit 4 standard.
Si l’API échoue, le plugin affiche un avertissement et Maven poursuit.
Le goal `rank` seul rejoue la décision que tu lui indiques. Il faut donc
choisir une décision correspondant à la version et à la population de tests.
Le goal `run` automatise la préparation de la décision pour le changement courant.
[Service de classement](ranking-service.md)

## Exécuter le changement courant

La version 0.2.0 a ajouté `testrank:run`. Tu lui donnes le chemin de TestRank,
son interpréteur Python et, si nécessaire, les classes à tester. Depuis la
version 0.4.0, la liste peut être découverte automatiquement pour les projets
JUnit 4 couverts par le périmètre décrit plus bas. Le plugin lit le commit courant et
son premier parent dans Git, enregistre les variables et appelle l’API locale
sur une copie de cette nouvelle décision. Il démarre et arrête cette API
automatiquement. Le modèle du 13 novembre est utilisé par défaut.

Le dépôt Java doit avoir un POM à sa racine, un commit avec parent et des
fichiers suivis propres. Les sorties `target/` doivent être ignorées dans
un `.gitignore` suivi. Ces contrôles viennent du collecteur déjà utilisé
pour les campagnes précédentes. Une liste explicite fixe la sélection
demandée à Surefire pour cette exécution.

Après avoir installé la version 0.4.0 avec la commande plus bas, ouvrir
PowerShell dans la racine du dépôt Java à tester. Adapter les quatre classes
de cet exemple à ce projet et renseigner le chemin du dépôt TestRank.

```powershell
$testrankHome = Read-Host 'Chemin de la racine du dépôt TestRank'
$testrankHome = (Resolve-Path -LiteralPath $testrankHome).Path
$rankPython = Join-Path $testrankHome 'data\processed\tools\rank-api-venv\Scripts\python.exe'
$maven = 'mvn'
$env:JAVA_HOME = Join-Path $testrankHome 'data\processed\tools\temurin8\jdk8u504-b01'
$classes = 'org.littleshoot.proxy.impl.ProxyUtilsTest,org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest,org.littleshoot.proxy.ProxyHeadersTest,org.littleshoot.proxy.StopProxyTest'
& $maven -B -ntp 'io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run' "-Dtestrank.home=$testrankHome" "-Dtestrank.python=$rankPython" "-Dtestrank.classes=$classes" '-Dtestrank.project=adamfisk@LittleProxy'
```

Appeler le seul objectif `run`. Il lance lui-même `test` dans un processus
Maven enfant. Le superviseur recueille le code de sortie de ce processus,
conserve les XML disponibles et signale son échec au Maven appelant.
Le mode hors ligne de l’appelant est transmis au processus enfant.

Les informations nécessaires à la prochaine exécution sont conservées sous
`data/processed/plugin-runs.sqlite`. Les preuves de chaque exécution sont
rangées sous `data/processed/plugin-runs/<identifiant>` dans TestRank.
Un identifiant neuf est créé automatiquement. Le reçu `ranking.json`
contient les scores et leur date, le journal conserve les sorties Maven,
et `summary.json` indique les résultats et les chemins des preuves.
L’historique est partagé entre les exécutions du même projet et de la même
copie de travail. Une autre copie démarre avec son propre historique.
Les anciens XML sont déplacés automatiquement dans le dossier de preuves
avant chaque nouvelle capture avec une liste explicite. Les fichiers compilés
peuvent alors rester dans `target`. La découverte automatique archive le
`target` entier pour repartir d'une compilation fraîche. Un verrou du dépôt empêche deux appels TestRank de préparer
simultanément cette copie de travail.

| Paramètre supplémentaire de `run` | Rôle |
|---|---|
| `testrank.home` | Racine du dépôt TestRank |
| `testrank.python` | Chemin absolu de Python avec les dépendances FastAPI installées |
| `testrank.classes` | Liste facultative de classes Java complètes, séparées par des virgules ; omettre pour la découverte automatique |
| `testrank.project` | Identité stable du projet, par défaut `groupId:artifactId` |
| `testrank.database` | Autre registre SQLite, placé hors du dépôt Java testé |
| `testrank.outputDir` | Autre dossier de preuves, placé hors du dépôt Java testé |
| `testrank.model` et `testrank.modelSha256` | Autre modèle et son empreinte |
| `testrank.mode` | `shadow` observe le classement, `reorder` applique l’ordre des classes JUnit 4 standard |

Le mode observation garde la décision complète et lance les classes demandées.
Si le classement échoue, un reçu d’indisponibilité est écrit et les tests
peuvent poursuivre. Un problème de configuration qui empêche la préparation
est signalé avant le lancement du Maven enfant.

## Découvrir les tests automatiquement

Avec la version 0.4.0, omettre `testrank.classes` pour laisser TestRank établir
la liste avant de calculer les scores. Le mode par défaut reste `shadow`.
Depuis la racine d'un projet Java conforme au périmètre ci-dessous :

```powershell
& $maven -B -ntp 'io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run' "-Dtestrank.home=$testrankHome" "-Dtestrank.python=$rankPython"
```

Le parcours suit cinq étapes :

1. Vérifier la configuration Maven effective et verrouiller le dépôt.
2. Archiver l'ancien `target` entier, puis lancer `test-compile` avec les tests désactivés.
3. Lire le bytecode des tests compilés et établir une liste triée des candidates.
4. Sceller cette liste et l'empreinte du manifeste dans la décision, puis demander le classement.
5. Exécuter les tests et vérifier que chaque classe découverte apparaît une seule fois dans les observations XML.

Le **bytecode** est le contenu des fichiers `.class` produits par le compilateur
Java. Le scanner charge les classes sans demander leur initialisation et
inspecte les annotations JUnit. Une annotation `@Test` désigne une méthode
de test. Un test **hérité** est une méthode définie dans une classe parente :
il est reconnu même si le fichier de la classe enfant ne contient aucun `@Test`.
Le scanner n'appelle ni constructeur ni méthode de test.

La sélection reprend les noms usuels de Surefire : `Test*`, `*Test`, `*Tests`
et `*TestCase`. Les classes internes contenant `$`, les classes abstraites
et les utilitaires sans test sont identifiés avec un motif d'exclusion.
Les tests `@Ignore` restent dans l'inventaire. Ces motifs sont décrits dans
la [documentation officielle Surefire](https://maven.apache.org/surefire/maven-surefire-plugin/examples/inclusion-exclusion.html).

Le dossier `target` contient les sorties de compilation. Une compilation
incrémentale peut y laisser le `.class` d'un test dont le fichier `.java`
a été supprimé. L'archivage dans `previous-target` évite de le redécouvrir
tout en conservant ses octets. Les sources du projet restent dans Git.
Ce mode refait donc la compilation ; son coût doit être inclus dans une
future mesure du temps total.

Le fichier `discovery.json` conserve la liste, les exclusions, les empreintes
du bytecode et des bibliothèques, la configuration contrôlée et la compilation
préparatoire. La décision contient son chemin et son SHA-256. Le sous-dossier
`junit4-discovery` garde les sources et journaux du scanner. Un **SHA-256** est
une empreinte qui permet de détecter un changement des octets d'un fichier.

Ce premier périmètre couvre un seul module Maven `jar`, les dossiers standard
`src/test/java`, `target/classes`, `target/test-classes`, JUnit 4 standard et la
sélection Surefire par défaut. Les filtres personnalisés, catégories, providers
personnalisés, exécutions Surefire supplémentaires et propriétés de sélection
dans le POM sont refusés en découverte automatique. Les profils ou propriétés
supplémentaires passés à la commande appelante sont également refusés, car ils
ne sont pas recopiés au Maven enfant. Les paramètres `testrank.*` et
`style.color` restent acceptés. Fournir une liste explicite permet de garder
le parcours précédent.

Les classes candidates utilisant `@RunWith`, JUnit 3, JUnit 5 ou TestNG sont
signalées comme non prises en charge ; elles ne disparaissent pas silencieusement
de la liste. Une erreur de compilation ou de découverte arrête la préparation
avant toute décision de test. Le journal indique le dossier des preuves.

L'essai du 18 novembre utilise un petit projet dédié : quatre classes,
cinq méthodes, dont une héritée. Il couvre les quatre motifs de noms et
exclut une classe abstraite, un utilitaire et un test imbriqué. Les scénarios
observation et ordre appliqué réussissent chacun les cinq cas. Après suppression
du fichier d'un test, le passage suivant trouve trois classes et réussit quatre
cas ; son ancien `.class` reste dans `previous-target`. Les 14 cas rapportés
sur ces trois passages réussissent. Les sentinelles des classes ne sont
déclenchées que pendant le processus de test supervisé. Une sentinelle est ici
une petite écriture datée qui permet de vérifier le moment de l'initialisation.
Le premier essai a échoué avant toute capture parce que Windows avait retiré
les guillemets du contrat JSON transmis au superviseur. Le transport est
désormais encodé en Base64, qui conserve les octets sans ces guillemets.
Les journaux du premier essai sont gardés. Cette vérification
porte sur le fonctionnement de la découverte, pas sur une performance du modèle.

Les résultats sont dans
`data/processed/plugin-smoke/discovery-20261118/index/results.json`.
La vérification indépendante des manifestes, décisions, XML et anciens fichiers
figés est conservée dans `data/processed/plugin-smoke/discovery-20261118/verification.json`.
Les six cas de refus et le lancement explicite compatible sont documentés sous
`data/processed/plugin-smoke/discovery-guards-20261118`.
Le script `plugin/tests/discovery_smoke.py` prépare un nouveau petit projet
Git puis vérifie les trois scénarios. Les chemins par défaut désignent les
preuves déjà produites ; choisir d'autres dossiers dans le script pour une
nouvelle campagne afin de conserver celles-ci.

```mermaid
flowchart LR
    A["Sources Java"] --> B["Compilation sans tests"]
    B --> C["Classes .class · découverte"]
    C --> D["Liste scellée et scores"]
    D --> E["Exécution des tests"]
    E --> F["XML comparés à la liste"]
```

## Appliquer l’ordre proposé avec JUnit 4

La version 0.3.0 propose le mode `reorder`. Ajouter le paramètre
`-Dtestrank.mode=reorder` à la commande `run`. Le plugin résout les dépendances
de test du projet et transmet leur classpath au superviseur. Un classpath
est la liste des dossiers et bibliothèques que Java utilise pour trouver
les classes.

Le superviseur compile une petite suite JUnit dans `target/test-classes`.
Elle charge les classes candidates par leur nom et les lance séquentiellement
dans l’ordre reçu de l’API. Le Maven enfant compile normalement le projet et
ses tests, puis demande à Surefire d’exécuter cette suite. Le lancement utilise
un seul fork et désactive le parallélisme.

```powershell
& $maven -B -ntp 'io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run' "-Dtestrank.home=$testrankHome" "-Dtestrank.python=$rankPython" "-Dtestrank.classes=$classes" '-Dtestrank.project=adamfisk@LittleProxy' '-Dtestrank.mode=reorder'
```

Ce premier support vise les classes JUnit 4 standard. Les classes utilisant
un runner personnalisé via `@RunWith`, dont les suites imbriquées et les
tests paramétrés, sont refusées par le lanceur ordonné. Leurs tests doivent
être lancés en mode observation avec une liste explicite. Le code original des tests est conservé.
La suite générée et son bytecode sont archivés avec leurs empreintes, puis
les deux classes injectées sont retirées du dossier de test après exécution.

Le fichier `class-order.tsv` enregistre le début et la fin de chaque classe.
Le superviseur vérifie que chaque candidate apparaît exactement une fois,
dans l’ordre demandé, et que les XML conservent la même population de classes.
Une trace incomplète ou un écart de population fait échouer la vérification.
Si le classement ou la compilation du lanceur est indisponible avant le
lancement Maven, le reçu le précise et la sélection habituelle est utilisée.

Le registre par défaut de ce mode est `data/processed/plugin-reorder.sqlite`.
Un registre est associé à un seul mode, pour garder les contextes d’exécution
identifiables. Les résultats reçus peuvent alimenter l’historique des prochains
appels dans ce registre. Les captures dont l’ordre est imposé sont exclues de
la préparation ordinaire du jeu d’apprentissage, avec le motif
`model_order_applied`.

L’essai du 18 novembre a exécuté deux fois les quatre classes LittleProxy,
soit 22 cas réussis. Au second passage, l’ordre observé correspond à celui
du modèle.

| Classe | Position dans le shadow archivé du 14 novembre | Position réellement observée au second passage reorder |
|---|---:|---:|
| `ProxyHeadersTest` | 3 | 1 |
| `ProxyToServerConnectionUtilsTest` | 1 | 2 |
| `StopProxyTest` | 4 | 3 |
| `ProxyUtilsTest` | 2 | 4 |

Le scénario historique avec un échec a également été exécuté en mode
ordonné. Les deux classes ont été lancées dans l’ordre proposé, les huit
cas ont été conservés et l’échec a bien fait échouer Maven.

Les 93 tests ciblés du pipeline et les six tests Java/JUnit du lanceur
passent. L’API indisponible et la compilation du lanceur indisponible sont
couverts par les tests de retour à la sélection habituelle. Les premiers
essais ont demandé deux ajustements, la mise en cache du provider Surefire
`junit47:2.19.1` et la lecture de plusieurs XML par le vérificateur. Surefire
a produit un rapport par classe dans ce projet.

La référence shadow est une exécution historique. Cette comparaison vérifie
le changement d’ordre et la conservation des tests. Le temps gagné et la
capacité à remonter les échecs sur de nouveaux changements restent à mesurer.

Pour vérifier le parcours sur LittleProxy, utiliser l’environnement Python
du service et les sources locales des campagnes précédentes.

```powershell
& $rankPython -B .\plugin\tests\reorder_smoke.py
```

```mermaid
flowchart TD
    A["Maven · testrank:run"] --> B["Lire le commit, son parent et les classes"]
    B --> C["Calculer les variables et enregistrer la décision"]
    C --> D["API locale temporaire · classement et reçu daté"]
    D --> E["Maven enfant · exécution des tests"]
    E --> F["Code de sortie et rapports XML"]
    F --> G["Résultats disponibles pour une prochaine décision"]
```

## Installer et essayer sur Windows

Depuis la racine de TestRank, compiler le plugin avec Maven et le placer
dans le dépôt Maven local de la machine avec `install`. Les commandes
utilisent le JDK 8 et Maven 3.9.10 disponibles sur ce poste.

```powershell
$env:JAVA_HOME = (Resolve-Path '.\data\processed\tools\temurin8\jdk8u504-b01').Path
$maven = 'mvn'
& $maven -B -ntp -f .\plugin\pom.xml install
```

Le premier build peut télécharger l’outil Maven qui génère le descripteur
du plugin. Maven se sert de ce fichier pour découvrir `run`, `rank` et `report`.
[Documentation de Maven Plugin Plugin](https://maven.apache.org/plugin-tools/maven-plugin-plugin/)

L’essai complet prépare une nouvelle copie de LittleProxy, démarre l’API sur
un port local temporaire et lance Maven deux fois. Il utilise le modèle et
la décision du 13 novembre, ainsi que l’environnement Python du service.
Par défaut, Maven résout ses dépendances depuis le cache local.

```powershell
$rankPython = '.\data\processed\tools\rank-api-venv\Scripts\python.exe'
& $rankPython -B .\plugin\tests\smoke.py
```

Le script indique le dossier des preuves sous `data/processed/plugin-smoke`.
Il compare les scores au reçu TestRank et les résultats de Surefire
méthode par méthode. Il vérifie aussi l’ordre des classes annoncé par Maven.

## Commande du plugin

Dans le terminal du projet à tester, après avoir démarré l’API et choisi une
décision compatible, appeler les deux objectifs autour de `test`.
Le chemin Maven complet permet à Maven de trouver la version installée.

```powershell
& $maven -B 'io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:rank' test 'io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:report' "-Dtestrank.runId=$runId" "-Dtestrank.decisionSha256=$decisionSha256"
```

`$runId` et `$decisionSha256` sont l’identifiant et l’empreinte du reçu
préexécution. Utiliser les valeurs de la décision que l’on souhaite rejouer.

| Paramètre Maven | Rôle |
|---|---|
| `testrank.endpoint` | Adresse locale de `/rank`. Par défaut `http://127.0.0.1:8765/rank` |
| `testrank.runId` | Identifiant de la décision enregistrée |
| `testrank.decisionSha256` | Empreinte de la décision enregistrée |
| `testrank.modelSha256` et `testrank.snapshotSha256` | Empreintes facultatives attendues du modèle et du registre |
| `testrank.reportsDirectory` | Dossier XML. Par défaut `${project.build.directory}/surefire-reports` |
| `testrank.skip` | `true` désactive les trois objectifs |

`report` résume les fichiers présents. Pour un nouveau build, utiliser un
dossier de rapports propre afin d’écarter d’anciens résultats. Quand `test`
fait échouer Maven avant `report`, appeler `report` séparément pour résumer
les XML disponibles.

## Résultat de l’essai du 14 novembre

Sur le commit LittleProxy `070e6c1`, le classement affiché par Maven correspond
aux quatre scores de la décision du 13 novembre. Il place `ProxyHeadersTest`
en tête avec un score de 0,076. Surefire exécute cette classe en troisième
position dans les deux passages.

| Situation | Journal avant les tests | Tests réussis | Bilan après les tests |
|---|---|---:|---|
| API disponible | Les quatre scores sont affichés | 11 | 4 XML, 0 échec |
| API indisponible | Un avertissement signale le délai dépassé | 11 | 4 XML, 0 échec |

`report` a aussi été exécuté sur les fichiers archivés du 12 novembre.
Il compte un échec sur huit cas, conformément aux deux rapports XML.
Les résultats et journaux de ces essais sont sous
`data/processed/plugin-smoke/rank-report-smoke-20261114`.

## Résultat du parcours automatique du 17 novembre

Deux appels consécutifs de `run` sur la même copie de LittleProxy ont créé
deux décisions neuves. Chacun exécute les quatre classes demandées et réussit
11 cas. La deuxième décision retrouve exactement une observation passée
par classe, reçue lors du premier appel.

Le second essai conserve `target` entre les deux appels. L’archivage des
anciens XML fonctionne automatiquement et les 22 cas réussissent à nouveau.
Les 17 tests ciblés Python passent aussi. Ils couvrent le service HTTP,
le modèle, la décision avant lancement, l’historique, les erreurs et
la présence d’anciens rapports hors de la nouvelle sélection.

Le parcours a aussi été testé sur le commit historique `7062538`, dont
l’échec était déjà connu. Les rapports conservent un échec sur huit cas,
et le Maven appelant termine avec un code d’erreur. Ce scénario vérifie
la propagation de l’erreur et la conservation des preuves.

L’appel cible la configuration du POM et la liste explicite de classes.
Les profils et autres propriétés de la ligne de commande Maven appelante
ne sont pas recopiés dans le processus enfant. Le délai du processus de
test est fixé à 300 secondes dans cette version.
