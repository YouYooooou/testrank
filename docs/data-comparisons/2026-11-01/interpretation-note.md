# Clarification après collecte — 1er novembre 2026

Note rédigée à partir de 12:40 UTC, après les trois captures du lot et avant
leur bilan final. Les fichiers protocol.md et protocol.json restent figés,
avec les empreintes relevées dans batch-start.json.

La phrase du protocole Markdown selon laquelle les durées XML « excluent
compilation, fixtures et forks » est trop large pour les **fixtures**.
Une fixture est une préparation ou un nettoyage autour du test, par exemple
les méthodes JUnit annotées @Before et @After. Certaines de ces opérations
peuvent appartenir à l'intervalle mesuré pour la méthode.

Les sources officielles de JUnit 4.12 ont été lues :
[BlockJUnit4ClassRunner](https://raw.githubusercontent.com/junit-team/junit4/r4.12/src/main/java/org/junit/runners/BlockJUnit4ClassRunner.java)
construit le bloc avec withBefores et withAfters ;
[ParentRunner](https://raw.githubusercontent.com/junit-team/junit4/r4.12/src/main/java/org/junit/runners/ParentRunner.java)
envoie testStarted avant son évaluation et testFinished après. Le raccord de
chronométrage Surefire 2.19.1 a été vérifié dans le bytecode des artefacts
locaux ; les URL d'archives de ses sources étaient inaccessibles à cet outil.

La formulation retenue pour le bilan est donc : **somme des durées testcase@time
rapportées par Surefire ; périmètre exact des préparations et nettoyages non
certifié. Ce coût séquentiel simulé n'est ni un temps complet Maven/CI observé
ni un gain de temps mesuré.**

La simulation réutilise les issues et durées réellement observées dans un
autre ordre. Elle suppose donc qu'elles ne changeraient pas avec l'ordre.
Cette hypothèse n'est pas vérifiée ; ressources partagées, démarrage des JVM,
cache et dépassements de délai peuvent la mettre en défaut. Les rangs sont
des propriétés de ces permutations et des issues reçues, pas une expérience
comparant cinq ordres réellement exécutés.

Seuls les textes de limites de evaluate_comparisons.py et du guide ont été
précisés après la collecte. Aucun calcul, règle de classement, population,
résultat, XML ou décision n'a changé. Les empreintes du programme avant et
après figurent dans verification.json. Les quatre modules de préparation et
de capture sont restés identiques aux empreintes d'avant le lot.

Deux écarts matériels au protocole sont également conservés dans le bilan :
les logs/JSON sont sous maven-runs/2026-11-01-comparisons plutôt que le dossier
indicatif maven-runs/2026-11-01 ; les dossiers target des deux premières versions
ont été déplacés entiers dans build-output-archives après collecte. Ce
déplacement a vidé le chemin de compilation avant la version suivante tout
en conservant les fichiers. Aucun paramètre de test ni résultat n'a été ajusté.
