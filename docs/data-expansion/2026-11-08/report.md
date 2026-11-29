# TestRank — collecte élargie terminée le 8 novembre 2026

L'étape suivante consistait à obtenir des observations plus variées avant
d'envisager un modèle. J'ai élargi la collecte jade4j de **3 à 21 classes de
tests**, puis exécuté ces classes sur **5 versions successives** du dépôt.

Résultat : **105 rapports XML, 610 cas rapportés dont 10 ignorés**, un échec
de vérification et aucune erreur d'exécution de méthode dans ce nouveau lot.
Les cinq captures sont complètes, y compris celle où Maven termine en erreur.

## 1. Pourquoi cette étape ?

jade4j est le logiciel Java qui fabrique du HTML à partir de patrons de pages
et de données. Il est notre deuxième terrain d'étude après LittleProxy.
Le petit lot du 4 novembre examinait seulement trois classes et sept méthodes.
Il vérifiait la collecte, mais couvrait peu de fonctions du projet.

Le nouveau lot ajoute notamment la génération HTML, l'analyse des patrons,
les chemins de fichiers, les chargeurs de patrons, les données et les exceptions.
Une **classe de tests** regroupe plusieurs vérifications ; un **cas rapporté**
correspond ici à une méthode mentionnée dans un rapport. Un cas **ignoré**
est déclaré mais son corps n'est pas exécuté. Un **commit** est une version Git.

| Périmètre | Ancien lot jade4j | Nouveau lot |
|---|---:|---:|
| Classes sélectionnées par version | 3 | 21 |
| Versions sélectionnées | 3 | 5 |
| Cas rapportés par version | 7 | 122 |
| Cas non ignorés par version | 7 | 120 |
| Observations de classes du lot | 9 | 105 |

Les mêmes méthodes sont répétées sur plusieurs versions. Les 610 cas ne sont
donc pas 610 méthodes différentes. Ce périmètre reste une sélection, et non
la suite entière de jade4j.

## 2. Préparation avant les essais

La lecture des sources a confirmé que les 21 classes existent dans les cinq
versions, avec 122 annotations de test dont deux méthodes déjà ignorées par
l'auteur. Les classes entièrement ignorées, paramétrées ou sans véritable
test actif n'ont pas été intégrées à ce lot. Le choix repose sur la structure
et les changements du code, avant les résultats des nouvelles exécutions.

Le [protocole](protocol.md) a été enregistré le **8 novembre à 11:26:27 UTC**,
avant le lancement du lot. Les versions suivent les premiers parents Git :

```text
dd99bc8 → b1b95a4 → 12a7ee7 → 5ec464d → bb914e5
```

Cette chaîne couvre une modification du chargement des patrons et une
refactorisation du traitement des chemins. Les descendants disponibles
correspondent surtout à des versions/reversions de métadonnées Maven.
Trois commits ont déjà été observés dans l'ancien petit lot : il ne faut pas
les présenter comme cinq versions entièrement nouvelles dans le registre.

Les sources ont aussi révélé un risque : le helper de fichiers récupère un
chemin d'URL sans décoder les espaces représentés par `%20`. Pour prévenir
ce problème d'environnement, la copie d'exécution neuve est située dans :

```text
C:\testrank-workspaces\2026-11-08\jade4j
```

Les preuves restent sous `data/processed/expansion/2026-11-08` dans TestRank.
La configuration `core.autocrlf=false` de cette copie conserve les retours
à la ligne stockés dans Git, sans conversion automatique Windows. Elle ne
change pas la configuration globale de Git. Les octets des sources sélectionnées
et du POM ont été comparés aux objets Git avant chaque capture.

Contexte conservé : JDK 8, Maven 3.9.10, tas Java demandé de 512 Mio et
`forkCount=0`, comme la reprise du 4 novembre. Les tests tournent donc dans
la JVM Maven. Les XML indiquent Windows 11, Java `1.8.0_504` et l'encodage
par défaut `Cp1252` ; les ressources Maven sont copiées en UTF-8.
Il n'y a pas de sonde ni d'ordre Surefire explicitement imposé.
Les sources, les tests et le POM du projet ont été conservés tels qu'ils sont
dans chaque commit. Les dossiers `target` précédents ont été archivés entiers.

La [revue des sources](source-review.md) et son JSON conservent les références
et empreintes. Les caches Maven/système restent partagés et la charge du PC
n'est pas contrôlée : aucune comparaison de vitesse avec le lot précédent.

## 3. Résultats réellement collectés

| Version | XML/classes | Cas rapportés | Ignorés | Échecs de vérification | Erreurs de méthode | Sortie Maven |
|---|---:|---:|---:|---:|---:|---:|
| `dd99bc8` | 21 | 122 | 2 | 0 | 0 | 0 |
| `b1b95a4` | 21 | 122 | 2 | 0 | 0 | 0 |
| `12a7ee7` | 21 | 122 | 2 | 1 | 0 | 1 |
| `5ec464d` | 21 | 122 | 2 | 0 | 0 | 0 |
| `bb914e5` | 21 | 122 | 2 | 0 | 0 | 0 |
| **Total** | **105** | **610** | **10** | **1** | **0** | — |

Les 600 cas non ignorés comprennent donc 599 cas sans échec rapporté et un
échec. Les deux méthodes ignorées par version sont celles déclarées dans
CompilerTest ; elles n'ont pas été transformées en réussites fictives.

Le superviseur a continué après la sortie Maven 1 parce que les rapports
étaient présents et la population exacte : aucune classe manquante,
inattendue, répétée ou entièrement ignorée. Cette règle était fixée avant
les essais. Une absence de XML aurait au contraire arrêté le lot pour examen.

## 4. L'échec trouvé, expliqué simplement

Le test concerné est :

```text
JadeConfigurationTest.testConfigurationWithNonExistingBasePath
```

Son intention est : « si je donne un dossier qui n'existe pas, le programme
doit le refuser ». Un refus de ce type est signalé par une **exception**, ici
`IllegalArgumentException`.

Dans `12a7ee7`, ce test fournit pourtant le dossier `/parser/`, qui existe.
Le programme l'accepte ; le test arrive alors à sa vérification de secours :
`fail("Expected IllegalArgumentException")`. JUnit rapporte une
`AssertionError`, c'est-à-dire une attente de test non satisfaite.

Le commit suivant, `5ec464d`, corrige déjà cette entrée du test :

```text
Avant : /parser/          → dossier existant
Après : /does/not/exist   → dossier inexistant
```

Ce commit ne modifie que cette ligne du test, sans correction de code de
production. Le nouveau scénario correspond à son intention et passe dans
nos captures suivantes. L'[analyse détaillée](failure-analysis.md) relie les
sources, le diff, les XML et le journal Maven.

Cette observation illustre pourquoi il faut expliquer les échecs : celui-ci
vient d'un scénario de test mal adapté pendant la refactorisation, pas d'une
preuve de défaut du produit à utiliser comme faute distincte. Son **label
observé reste 1** dans les données ; l'explication est conservée à côté.
Les anciens tests pilotes ne comprenaient pas JadeConfigurationTest : leurs
réussites antérieures restent exactes sur leur petit périmètre.

## 5. Historique et conservation des preuves

Avant chaque Maven, les variables historiques, le changement Git et cinq
ordres simples ont été enregistrés. Chaque classe disposait successivement
de **0, 1, 2, 3 et 4 observations antérieures** dans ce nouveau clone.
Les résultats étaient reçus strictement avant la décision suivante.

La nouvelle copie commence volontairement avec zéro historique, car notre
politique distingue le projet et le chemin du dépôt. Aucun résultat des
anciens clones ou des diagnostics n'a été importé dans ses variables.
La qualification regroupe ensuite les mêmes projet/commit à travers les
clones pour qu'ils restent ensemble dans un futur découpage.

Les cinq ordres enregistrés restent des comparaisons simulées : ils n'ont
pas tous été imposés aux tests. Sur les versions sans classe en échec,
le rappel des échecs reste inconnu. L'APFD reste inconnu faute d'inventaire
de défauts distincts. Aucun temps de CI gagné n'est annoncé.

## 6. État du registre avant et après

| Mesure du registre principal | Avant | Après |
|---|---:|---:|
| Tentatives | 11 | 16 |
| Rapports XML / observations de classes | 32 | 137 |
| Cas de méthodes rapportés | 97 | 707 |
| Décisions enregistrées avant tests | 8 | 13 |
| Lignes avec les éléments préparatoires requis | 24 | 129 |
| Groupes projet/commit avec ces éléments | 6 | 8 |

Les 707 cas comprennent 10 ignorés. Les cinq anciennes erreurs de méthode
LittleProxy restent dans les données, ainsi que la tentative jade4j sans XML
du 4 novembre. Les diagnostics séparés restent séparés.

La qualification examine maintenant **140 lignes** : les 137 observations
réelles et les trois classes attendues sans résultat dans cette ancienne
tentative interrompue. Elle conserve 133 labels 0, quatre labels 1 et trois
labels inconnus. Les 129 lignes préparées ne constituent pas un jeu
d'entraînement validé ; `training_ready=false`, aucune partition créée.

Il y a 11 groupes projet/commit au total et seulement quatre groupes avec
échec observé, dont trois associés aux anciens timeouts LittleProxy. Ce
pilote ne permet pas de démontrer une performance générale d'apprentissage.

## 7. Ce qui a été ajouté à TestRank et comment c'est vérifié

J'ai réutilisé les scripts de collecte et de calcul existants. Le code métier
du pipeline n'a pas changé. La campagne ajoute une orchestration bornée,
un protocole, les archives du code réellement exécuté, les nouvelles données,
les exports et les audits indépendants.

Les **47 tests ciblés** de qualification, comparaison et mode de lancement
passent en 17,562 secondes. La dernière suite complète du 4 novembre comptait
378 tests réussis ; elle n'a pas été relancée pour cette collecte de données.

La [vérification indépendante](verification.json) recoupe les XML et leurs
empreintes avec SQL, les anciennes lignes, les sources Git, les décisions,
les variables historiques et les groupes. Les [contrôles finaux](validation.json)
consignent aussi le rejeu des anciens exports, la conservation des snapshots,
les liens et la syntaxe des scripts de campagne.

Nouvelle copie figée :

```text
data/processed/expansion/2026-11-08/prospective-snapshot-expanded-2026-11-08.sqlite
SHA-256 : b7ed922f35c33829e863a899ba9a2632ab8fc03efb5f041b946eb281a3db1c44
```

Les fichiers détaillés restent locaux sous `data/processed`, exclus de Git.
Le clone sans espace est conservé au chemin indiqué pour inspection.
Les scripts ponctuels reproductibles de cette campagne sont dans `tmp/nov8`.

## 8. Prochaine progression

L'étape de collecte élargie est terminée. La suite consiste à définir et
contrôler un découpage temporel par groupes, tout en qualifiant davantage
les échecs utilisables. Il faudra garder les mêmes versions ensemble,
respecter la disponibilité des labels et distinguer défauts du produit,
scénarios de tests incorrects et incidents d'environnement.

Le calcul historique partagé ne filtre toujours pas les diagnostics par
provenance : leur isolation reste nécessaire avant toute importation commune.
Les groupes JSON sont triés par projet/SHA, pas chronologiquement.
Le modèle, le service, le plugin Maven TestRank et la boucle MLOps restent
à construire après ces contrôles. Les fins CI historiques manquent toujours.

Pour les mots techniques et l'ensemble du fonctionnement, le
[guide pour débuter](../../comprendre/2026-11-04/guide-debutant.md) décrit les
fondations à la date de sa rédaction ; ce rapport donne l'avancée du 8 novembre.
