# Reprise jade4j sans JVM de test séparée

Préenregistrement de reprise : **2026-11-04T17:29:26.973160+00:00** UTC.
Le protocole initial et son premier essai restent conservés. Les deux autres
identifiants initiaux n'ont pas été tentés après l'arrêt conservateur du lot.

La compilation du premier essai a réussi (114 sources et39 sources de tests),
ainsi que le contrôle Enforcer. Surefire2.20.1 a arrêté sa JVM avant les tests :
son dump contient « Killing self fork JVM. Maven process died. ». Le code
Surefire2.20.1 associe ce texte à son contrôleur de processus ; cela ne prouve
pas la cause précise de sa décision dans cet environnement.

Nouvelle option explicite **-DforkCount=0** : les tests s'exécutent dans la JVM
Maven, sans ce processus de test séparé. Les sources, POM, JDK8 et version
Surefire restent inchangés. Le contexte est différent et sera enregistré ;
aucune équivalence avec les anciens jobs CI ou comparaison de vitesse n'est
revendiquée. Le mode est décrit dans la
[documentation Apache](https://maven.apache.org/surefire/maven-surefire-plugin/examples/fork-options-and-parallel-execution.html).
Le chemin du message est consultable dans le
[code2.20.1](https://raw.githubusercontent.com/apache/maven-surefire/surefire-2.20.1/surefire-booter/src/main/java/org/apache/maven/surefire/booter/ForkedBooter.java).

Les trois nouvelles tentatives r1/r2/r3 gardent les commits, parents, trois
classes et sept méthodes du protocole initial, un délai600s et les décisions
avant tests. Le premier échec sans XML est exclu de l'historique, sans résultat
inventé : les captures utilisables peuvent encore fournir0/1/2 observations.
Les anciens fichiers target, y compris les dumps, sont archivés entièrement.
Le nouveau lot possède son propre dossier de preuves et de snapshots.
