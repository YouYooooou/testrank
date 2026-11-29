# Changements Git et classements de comparaison

Cette étape ajoute deux composants, sans entraînement de modèle :

- ml/scripts/comparison_plan.py décrit le changement et prépare cinq ordres ;
- ml/scripts/evaluate_comparisons.py simule ensuite ces ordres avec les résultats
  réellement reçus.

Le [protocole du 1er novembre](2026-11-01/protocol.md) fixe la première cohorte,
les trois versions et les règles avant exécution. Son JSON conserve les
SHA Git, sources, configurations et nombres statiques indicatifs.
Le [bilan expliqué](2026-11-01/report.md) décrit les trois captures réelles,
les résultats et les limites de cette première simulation.

## Préparer un plan avant les tests

Avec --record-decision, le runner conserve déjà les variables historiques.
L'option supplémentaire --change-base ajoute un plan de comparaison versionné
local-comparison-plan-v1 dans cette même décision immuable.

La base doit être le **premier parent exact** du HEAD capturé. Pour un commit
de fusion, cela définit précisément les deux versions comparées. Branches,
SHA abrégés, objets absents, mauvais parents et contexte modifié sont refusés.

Les lectures Git portent sur deux objets commit, avec diff externe, textconv,
remplacements d'objets et récupération réseau désactivés. Les chemins sont
séparés par NUL ; espaces, tabulations et retours à la ligne sont préservés.
Les renommages sont décrits comme suppression et ajout. Les compteurs de
fichiers binaires restent inconnus, pas zéro.

Les variables de changement comprennent le nombre de fichiers modifiés,
les fichiers Java, les lignes connues ajoutées/supprimées et une proximité
entre noms de classes et noms de fichiers Java. Cette proximité est une
heuristique de noms, pas une preuve d'appel, de couverture ou de causalité.

Les cinq permutations enregistrées avant Maven sont :

| Nom | Règle |
|---|---|
| selector_declared | Ordre des classes explicitement demandé |
| random_seeded | Ordre reproductible selon une graine fixée |
| history_failure_first | Au moins un échec historique admissible en premier |
| short_history_duration_first | Moyennes historiques connues les plus courtes d'abord |
| changed_name_proximity_first | Proximité des noms avec les fichiers Java modifiés décroissante |

Les inconnues restent explicites. Tous les ex aequo conservent l'ordre déclaré.
Chaque permutation contient toutes les classes une seule fois. Le plan inclut
les règles, la graine, les scores, les fichiers et les empreintes.

Les quatre tables de collecte, schema_version=1 du journal et la politique
historique prospective-class-history-v1 restent compatibles. Le sous-contrat
de comparaison possède sa propre version. Les anciennes décisions ne sont
ni modifiées ni enrichies après leurs tests.

## Nouvelles options du runner

Exemple de lancement avec population et parent connus, dans le clone
de l'expérience déjà placé sur dfdb375 :

```powershell
$comparisonClasses = 'org.littleshoot.proxy.impl.ProxyUtilsTest,org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest,org.littleshoot.proxy.StopProxyTest,org.littleshoot.proxy.DirectRequestTest,org.littleshoot.proxy.ProxyHeadersTest'
.\.venv\Scripts\python.exe ml\scripts\run_maven_capture.py --database data\processed\prospective.sqlite --repository data\processed\workspaces\2026-11-01\LittleProxy --project 'adamfisk@LittleProxy' --run-id 'my-new-unique-comparison-id' --java-home data\processed\tools\temurin8\jdk8u504-b01 --java-max-heap-mb 512 --tests $comparisonClasses --record-decision --change-base b92ed54a99cc18125cf074d803aac511ba9216c9 --comparison-seed 20261101 --timeout-seconds 300
```

Adapter le commit, son parent et l'identifiant pour un nouveau lancement.
Cette commande exécute réellement les tests. Le
[guide du runner](../data-collection/runner.md) précise les sorties et limites
de mémoire. Le tas demandé par JAVA_TOOL_OPTIONS peut être remplacé par une
option JVM explicite du POM.

## Simuler les ordres après réception

Le programme lit les ordres **déjà enregistrés** ; il ne les recalcule pas
selon les résultats courants. Il vérifie les empreintes, le contexte et
l'ordre décision → processus → réception.

La population doit correspondre exactement aux classes prévues : aucune
absente, inattendue, répétée ou entièrement ignorée. Sinon les métriques
globales ne sont pas produites ; les motifs restent visibles.

Sur une population complète avec échecs, les métriques concernent des
**classes échouées** : rappel parmi les k premières, position du premier
échec et somme des durées rapportées jusqu'à celui-ci. Une durée manquante
dans ce préfixe empêche de calculer cette somme.

Sans échec, rappel et premier échec restent NULL. Aucun APFD de fautes
distinctes n'est déduit des classes. Les durées XML sont des sommes des durées
rapportées pour les méthodes. Certaines préparations et certains nettoyages
peuvent y être inclus ; leur périmètre exact n'est pas certifié. Ces sommes
ne sont ni le temps complet Maven/CI ni un gain de temps mesuré.

Surefire n'a appliqué aucun des cinq ordres dans le lot du 1er novembre.
Les métriques sont donc une
**simulation séquentielle**, pas une comparaison de cinq exécutions réelles.
model_used=false et ordering_applied=false restent vrais.
La simulation suppose que changer l'ordre conserverait les issues et durées
observées. Cette hypothèse n'est pas vérifiée, en particulier pour des délais
dépassés ou des tests partageant des ressources.
Le [diagnostic du 2 novembre](../data-diagnostics/2026-11-02/report.md) examine
précisément cette sensibilité. Les captures avec un ordre Surefire explicitement
demandé sont exclues de ce simulateur avec le motif explicit_surefire_order_control.

Le CLI accepte une base figée, un --expected-sha256 facultatif pour épingler
sa source et un --output nouveau, jamais remplacé. Les bases actives avec
journaux SQLite ou changeant pendant la lecture sont refusées.
