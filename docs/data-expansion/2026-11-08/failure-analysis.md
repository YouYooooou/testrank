# Comprendre l'échec jade4j observé au commit 12a7ee7

Cette analyse suit la collecte du 8 novembre 2026. Elle compare les objets Git
historiques avec les rapports XML des essais déjà terminés. Aucun nouveau Maven,
aucune relance et aucune modification du code ou des tests n'ont été effectués
pour cette analyse. La revue des sources et les protocoles préenregistrés restent
inchangés.

## Résultat observé

Dans `jade-20261108-03-12a7ee7`, les 21 classes sélectionnées sont présentes.
Surefire rapporte 122 cas, avec **1 failure, 0 error et 2 skipped**. Maven termine
avec le code 1 et le collecteur conserve le run `finished_with_reports`.

La méthode en échec est :

```text
de.neuland.jade4j.template.JadeConfigurationTest
  .testConfigurationWithNonExistingBasePath
java.lang.AssertionError: Expected IllegalArgumentException
JadeConfigurationTest.java:43
```

Une `AssertionError` indique ici que le test a atteint un appel explicite à
`fail(...)` : il attendait une exception qui n'a pas été levée. Ce n'est pas
un timeout, ni une erreur de compilation, ni un arrêt avant les tests.
Le [journal du lancement](../../../data/processed/expansion/2026-11-08/maven-runs/jade-20261108-03-12a7ee7.maven.log)
porte la même méthode et la même ligne. SHA-256 du journal :
`25b9a848fb21c91e496ff584adedc6540e3354c1614d3f68e993c7936c34cda4`.

## Le changement de responsabilité dans le code

Avant la refactorisation, au commit
`b1b95a403c12d41ead35e9c050d1336f313d6dbc` :

- Le test appelle `JadeConfiguration.setBasePath(...)` avec un chemin finissant
  par `/does/not/exist`, à la ligne 41 de `JadeConfigurationTest.java`.
- `JadeConfiguration.setBasePath` vérifie que ce chemin existe et désigne un
  répertoire. Le contrôle se trouve aux lignes 202–208 ; la ligne 205 lève
  `IllegalArgumentException` lorsque le chemin est invalide.
- Le test attend cette exception et la capture. Il ne doit pas atteindre
  `fail("Expected IllegalArgumentException")`.

Au commit `12a7ee75382229da9019c878e821189a73c56a3f`, la gestion des chemins est
refactorisée :

- La validation du répertoire passe dans les constructeurs de
  `FileTemplateLoader`. Ils appellent `validateFolderPath` aux lignes 19 et 25.
  Cette méthode contrôle `exists()`/`isDirectory()` et lève l'exception à la
  ligne 35 de `FileTemplateLoader.java`.
- `JadeConfiguration.setBasePath` devient une méthode dépréciée sans corps
  fonctionnel, à la ligne 211 ; le chemin doit désormais être fourni au loader.
- Le test négatif est adapté à ce loader, **mais reçoit `/parser/` à la ligne
  40**, un répertoire de ressources qui existe. Son nom annonce toujours un
  chemin inexistant, alors que ses données décrivent un chemin valide.
- La construction du loader ne lève donc pas l'exception attendue. Le test
  atteint son `fail(...)` à la ligne 43, exactement celle du XML observé.

Le symptôme et les sources concordent ainsi avec un scénario négatif devenu
incohérent pendant la refactorisation. Cela ne démontre pas que le loader refuse
mal un répertoire inexistant : ce cas n'est précisément plus fourni à cette
version du test.

## Ce que corrige le commit suivant

Le diff complet de
`12a7ee75382229da9019c878e821189a73c56a3f` vers
`5ec464dce5a6850cce9d764d65a463a42ca90be2` ne modifie **qu'un fichier de test**, et
une seule ligne de ce fichier :

```diff
- ...getRootResourcePath() + "/parser/", "UTF-8");
+ ...getRootResourcePath() + "/does/not/exist", "UTF-8");
```

La validation de production de `FileTemplateLoader` reste identique.
Le test reçoit à nouveau un chemin inexistant, le constructeur peut lever
l'exception et le bloc `catch` termine normalement le test.
**C'est une correction des données du scénario de test, pas une modification
de la validation de production.**

Au commit `bb914e57b23e0fd5485f5b971a711fe103839335`, les anciennes méthodes
`getBasePath` et `setBasePath` dépréciées sont retirées de `JadeConfiguration`.
Le scénario négatif corrigé et la validation du loader restent inchangés.

## Recoupement avec les résultats déjà collectés

La classe `JadeConfigurationTest` rapporte sept cas dans chacune des quatre
captures ci-dessous, sans cas ignoré dans cette classe :

| Commit / run | Résultat de la méthode examinée | Échecs/erreurs dans la classe |
|---|---|---|
| `b1b95a4`, `jade-20261108-02-b1b95a4` | Sans échec rapporté | 0 / 0 |
| `12a7ee7`, `jade-20261108-03-12a7ee7` | `AssertionError`, ligne 43 | 1 / 0 |
| `5ec464d`, `jade-20261108-04-5ec464d` | Sans échec rapporté | 0 / 0 |
| `bb914e5`, `jade-20261108-05-bb914e5` | Sans échec rapporté | 0 / 0 |

Les empreintes ci-dessous portent sur les octets XML relus indépendamment
depuis les dossiers `target` conservés ; leur rapprochement avec les archives
du registre fait partie de la vérification globale du lot :

| Run | SHA-256 de `TEST-de.neuland.jade4j.template.JadeConfigurationTest.xml` |
|---|---|
| `jade-20261108-02-b1b95a4` | `5208c3916888bf9ff016d8efd593304d785e4108eb364d9bcec11e50542a3cd1` |
| `jade-20261108-03-12a7ee7` | `9a5bbb80d9f7a4760992a130d43d2fa15630912355eee29dec47a2c8ed909538` |
| `jade-20261108-04-5ec464d` | `dd0fb16c163bdd91862db30d7b727d17ffef0429472d394f866256b7576f7d76` |
| `jade-20261108-05-bb914e5` | `c5f75103e1a4b33b4e38c7f64c021470956d2f609d19bdc5cbd6b95e1c4d4312` |

Les trois premiers XML proviennent de
`data/processed/expansion/2026-11-08/build-output-archives/<run>-target/surefire-reports/`.
Le dernier provient du `target/surefire-reports` de la copie d'exécution
`C:/testrank-workspaces/2026-11-08/jade4j` au commit final.

## Pourquoi le petit pilote précédent n'avait pas montré cet échec

Le 4 novembre, les trois classes sélectionnées étaient `ArgumentSplitterTest`,
`JadeEscapeTest` et `BooleanUtilTest`, soit sept méthodes. **JadeConfigurationTest
ne faisait pas partie de cette population.** Ces trois classes n'appellent pas
ce scénario de répertoire inexistant. Leurs résultats verts au même commit
`12a7ee7` ne démontraient donc pas la réussite de l'ensemble des tests jade4j.

L'élargissement avait choisi les 21 classes avant les nouveaux résultats, selon
leur structure et leur rôle. Il révèle maintenant un échec naturel des tests
historiques qui était hors du périmètre initial. Nous n'avons pas ajouté de
faute ni modifié une assertion pour produire un résultat positif.

## Ce que cela apporte à TestRank, et ses limites

- Le collecteur conserve un résultat d'assertion réel sur jade4j, différent des
  timeouts LittleProxy précédents. Cette observation augmente la diversité du
  pilote, sans constituer un grand ensemble d'échecs représentatifs.
- Le label d'échec observé de `JadeConfigurationTest` doit rester conservé pour
  ce run. L'explication « scénario de test incohérent » enrichit son interprétation ;
  elle ne justifie pas de transformer le résultat en réussite après coup.
- L'analyse de sources explique de manière cohérente le mécanisme immédiat
  de l'assertion. Nous n'avons ni expérience contrefactuelle avec code modifié,
  ni répétitions de stabilité, ni preuve sur l'ensemble des environnements.
- Une erreur de test et un défaut fonctionnel de l'application sont des notions
  différentes. Ce cas n'établit pas un défaut de traitement de tous les chemins,
  ni un comportement de sécurité générale de jade4j.
- Aucune cartographie exhaustive de fautes distinctes n'est créée. L'APFD reste
  non justifié ; aucune précision de modèle ni amélioration réelle de CI n'est
  déduite de ce seul exemple.
- Le retour à un résultat sans échec aux commits suivants est observé sous le
  contexte local déclaré, dont JDK 8 et `forkCount=0`. Il ne certifie pas les
  anciens jobs Travis ni les résultats futurs.

## Références de sources

Les chemins, blobs Git et SHA-256 complets de chaque fichier sélectionné aux
cinq commits figurent dans la [revue source figée](source-review.json).
Les comparaisons ont utilisé `git cat-file blob <commit>:<chemin>` et `git diff`
sur les objets locaux du clone historique propre, avec
`--no-optional-locks --no-replace-objects`.

- `src/test/java/de/neuland/jade4j/template/JadeConfigurationTest.java` :
  méthode négative ligne 38 ; entrée ligne 41 à b1b95, ligne 40 à partir de
  12a7 ; appel `fail` ligne 42 à b1b95, ligne 43 après refactorisation.
- `src/main/java/de/neuland/jade4j/template/FileTemplateLoader.java` :
  contrôle ajouté à 12a7, appels lignes 19/25 et exception ligne 35, inchangés
  à 5ec et bb914.
- `src/main/java/de/neuland/jade4j/JadeConfiguration.java` :
  validation de `setBasePath` lignes 202–208 à b1b95 ; méthode dépréciée vide
  ligne 211 à 12a7/5ec ; méthodes retirées à bb914.
