# TestRank — deux étapes terminées le 4 novembre 2026

Nous disposons maintenant d'un diagnostic plus précis du démarrage de LittleProxy
et d'une collecte réelle sur un deuxième projet, jade4j. Le registre principal
contient **11 tentatives, 32 observations de classes et 97 exécutions de méthodes**.
Les diagnostics instrumentés sont conservés dans un registre séparé.

Les **378 tests automatisés du code TestRank passent**. Aucun modèle n'a encore
été entraîné : les données restent un petit pilote, avec des limites explicites.

## 1. Pourquoi ces deux étapes ?

L'idée de TestRank est de choisir quelles classes de tests Java exécuter en
premier après un changement de code. Pour apprendre à le faire, il faut connaître
les changements, l'historique disponible avant la décision et les résultats
obtenus ensuite. Connaître les réponses à l'avance fausserait l'évaluation.

Avant ce travail, nous avions déjà inspecté les anciennes données RTPTorrent,
préservé leurs répétitions, rapproché des jobs et des builds, puis construit une
collecte Maven locale. Nous avions ajouté des variables historiques, des
variables de changement et cinq classements simples enregistrés avant les tests.
Les dates de fin des anciens builds restent absentes : cette ancienne source
ne fournit toujours pas un historique temporel certifié pour l'entraînement.

Les essais LittleProxy avaient aussi révélé des dépassements de délai variables,
même sans changer le code. Avant d'interpréter ces erreurs comme des défauts à
prédire, il fallait mieux comprendre le contexte d'exécution. En parallèle,
travailler sur un seul projet ne suffisait pas pour éprouver le pipeline.

Nous avons donc réalisé les deux étapes suivantes : mesurer des parties précises
du test LittleProxy, puis essayer le même pipeline sur jade4j.

## 2. Première étape : regarder où le test LittleProxy passe du temps

### Ce qui a été construit

J'ai ajouté une **sonde**, c'est-à-dire un petit programme qui relève des instants
pendant l'exécution. C'est un agent Java chargé avec `-javaagent`. Il ajoute des
appels de mesure au bytecode chargé en mémoire. Le **bytecode** est la forme
compilée du programme que la JVM exécute ; les fichiers source et le POM du
projet étudié restent identiques.

La sonde observe quatre classes précises, pour mesurer le corps des méthodes
DirectRequestTest, le démarrage du proxy, la recherche du nom de machine et
plusieurs appels HTTP. Un **proxy** est ici un serveur intermédiaire qui reçoit
une requête et la transmet. **HTTP** est le protocole utilisé pour ces échanges.

Chaque invocation reçoit un identifiant pour rattacher les événements à la
bonne méthode. Les événements restent en mémoire et sont écrits à la fermeture
de la JVM. Les empreintes du JAR, du code et des classes transformées permettent
de contrôler ce qui a réellement été utilisé. Une **empreinte SHA-256** est une
signature numérique permettant de détecter un changement de contenu.

Le runner accepte désormais `--phase-agent` et `--phase-events-dir`. Il refuse
d'associer cette instrumentation à une décision ordinaire de classement.
L'auditeur vérifie les traces et les résultats XML ; le simulateur de classements
exclut les exécutions instrumentées.

### Comment les essais ont été organisés

Le protocole a été enregistré avant les essais. Huit lancements réels utilisent
le même commit `43ee962`, cinq classes et le délai JUnit inchangé de 5 secondes.
Un **commit** est une version enregistrée du code dans Git.

Dans le contexte A, DirectRequestTest passe en premier ; dans B, elle passe en
dernier. La séquence est **A B B A B A A B**, soit quatre essais par contexte.
Cette organisation contrebalance la position des deux contextes dans le lot.
Les messages `Running` des logs confirment les positions réellement annoncées.
Elle ne neutralise toutefois pas tous les effets des caches ou de la charge du PC.

Le JDK 8 et Maven sont les mêmes. Les dossiers de compilation `target` sont
archivés entre les essais ; le cache des dépendances et les caches système
restent partagés. Le runner demande 512 Mio de tas Java, mais le POM conserve
son option `Xmx1g`. Les JVM de tests instrumentées rapportent un maximum effectif
de **954 728 448 octets** : il ne faut donc pas prétendre qu'elles étaient
limitées à 512 Mio. Le **tas** est une partie de la mémoire utilisée par Java.

### Résultats réellement obtenus

Les huit lancements ont produit **40 rapports XML et 120 exécutions de méthodes**,
sans échec, erreur ni méthode ignorée. Les timeouts antérieurs n'ont pas été
reproduits dans ce lot instrumenté.

Pour `testAnswerBadRequestInsteadOfEndlessLoop`, voici les médianes de quatre
mesures par contexte. La **médiane** est la valeur centrale d'une série triée ;
avec quatre valeurs, on prend la moyenne des deux centrales.

| Partie observée | Classe en premier | Classe en dernier |
|---|---:|---:|
| Corps complet de la méthode | 2,724 s | 0,170 s |
| Démarrage du proxy | 1,377 s | 0,032 s |
| Appel HTTP observé | 0,777 s | 0,132 s |
| Construction du client HTTP | 0,400 s | 0,097 s |
| Exécution de la requête HTTP | 0,369 s | 0,034 s |

Ces intervalles s'emboîtent : **il ne faut pas additionner les lignes**.
Par exemple, construire le client fait partie de l'appel HTTP. Les valeurs
montrent un coût plus élevé quand cette classe ouvre la suite dans ces essais.
Elles ne mesurent pas un gain de CI obtenu par TestRank.

### Un problème important découvert dans la mesure elle-même

La sonde récupère le numéro du processus par `RuntimeMXBean.getName()` avant
les tests. La source locale du JDK 8 montre que ce chemin peut rechercher le
nom de la machine via `InetAddress.getLocalHost().getHostName()`.
Cette opération peut **préchauffer** une recherche de nom : un résultat déjà
obtenu peut être réutilisé ensuite par un cache.

La recherche de nom mesurée dans le test est très courte, mais cela ne permet
donc **pas d'écarter DNS comme contributeur aux anciens ralentissements**.
Le **DNS** aide à associer des noms de machines à des adresses réseau.
La solution à ce problème d'interprétation a été de conserver les traces et
de documenter cette limite, sans attribuer une cause certaine aux timeouts.
Un futur contrôle devra éviter ce préchauffage et comporter des références
sans sonde.

Autre précaution : une phase sans retour normal reste **incomplète**, avec une
durée inconnue. Une exception HTTPS attendue par un test peut laisser un appel
HTTP ouvert dans les traces alors que JUnit considère le test réussi. Inversement,
un retour tardif ne doit jamais effacer une erreur de délai indiquée dans le XML.
Les préparations/nettoyages JUnit et l'instant exact du déclenchement du délai
ne sont pas mesurés par ces points d'observation.

Les [preuves indépendantes](../../data-profiling/2026-11-04/verification.json)
recoupent les XML, les ordres, les transformations et les médianes avec un calcul
séparé. Le [guide de la sonde](../../data-profiling/README.md) donne les commandes.

## 3. Deuxième étape : collecter sur jade4j

### Le périmètre choisi

J'ai vérifié les sources et le POM de trois versions successives de jade4j :

| Version courte | Parent comparé |
|---|---|
| `12a7ee7` | `b1b95a4` |
| `5ec464d` | `12a7ee7` |
| `bb914e5` | `5ec464d` |

Le **parent** est la version précédente de cette branche Git. Le **POM** est
le fichier de configuration Maven : dépendances, compilation et plugins.
Un **plugin** ajoute une fonction à Maven. Surefire est celui qui exécute les
tests et produit leurs rapports ; Enforcer vérifie certaines règles du build.
Une **dépendance** est une bibliothèque nécessaire au projet.

Trois classes ont été sélectionnées : `ArgumentSplitterTest` (5 méthodes),
`JadeEscapeTest` (1) et `BooleanUtilTest` (1). Le contenu de ces tests est identique
sur les trois versions. C'est un contrôle du pipeline sur plusieurs versions,
avec **sept méthodes exécutées trois fois**, pas 21 méthodes différentes ni
la suite complète du projet.

### Le problème réel de la première tentative

Le cache local ne contenait pas une partie des anciennes dépendances et plugins.
Le premier Maven les a téléchargés. La compilation a ensuite réussi, ainsi que
le contrôle Enforcer : 114 sources de production et 39 sources de tests ont été
compilées. Compiler toutes ces classes ne signifie pas les exécuter toutes.

Surefire 2.20.1 a cependant arrêté sa JVM de tests avant l'exécution des méthodes.
Son dump contient : « Killing self fork JVM. Maven process died. ».
Le code de cette version associe ce message au contrôleur du processus Maven ;
il ne démontre pas pourquoi ce contrôleur a conclu que le processus était mort.
La cause précise reste inconnue. Voir le
[code Apache de Surefire 2.20.1](https://raw.githubusercontent.com/apache/maven-surefire/surefire-2.20.1/surefire-booter/src/main/java/org/apache/maven/surefire/booter/ForkedBooter.java).

Cette tentative est conservée sous `jade-20261104-01-12a7ee7`, avec un code de
sortie 1 et **aucun rapport de test**. Elle ne reçoit aucun label de réussite
ou d'échec de classe. Les deux autres identifiants du protocole initial n'ont
pas été tentés après cet arrêt du lot.

### La solution appliquée et son résultat

J'ai ajouté au runner une option bornée : `--surefire-fork-count`, avec 0 ou 1.
Le mode `0` lance les tests dans la JVM Maven plutôt que dans une JVM de tests
séparée. C'est le comportement décrit dans la
[documentation Apache](https://maven.apache.org/surefire/maven-surefire-plugin/examples/fork-options-and-parallel-execution.html).
Une **JVM** est le processus qui fait fonctionner le programme Java ; un **fork**
désigne ici le lancement d'un processus de tests séparé.

Un nouveau protocole a été enregistré avant la reprise, avec trois nouveaux
identifiants. Les sources, le POM, le JDK et la version de Surefire ont été
conservés. Le mode `forkCount=0` est inscrit dans la commande et la provenance ;
les logs confirment l'absence de fork. Ce contexte différent devra être pris
en compte dans les analyses futures.

**Les trois reprises ont réussi : 9 XML, 9 observations de classes,
21 exécutions de méthodes, zéro échec, erreur ou méthode ignorée.**
Les décisions ont été enregistrées avant chaque lancement. Pour chaque classe,
elles utilisaient respectivement 0, puis 1, puis 2 observations antérieures
déjà reçues. La tentative sans rapport est explicitement exclue de cet historique.

Les [vérifications indépendantes](verification.json) recoupent les fichiers XML,
les compteurs SQL, les empreintes, les parents Git et cette chronologie.
Les anciennes lignes du registre, y compris l'essai interrompu, sont préservées.
Les [protocoles](retry-protocol.md) et la [revue des sources](source-review.md)
permettent de retrouver les paramètres exacts.

## 4. Préparer les données sans annoncer prématurément un modèle

Le nouveau script `ml/scripts/qualify_prospective.py` lit une copie figée du
registre et produit un inventaire de préparation. Une **copie figée**, ou
snapshot, permet de travailler sur des données dont le contenu ne change pas.
Le script distingue le résultat observé et l'admissibilité de la ligne :
un test peut avoir un résultat connu mais manquer d'une décision enregistrée
avant son lancement.

Un **label** est la réponse que l'on voudrait prédire : `1` pour un échec ou
une erreur observée, `0` pour aucun échec observé, `NULL` quand le résultat ne
peut pas être attribué. Une **feature** est une information d'entrée, par exemple
le nombre d'échecs antérieurs ou la proximité du nom du test avec un fichier modifié.

L'inventaire actuel contient 35 lignes candidates : les 32 observations de
classes, plus 3 classes attendues mais sans résultat dans la tentative interrompue.
Il conserve **29 labels 0, 3 labels 1 et 3 labels inconnus**. Les trois labels 1
proviennent des anciens runs LittleProxy ; ils représentent une classe en erreur
dans trois runs, avec cinq erreurs de méthodes au total. Ils ne prouvent pas
l'existence de trois défauts logiciels distincts.

**24 lignes ont les éléments de préparation requis**, réparties sur 6 groupes
projet/commit : 15 anciennes lignes LittleProxy et 9 nouvelles lignes jade4j.
Les 11 autres lignes restent visibles avec leurs motifs : 6 sans décision,
2 avec des variables historiques mais sans plan de changement, et 3 sans résultat.
Les diagnostics restent hors de cet ensemble.

Le regroupement utilise le couple **projet + commit**, même si plusieurs copies
du dépôt ont exécuté la même version. Un futur découpage devra garder ces
répétitions ensemble. Sinon, le modèle pourrait retrouver dans le test une
version déjà vue à l'entraînement : c'est une forme de **fuite de données**.
De plus, un label d'entraînement devra être disponible avant la décision évaluée.
La date du commit ne suffit pas à établir cette disponibilité.

Les groupes exportés sont triés par nom de projet et SHA : leur position dans
le JSON n'est pas un ordre temporel. Le calcul des historiques ne filtre pas
lui-même les diagnostics par provenance ; leur séparation en registres et clones
distincts empêche actuellement ce mélange. Il faudra renforcer cette règle
avant toute importation de diagnostics dans un historique commun. La qualification
ne relit pas les XML : le contrôle indépendant des archives complète ce travail.

Le script indique donc explicitement `training_ready=false` et ne crée aucune
partition entraînement/test. Il reste trop peu de versions et d'échecs variés.
Sur jade4j, le **rappel** des échecs, c'est-à-dire la proportion des classes en
échec retrouvées, reste inconnu puisqu'aucune classe n'a échoué. L'**APFD**, une
mesure de détection précoce de défauts distincts, reste aussi inconnu.

## 5. Où retrouver ce travail ?

| Emplacement | Rôle |
|---|---|
| `ml/instrumentation/phase_agent/` | Sources Java et construction de la sonde |
| `ml/scripts/run_maven_capture.py` | Lance Maven, enregistre options, décisions et résultats |
| `ml/scripts/audit_phase_timings.py` | Contrôle les traces et résume les durées |
| `ml/scripts/qualify_prospective.py` | Prépare l'inventaire des lignes et groupes futurs |
| `ml/tests/` | Tests automatisés de TestRank |
| `docs/data-profiling/2026-11-04/` | Protocole et vérification du diagnostic |
| `docs/data-expansion/2026-11-04/` | Revue jade4j, protocoles, bilan et vérifications |
| `data/processed/phase-diagnostics/2026-11-04/` | Registre séparé, JAR, traces, XML et logs du diagnostic |
| `data/processed/expansion/2026-11-04/` | Preuves de la tentative jade4j interrompue |
| `data/processed/expansion/2026-11-04-retry/` | Reprises, snapshot, qualification et comparaisons |
| `data/processed/prospective.sqlite` | Registre principal des captures locales |
| `data/processed/workspaces/` | Copies isolées des projets exécutés |
| `data/raw/` | Sources brutes conservées |

Les fichiers volumineux sous `data/processed` restent locaux et exclus de Git.
Le [guide d'expansion](../README.md) donne les commandes pour rejouer les audits.

## 6. Vérification et prochaines étapes

La suite complète passe **378 tests en 341,646 secondes**, contre 327 auparavant.
Les 51 cas supplémentaires couvrent la sonde, les traces incomplètes, les options
du runner, les exclusions et la qualification. Les XML réels, les empreintes,
les médianes, les ordres et les anciennes lignes ont aussi été recoupés avec
des contrôles indépendants. Les erreurs Java historiques restent dans les données.
Le [bilan de validation](validation.json) consigne les contrôles finaux.

La prochaine étape utile est d'élargir la collecte à davantage de versions et
de classes, avec des échecs exploitables et un protocole fixé avant les essais.
Le diagnostic LittleProxy mérite aussi un contrôle sans préchauffage du nom
de machine, accompagné de références sans sonde.

Ensuite, nous pourrons définir un vrai découpage temporel par groupes, contrôler
la disponibilité de chaque label et comparer les heuristiques sur plusieurs
graines aléatoires. Ce sera seulement après cette qualification que l'entraînement
d'un premier modèle aura un sens. Le service de classement, le plugin Maven,
le tableau de bord et la boucle MLOps restent des étapes ultérieures.
