# Comprendre TestRank depuis zéro

État expliqué au **4 novembre 2026**, d'après les rapports et les données
locales vérifiés. Ce guide présente l'idée, le fonctionnement prévu, les éléments
déjà construits, les difficultés et la suite. Les exemples inventés sont signalés.

## 1. L'idée de départ : obtenir plus vite un retour utile

Quand un développeur modifie un logiciel, il peut casser sans le vouloir une
fonction qui marchait auparavant. On appelle cela une **régression**.
Les **tests automatisés** exécutent des vérifications pour repérer ces problèmes.

Imagine une application avec mille vérifications. Si la vérification qui trouve
un problème est exécutée à la fin, le développeur attend longtemps avant de savoir
qu'il doit corriger son code. L'idée de TestRank est de proposer un ordre plus
utile : commencer par les classes de tests les plus susceptibles d'échouer
pour le changement en cours.

**Exemple entièrement fictif :** A prend 10 minutes, B 8 minutes, C 12 minutes
et D 1 minute. D est le seul test qui échoue. Avec A→B→C→D, le problème apparaît
après 31 minutes ; avec D→A→B→C, il apparaît après 1 minute. Si nous exécutons
tout, le total reste 31 minutes dans cet exemple. Nous avons seulement avancé
le premier retour utile. Ces nombres n'ont pas été mesurés sur notre projet.

La **priorisation** change l'ordre. La **sélection** choisit seulement une partie
des tests et peut manquer un problème ; elle demande des garanties supplémentaires.
Notre premier objectif pratique est la priorisation. Nous n'avons pas encore
mesuré de gain réel obtenu par un modèle TestRank.

## 2. Qu'est-ce qu'un test, une méthode et une classe ?

Un programme contient des instructions, le **code source**, écrites dans un
langage comme Java. Une **méthode** est un morceau de code nommé qui réalise
une opération. Une **classe** regroupe des méthodes et des données.

Une méthode de test prépare une situation, appelle le programme, puis compare
le résultat obtenu à celui attendu. Cette comparaison s'appelle une **assertion**.

Exemple fictif : une fonction d'addition reçoit 2 et 3. Le test attend 5. S'il
obtient -1, l'assertion échoue. Si le programme ne parvient pas à démarrer, on
peut avoir une erreur avant même cette comparaison.

Une **classe de tests** est un regroupement nommé de méthodes de test,
généralement défini dans un fichier `.java`. Elle peut contenir une méthode,
quatre méthodes ou beaucoup plus. TestRank travaille
d'abord au niveau **classe**. Il cherche l'ordre des classes ; il ne prédit
pas encore l'ordre individuel de chaque méthode.

```text
Projet Java
└── Classe de tests : ExempleTest
    ├── méthode : additionDeDeuxPositifs
    ├── méthode : additionAvecZero
    └── méthode : additionDeDeuxNegatifs
```

Une **exécution** est une occurrence dans le temps. Les mêmes 7 méthodes lancées
sur 3 versions donnent 21 exécutions de méthodes, tout en restant 7 méthodes
distinctes. Une **observation de classe** regroupe ce qu'un rapport dit d'une
classe lors d'un lancement précis.

## 3. TestRank, LittleProxy et jade4j : trois rôles différents

**TestRank est le projet que nous construisons. LittleProxy et jade4j sont
deux logiciels Java existants dont nous étudions les tests.** Ils existaient
avec leur code et leurs tests avant notre travail.

TestRank utilise leur historique et de nouvelles exécutions pour construire
une méthode de priorisation. LittleProxy ne devient pas le serveur de TestRank,
et jade4j ne devient pas son intelligence artificielle.

![Carte du rôle de TestRank, LittleProxy et jade4j](figures/roles-projets.png)

### LittleProxy, expliqué sans vocabulaire réseau préalable

Pour afficher une page, un navigateur envoie une **requête** à un **serveur**,
qui renvoie une **réponse**. Un serveur est un programme qui répond à des
demandes ; il peut tourner sur un autre ordinateur ou sur le même PC.

LittleProxy peut se placer entre les deux et transmettre ces échanges :

```mermaid
flowchart LR
  N["Navigateur ou client"] -->|"demande d'une page"| P["LittleProxy : intermédiaire"]
  P -->|"transmission"| S["Serveur du site"]
  S -->|"réponse"| P
  P -->|"réponse transmise"| N
```

Cet intermédiaire s'appelle un **proxy**. **HTTP** est le protocole, autrement
dit les règles de communication, utilisé pour ces demandes et réponses web.
**HTTPS** ajoute une protection des échanges avec TLS. Un **client** est le
programme qui fait la demande ; ce n'est pas forcément une personne.

LittleProxy peut transmettre ou filtrer ces messages. Un **filtre** est du code
qui examine un échange et peut le modifier ou le refuser. Un **en-tête HTTP**
est une information accompagnant le message, par exemple un type de contenu.
LittleProxy utilise **Netty**, une bibliothèque Java qui gère des communications
réseau. Un **port**, comme 8080, identifie un point de communication sur une machine.

Nous utilisons LittleProxy parce que ses tests fournissent des cas concrets
pour construire notre collecte et examiner des résultats variables. Nous n'avons
pas développé LittleProxy lui-même.

| Classe réellement étudiée | Ce qu'elle vérifie, simplement |
|---|---|
| `ProxyUtilsTest` | Des opérations utilitaires, notamment le découpage d'adresses ou d'en-têtes HTTP. |
| `ProxyToServerConnectionUtilsTest` | L'interprétation d'adresses ; un résolveur est simulé dans ce test. |
| `DirectRequestTest` | Le comportement d'un proxy local face à des requêtes qui le visent directement. Un cas attend une réponse 400 plutôt qu'une boucle sans fin. |
| `ProxyHeadersTest` | Le traitement d'un en-tête qui ne doit pas être transmis tel quel. |
| `StopProxyTest` | Des appels d'arrêt du proxy. Cela ne certifie pas l'arrêt immédiat de tous ses threads. |

Un **résolveur** recherche une adresse à partir d'un nom de machine. Le **DNS**
participe à cette association de noms et d'adresses. Un objet **simulé** remplace
ici un composant réel pour contrôler le cas testé. Un **thread** est un fil
d'exécution à l'intérieur d'un processus.

Les tests réseau démarrent parfois un serveur local, créent des clients et
attendent une réponse. Leur coût peut dépendre des initialisations, des caches
et de la charge du PC. Cela explique pourquoi un résultat de test n'est pas
automatiquement la preuve d'un défaut introduit par le dernier changement.

### jade4j, un autre type de logiciel

jade4j fabrique du **HTML**, le langage qui décrit la structure d'une page web,
à partir d'un **template** et de données. Un template est un patron de page
contenant des emplacements à remplir.

Exemple adapté de son README :

```text
Patron de page : title= pageName
Donnée : pageName = "My Bookshelf"
                    ↓ jade4j
Résultat HTML : <title>My Bookshelf</title>
```

Le mot `model` dans le README jade4j désigne les données à insérer dans la page.
Il ne désigne pas un modèle d'apprentissage automatique.

Nous avons sélectionné trois classes : `ArgumentSplitterTest` (5 méthodes de
découpage de paramètres), `JadeEscapeTest` (1 méthode sur un cas précis de
caractères antislashs) et `BooleanUtilTest` (1 méthode de conversion en vrai/faux).
Par exemple, un découpage doit éviter de couper une virgule placée à l'intérieur
d'une chaîne entre guillemets. Ce sont des tests de petites fonctions de jade4j,
pas une validation de toutes ses fonctionnalités.

jade4j sert à vérifier que notre chaîne fonctionne sur un **deuxième projet**.
Trois versions et sept mêmes méthodes constituent un contrôle du pipeline ;
ce petit lot ne démontre pas qu'un modèle se généraliserait à tout nouveau projet.

## 4. Les outils autour des projets Java

| Élément | Rôle concret | Image pour le retenir |
|---|---|---|
| Java | Langage dans lequel LittleProxy et jade4j sont écrits. | La langue du programme étudié. |
| JDK | Boîte à outils Java contenant notamment le compilateur et le lanceur. | L'atelier Java. |
| Compilation | Transformation des sources en bytecode exécutable par Java. | Préparer le programme avant de le lancer. |
| JVM | Machine virtuelle Java qui exécute ce bytecode dans un processus. | Le moteur en fonctionnement. |
| Maven | Organise dépendances, compilation et lancement des tests. | Le coordinateur de construction. |
| `pom.xml` | Configuration Maven : bibliothèques, versions, plugins, options. | La recette de construction. |
| Dépendance | Bibliothèque réutilisée par le projet, par exemple Netty. | Une pièce déjà fabriquée. |
| JUnit | Bibliothèque qui définit et exécute les vérifications Java. | Le cadre des tests. |
| Surefire | Plugin Maven qui lance les tests et écrit leurs rapports. | Le responsable du passage des tests. |
| Enforcer | Plugin Maven qui contrôle des règles de construction. | Un contrôle préalable. |
| Python | Langage de nos scripts de collecte, contrôle et préparation. | Nos outils d'analyse. |
| `.venv` | Environnement Python local au projet. | Une boîte séparée pour ses outils Python. |

Un **processus** est un programme en cours d'exécution. Maven peut créer une
autre JVM pour les tests : c'est ici un **fork**. Avec `forkCount=0`, les tests
tournent dans la JVM Maven ; cela change leur isolation et doit être enregistré.

Le **tas Java** est une zone de mémoire utilisée pour les objets. `-Xmx` demande
un maximum pour cette zone, pas pour toute la mémoire du processus. Le **cache**
garde des éléments déjà obtenus : une bibliothèque téléchargée, une classe
initialisée, une réponse de résolution. Un premier lancement peut donc différer
des suivants même à code identique.

## 5. Git : suivre précisément les versions

Un **dépôt Git**, ou repository, conserve des versions du code. Un **commit**
est une version enregistrée avec un identifiant, souvent présenté par ses sept
premiers caractères. Par exemple, `43ee962` est une écriture courte d'un commit
LittleProxy, pas un score ni un identifiant de test.

Le **parent** est une version précédente reliée au commit. Un **diff** décrit
les fichiers et les lignes modifiés entre deux versions. Le **HEAD** indique
la version actuellement sélectionnée dans une copie de travail.

Un **clone** est une copie du dépôt. Nos **workspaces** sont des copies isolées
où nous sélectionnons et exécutons les versions. Nous conservons les sources
brutes à part. Une fusion peut avoir plusieurs parents ; nos comparaisons
récentes utilisent le premier parent exact, enregistré explicitement.

Deux identifiants peuvent se ressembler mais avoir des rôles différents : le
SHA d'un commit Git identifie un objet Git ; une empreinte SHA-256 de fichier
sert dans notre pipeline à vérifier son contenu. Il ne faut pas les confondre.

## 6. CI, build et job : ce que signifient les anciens résultats

La **CI**, intégration continue, automatise des contrôles après un changement
de code. Travis CI est le service qui a produit les exécutions historiques
présentes dans nos archives.

Un **build** désigne un ensemble de travail automatisé autour d'une version.
Un build peut comporter plusieurs **jobs** : par exemple un lancement avec
Java 7 et un autre avec Java 8. Ces jobs peuvent fonctionner en parallèle.
Chaque job peut exécuter plusieurs classes, contenant elles-mêmes des méthodes.

```mermaid
flowchart TD
  C["Version du code"] --> B["Build CI"]
  B --> J1["Job 1 : configuration Java A"]
  B --> J2["Job 2 : configuration Java B"]
  J1 --> CL["Plusieurs classes de tests"]
  CL --> M["Plusieurs méthodes par classe"]
```

Le job `6029914` rencontré dans ton script est un identifiant de lancement
Travis. Le nom `org.littleshoot.proxy.RegexHttpRequestFilterTest` est le nom
complet d'une classe. Les points séparent les éléments du **package**, un
espace de noms qui organise les classes et évite des noms ambigus.

Une ligne de notre CSV historique décrit une observation de classe dans un job.
Elle ne décrit ni un projet entier ni nécessairement une méthode unique.

| Colonne historique | Signification |
|---|---|
| `travisJobId` | Identifiant du job. |
| `testName` | Nom rapporté de la classe. |
| `index` | Position rapportée dans la séquence du job ; pas une date. |
| `duration` | Durée rapportée pour cette observation. |
| `count` | Nombre de méthodes/cas rapportés. |
| `failures` | Comparaisons attendues/obtenues qui ont échoué. |
| `errors` | Erreurs signalées pendant les tests, dont certains dépassements de délai. |
| `skipped` | Tests déclarés ignorés ; ils ne doivent pas être assimilés à des réussites exécutées. |

Un code de sortie Maven non nul peut signifier une erreur de compilation, de
dépendance ou de tests. Sans rapport XML, on ne conclut pas qu'une classe précise
a échoué. C'est exactement le cas de la première tentative jade4j.

## 7. Les deux sources de données que nous avons aujourd'hui

### A. Les archives historiques

**RTPTorrent** est un jeu de données de résultats de tests, provenant de
20 projets Java. Un **dataset** est simplement un ensemble de données à étudier.
Ce n'est pas un logiciel lancé à la place de LittleProxy. Le nom n'indique pas
que nous développons un client de téléchargement BitTorrent.

**TravisTorrent** apporte des métadonnées CI : informations qui décrivent le
contexte des résultats, comme le build, les commits associés et une date de début.
Nous avons rapproché les archives par projet et identifiant de job.

Un **CSV** est un tableau stocké sous forme de texte. **SQLite** est une base
relationnelle rangée dans un fichier local ; elle permet de relier des tables
et de rechercher des lignes sans tout charger dans un grand tableau en mémoire.
**SQL** est le langage utilisé pour ces requêtes.

L'inspection a parcouru **23 112 540 lignes**, dont 17 invalides, sur 20 projets.
Elle a trouvé **110 126 jobs**. Cela ne signifie pas que nous avons compilé
20 projets : nous avons d'abord analysé leurs fichiers de résultats.

Les tables `untreated` représentent une baseline fournie avec le dataset,
c'est-à-dire un traitement de référence sans la priorisation que l'on cherche
à étudier. Nous les avons utilisées pour retrouver des correspondances de build.
Elles ne sont ni des données « sales » à jeter ni une liste exhaustive des jobs.

Initialement, elles ne reliaient que **6 198 jobs** à des builds. Les archives
complémentaires ont porté ce nombre à **66 447**, soit 60,34 % des 110 126 jobs.
Il reste **43 679 jobs** incomplets pour ce rapprochement.

![Correspondances historiques de jobs retrouvées](figures/couverture-jobs-builds.png)

**Limite persistante : les dates de fin historiques ne sont pas établies.**
Retrouver un build et son début ne dit pas à quel instant son résultat est devenu
disponible. Ces 66 447 correspondances ne sont donc pas 66 447 exemples prêts
pour un entraînement temporel certifié.

### B. Les nouvelles captures locales

Une **capture prospective** signifie que nous enregistrons ce qui est connu,
puis lançons les tests, puis recevons leurs résultats. Nous connaissons ainsi
la chronologie réelle de cette nouvelle exécution.

Nous exécutons d'anciens commits aujourd'hui, avec nos outils et notre PC.
Ce sont de **nouvelles mesures locales**, pas la récupération des heures de fin
des anciens jobs Travis. Les deux sources restent distinctes.

## 8. Comment fonctionne la chaîne déjà construite ?

Voici le déroulement simplifié d'une capture récente avec décision :

![Carte de la chaîne de traitement avant et après les tests](figures/chaine-testrank.png)

Le **runner** supervise le lancement : commandes, versions, début/fin du
processus, délai global et sorties. Le **collecteur** lit et archive les XML.
Le **registre** garde les runs, rapports, observations, décisions et provenance.
Une **provenance** permet de retrouver d'où vient une valeur et comment elle
a été obtenue. Un **run** est un lancement identifié dans ce registre.

Un fichier **XML** décrit les résultats des tests dans une structure de balises.
Un fichier **JSON** décrit les paramètres, décisions ou résultats sous forme
de champs et listes. Un **log** est le journal textuel de ce qu'un outil a affiché.
Ces trois formes se complètent ; une phrase « BUILD SUCCESS » n'est pas toute
la preuve d'une population de tests exécutée.

Les archives XML sont copiées et vérifiées par empreinte. Les sorties des
versions précédentes sont conservées avant de réutiliser un dossier `target`.
Un **snapshot** est une copie figée de la base pour rejouer un audit sur exactement
les mêmes données. **Reproductible** signifie ici que l'on peut retrouver les
entrées, règles et calculs ; cela ne promet pas les mêmes durées réseau à chaque fois.

## 9. Features, labels et modèle : l'IA envisagée

Une **feature**, ou variable d'entrée, est une information utilisée pour décider.
Pour une classe, nous avons notamment calculé le nombre de résultats antérieurs,
le nombre et la proportion d'échecs antérieurs, les durées connues et des
informations sur les changements Git. Une proximité de noms est un signal
simple ; elle ne prouve pas une dépendance réelle entre les fichiers.

Un **label**, ou cible, est la réponse observée que l'on voudrait apprendre
à prédire : `1` pour une classe avec échec/erreur observé, `0` pour une classe
admissible sans échec observé, `NULL` si l'attribution est inconnue ou ambiguë.
`NULL` ne veut pas dire zéro. Un label 0 ne prouve pas que tous les scénarios
possibles du logiciel fonctionnent.

Un **modèle de machine learning** apprendrait sur des exemples anciens à
associer ces variables à un risque. Il pourrait ensuite produire un score pour
des classes sur un nouveau changement. Le **classement** ordonnerait ces scores.
Ce modèle n'est pas encore entraîné et aucun score de probabilité fiable n'est
disponible aujourd'hui.

Nous avons construit cinq **heuristiques**, c'est-à-dire des règles simples,
servant de points de comparaison :

1. Garder la liste déclarée des classes.
2. Mélanger cette liste de manière reproductible avec une graine aléatoire.
3. Placer d'abord les classes ayant des échecs passés.
4. Placer d'abord celles dont les durées historiques sont courtes.
5. Favoriser la proximité des noms avec les fichiers Java modifiés.

La **graine** fixe le tirage pseudo-aléatoire pour le retrouver. Ces règles
ne sont pas un modèle appris. Dans les lots de comparaison, leurs ordres ont
été enregistrés avant les tests puis **simulés** sur les résultats reçus.
Ils n'ont pas été tous imposés à Maven. La liste déclarée n'est donc pas
automatiquement l'ordre d'exécution réel annoncé par Surefire.

Changer réellement l'ordre peut aussi changer les durées ou les issues des
tests. Une simulation qui réutilise les mêmes résultats n'établit donc pas
un gain réel de temps. Les essais d'ordre du diagnostic ont un autre rôle
et restent séparés de ces comparaisons.

## 10. Pourquoi le respect du temps est indispensable

La **fuite temporelle** consiste à utiliser, pour une décision passée, une
information qui n'était pas encore disponible à cet instant. C'est comme
prétendre réussir un examen après avoir lu les réponses.

Exemple fictif :

```text
09 h 00 : résultat ancien reçu → utilisable à 10 h
10 h 00 : décision pour le nouveau lancement
10 h 01 : lancement des tests
10 h 05 : nouveau résultat reçu → ne devait pas servir à la décision de 10 h
```

La date d'enregistrement d'un commit ne dit pas quand ses tests ont terminé.
Et si plusieurs jobs tournent en parallèle, additionner leurs durées à l'heure
de début ne fournit pas une fin certifiée du build.

Nous exigeons donc des résultats reçus **strictement avant** le début stocké
de la décision cible. Nous conservons la décision avant le processus Maven.
Sur les reprises jade4j, chaque classe avait successivement 0, puis 1, puis
2 résultats antérieurs admissibles. La tentative sans XML n'a pas contribué.

Un futur découpage devra aussi conserver ensemble les répétitions d'un même
couple **projet + commit**. Sinon, le modèle pourrait revoir à l'évaluation une
version déjà présente à l'entraînement. Les labels d'entraînement devront être
disponibles avant les décisions évaluées. Les groupes exportés ne sont pas
encore des partitions entraînement/validation/test.

## 11. Ce qui a été fait depuis le début

| Période | Travail réalisé | Pourquoi cette étape était nécessaire |
|---|---|---|
| 9 octobre | Environnement, dépôt et cadrage. | Définir le problème et disposer des outils. |
| 23 octobre | Inspection des résultats des 20 projets. | Comprendre les colonnes, volumes et erreurs de format. |
| 23 octobre | Rapprochement de deux archives de métadonnées CI. | Passer de 6 198 à 66 447 correspondances job/build sans inventer les fins absentes. |
| 24 octobre | Contrôle des répétitions LittleProxy puis audit général. | Distinguer répétition d'une classe et copie strictement identique. |
| 24–26 octobre | Normalisation et labels candidats LittleProxy. | Organiser les données, conserver leur origine et laisser les cas ambigus à réviser. |
| 26 octobre | Recherche des classes dans les sources Git archivées. | Vérifier si le nom rapporté correspond à une déclaration de classe ; ce contrôle statique ne prouve pas l'exécution CI. |
| 31 octobre | Premières exécutions réelles et runner Maven. | Produire nos propres résultats avec une chronologie connue. |
| 31 octobre | Variables historiques et première décision avant tests. | Utiliser seulement le passé réellement disponible. |
| 1er novembre | Variables de changement et cinq classements simples. | Disposer de comparaisons de référence avant un modèle appris. |
| 2 novembre | Répétitions à commit fixe et contrôles de délai. | Examiner les variations sans changer le code. |
| 4 novembre | Sonde interne, huit essais contrebalancés, puis jade4j. | Localiser des coûts et vérifier le pipeline sur un deuxième projet. |
| 4 novembre | Qualification préparatoire par lignes et groupes. | Distinguer résultat connu, données préparées et véritable jeu d'entraînement validé. |

### Ton premier contrôle de doublons, replacé dans l'ensemble

Le CSV LittleProxy contient **15 799 observations** et **15 772 couples
job/classe**. La différence vient de 27 couples présents deux fois, soit
54 observations concernées. Ce ne sont pas des copies strictement identiques :
des durées, positions et parfois des comptages diffèrent.

Dans ton exemple, la même classe du job 6029914 apparaissait aux positions
0 et 17, avec des durées 0,608 s et 0,047 s. Les deux observations rapportaient
zéro failure et zéro error. Le contrôle n'a pas prouvé la raison de cette
répétition ; nous n'avons donc pas supprimé arbitrairement une des lignes.

Après préparation, les 15 772 couples donnent **14 726 labels candidats**
(14 539 sans échec observé et 187 avec échec) et **1 046 couples à réviser**.
Ces labels historiques ne deviennent pas automatiquement des exemples
temporels utilisables, puisque les fins CI restent absentes.

## 12. Les problèmes rencontrés et ce que nous avons fait

| Problème | Explication simple | Réponse apportée | Situation actuelle |
|---|---|---|---|
| Très gros CSV et valeurs invalides | Tout charger en mémoire serait coûteux ; certaines durées sont illisibles. | Lecture progressive, validation, compteurs et exclusions explicites. | Inspection effectuée ; sources conservées. |
| Peu de liens job/build dans `untreated` | Une grande partie du contexte manquait ; l'échantillon retrouvé était biaisé vers les échecs. | Croisement de deux archives, par projet et job. | Couverture améliorée à 60,34 %, encore partielle. |
| Dates de fin CI absentes | Impossible de certifier quand un résultat historique était connu. | Refus de fabriquer une fin ; nouvelles collectes locales horodatées. | Blocage historique toujours présent. |
| Classes répétées et noms ambigus | Même nom plusieurs fois ne signifie pas copie inutile. | Conservation des observations et labels inconnus pour révision. | Pas de fusion arbitraire. |
| Source `prepare_targets.py` absente malgré d'anciennes sorties | Les résultats seuls ne permettaient pas de rejouer le calcul. | Source rétablie à partir du contrat, tests et recoupement de chaque résultat. | Étape reproductible restaurée ; cause de l'absence non établie. |
| Java 21 incompatible avec les anciennes configurations | Un logiciel ancien n'utilise pas forcément les options du Java récent. | JDK 8 portable sélectionné pour les enfants, sans changer Java global ni le POM. | Captures récentes exécutées avec ce contexte enregistré. |
| Anciennes dépendances absentes du cache | Maven ne pouvait pas tout construire immédiatement. | Téléchargements et conservation des logs. | Les lots ont ensuite pu compiler. |
| Allocation de mémoire Java impossible sur une tentative | La JVM demandait trop de mémoire disponible. | Option bornée du runner pour le tas des processus enfants. | Ne garantit pas que tout le processus consomme seulement ce maximum. |
| Timeouts LittleProxy variables | Une méthode dépasse parfois 5 secondes, même à code fixe. | Répétitions, contrôles d'ordre, traces et sonde séparés. | Cause précise non établie. |
| Sonde pouvant préchauffer une recherche de nom | L'observateur peut changer ce qu'il mesure. | Limite DNS documentée, traces conservées, pas de conclusion causale forcée. | Un contrôle sans ce préchauffage reste à faire. |
| Ancienne décision de diagnostic portant un libellé inexact | Elle annonçait un ordre non contrôlé alors qu'un ordre avait été demandé. | Décision conservée et écart documenté ; gardes ajoutées au runner/simulateur. | Ce contrôle n'est pas utilisé comme comparaison de classement. |
| Premier lancement jade4j sans XML | La JVM Surefire séparée s'arrête avant les méthodes. | Échec de lancement conservé ; nouveau protocole et reprise avec `forkCount=0`. | Trois reprises réussies ; cause exacte de l'arrêt initial inconnue. |
| Trop peu d'échecs variés pour le ML | Un petit pilote peut produire des scores trompeurs. | Qualification explicite, groupes projet/commit, aucun entraînement lancé. | Collecte à élargir avant le modèle. |

Un **timeout** est un dépassement du délai accordé. Le délai JUnit de 5 secondes
concerne une méthode de test ; le délai global du superviseur Maven est autre
chose. Dépasser le premier ne veut pas dire que le second a expiré.

Les diagnostics du 2 novembre ont montré la même méthode en erreur puis sans
erreur à code fixe. Cela révèle une sensibilité aux conditions d'exécution,
pas automatiquement une faute du dernier commit. Un test souvent appelé
**flaky** varie de résultat sans changement pertinent apparent ; il faut
étudier les causes et le contexte avant de le classer définitivement ainsi.

## 13. Que disent exactement les mesures récentes LittleProxy ?

La **sonde Java**, ou agent, ajoute des points de mesure au bytecode chargé
en mémoire. Elle ne modifie pas les sources ni le POM du logiciel étudié,
mais peut influencer son exécution. L'**instrumentation** est cette insertion
de points d'observation.

Huit lancements au même commit ont alterné deux contextes dans l'ordre
**A B B A B A A B** : A fait passer DirectRequestTest en premier ; B la fait
passer en dernier. Quatre essais par contexte contrebalancent leur position
dans le lot, sans supprimer tous les effets de cache ou de charge machine.

Pour sa première méthode étudiée, la médiane du corps est **2,724 s en premier**
contre **0,170 s en dernier**. Pour le démarrage du proxy : **1,377 s** contre
**0,032 s**. Une **médiane** est la valeur centrale des mesures triées, moins
influencée qu'une moyenne par une seule valeur extrême.

Les huit lancements instrumentés n'ont rapporté aucun timeout. Cela ne prouve
pas qu'il soit corrigé : les anciennes erreurs n'ont simplement pas été
reproduites dans ce contexte. Les intervalles mesurés peuvent s'emboîter,
donc leurs médianes ne s'additionnent pas.

La sonde obtient un identifiant de processus par un chemin du JDK 8 qui peut
déjà rechercher le nom de la machine. Elle peut donc remplir un cache avant
les tests. Les faibles durées observées de recherche du nom de machine ne permettent pas
d'exclure DNS comme contributeur aux anciens ralentissements sans sonde.
Une phase sans retour normal reste inconnue ; elle n'est ni mise à zéro
ni automatiquement déclarée bloquée. Le résultat JUnit/XML reste conservé.

## 14. L'état actuel, sans mélanger les compteurs

Le développement de TestRank est actuellement centré sur les **fondations
de données et d'expérimentation**. Le futur produit complet n'est pas livré.

| Ensemble | Contenu vérifié | Ce que ce nombre ne signifie pas |
|---|---|---|
| Archives historiques | 20 projets inspectés, environ 23,1 millions de lignes. | 20 logiciels compilés localement ou un jeu temporel prêt. |
| Registre principal local | 11 tentatives : 10 avec rapports, 1 sans rapport ; 2 projets. | 11 versions toutes différentes et réussies. |
| Résultats du registre principal | 32 observations de classes, 97 exécutions de méthodes, 8 décisions. | 97 méthodes différentes ou 97 projets. |
| Erreurs de méthode dans ce registre | 5 anciennes erreurs de délai LittleProxy, sur 3 observations de classe. | 5 défauts logiciels distincts établis. |
| Diagnostic séparé du 2 novembre | 5 runs, 25 observations de classes, 75 exécutions de méthodes. | Des lignes ajoutées aux 97 méthodes principales. |
| Diagnostic séparé du 4 novembre | 8 runs, 40 observations de classes, 120 exécutions de méthodes. | Une preuve de gain CI ou de correction des timeouts. |
| Code de TestRank | Dernière suite complète : 378 tests automatisés réussis. | 378 résultats LittleProxy/jade4j pour entraîner le modèle. |

Les 378 tests vérifient **nos scripts TestRank** : lecture des données, rejets,
chronologie, empreintes, supervision, calculs et gardes. Les tests Java étudiés
vérifient **LittleProxy et jade4j**. Ce sont deux étages de contrôle différents.

L'inventaire de qualification contient 35 lignes : 32 observations réelles plus
3 classes attendues sans résultat dans la tentative jade4j interrompue.
Il prépare 24 lignes disposant de la décision et du contexte requis ; 11 restent
à réviser. Les labels sont 29 zéros, 3 uns et 3 inconnus. Les deux façons de compter
ne sont pas interchangeables : un résultat connu peut manquer d'un plan avant tests.

![Deux lectures des mêmes 35 lignes de qualification](figures/qualification-locale.png)

Ces 24 lignes sont réparties sur 6 groupes préparés projet/commit. Ce nombre
est encore trop petit et dominé par peu de cas d'erreur. `training_ready=false`
signifie explicitement « pas encore prêt pour entraîner ».

| Élément du projet | État réel |
|---|---|
| Inspection, récupération, audit, normalisation | Implémentés et exécutés sur les périmètres documentés. |
| Collecteur Maven local et archivage | Implémentés, utilisés sur LittleProxy et jade4j. |
| Variables historiques et de changement | Implémentées sur le pilote local. |
| Cinq règles de classement et simulations | Implémentées ; performances générales non démontrées. |
| Diagnostic de délai et instrumentation | Réalisés ; cause initiale non établie. |
| Qualification des lignes/groupes | Préparatoire ; aucune partition d'apprentissage créée. |
| Modèle appris | Aucun entraînement effectué. |
| API/service de classement | Prévu, pas implémenté. |
| Plugin Maven TestRank | Prévu, pas implémenté. Surefire est un plugin existant d'un autre projet. |
| Backend, dashboard, automatisation MLOps | Répertoires de préparation/projets futurs, pas un produit utilisable. |

## 15. Cartographie des dossiers : où vit chaque chose ?

L’arborescence ci-dessous part de la racine du dépôt TestRank.

```text
testrank/
├── README.md            → porte d'entrée et commandes
├── docs/                → explications, politiques, protocoles, résultats
├── ml/                  → code Python de données/expérimentation
│   ├── scripts/         → programmes qui inspectent, collectent et calculent
│   ├── tests/           → contrôles automatisés de ces programmes
│   ├── instrumentation/ → sonde Java de mesure
│   └── data/            → emplacement ML préparatoire ; voir data/ pour les lots
├── data/
│   ├── raw/             → archives sources conservées
│   └── processed/       → bases, copies de projets, outils et résultats dérivés
│       ├── workspaces/  → clones Git utilisés pour les nouvelles exécutions
│       ├── tools/       → notamment le JDK 8 portable
│       ├── prospective.sqlite → registre principal
│       ├── prospective.sqlite.reports/ → XML archivés du registre
│       ├── timeout-diagnostics/ → diagnostic du 2 novembre, séparé
│       ├── phase-diagnostics/   → diagnostic instrumenté, séparé
│       └── expansion/          → preuves jade4j et qualification
├── plugin/              → prévu pour le futur plugin Maven TestRank
├── backend/             → prévu pour les fonctions serveur
├── dashboard/           → prévu pour l'interface visuelle future
├── infra/               → préparation d'infrastructure ; pas de déploiement livré
├── .venv/               → Python local du projet
├── .git/                → historique et métadonnées Git
├── .gitignore           → règles des fichiers exclus de Git
├── .idea/               → configuration locale d'éditeur
├── tmp/                 → scripts ponctuels, vérifications et intermédiaires
└── output/              → espace pour des livrables générés
```

Un répertoire vide ou préparé n'est pas une fonctionnalité livrée.
Les gros jeux de données, outils et résultats détaillés restent locaux, hors
du suivi Git. Cela évite de les confondre avec les sources versionnées du code.

### Les scripts, traduits en actions

| Fichier dans `ml/scripts/` | Son rôle |
|---|---|
| `inspect_dataset.py` | Lire les CSV et dresser l'inventaire initial. |
| `fetch_travistorrent.py` | Télécharger/reprendre les archives de contexte CI et vérifier leur contenu. |
| `recover_metadata.py` | Relier projets/jobs/builds/commits et stocker le contexte. |
| `check_duplicates.py` | Notre premier exercice de contrôle des répétitions LittleProxy. |
| `audit_dataset.py` | Contrôler les anomalies et répétitions sur les gros lots. |
| `normalize_dataset.py` | Organiser les observations sources et leurs relations sans effacer leur origine. |
| `prepare_targets.py` | Proposer les labels historiques et signaler les cas à réviser. |
| `target_snapshot.py` | Centraliser les lectures vérifiées, empreintes et publications de captures. |
| `audit_test_identities.py` | Chercher les déclarations de classes dans les versions Git disponibles. |
| `collect_prospective.py` | Commencer/terminer une collecte et archiver les rapports XML. |
| `run_maven_capture.py` | Superviser Maven, ses options et la chronologie du lancement. |
| `prospective_features.py` | Calculer les variables à partir du passé admissible. |
| `comparison_plan.py` | Calculer le contexte de changement et les cinq ordres de référence. |
| `evaluate_comparisons.py` | Vérifier puis simuler les ordres enregistrés avant les tests. |
| `audit_timeout_repeats.py` | Comparer les répétitions et les timeouts à commit fixe. |
| `audit_phase_timings.py` | Contrôler les traces internes et résumer les durées mesurées. |
| `qualify_prospective.py` | Distinguer lignes préparées, exclusions, labels et groupes futurs. |

### Les tables principales du registre local

| Table | Ce qu'elle range |
|---|---|
| `runs` | Une tentative de lancement, sa version et son état. |
| `run_reports` | Les rapports XML rattachés au run, leurs chemins et empreintes. |
| `observations` | Les résultats rapportés pour les classes et méthodes. |
| `decisions` | Les variables et ordres enregistrés avant l'exécution, quand ce mode était utilisé. |
| `provenance` | Les commandes, versions et preuves de contexte. |

Les relations évitent de recopier toutes les informations dans chaque ligne.
Une **jointure** relie des tables. Une mauvaise jointure peut multiplier
artificiellement les observations si un job correspond à plusieurs commits ;
nos relations sont conservées séparément pour ne pas confondre ces nombres.

## 16. Ce qui manque et dans quel ordre avancer

1. **Élargir et qualifier les données locales.** Plus de versions, de classes
   et d'échecs exploitables ; garder la chronologie et expliquer les exclusions.
   Les conditions de réutilisation du dataset RTPTorrent restent aussi à confirmer
   avant une redistribution : la licence du code TestRank ne règle pas celle
   des données externes.
2. **Poursuivre les contrôles de contexte.** Pour LittleProxy, comparer des
   références sans sonde et un diagnostic sans préchauffage du nom de machine.
3. **Définir les partitions temporelles.** Entraînement sur les données
   réellement disponibles dans le passé, validation pour les choix, test pour
   l'évaluation finale ; conserver les groupes projet/commit ensemble.
4. **Évaluer les règles simples.** Plusieurs tirages aléatoires, résultats par
   projet et incertitude ; ne pas se contenter d'un cas qui semble favorable.
5. **Entraîner un premier modèle seulement quand les données le permettent.**
   Le comparer aux règles avec la même population et le même découpage.
6. **Construire le service et le plugin Maven TestRank.** Rendre le classement
   utilisable par un autre programme puis dans un build ; prévoir des replis
   lorsque l'information est insuffisante.
7. **Mesurer réellement l'ordre et les temps.** Vérifier les échecs détectés
   tôt, le coût de TestRank et les effets d'ordre au lieu d'assimiler simulation
   et gain réel.
8. **Ajouter ensuite interface et MLOps.** Suivre les résultats, versions du
   modèle, dégradations et réentraînements quand le cœur fonctionne.

Le **rappel des échecs** indique quelle part des classes en échec est retrouvée
dans un sous-ensemble ou un préfixe de la liste. Sans classe en échec, ce rappel
reste inconnu pour cette mesure : on ne met pas artificiellement 100 %.
L'**APFD** mesure la précocité de détection de défauts distincts. Nos simples
erreurs de méthodes ne fournissent pas un inventaire de tels défauts, donc
nous ne fabriquons pas cette métrique.

Une **API** est une interface qu'un programme appelle. Le service de classement
prévu serait accessible par une API, par exemple avec FastAPI. Le **backend**
désigne les traitements côté serveur ; le **dashboard** une interface de suivi.
**MLOps** regroupe les pratiques de versionnement, suivi et renouvellement des
modèles. DVC et MLflow sont envisagés pour suivre données/expériences/modèles ;
ils ne sont pas présentés ici comme une chaîne déjà intégrée. Spring Boot et
React font partie de l'architecture future envisagée, pas d'un service livré.

## 17. Les noms techniques de ton idée initiale : ce qui était envisagé

Ton texte de départ décrivait une architecture complète, plus large que la
partie déjà développée. Voici comment lire les autres noms sans les prendre
pour des fonctionnalités livrées.

| Terme du plan initial | Explication et rôle envisagé |
|---|---|
| Open-source | Code publié avec une licence qui définit les droits d'utilisation et de modification. Le dépôt TestRank contient une licence MIT ; les données et dépendances ont leurs propres conditions. |
| LightGBM | Famille d'outils d'apprentissage par arbres, envisagée pour apprendre les scores de classement. Aucun modèle LightGBM n'a été entraîné ici. |
| Classification binaire | Apprendre à distinguer deux catégories, ici échec observé ou absence d'échec observé. Elle serait une piste de comparaison au classement. |
| Ranking | Apprendre un ordre entre plusieurs candidats pour un même contexte. L'ordre est l'objectif ; un score n'est pas automatiquement une probabilité bien calibrée. |
| Ablation | Refaire une évaluation en retirant une famille de variables pour voir ce qu'elle apporte. Ce travail reste à faire. |
| Généralisation | Vérifier si la méthode fonctionne sur des versions ou projets différents de ceux utilisés pour apprendre. Deux petites collectes ne la démontrent pas. |
| SHAP | Méthode pour expliquer la contribution de variables à une prédiction du modèle. Aucun modèle à expliquer n'est disponible actuellement. |
| Bootstrap / intervalle de confiance | Rééchantillonner des données pour estimer l'incertitude d'une mesure, en respectant leur structure. Ce n'est pas une garantie de performance future. |
| PostgreSQL | Serveur de base de données envisagé pour le produit. Le pilote utilise actuellement des fichiers SQLite locaux. |
| Parquet | Format de fichiers tabulaires pensé pour l'analyse de données. Ce n'est pas le format du registre pilote actuel. |
| DVC | Outil envisagé pour versionner les données et reproduire des étapes de calcul. Les empreintes et snapshots locaux actuels ne constituent pas une intégration DVC. |
| MLflow | Outil envisagé pour suivre les expériences, paramètres, résultats et versions de modèles. Pas de chaîne MLflow opérationnelle annoncée. |
| Model registry | Catalogue des modèles enregistrés, avec leurs versions. À distinguer de notre registre SQLite actuel, qui catalogue surtout des exécutions et décisions. |
| Champion / challenger | Modèle utilisé comme référence et modèle candidat à comparer. Ces rôles n'existent pas encore dans un service TestRank. |
| Mode shadow, ou ombre | Calculer des propositions sans influencer l'exécution réelle. Utile pour observer avant d'activer un futur modèle ; un service en mode ombre n'est pas encore livré. |
| Mode reorder | Réordonner les tests exécutés. Il faudra vérifier l'application réelle de l'ordre et ses effets. |
| Mode select | Exécuter seulement certains tests, avec le risque d'omettre un échec. Il demanderait des garde-fous plus importants. |
| Dérive | Changement des données ou des comportements au fil du temps pouvant dégrader le modèle. |
| Evidently | Outil envisagé pour analyser cette dérive et des indicateurs ; aucune surveillance en production n'est présente. |
| Docker | Outil pour emballer une application et son environnement dans un conteneur. Les captures décrites ici ont été lancées localement sous Windows, pas dans une chaîne Docker livrée. |
| GitHub Actions | Service d'automatisation envisagé pour des contrôles et réentraînements planifiés. Aucune boucle de réentraînement n'est installée. |
| Spring Boot / Flyway | Outils envisagés pour le backend Java et l'évolution contrôlée de son schéma de base. Pas de backend TestRank fonctionnel à ce stade. |
| React | Bibliothèque envisagée pour le tableau de bord dans le navigateur. Aucun dashboard utilisable n'est livré. |
| JGit | Bibliothèque Java envisagée pour lire Git dans le futur plugin. Les scripts du pilote utilisent actuellement des commandes Git. |
| ClassOrderer / PostDiscoveryFilter | Pistes du plan initial autour de JUnit 5 pour ordonner ou filtrer des classes. Leur compatibilité et leur intégration restent à valider ; nos projets historiques utilisent JUnit 4. |
| ServiceLoader | Mécanisme Java de découverte d'extensions, envisagé pour enregistrer de tels composants. Aucun branchement TestRank de ce type n'est livré. |
| `testrank:rank` / `testrank:report` | Noms envisagés de commandes du futur plugin Maven : obtenir un classement puis remonter les résultats. Ces commandes n'existent pas encore dans un plugin installé. |
| PIT / mutation | Piste facultative : modifier volontairement le code pour créer des fautes artificielles et voir quels tests les détectent. Aucun mutant n'a été injecté dans les lots décrits ; ces résultats devraient être séparés des échecs naturels. |
| `maven-invoker-plugin` | Outil envisagé pour tester le futur plugin Maven en lançant de petits projets exemples. Le plugin TestRank lui-même reste à construire. |

Un **garde-fou** est une règle qui empêche une décision injustifiée ou un
comportement indésirable. Nous avons déjà des gardes sur les dates, les empreintes
et la séparation des diagnostics. Le futur mode de sécurité du produit serait
autre chose : revenir à un comportement convenu si le service est indisponible
ou si les informations manquent. Il n'est pas livré aujourd'hui.

Le plan initial parlait de données antérieures au commit. Nous avons précisé
la règle opérationnelle : pour une décision de test, il faut des résultats
**effectivement disponibles avant cette décision**. Le commit est une version
du code ; ce n'est pas une preuve de réception des résultats. C'est une précision
de méthode indispensable pour une évaluation honnête.

## 18. Questions pour vérifier que tu as compris

**LittleProxy est-il notre intelligence artificielle ?** Non. C'est un logiciel
Java de proxy dont nous étudions les tests pour construire TestRank.

**Pourquoi faut-il des échecs dans les données ?** Pour étudier la détection
précoce d'un problème, il faut des exemples où un problème est observé.
Uniquement des réussites ne permettent pas d'évaluer cette capacité.

**Pourquoi ne pas supprimer toutes les répétitions ?** Elles peuvent représenter
des observations différentes. Sans preuve de copie inutile, les effacer détruirait
de l'information et pourrait changer les labels.

**Pourquoi ne pas entraîner immédiatement avec les millions de lignes ?**
Le volume n'assure ni l'identité du code exécuté, ni la qualité des labels,
ni la disponibilité temporelle. Les fins historiques manquent encore.

**Pourquoi 378 tests réussis alors que LittleProxy a des erreurs ?** Les premiers
contrôlent notre code TestRank. Les secondes sont des résultats du logiciel étudié
que ce code doit justement conserver correctement.

**Que sait faire le projet aujourd'hui ?** Inspecter, relier, conserver, collecter
et contrôler des données, calculer des variables, enregistrer des règles simples,
simuler ces ordres et diagnostiquer des exécutions. L'apprentissage et le produit
de classement utilisable restent à réaliser.

## 19. Preuves et lectures pour aller plus loin

- [Journal de travail depuis le début](../../journal.md).
- [Inspection des 20 projets](../../data-inspection/inspection.md).
- [Récupération des métadonnées CI](../../data-recovery/recovery.md).
- [Ton contrôle des répétitions LittleProxy](../../data-quality/littleproxy.md).
- [Préparation des labels et problèmes de dates](../../data-targets/2026-10-26/verification.md).
- [Correspondances statiques des classes](../../data-identities/2026-10-26/identities.md).
- [Premières exécutions et choix techniques](../../data-collection/2026-10-31/report.md).
- [Variables historiques](../../data-features/2026-10-31/report.md).
- [Cinq classements et limites des simulations](../../data-comparisons/2026-11-01/report.md).
- [Diagnostic à code fixe du 2 novembre](../../data-diagnostics/2026-11-02/report.md).
- [Bilan des deux dernières étapes](../../data-expansion/2026-11-04/report.md).
- [Dernière validation complète du code TestRank](../../data-expansion/2026-11-04/validation.json).

Les définitions de LittleProxy et jade4j ont été recoupées avec les README et
tests des clones locaux utilisés. Les chiffres sont ceux des captures et rapports
cités. Aucun nouveau lancement Maven ni entraînement n'a été réalisé pour écrire
ce guide.
