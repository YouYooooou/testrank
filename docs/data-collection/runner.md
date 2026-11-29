# Exécuter Maven et conserver les preuves locales

`ml/scripts/run_maven_capture.py` supervise une nouvelle exécution locale. Il vérifie les versions publiques de Maven et Java, ouvre le run avec `collect_prospective.begin_run`, lance Maven, attend sa sortie, puis appelle `finish_run`. Il ne lance aucune prédiction, aucun entraînement et aucune évaluation prospective.

Exemple PowerShell, après initialisation du registre par le collecteur :

```powershell
& '.\.venv\Scripts\python.exe' 'ml\scripts\run_maven_capture.py' `
  --database 'data\processed\prospective.sqlite' `
  --repository 'data\processed\workspaces\2026-10-31\LittleProxy' `
  --project 'adamfisk@LittleProxy' `
  --run-id 'littleproxy-local-001' `
  --java-home 'data\processed\tools\temurin8\jdk8u504-b01' `
  --tests 'ProxyUtilsTest,ProxyToServerConnectionUtilsTest' `
  --timeout-seconds 300 `
  --output-dir 'data\processed\maven-runs\2026-10-31'
```

`--maven` peut désigner un exécutable ou `mvn.cmd` ; à défaut le programme cherche `mvn` dans le PATH courant. `--java-home` sélectionne Java uniquement dans l’environnement des processus enfants : `JAVA_HOME` et le début du PATH changent pour ces processus. La configuration globale et le POM ne sont pas modifiés. Le programme vérifie et enregistre les versions du contexte choisi ; il ne conserve pas une copie de l’environnement ni les annonces telles que `JAVA_TOOL_OPTIONS`. Le journal Maven peut contenir ce que le projet et ses tests écrivent ; il reste local.

La commande est construite comme une liste d’arguments fixes, sans `shell=True` :

```text
mvn --batch-mode --no-transfer-progress test -DfailIfNoTests=true -Dsurefire.failIfNoSpecifiedTests=true [-Dtest=ClasseA,ClasseB]
```

Seuls les noms de classes Java, simples ou qualifiés, séparés par des virgules sont acceptés pour `--tests`. Les motifs, méthodes, options Maven supplémentaires et caractères de commande sont refusés. Sous Windows, les chemins de Maven, du dépôt et du JDK refusent aussi les caractères spéciaux du shell. Les espaces sont acceptés. Le runner n’offre aucun goal de publication ou de déploiement. Un projet Maven reste du code exécuté localement : ses plugins et ses tests peuvent produire leurs propres effets et accéder au réseau.

Le dépôt doit satisfaire les vérifications du [collecteur](prospective.md) : code suivi propre, POM et HEAD inchangés, sorties `target/` ignorées et rapports nouveaux. Un run actif par dépôt est autorisé dans un même registre. Aucun registre n’est créé implicitement par le runner.

## Enregistrer les variables avant les tests

L'option facultative `--record-decision` ajoute le
[journal de variables historiques](../data-features/policy.md).
Elle exige `--tests` avec des noms **qualifiés et uniques** :

```powershell
& '.\.venv\Scripts\python.exe' 'ml\scripts\run_maven_capture.py' `
  --database 'data\processed\prospective.sqlite' `
  --repository 'data\processed\workspaces\2026-10-31\LittleProxy' `
  --project 'adamfisk@LittleProxy' `
  --run-id 'lp-next-history-unique-id' `
  --java-home 'data\processed\tools\temurin8\jdk8u504-b01' `
  --tests 'org.littleshoot.proxy.impl.ProxyUtilsTest,org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest' `
  --java-max-heap-mb 512 `
  --record-decision
```

Adapter l'identifiant et les chemins. Cette commande lance réellement Maven ;
elle n'est pas une commande de simple lecture. Ne pas relancer init sur le
registre existant.

Le runner calcule les variables après begin, avec un cutoff fixé au début
stocké. Il les commite dans la table decisions avant le marqueur executor et
avant le lancement Maven test. Si cet enregistrement échoue, les tests ne sont
pas démarrés. La décision et ses entrées historiques sont conservées et
protégées contre remplacement, modification et suppression, même si la suite
est abandonnée.

L'extension est facultative et additive : les anciens runs sans décision et
le mode sans cette option restent utilisables. Les noms simples restent
acceptés seulement dans le mode historique sans journal.

Le JSON de lancement comprend decision, avec le payload complet et son
SHA-256. La liste conserve l'ordre demandé du sélecteur, mais ne configure
aucun ordre d'exécution Surefire. Aucun modèle, score ou entraînement n'est
ajouté : model_used=false et ordering_applied=false.

## Preuves et situations d'erreur

L'option facultative --java-max-heap-mb accepte un entier entre 32 et 32768.
Elle ajoute -XmxNm à JAVA_TOOL_OPTIONS dans l'environnement enfant uniquement,
en conservant les options déjà présentes. Elle s'applique donc aussi aux
sondages de version et aux JVM de tests qui héritent de cet environnement.
Le choix est enregistré dans le JSON et la provenance executor.

Il s'agit du tas Java, la mémoire des objets, pas d'une limite sur toute la
mémoire du processus. Des options JVM explicites du POM ou de la ligne de
commande peuvent avoir priorité. La configuration système et l'environnement
du processus parent ne sont pas modifiés. Cette option a permis d'éviter
l'allocation automatique excessive du JDK 8 dans le contexte local observé.

Chaque identifiant réserve exclusivement `<run-id>.maven.log` et `<run-id>.json`, par défaut dans `data/processed/maven-runs`. Les sorties sont refusées dans le dépôt testé et dans `data/raw`. Un fichier préexistant n’est jamais remplacé. Le JSON contient la commande, le répertoire, les versions publiques, les heures UTC de début et de sortie observées, le code de sortie, l’empreinte SHA-256 et la taille du journal, ainsi que l’état et les compteurs du collecteur. Les entrées de provenance `executor` et `process_exit` complètent le registre avant sa finalisation.

Le code de sortie du processus et les résultats des classes restent distincts : Maven peut sortir avec `0` alors qu’un XML contient un échec, notamment selon sa configuration. Un code non nul sans rapport peut représenter une erreur de compilation ; le collecteur conserve l’état `no_reports_nonzero_exit`, avec zéro observation. Une sortie `0` sans rapport est refusée puis abandonnée. Le code de sortie du runner est `0` pour une collecte terminée avec une sortie Maven `0`, `1` pour une erreur ou une sortie Maven non nulle, `124` pour un délai dépassé et `130` pour une interruption. Ce code ne constitue pas un label de classe.

En cas de délai dépassé ou d’interruption, le runner arrête l’arbre enfant qu’il a créé (`taskkill /PID … /T /F` sous Windows, groupe de processus sous POSIX). Il n’importe pas les XML partiels. Après arrêt confirmé, il abandonne le run et conserve le journal et le JSON. Si l’arrêt de l’arbre ne peut pas être confirmé, le JSON indique `manual_cleanup_required` et le run reste actif : il faut inspecter et arrêter les processus concernés avant d’utiliser la commande `abort` du collecteur. Cette précaution évite d’ouvrir un nouveau run pendant que l’ancien processus pourrait encore écrire. Des processus volontairement détachés de l’arbre ou du groupe ne sont pas garantis par ce superviseur minimal. Une fermeture forcée du superviseur ou de la machine peut également nécessiter cette inspection.

Si la collecte échoue après la sortie du processus, le runner conserve l’heure de sortie déjà observée, le journal et le JSON, puis abandonne le run encore actif. Il ne réécrit jamais un run déjà finalisé. Les heures proviennent de l’horloge locale ; les timestamps XML ne sont jamais transformés en fin CI. La primitive conserve `completion_kind=manual_local_declaration` ; la provenance supplémentaire décrit la supervision locale. Ni une fin CI historique certifiée, ni l’exhaustivité de tous les tests du projet, ni la disponibilité historique de résultats de classes n’en découlent.

Les tests `ml/tests/test_run_maven_capture.py` utilisent seulement des dépôts Git temporaires et un faux exécutable Maven. Ils ne lancent pas Maven réel, ne téléchargent rien et n’initialisent aucune capture de projet réel.

Pour un diagnostic, `--full-test-stacktraces` demande les traces Surefire
complètes. `--surefire-run-order` accepte seulement `filesystem`, `alphabetical`
ou `reversealphabetical` et demande un ordre réel, à recouper avec le journal.
Ce contrôle est incompatible avec `--record-decision` et `--change-base` :
le journal historique v1 est réservé au contexte sans contrôle d'ordre.
Les traces complètes seules restent compatibles avec une décision.
Le [guide des diagnostics](../data-diagnostics/README.md) détaille les commandes
et la séparation entre répétitions de référence et essais de contrôle.
