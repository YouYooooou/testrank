# Préenregistrement : cinq classes LittleProxy et simulations d'ordres

Identifiant : `littleproxy-five-class-local-comparisons-2026-11-01-v1`. Version 1.

**Enregistré le 1er novembre 2026 à 12:17:48 UTC**, avant les nouvelles exécutions de ce lot. Date du client : **2026-11-01**, fuseau Africa/Casablanca. L'heure provient de `clock.curr_time`, sans certification par un tiers. Ce document ne contient aucun résultat Maven du lot ; sa préparation a seulement lu des objets Git locaux.

Le but est d'élargir la collecte et d'enregistrer **cinq ordres de comparaison avant Maven**, puis d'en simuler les conséquences après réception des résultats. Aucun modèle ML n'est utilisé et aucun de ces ordres n'est appliqué à Surefire. Le [JSON associé](protocol.json) fixe les identifiants, sources, règles et versions détaillées.

## Cohorte fixe et unité

Les cinq classes restent identiques, **dans cet ordre déclaré**, pour les trois tentatives :

| Position | Classe qualifiée | Annotations @Test indicatives |
|---|---|---|
| 1 | org.littleshoot.proxy.impl.ProxyUtilsTest | 7 aux trois versions |
| 2 | org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest | 1 aux trois versions |
| 3 | org.littleshoot.proxy.StopProxyTest | 2 aux trois versions |
| 4 | org.littleshoot.proxy.DirectRequestTest | 3 à dfdb375, puis 4 |
| 5 | org.littleshoot.proxy.ProxyHeadersTest | 1 aux trois versions |

L'unité de comparaison est **une classe dans un run local** : 15 couples prévus, pas quinze classes distinctes. Les comptes statiques sont 14, 15 et 15 annotations, soit 44 au total. Ce ne sont pas des méthodes déjà exécutées ni des résultats acquis. Les XML devront fournir les compteurs réels. Aucun ajout, retrait ou remplacement de classe ne sera décidé selon les échecs observés.

Les deux premières classes sont les utilitaires déjà étudiés. StopProxy démarre et arrête un proxy sur port éphémère. DirectRequest interroge le proxy sur loopback, avec un timeout JUnit de 5 secondes par méthode ; un cas HTTPS local est volontairement invalide. ProxyHeaders utilise un MockServer sur port éphémère et vérifie un en-tête. Ces trois ajouts ne contiennent pas de sleep explicite dans les sources examinées. Ils démarrent néanmoins des serveurs et des threads ; ce périmètre est plus exigeant que les seuls utilitaires. Les cibles HTTP lues sont locales, sans certification de tous les accès réseau possibles des plugins et dépendances.

## Versions exactes et bases des diffs

L'archive locale `data/raw/rtptorrent/MSR2/repo/adamfisk@LittleProxy` a pour tip `70edbe1c502d79449fb5ceb9d00cca6a0759d56f`. Aucun descendant n'est atteignable depuis ses références locales. Les trois versions choisies sont donc **antérieures à ce tip**, et consécutives sur sa chaîne de premiers parents.

| Ordre et run_id | Commit cible complet | Premier parent / base exacte du diff |
|---|---|---|
| 1 — lp-20261101-01-dfdb375 | dfdb37536891062c4d0364f590fd7af878461961 | b92ed54a99cc18125cf074d803aac511ba9216c9 |
| 2 — lp-20261101-02-2371cd7 | 2371cd74fb6452d532d0d7dba78482c7d7557eee | dfdb37536891062c4d0364f590fd7af878461961 |
| 3 — lp-20261101-03-43ee962 | 43ee962b0bb8f107409943670d49def683c2c082 | 2371cd74fb6452d532d0d7dba78482c7d7557eee |

Les trois cibles sont des fusions ; on utilise leur **premier parent**, pas arbitrairement le dernier checkout utilisé :

- dfdb375 corrige la suppression de sdch/SDCH dans Accept-Encoding et modifie ProxyUtils ainsi que son test.
- 2371cd7 ajoute l'option de requête d'origine, son traitement et une méthode dans DirectRequestTest.
- 43ee962 met à jour Netty et adapte ProxyHeadersTest : l'attente Transfer-Encoding: identity liée à l'ancien comportement est retirée.

La présence de chaque fichier, son package, sa déclaration de classe, ses annotations et son identifiant de blob Git ont été lus à chacune des trois versions. Les parents complets, blobs et chemins sont conservés dans le JSON. Aucune compilation n'a servi à cette vérification statique.

## POM réellement lu

Les trois versions construisent **org.littleshoot:littleproxy:1.1.2-SNAPSHOT**, ciblent Java 1.7 et déclarent JUnit 4.12, Surefire 2.19.1 et Compiler 3.6.0. **Guava vaut 18.0**, contrairement aux versions 20/23 du lot exécuté précédemment.

| Dépendance / configuration | dfdb375 | 2371cd7 | 43ee962 |
|---|---|---|---|
| Netty par défaut | 4.0.42.Final | 4.0.42.Final | 4.0.44.Final |
| Netty du profil netty-4.1, non activé | 4.1.6.Final | 4.1.6.Final | 4.1.8.Final |
| Guava | 18.0 | 18.0 | 18.0 |
| MockServer | 3.10.4 | 3.10.4 | 3.10.4 |
| Mockito | 2.3.0 | 2.3.0 | 2.3.0 |
| Apache HttpClient | 4.5.2 | 4.5.2 | 4.5.2 |

Le POM est identique entre les deux premières versions. Le troisième change les propriétés Netty. Les autres versions déclarées sont détaillées dans le JSON, notamment Jetty 8.1.17.v20150415 et SLF4J 1.7.21. Ce relevé ne constitue pas une résolution effective de toutes les dépendances transitives.

Aucun profil `release` ni `netty-4.1` ne sera explicitement activé pour ce lot. Le profil release désactiverait les tests. Aucune source ni aucun POM ne sera adapté pour obtenir un résultat.

## Exécution prévue et préservation

Un **nouveau clone d'expérience isolé** sera créé par l'exécution principale sous **data/processed/workspaces/2026-11-01/LittleProxy**. Ce chemin reste identique pour les trois versions du lot. Le registre reste **data/processed/prospective.sqlite**, mais son filtre d'historique exige le même chemin exact de dépôt : les quatre captures précédentes de l'ancien clone seront donc exclues. Le contexte prévu utilise Maven 3.9.10 et le JDK portable existant **Temurin 8.0.504+1**, sous `data/processed/tools/temurin8/jdk8u504-b01`. Sa provenance et l'empreinte de l'archive sont dans `data/processed/tools/temurin8/runtime.json`.

Chaque run utilise le sélecteur fixe ci-dessus, `--record-decision`, sa base `--change-base` complète, `--comparison-seed 20261101`, **un délai de 300 secondes** et l'option enfant **java_max_heap_mb=512**. Les journaux et JSON sont prévus sous `data/processed/maven-runs/2026-11-01`, avec des noms propres à chaque run.

L'option heap passe par JAVA_TOOL_OPTIONS dans l'environnement enfant et préserve les options existantes ainsi que l'environnement parent. **Le POM conserve toutefois l'argLine Surefire `-Xmx1g -XX:MaxPermSize=256m`** : transmettre 512 par l'environnement ne certifie pas, à lui seul, le plafond effectif de chaque JVM forkée.

Avant Maven, le runner doit figer en base la décision, les variables historiques, leur capture logique traçable, le diff et les cinq permutations, puis enregistrer son marqueur de lancement. Les heures réellement relevées, versions, sélecteur, POM utilisé et empreintes des journaux/XML sont conservés.

L'état antérieur annoncé comporte **quatre captures et une décision**. L'exécution principale devra les recouper avant/après : aucune réinitialisation du registre, aucune modification de ces preuves, aucune décision ajoutée rétrospectivement. Les CSV, l'archive Git et les anciennes dates CI sont préservés. L'ancien dossier **data/processed/workspaces/2026-10-31/LittleProxy** ne sera jamais changé de checkout pour ce lot : son HEAD initial **70edbe1c502d79449fb5ceb9d00cca6a0759d56f** reste intact. Le nouveau clone, les bases, archives XML et journaux sont conservés après les trois tentatives.

Entre versions, l'exécution principale nettoiera uniquement **target/ du nouveau clone**, **avant begin**, après sauvegarde et vérification des XML précédents et absence de processus/run actif. Cela force une compilation propre et évite les rapports périmés. Ce nettoyage ne concerne ni l'ancien clone, ni les journaux, ni les preuves archivées du collecteur. finish contrôle la nouveauté des XML ; un refus pour rapport périmé n'est pas transformé en réussite. Un arrêt incertain conserve le run actif avec manual_cleanup_required ; pas d'import partiel ni de nouvelle tentative concurrente.

## Temps local et historique admissible

La politique historique reste `prospective-class-history-v1` : même projet, **même chemin de dépôt**, autre run finalisé avec rapports, réception UTC **strictement antérieure** au début stocké de la cible. L'égalité est exclue. Une classe historique répétée ou sans méthode déclarée non ignorée n'alimente pas ses variables. Une durée inconnue reste NULL.

**Les quatre premières captures portent sur des commits Git plus récents, mais leur ancien chemin de dépôt les exclut de ce lot.** Le nouveau clone démarre sans historique : avant les trois lancements, il peut disposer au plus de **0, puis 1, puis 2 groupes antérieurs admissibles par classe**. Ces nombres ne sont pas garantis si une collecte échoue ou si un groupe est absent, répété ou entièrement ignoré. Les anciens runs et leur décision restent préservés dans le registre.

Les versions du nouveau lot suivent les premiers parents Git, mais leurs tests sont exécutés maintenant en novembre 2026. Cela ne constitue **ni un backtest certifié, ni une reconstitution des jobs Travis de 2017**. Les nouvelles heures ne remplacent jamais les fins CI historiques manquantes. L'absence d'historique est un **cold start des variables**, pas la preuve d'un cache Maven froid : les dépendances déjà téléchargées peuvent rester en cache, même après nettoyage de target/.

## Cinq baselines figées

Politique de plan : `local-comparison-plan-v1`. La graine commune est **20261101**. Tous les ex aequo gardent l'ordre du sélecteur ; chaque ordre contient exactement les cinq classes une seule fois.

| Nom exact | Règle préenregistrée |
|---|---|
| selector_declared | Ordre exact des cinq noms déclarés, sans prétendre mesurer l'ordre Surefire. |
| random_seeded | Tri croissant par SHA-256 du JSON canonique [20261101, classname], UTF-8 ; aucun générateur aléatoire global. |
| history_failure_first | Au moins un échec historique admissible d'abord, puis les autres. Pas de tri supplémentaire par fréquence ou récence. |
| short_history_duration_first | Moyenne des durées historiques connues croissante ; inconnues NULL ensuite. |
| changed_name_proximity_first | Score maximal de Jaccard des tokens du nom de classe et des basenames Java modifiés, décroissant. |

Le JSON canonique du tri aléatoire correspond à `json.dumps([seed, classname], ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)`, puis encodage UTF-8 et SHA-256.

Pour la proximité, le diff est exactement premier parent → cible, avec `--no-ext-diff --no-textconv --no-renames --diff-algorithm=myers`. Les ajouts et suppressions sont inclus ; un renommage est représenté par suppression+ajout. Les fichiers Java de production **et de test** sont considérés.

On utilise le nom simple de la classe et le basename des fichiers finissant exactement par .java. Après retrait de l'extension côté fichier, le suffixe terminal Test ou Tests est retiré des deux côtés. Les tokens sont extraits par `[A-Z]+(?=[A-Z][a-z]|[^A-Za-z]|$)|[A-Z]?[a-z]+|[0-9]+`, mis en minuscules et transformés en ensembles. Le score est le maximum intersection/union ; il vaut zéro sans fichier Java pertinent ou sans token partagé. C'est une **heuristique de nom**, pas une preuve de dépendance, de couverture ou de causalité. Un fichier de test modifié peut lui-même augmenter le score de sa classe.

## Simulation et métriques

Politique : `recorded-class-order-simulation-v1`. Le rapport doit garder **les trois run_id prévus**, y compris les tentatives abandonnées ou sans résultat exploitable. La population ne doit pas être réduite silencieusement aux seules classes réussies ou disponibles.

Un run est comparable seulement avec un plan préexécution valide et une chronologie supervisée cohérente, l'état finished_with_reports, **exactement une observation pour chacune des cinq classes**, aucune classe inattendue et au moins une méthode déclarée non ignorée par classe. Les absences, répétitions, classes inattendues et groupes entièrement ignorés rendent la population non évaluable, avec raisons et couverture conservées.

Une classe est en échec si failures > 0 ou errors > 0 ; le code de sortie Maven demeure séparé. Pour chaque ordre enregistré :

- **recall_at_k**, pour k = 1, 2, 3, 4 et 5 : proportion des classes échouées déjà retrouvées parmi les k premières.
- **first_failing_class_rank** : premier rang, commençant à 1, d'une classe échouée.
- **reported_duration_prefix_to_first_failure_seconds** : somme finie des durées XML du préfixe jusqu'à cette classe incluse, seulement si elles sont toutes connues.

**Sans classe échouée, ces métriques de détection restent NULL.** Zéro échec n'est pas une réussite prédictive. Une population incomplète n'obtient pas de métriques globales artificiellement calculées sur son sous-ensemble.

**APFD reste NULL**, faute de correspondance avec des fautes distinctes. Les classes échouées ne sont pas des bugs indépendants. Les sommes de durées XML excluent compilation, fixtures et forks ; elles ne représentent ni un temps de CI observé ni un gain mesuré de TestRank.

Aucun réglage des baselines selon les résultats, aucun meilleur modèle annoncé, aucun entraînement ni généralisation validée. Trois versions et cinq classes forment un pilote de collecte et simulation. Un futur jeu temporel devra définir une cohorte et des dates admissibles, en regroupant les mêmes commits entre partitions.

## Conservation du préenregistrement

Une révision de préparation, **avant le premier Maven**, a remplacé la réutilisation de l'ancien clone par un nouveau chemin d'expérience. Elle isole l'historique et préserve l'ancien checkout ; **cohorte, commits, run_id et graine restent inchangés**. L'horodatage ci-dessus correspond à cette version prête à être figée.

Ces deux fichiers sont conservés après lancement. Tout écart — environnement, population, délai, abandon ou relance — sera décrit dans un bilan séparé et daté, sans réécrire ce plan selon les résultats. Les empreintes du protocole doivent être relevées avant les nouveaux tests.

Sources locales lues : les trois commits de l'archive Git, leurs premiers parents, les cinq sources de classe et leurs POM ; `ml/scripts/prospective_features.py`, `comparison_plan.py`, `evaluate_comparisons.py`, `run_maven_capture.py` et la provenance du JDK. Aucune de ces lectures ne lance Maven.

