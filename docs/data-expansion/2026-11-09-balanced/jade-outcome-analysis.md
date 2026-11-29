# jade4j : comprendre les deux comparaisons en échec du lot alterné

Analyse du lot exécuté le **9 novembre 2026**, à partir des cinq captures
terminées et des sources Git historiques. La revue de périmètre avait été
figée le 8 novembre ; le [protocole de lancement](protocol.json) a été enregistré
avant les nouvelles issues. Aucun test n'a été relancé et aucun contexte,
code source, test ou label n'a été modifié pour cette analyse.

## Ce qui est réellement observé

Chaque capture jade4j contient les vingt classes prévues et 118 cas rapportés,
dont deux méthodes déjà ignorées dans CompilerTest. Les XML ont été relus
indépendamment depuis les dossiers target archivés, en comparant les éléments
testcase et leurs statuts aux compteurs des suites.

| Commit | Rapports / cas | Failures | Errors | Skipped | Sortie Maven |
|---|---:|---:|---:|---:|---:|
| `f2e2d5f` | 20 / 118 | 2 | 0 | 2 | 1 |
| `b91f08a` | 20 / 118 | 0 | 0 | 2 | 0 |
| `b92f378` | 20 / 118 | 0 | 0 | 2 | 0 |
| `5a7f2c7` | 20 / 118 | 0 | 0 | 2 | 0 |
| `ea6ef5b` | 20 / 118 | 0 | 0 | 2 | 0 |

Total jade4j : **100 observations de classes, 590 cas rapportés, 10 ignorés,
2 failures et aucune error**. Ce sont les mêmes classes sur plusieurs versions,
pas 590 méthodes distinctes. Les deux failures appartiennent à une seule
observation de classe : `de.neuland.jade4j.compiler.CompilerTest` au premier run.

Les méthodes concernées sont :

- `mixinWithComplexParameter`, appel du test ligne 334, comparaison ligne 463 ;
- `reportedIssue90`, appel ligne 415, comparaison ligne 463. Cette méthode
  utilise la ressource appelée `reportedIssue89` ; la différence de nom est
  présente dans le test historique, pas créée par notre collecteur.

Les deux événements sont des `org.junit.ComparisonFailure` : deux chaînes
comparées diffèrent. Ils ne sont pas des timeouts ou des échecs de compilation.
Le [résumé du lot](../../../data/processed/expansion/2026-11-09-balanced/summary.json)
conserve ces observations, les types et les références des rapports.

## L'encodage, expliqué simplement

Un fichier contient des octets. Un **encodage** indique comment transformer
ces octets en caractères. Les mêmes octets lus avec une autre règle peuvent
produire un texte différent, même si le fichier n'a pas changé.

Les propriétés conservées dans les XML indiquent, sur les cinq captures :

```text
file.encoding = Cp1252
java.version = 1.8.0_504
os.name = Windows 11
```

Le contexte planifié conserve JDK 8, Surefire dans la JVM Maven avec forkCount0,
le chemin sans espaces et l'encodage par défaut. Le passage à b91f08 n'est pas
accompagné d'un changement d'encodage JVM : les rapports indiquent toujours
Cp1252, y compris ceux des captures devenues sans échec.

## Le mécanisme précis dans CompilerTest

Au commit `f2e2d5f56e502bed11c72318446abcc1dbabcb3e` :

1. Le chargeur des patrons lit les fichiers jade en UTF-8.
2. Le test construit la chaîne HTML produite par jade4j.
3. Il lit la chaîne HTML attendue depuis un fichier, via `readFile`.
4. Ce helper appelle `FileUtils.readFileToString(File)` sans encodage explicite,
   à la ligne 496. Dans ce contexte, cette lecture utilise Cp1252.
5. La comparaison de la ligne 463 reçoit donc un attendu mal décodé face au
   résultat Unicode du rendu.

Les caractères observés dans les **XML UTF-8** correspondent précisément à
ce mécanisme :

| Ressource | Octets UTF-8 | Lecture correcte | Lecture des mêmes octets en Cp1252 | Comparaison XML |
|---|---|---|---|---|
| Euro du cas `mixin_with_complex_parameter` | `E2 82 AC` | `€`, U+20AC | `â‚¬`, U+00E2 U+201A U+00AC | Attendu `â‚¬`, obtenu `€`. |
| Premier caractère de « 关于 » du cas `reportedIssue89` | `E5 85 B3` | `关`, U+5173 | `å…³`, U+00E5 U+2026 U+00B3 | Attendu mal décodé, obtenu chinois Unicode. |

Il faut donc éviter de conclure que le HTML produit a perdu ces caractères.
Dans les messages XML examinés, c'est la **lecture du résultat attendu par le
test** qui porte ces séquences mal décodées. Cette analyse explique le mécanisme
immédiat des deux comparaisons dans le contexte collecté ; elle ne certifie pas
toutes les fonctions de rendu du logiciel.

## Ce que change réellement b91f08

Le commit suivant est
`b91f08a89c1c89d8227a580bac3cfceedfd10098`. Dans CompilerTest, il change une seule
ligne du helper de lecture :

```diff
- .getCompilerResourcePath(fileName)));
+ .getCompilerResourcePath(fileName)),"UTF-8");
```

Le même commit rend aussi explicite l'encodage du lecteur dans IssuesTest,
suite paramétrée hors de notre sélection. **Il ne modifie pas la production.**
Les arbres Git `src/main/java` des deux commits sont identiques :
`035cc274d5c54b56ca74de8bd687eb03b6c38fc9`. Leurs ressources utilisées ici sont
également identiques. Le changement pertinent est donc une correction historique
du lecteur d'attendus dans les tests, déjà présente dans Git, et non un correctif
que nous avons appliqué après observation.

À partir de b91f08, ces deux méthodes ne rapportent plus d'échec dans les
captures locales, tout en gardant Cp1252 comme encodage JVM. Les trois versions
suivantes ne rapportent pas non plus d'échec dans le périmètre sélectionné.
Une seule capture par commit ne permet pas d'estimer une stabilité générale.

## Pourquoi le journal de console peut tromper le lecteur

Le journal Maven est conservé en octets bruts. La ligne de comparaison contient
notamment des octets Cp1252. Si on affiche ce journal comme s'il était entièrement
UTF-8, l'attendu peut sembler contenir un euro normal tandis que le résultat
semble contenir un caractère de remplacement : cela inverse visuellement
l'interprétation que donnent les chaînes du XML.

Le recoupement a donc utilisé les XML et les points de code Unicode, puis
les octets des fichiers sources et du journal. Le journal n'a été ni converti,
réécrit ni « réparé ». Une apparence de console ne remplace pas le contenu
structuré du rapport de test.

## Empreintes et provenance contrôlées

Les cinq XML ci-dessous sont ceux de CompilerTest. Les vingt rapports de chaque
run ont été parcourus pour les compteurs globaux :

| Run | SHA-256 du XML CompilerTest |
|---|---|
| `jade-balanced-20261109-01-f2e2d5f` | `00066f9d678b2b99aca4e82fbfa6f40b10159b69eb54ffcf29c51463e500a024` |
| `jade-balanced-20261109-02-b91f08a` | `09b7f5f1ec22b4b20800487c2ce77ac1c40f3cc7850b60b403a0e4d3f55fd99d` |
| `jade-balanced-20261109-03-b92f378` | `48f1419767a851e3ce088886c00e7a550d8d38c695672e31e569dee26d0f101a` |
| `jade-balanced-20261109-04-5a7f2c7` | `116d66304ea9dff9b006bce6b99142a8f2a295e4d42334e470571d67f6c7a1a5` |
| `jade-balanced-20261109-05-ea6ef5b` | `9887f53da73eee99c55125e0857fcfbd9520592fe2001fa1a712f3cd52e4dbc6` |

Chemin commun des preuves relues :
`data/processed/expansion/2026-11-09-balanced/build-output-archives/<run>-target/surefire-reports/TEST-de.neuland.jade4j.compiler.CompilerTest.xml`.

Les empreintes Git des deux HTML attendus, identiques dans f2e2d5 et b91f08 :

- `mixin_with_complex_parameter.html` :
  `3281a7074788c23da8f2b136adc6c3e96da1d35fba2bfa4b3cbe0c396cb0b58d`.
- `reportedIssue89.html` :
  `6246c476feaada830da55f86e8e692d05bf5f3267264e4108d38abba0fbf8833`.

Sources : `src/test/java/de/neuland/jade4j/compiler/CompilerTest.java`, méthodes
aux lignes 333–334 et 414–415, lecture attendue ligne 454, assertion ligne 463,
helper lignes 493–496 ; `FileTemplateLoader.getReader` lit avec l'encodage
fourni, ligne 34. Les blobs, POM, classes et ressources sont référencés dans la
[revue source préexistante](../2026-11-08-balanced/jade-source-review.json).

## Conséquences pour TestRank et limites

- Les deux méthodes en failure donnent **un label de classe positif** pour
  CompilerTest au premier run. Ce résultat reste intact, même si l'explication
  montre un problème de lecture dans le test plutôt qu'une corruption du rendu.
- L'encodage avait été identifié comme risque dans la revue précédant les issues.
  Les cinq commits et vingt classes ont été sélectionnés avant les nouvelles
  observations. Aucune faute n'a été injectée et aucune classe n'a été retirée
  après son échec.
- Nous avons maintenant une autre forme d'échec observé que les timeouts
  LittleProxy. Cela enrichit le pilote sans constituer un grand échantillon
  représentatif ni une cartographie de défauts distincts.
- L'échec dépend du contexte de lecture. Nous n'avons pas changé ce contexte,
  testé tous les encodages ou reproduit les anciennes conditions Travis.
- Les issues et explications sont déjà inspectées. Une nouvelle préparation de
  partitions reste rétrospective ; ces résultats ne deviennent pas un jeu aveugle
  tenu à l'écart pour choisir un modèle.
- Aucun modèle, APFD, gain réel de CI ou correction de stabilité générale n'est
  établi par cette analyse. Les labels et les archives restent conservés.
