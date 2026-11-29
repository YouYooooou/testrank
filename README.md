# TestRank

TestRank vise à prioriser les classes de tests Java/Maven selon leur risque
d'échec, pour obtenir plus tôt un retour en intégration continue. Le projet
dispose d’un premier modèle, d’un service local de classement et d’un plugin
Maven avec un mode observation et un mode d’exécution ordonnée pour JUnit 4.

| Composant | Rôle |
| --- | --- |
| [`plugin/`](plugin/) | Classe les tests avant leur exécution Maven et peut appliquer l’ordre proposé dans le périmètre JUnit 4 pris en charge. |
| [`ml/`](ml/) | Collecte les résultats, calcule les variables de classement et expose le service FastAPI. |
| [`backend/`](backend/) et [`dashboard/`](dashboard/) | Application Spring Boot et React pour consulter ou lancer des exécutions locales. |

Une application locale Spring Boot et React permet aussi de consulter les
projets, les exécutions, les résultats par classe et de rejouer un classement.
La page **Lancer des tests** permet de démarrer une nouvelle exécution Maven
depuis un profil local, de consulter son journal et de demander son annulation.
Les nouveaux résultats disposent de leur propre registre et du classement
enregistré avant les tests. [Lancer et suivre les tests](docs/lancer-depuis-interface.md)
L'écran **Configurer un projet** permet de vérifier et gérer les profils
locaux depuis React. [Configurer un projet pas à pas](docs/configurer-un-projet.md)
Le backend lit les données existantes en lecture seule et appelle le service
Python pour les scores. [Démarrer l’application et comprendre ses écrans](docs/application-web.md)

Depuis PowerShell à la racine de TestRank, avec Java 17, Maven, Node.js 22.12+
et l’environnement Python du service installé :

```powershell
.\scripts\start-app.ps1 -Build
```

L’interface s’ouvre sur `http://127.0.0.1:8091`. Pour les lancements suivants,
omettre `-Build`. Le terminal reste ouvert ; `Ctrl+C` arrête les services.

Le tableau de bord utilise un registre SQLite et un modèle préparés localement.
Après un clonage, suivre la [préparation du service de classement](docs/ranking-service.md)
et le [guide de collecte Maven](docs/data-collection/runner.md) pour produire
les données nécessaires à une exécution locale.

Le [cadrage](docs/cadrage.md) décrit les objectifs, les métriques et le périmètre.
Le [journal](docs/journal.md) suit l'avancement et les résultats réels.
Le [guide pour débuter](docs/comprendre/2026-11-04/guide-debutant.md) explique
le fonctionnement depuis zéro, les mots techniques, les projets étudiés,
les problèmes et le rôle des dossiers, avec cartes et graphiques.

## État actuel

Les étapes implémentées sont l'inspection des données RTPTorrent, le
rapprochement avec les métadonnées CI TravisTorrent et l'audit des répétitions
et des positions, ainsi que la normalisation pilote de LittleProxy. Elles
produisent des statistiques, des bases SQLite locales et des contrôles de
qualité, sans modifier les résultats sources. La collecte Maven locale,
les variables historiques, les variables de changement et cinq classements
simples enregistrés avant les tests sont également implémentés. Le
[bilan des classements](docs/data-comparisons/2026-11-01/report.md) explique ces
résultats ; le [diagnostic du 2 novembre](docs/data-diagnostics/2026-11-02/report.md)
examine ensuite les délais variables à commit fixe.
Le [bilan du 4 novembre](docs/data-expansion/2026-11-04/report.md) ajoute huit
diagnostics instrumentés et trois collectes jade4j réussies après une tentative
sans rapport. Le [lot élargi du 8 novembre](docs/data-expansion/2026-11-08/report.md)
porte ensuite jade4j à 21 classes sur cinq versions, avec un échec de scénario
de test expliqué. La [collecte alternée du 9 novembre](docs/data-expansion/2026-11-09-balanced/report.md)
ajoute ensuite dix groupes projet/commit. Le suivi ciblé du 12 novembre reproduit
un défaut de traitement d’en-tête LittleProxy et un problème de portabilité
d’un test jade4j avec JUnit. La comparaison simulée situe l’échec LittleProxy
au rang 1 sur 2 avec la règle des fichiers modifiés. [Bilan du suivi ciblé](docs/data-expansion/2026-11-12-followup/report.md)
Le [premier découpage temporel](docs/data-splits/2026-11-08/report.md) répartissait
les 129 lignes préparées en 10 d'apprentissage, 5 de validation et
114 de test, avec versions répétées regroupées et historique progressif
explicitement déclaré. Le support reste insuffisant et rétrospectif.
Le nouveau découpage conserve 254 lignes préparées en 179 train, 25 validation
et 50 test, avec les deux projets dans chaque ensemble. Validation et test
n'ont aucun échec observé ; le rappel des échecs y reste inconnu.
Le 13 novembre, une régression logistique entraînée sur les 179 lignes
d’apprentissage a classé les classes avant quatre nouvelles exécutions Maven.
Les 60 cas ont réussi, donc la capacité de détection reste à mesurer. Le registre
principal contient 36 tentatives, 286 observations de classes et 1 438 cas
rapportés, dont 20 ignorés. [Rapport et commande d’entraînement](docs/data-expansion/2026-11-13-model/report.md)

Le service FastAPI rejoue un classement à partir de l’identifiant et de
l’empreinte d’une décision enregistrée. L’API est disponible sur la machine
locale et renvoie toutes les classes candidates et leurs scores.
[Démarrer le service et essayer un classement](docs/ranking-service.md)

Le plugin Maven affiche le classement proposé avant la phase de test et
résume ensuite les rapports Surefire disponibles. En cas d’indisponibilité
de l’API, Maven poursuit les tests prévus. [Installer et essayer le plugin](docs/maven-plugin.md)

La version 0.2.0 ajoute `testrank:run`. Cet objectif prépare une décision
pour le commit courant, obtient son classement via une API temporaire, puis
supervise les tests et archive leurs résultats. Chaque nouvelle exécution
reçoit un identifiant automatiquement. [Exécuter le changement courant](docs/maven-plugin.md#exécuter-le-changement-courant)

La version 0.3.0 permet d’appliquer le classement avec
`-Dtestrank.mode=reorder`. Une suite JUnit 4 enregistre l’ordre réel de
chaque classe pour le vérifier après exécution.
[Appliquer l’ordre proposé](docs/maven-plugin.md#appliquer-lordre-proposé-avec-junit-4)

La version 0.4.0 découvre les classes de tests quand `testrank.classes` est
omis, pour les projets Maven à un module utilisant JUnit 4 et la sélection
Surefire standard. Elle reconnaît aussi les méthodes héritées, archive les
anciens fichiers compilés et scelle l'inventaire avant le classement.
[Découverte automatique et périmètre](docs/maven-plugin.md#découvrir-les-tests-automatiquement)

Sur l'extraction locale, le rapprochement retrouve **66 447 jobs sur 110 126**,
avec build, relations vers des commits et date de début. Il reste **43 679 jobs**
incomplets. Les dates de fin ne sont pas fournies par les archives : l'historique
reste exclu par le garde-fou temporel tant qu'elles ne sont pas établies.

## Inspecter RTPTorrent

Prérequis : Python 3.11 ou plus récent. Le script utilise uniquement la
bibliothèque standard ; aucune installation de paquet n'est nécessaire.

Source du dataset : [notice RTPTorrent sur Zenodo](https://zenodo.org/records/3712290).
Les fichiers du dataset doivent être extraits sous cette forme :

```text
data/raw/rtptorrent/MSR2/
  readme.md
  tr_all_built_commits.csv
  adamfisk@LittleProxy/
    adamfisk@LittleProxy.csv
    baseline/LittleProxy@untreated.csv
  ...
```

Depuis la racine du dépôt, dans PowerShell :

```powershell
# Environnement virtuel déjà créé localement
.\.venv\Scripts\python.exe ml\scripts\inspect_dataset.py

# Inspection de deux projets seulement, dans un autre dossier de rapports
.\.venv\Scripts\python.exe ml\scripts\inspect_dataset.py --projects 'adamfisk@LittleProxy' 'square@okhttp' --output-dir docs\inspection-partielle

# Autre emplacement du dataset
.\.venv\Scripts\python.exe ml\scripts\inspect_dataset.py --data-dir 'D:\datasets\MSR2'
```

Sans environnement virtuel, remplacer `.\.venv\Scripts\python.exe` par `py -3.11`
ou par la commande de votre installation Python.

La commande complète génère deux rapports de synthèse :

- [Rapport lisible](docs/data-inspection/inspection.md).
- [Rapport JSON](docs/data-inspection/inspection.json), avec les compteurs détaillés
  et jusqu'à cinq exemples de lignes invalides par projet.

Les CSV sont parcourus progressivement. Seuls les identifiants des classes,
des jobs et leurs correspondances sont conservés en mémoire. Le fichier global
des commits est lu une seule fois, même pour plusieurs projets. L'inspection
complète lit plusieurs gigaoctets et peut prendre plusieurs minutes.

## Interpréter les résultats

Une ligne brute représente une exécution de classe dans un job Travis CI.
Elle est en échec si `failures > 0` **ou** `errors > 0`. Une méthode ignorée
(`skipped`) n'est pas un échec. Les compteurs distinguent les exécutions de
classes, les classes distinctes, les jobs et les builds.

Les lignes mal formées, les identifiants de job absents ou non numériques,
les valeurs numériques invalides ou négatives, les durées infinies/NaN et les
comptages de méthodes incohérents sont exclus des statistiques. Les exclusions
sont comptées et leurs motifs sont enregistrés. Les colonnes obligatoires
manquantes provoquent une erreur explicite plutôt qu'un rapport trompeur.

La baseline `untreated` sert ici uniquement à retrouver les builds associés
aux jobs. Les correspondances job/commit multiples sont préservées et signalées.
Le script accepte les en-têtes `git_commit_id` et `sha` pour cette correspondance.
Les fichiers `optimal-*` ne sont pas lus.

Sur l'extraction locale inspectée, tous les builds identifiés par cette baseline
ont un échec pour 19 projets sur 20, alors que de nombreux jobs bruts réussissent.
La couverture job/build est partielle. Restreindre l'entraînement à ces seules
correspondances pourrait donc introduire un biais important ; il faut examiner
et compléter les métadonnées avant de construire le jeu d'entraînement.

Le classement de cinq candidats dans le rapport repose sur le volume de builds
avec échecs. Le choix des trois à cinq projets d'étude reste à faire après
vérification de leur qualité et du périmètre Java/Maven.

## Limites de cette première étape

- Aucun timestamp de début ou fin de build n'a encore été vérifié. L'ordre des
  lignes et les identifiants numériques ne suffisent pas à garantir l'absence
  de fuite temporelle. Il faudra réunir tous les jobs d'un build et n'utiliser
  que les résultats disponibles avant chaque prédiction.
- L'inspection initiale ne contrôle pas les doublons `(job, classe)` ni les
  positions répétées. L'audit complémentaire ci-dessous les examine ; les
  nombres d'exécutions de l'inspection restent des nombres de lignes valides.
- Les durées cumulées ne sont pas des temps de CI : les jobs peuvent tourner
  en parallèle. Les échecs observés ne prouvent pas qu'un test est stable.
- La licence MIT de ce dépôt ne détermine pas celle du dataset. Les conditions
  de réutilisation du dataset restent à vérifier avant redistribution.

Les données brutes et l'environnement virtuel sont exclus de Git. Les rapports
contiennent uniquement des statistiques agrégées.

## Contrôle pédagogique des répétitions : LittleProxy

Un contrôle complémentaire, limité au petit projet LittleProxy, recherche les
répétitions `(job, classe)`, les copies CSV identiques, les labels opposés et les
positions occupées par plusieurs classes dans un même job :

```powershell
.\.venv\Scripts\python.exe .\ml\scripts\check_duplicates.py
```

Résultat : 27 couples répétés sur 15 799 lignes, aucune copie strictement
identique, aucun label opposé parmi les répétitions et aucune collision de
positions. Aucune ligne n'a été supprimée. Le
[rapport LittleProxy](docs/data-quality/littleproxy.md) détaille les constats et
leurs limites. Le script pédagogique conserve des compteurs en mémoire ; il
ne remplace pas la validation des lignes et n'a pas été étendu aux 19 autres
projets.

## Audit de qualité des projets

L'auditeur réutilise la validation du premier script, puis répartit les lignes
valides dans des fichiers temporaires par identifiant de job. Toutes les lignes
d'un job sont regroupées, même si elles sont entrelacées dans le CSV. Une seule
partition est analysée en mémoire à la fois ; les inventaires des jobs et noms
de tests restent en mémoire pour le projet courant. Une partition dépassant
128 Mio est refusée avant chargement ; `--partitions` permet d'en augmenter le nombre.
Le dossier de travail doit disposer de l'espace nécessaire aux partitions d'un
projet. Elles sont supprimées à la fin, y compris si l'audit échoue.

```powershell
# Tous les projets, avec la base de métadonnées récupérée localement
.\.venv\Scripts\python.exe ml\scripts\audit_dataset.py

# Un sous-ensemble, avec un autre dossier de rapports
.\.venv\Scripts\python.exe ml\scripts\audit_dataset.py --projects 'adamfisk@LittleProxy' 'brettwooldridge@HikariCP' --output-dir data\processed\audit-partiel

# Audit structurel seul si la base CI n'est pas disponible
.\.venv\Scripts\python.exe ml\scripts\audit_dataset.py --without-metadata
```

Les [résultats comparatifs](docs/data-quality/audit.md) et leur
[JSON détaillé](docs/data-quality/audit.json) distinguent :

- les lignes invalides et leurs motifs ;
- les répétitions de classe, les copies textuellement identiques et les labels
  opposés dans un même couple `(job, classe)` ;
- les positions répétées et les positions partagées par plusieurs classes ;
- les noms à examiner, les durées nulles, les observations sans méthode et les
  observations où toutes les méthodes sont ignorées ;
- la couverture CI, séparément pour les jobs avec et sans échec de classe.

Les CSV et la base CI sont ouverts en lecture seule. La base doit être une
copie statique produite par `recover_metadata.py`, sans écriture concurrente ni
journal WAL actif. Leurs empreintes SHA-256 figurent dans le rapport.
Les données invalides sont exclues des statistiques
validées, sans être effacées des sources. Aucune règle de fusion ou de sélection
pour l'entraînement n'est appliquée.

Le choix des projets doit aussi tenir compte du périmètre Maven mono-module.
L'[examen des dépôts archivés](docs/data-quality/repository-heads.md) relève les
manifestes au HEAD de chaque archive ; il ne certifie pas les anciens commits
ni la reproductibilité d'un build.
La [comparaison des pistes](docs/data-quality/project-review.md) croise les
résultats avec ce périmètre, les durées et les écarts de couverture entre jobs
avec et sans échec. Elle oriente les vérifications, sans valider un lot
d'entraînement.

## Vérification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s ml\tests -v
```

Les tests utilisent de petits CSV temporaires : ils ne nécessitent pas le
téléchargement du dataset. Ils vérifient notamment les labels, les exclusions
de lignes invalides et les correspondances entre jobs, builds et commits.

## Retrouver les builds, commits et dates de CI

L'article RTPTorrent indique que les informations supplémentaires se retrouvent
en reliant ses identifiants aux métadonnées TravisTorrent. Le téléchargement
utilise par défaut une copie archivée de `travistorrent_8_2_2017.csv.gz`, le
snapshot cité dans l'article, déposé sur Internet Archive sous le nom de Moritz
Beller (192 Mo). La taille et l'empreinte MD5 sont fixées d'après la notice
de l'archive ; une empreinte SHA-256 est également enregistrée.

Le site des auteurs redirige aussi vers Figshare. Cette autre archive,
`final-2017-01-25.csv.gz` (265 Mo), ne couvre que 9 de nos 20 projets : notre
premier rapprochement avec elle a retrouvé 30 924 jobs, et la liste des jobs
frères n'ajoute aucun lien. Elle contient aussi des jobs absents du snapshot
exact ; l'import combine donc les archives téléchargées, tout en isolant les
contradictions. Elle reste disponible en option, avec un
[résumé de comparaison](docs/data-recovery/figshare-summary.json).

```powershell
# Téléchargement vérifié et réutilisable ; les morceaux complets sont conservés
.\.venv\Scripts\python.exe ml\scripts\fetch_travistorrent.py

# Complément utilisé pour reproduire la couverture maximale du rapport
.\.venv\Scripts\python.exe ml\scripts\fetch_travistorrent.py --source figshare

# Construction locale : combine automatiquement les archives présentes
.\.venv\Scripts\python.exe ml\scripts\recover_metadata.py

# Facultatif : préparer uniquement l'index des jobs locaux
.\.venv\Scripts\python.exe ml\scripts\recover_metadata.py --inventory-only

# Limiter explicitement l'import à une seule source
.\.venv\Scripts\python.exe ml\scripts\recover_metadata.py --metadata data\raw\travistorrent\exact\travistorrent_8_2_2017.csv.gz
```

Le téléchargement parallèle conserve un éventuel ancien fichier partiel,
vérifie les plages HTTP et contrôle l'archive complète avant de l'accepter.
Une interruption permet de reprendre à partir des morceaux déjà terminés.

Le rapprochement utilise **le job et le projet**, contrôle la cohérence avec
la baseline, conserve toutes les relations job/commit et isole les
contradictions. Un commit original de CI reste distinct des autres commits
inclus dans le build. Un build réussi n'est pas assimilé à une classe de test
réussie : le statut de CI et le label de test ont des rôles différents.
Les deux sources sont contrôlées avant de remplacer une base existante. Leurs
empreintes et les notices associées sont conservées dans la provenance.

Les sorties sont :

- `data/processed/ci-metadata.sqlite` : tables `jobs`, `job_commits`, `job_issues`
  et `provenance`, utilisables pour la suite du pipeline.
- `data/processed/ci-metadata.inventory.json` : cache des identifiants de jobs,
  invalidé si les tailles ou dates de modification des fichiers bruts changent.
  Il accélère les relances, sans remplacer une version DVC du dataset.
- [Rapport de récupération](docs/data-recovery/recovery.md) et son
  [JSON](docs/data-recovery/recovery.json) : comparaison avant/après et limites.

Les fichiers locaux de données sont exclus de Git ; seuls les résumés sont
destinés au dépôt. L'inventaire des jobs examine les identifiants : il ne
remplace pas la validation des résultats faite par le premier script.

Le champ `gh_build_started_at` est alimenté par `build[:started_at]` dans
l'[extracteur officiel](https://github.com/TestRoots/travistorrent-tools/blob/master/lib/ghtorrent_extractor/ghtorrent_extractor.rb).
L'import accepte aussi `tr_started_at` et `tr_finished_at` pour une source
complémentaire fournissant des **dates au niveau build**, en UTC. Il ne traite
pas ces colonnes comme des dates propres à chaque job.

**Aucune date de fin n'est inventée.** `début + durée` peut être trompeur pour
des jobs parallèles ou des relances. Une date de commit ne dit pas quand les
tests ont terminé. La fonction `available_history` n'autorise que les résultats
non contradictoires d'autres builds dont la fin explicite précède strictement
le début de la prédiction. Un build incomplet reste exclu de cet historique.

Sources : [article RTPTorrent](https://www.mattis.berlin/files/2020-preprint-mattis-rtptorrent-msr20.pdf),
[accès officiel TravisTorrent](https://testroots.github.io/travistorrent-site/page_access/),
[copie du snapshot exact](https://archive.org/details/travistorrent_8_2_2017.csv),
[archive alternative](https://figshare.com/articles/dataset/TravisTorrent/19314170).
Les notices indiquent respectivement CC BY-NC-ND 3.0 pour Internet Archive et
CC BY 4.0 pour Figshare. Ces indications sont conservées dans la provenance,
séparément de la licence MIT du code et de la licence RTPTorrent à confirmer.

## Normaliser les observations : pilote LittleProxy

Le normaliseur produit une base locale traçable en conservant chaque observation
valide, ses valeurs sources et ses références au CSV. Les répétitions ne sont
pas fusionnées. Les enregistrements invalides sont mis à part avec leur motif.

```powershell
# LittleProxy uniquement par défaut ; utilise la base CI locale en lecture seule
.\.venv\Scripts\python.exe ml\scripts\normalize_dataset.py

# Autre projet et autre sortie, pour préserver le pilote
.\.venv\Scripts\python.exe ml\scripts\normalize_dataset.py --projects 'dynjs@dynjs' --database data\processed\dynjs-executions.sqlite --output-dir data\processed\dynjs-normalization

# Préparer les observations sans métadonnées CI
.\.venv\Scripts\python.exe ml\scripts\normalize_dataset.py --without-metadata
```

La sortie par défaut est `data/processed/test-executions.sqlite`, exclue de Git.
Le [rapport de normalisation](docs/data-normalization/normalization.md), son
[JSON](docs/data-normalization/normalization.json) et le
[contrat des tables et indicateurs](docs/data-normalization/schema.md)
décrivent les transformations et leurs limites.
Le [bilan vérifié du pilote](docs/data-normalization/verification.md) explique
les difficultés rencontrées, les décisions et les contrôles effectués.

Résultat LittleProxy : 15 799 observations conservées, aucun rejet, 27 groupes
répétés représentant 54 observations ; 1 025 observations entièrement ignorées,
806 durées nulles et 10 noms courts signalés. 431 jobs sont rattachés à
271 builds distincts. Les 1 537 relations job/commit conservent leurs sources
dans une table séparée ; la vue `execution_context` ne multiplie pas les
observations.

Les bases SQLite doivent être statiques et sans journaux actifs. La construction
provisoire et les contrôles d'intégrité protègent une ancienne base en cas
d'erreur. L'identité traçable d'une observation est l'empreinte du CSV et son
numéro d'enregistrement, distinct de sa ligne physique de fin.

Un [sondage des dates de fin CI](docs/data-normalization/ci-end-probe.md) relève
les réponses aux accès publics testés sur trois builds, leurs limites et
l'absence de date acceptée. Aucune fin n'est inventée, aucune prédiction ni
table d'entraînement validée n'est produite.

## Préparer les cibles candidates : pilote LittleProxy

Une **cible** est le résultat que le futur modèle cherchera à prédire pour une
classe dans un job : `1` pour un échec observé, `0` pour aucun échec observé.
Le programme conserve un label vide (`NULL`) quand les observations demandent
une révision. Toutes les observations restent reliées à leur enregistrement source.

```powershell
# Nouvelle capture séparée, pour conserver les résultats précédents
.\.venv\Scripts\python.exe ml\scripts\prepare_targets.py --database data\processed\class-targets-2026-10-26.sqlite --output-dir docs\data-targets\2026-10-26

# Vérifications automatisées de tout le pipeline
.\.venv\Scripts\python.exe -m unittest discover -s ml\tests
```

Cette commande produit 15 772 couples à partir des 15 799 observations :
14 726 labels candidats (14 539 sans échec observé, 187 avec échec) et
1 046 couples à réviser. Les répétitions sont gardées sans label ; les
observations sans méthode déclarée non ignorée et les noms non qualifiés
ou atypiques ne reçoivent pas de label automatique. Une durée nulle
n'empêche pas, à elle seule, de proposer un label.

La [politique et le rôle des tables](docs/data-targets/policy.md), le
[rapport de cette capture](docs/data-targets/2026-10-26/targets.md) et le
[bilan de vérification](docs/data-targets/2026-10-26/verification.md)
expliquent les règles et les résultats. Le fichier source manquant a été
rétabli en comparant la nouvelle exécution aux artefacts déjà présents du
24 octobre ; ces anciens artefacts sont conservés.

`historical_available_at` exige une fin CI explicite et cohérente. Il reste
vide partout sur ce pilote : **0 candidat historique utilisable**.
`observed_available_at` date la lecture effective de cette capture locale.
Les 10 211 candidats disposant aussi d'un contexte build/début peuvent
initialiser un historique pour des décisions futures après capture,
sous réserve des autres vérifications. Cette date locale ne permet pas de
rejouer les décisions de 2012–2016. Aucune nouvelle prédiction ni évaluation
prospective n'a encore été collectée.

La fonction `available_history` vérifie le manifeste et l'empreinte de la base,
utilise le début CI stocké de la cible et ne retient que les fins strictement
antérieures, dans le même projet et dans un autre build. Les incohérences
entre les jobs observés d'un build bloquent son contexte. Les détails du
[nouveau sondage des archives](docs/data-targets/2026-10-26/temporal-probe.md)
expliquent pourquoi aucune nouvelle fin n'a été importée.

Sans arguments, le programme utilise `data/processed/class-targets.sqlite` et
`docs/data-targets` et remplace ces sorties après validation ; choisir un nom de
capture différent pour préserver un résultat antérieur. Les bases et manifestes
locaux restent exclus de Git. Un manifeste lie la base, sa source et sa date de
capture par des empreintes SHA-256 ; la lecture refuse une paire incohérente.

## Vérifier les noms dans le code et préparer de nouvelles observations

Le contrôle suivant lit les classes Java aux **commits d'origine référencés**
par les métadonnées. Il compare package et déclaration de classe ; il ne
remplace pas un commit manquant par le HEAD de l'archive ou par un commit inclus.

```powershell
.\.venv\Scripts\python.exe ml\scripts\audit_test_identities.py --output-dir docs\data-identities\2026-10-26 --details data\processed\test-identities-2026-10-26.json
```

Sur LittleProxy, 225 des 264 originaux renseignés sont lisibles localement.
7 672 groupes ont une correspondance dans les sources ; 3 301 pointent vers
un original absent, 4 798 n'ont pas d'original et un nom court reste non résolu
dans le périmètre lisible. Les 225 POM examinés ont un seul POM sans module
déclaré. Cela reste un indice statique, sans certification du checkout CI ou
de la compilation. Les observations et les labels précédents sont préservés.

Le croisement avec les labels donne 7 126 candidats avec correspondance source,
dont 162 avec échec. Aucun historique temporel n'est débloqué par cette seule
vérification. Le [bilan pédagogique](docs/data-identities/2026-10-26/verification.md),
le [rapport](docs/data-identities/2026-10-26/identities.md) et les
[recoupements](docs/data-identities/2026-10-26/checks.json) expliquent ces nombres.
Les preuves détaillées volumineuses restent dans `data/processed`, exclu de Git.

Pour les nouvelles exécutions, `ml/scripts/collect_prospective.py` fournit un
registre local séparé : `begin` fige le contexte avant un lancement manuel de
Maven ; `finish` lit les rapports Surefire ensuite et conserve leurs octets,
empreintes, résultats et date réelle de réception. Le code de sortie de Maven
reste distinct des résultats des classes. Les anciennes dates CI ne sont pas
remplies par ces nouvelles observations.

`abort` ferme une collecte abandonnée avec son motif, sans résultat inventé.
Un seul run reste actif par dépôt dans un registre. Le registre local
`data/processed/prospective.sqlite` a été initialisé le 26 octobre. Il contient
maintenant **7 exécutions Maven collectées**, en deux lots de LittleProxy.
L'[état initial du 26 octobre](docs/data-collection/verification.md) est conservé
et le [bilan du 31 octobre](docs/data-collection/2026-10-31/report.md) décrit les
nouvelles captures. La [quatrième capture et son journal avant tests](docs/data-features/2026-10-31/report.md)
complètent ensuite ce premier lot. Les
[trois captures du 1er novembre](docs/data-comparisons/2026-11-01/report.md)
ajoutent cinq classes par lancement et les premières simulations de classement.
Il ne faut pas relancer `init` sur ce fichier existant.

Le [guide du collecteur](docs/data-collection/prospective.md) contient les
commandes manuelles et les limites : cette primitive ne lance pas Maven.
Le nouveau superviseur décrit ci-dessous automatise son lancement et la
collecte locale. Aucune fin CI historique certifiée ni prédiction prospective
n'est produite par ces captures.

Validation au 26 octobre : **172 tests réussis**, dont 11 pour les
correspondances Java et 32 pour le collecteur. Les cas utilisent des sources
et rapports isolés ; aucun Maven externe n'a été exécuté pour les obtenir.

## Exécuter Maven avec le collecteur

`ml/scripts/run_maven_capture.py` enchaîne les contrôles, `begin`, le processus
Maven et `finish`. Il conserve la commande, les versions publiques de Java et
Maven, les heures, le code de sortie et le journal avec son empreinte. Un délai
dépassé ou une interruption n'importe pas de rapport partiel ; un arrêt non
confirmé conserve le verrou du run. Les sorties existantes ne sont pas écrasées.

```powershell
.\.venv\Scripts\python.exe ml\scripts\run_maven_capture.py --database data\processed\prospective.sqlite --repository data\processed\workspaces\2026-10-31\LittleProxy --project 'adamfisk@LittleProxy' --run-id 'lp-next-unique-id' --java-home data\processed\tools\temurin8\jdk8u504-b01 --tests 'ProxyUtilsTest,ProxyToServerConnectionUtilsTest' --output-dir data\processed\maven-runs\2026-10-31
```

Adapter le dépôt, le JDK et l'identifiant unique pour une autre exécution.
Le [guide du superviseur](docs/data-collection/runner.md) décrit les options.
La copie de travail est séparée des données brutes ; le JDK 8 portable a été
vérifié et sélectionné uniquement pour les processus enfants. Le POM et les
tests d'origine n'ont pas été modifiés.

Premier lot réel : **3 lancements réussis, 24 exécutions de méthodes, 0 échec,
6 rapports XML et 6 observations de classes**. Ce sont les mêmes huit méthodes
sur trois versions, pas la suite complète ni 24 méthodes différentes. Une
copie datée du registre est conservée dans
`data/processed/prospective-snapshot-2026-10-31.sqlite`. Les XML et leurs
empreintes ont été recoupés avec ses lignes.

Le [bilan et les difficultés](docs/data-collection/2026-10-31/report.md), son
[JSON vérifié](docs/data-collection/2026-10-31/report.json) et les
[versions et le périmètre](docs/data-collection/2026-10-31/versions-and-scope.md)
distinguent ces nouveaux lancements locaux des anciens jobs Travis. Le cache
froid puis chaud empêche d'en tirer un gain de temps de TestRank ; aucune
prédiction ni métrique de détection d'échecs n'est évaluée sur ce lot sans échec.

Validation du premier lot au 31 octobre : **189 tests Python réussis**, dont 17 nouveaux
cas du superviseur et des chemins, ainsi que les 24 exécutions de méthodes
Java réelles. Les tests de délai et d'interruption vérifient l'arrêt des
processus enfants sous Windows et l'absence d'import de rapports partiels.

## Variables historiques et journal avant exécution

`ml/scripts/prospective_features.py` calcule les premières informations
historiques par classe : nombre de résultats antérieurs, échecs observés,
proportion d'échecs, durées connues et temps écoulé depuis les derniers résultats.
Seuls les runs du même projet et du même dépôt, reçus strictement avant le
début stocké de la cible, sont admissibles. Les classes répétées ou entièrement
ignorées restent à réviser ; sans historique, la proportion reste inconnue.

Le runner accepte désormais `--record-decision`, avec des `--tests` qualifiés
et uniques. Il conserve population, variables, références et empreintes dans
une décision immuable **avant** le lancement des tests. Une erreur de préparation
empêche ce lancement. Cette option ne produit pas de modèle et ne configure
aucun ordre de tests : elle prépare les futures comparaisons.

Le [contrat et les limites](docs/data-features/policy.md) expliquent le cutoff,
les inconnues, la capture logique des sources et le stockage. Le
[guide du runner](docs/data-collection/runner.md) donne la commande avec option.
Les anciennes captures restent sans décision reconstruite a posteriori.

Résultat de l'étape du 31 octobre : la quatrième exécution a reçu **deux XML et
huit exécutions de méthodes sans échec**, avec un journal préexécution contenant
trois résultats historiques par classe. Le registre totalise quatre runs,
huit observations et 32 exécutions des mêmes huit méthodes. Un problème
d'allocation Java a été résolu par une option de mémoire enfant facultative,
sans modifier Java global ni le POM. Le [rapport et les vérifications](docs/data-features/2026-10-31/report.md)
détaillent ce résultat, le rejeu des anciennes captures et la validation.
La suite complète à cette date passe **244 tests Python** ; les huit méthodes Java
de cette nouvelle capture ont également été exécutées sans échec.

Un audit rétrospectif séparé peut lire la copie figée des trois premiers runs :

```powershell
.\.venv\Scripts\python.exe ml\scripts\prospective_features.py --database data\processed\prospective-snapshot-2026-10-31.sqlite --expected-sha256 33ce185a8f7f99eb402bf5d6abe0484426ed3b6c734288c9fe1f8f555bf54ec9 --output data\processed\features\my-new-replay.json
```

La sortie doit être nouvelle. Ce mode ne modifie pas la base, ne crée aucune
décision et marque la population comme reçue après les anciens tests.

## Changements Git et premières comparaisons

`ml/scripts/comparison_plan.py` ajoute les différences entre le premier parent
exact et le commit cible. Avec `--record-decision --change-base SHA_COMPLET`,
le runner enregistre aussi cinq ordres : déclaré, aléatoire reproductible,
échecs passés d'abord, durées historiques courtes d'abord et proximité des noms
avec les fichiers Java modifiés. Les décisions sont terminées avant Maven.

Le [protocole du 1er novembre](docs/data-comparisons/2026-11-01/protocol.md)
fixe cinq classes et trois versions antérieures consécutives, dans un nouveau
clone. L'ancien clone et les anciennes données sont préservés. Résultat :
**15 XML, 15 observations et 44 exécutions de méthodes supplémentaires**.
Les trois lancements rapportent respectivement 2, 1 et 2 erreurs de délai
JUnit de 5 secondes dans DirectRequestTest. Leur cause reste à déterminer.

`ml/scripts/evaluate_comparisons.py` lit une base figée, vérifie population,
empreintes et chronologie puis simule uniquement les ordres déjà enregistrés.
Au deuxième et troisième lancement, la règle des échecs passés place la classe
en erreur première, contre quatrième dans la liste déclarée. Ces rangs
réutilisent les issues observées ; aucun de ces ordres n'a été imposé à Surefire
dans le lot du 1er novembre.
Ils ne constituent ni un gain de temps mesuré ni une preuve de généralisation.

Le [bilan expliqué](docs/data-comparisons/2026-11-01/report.md), le
[guide des commandes et règles](docs/data-comparisons/README.md), le
[contrôle indépendant](docs/data-comparisons/2026-11-01/verification.json) et le
[recoupement des 23 XML](docs/data-comparisons/2026-11-01/xml-verification.json)
conservent les résultats et leurs limites. Au 1er novembre, le registre totalise
7 runs, 23 observations, 76 exécutions de méthodes et 4 décisions préexécution.
La copie figée du lot est
`data/processed/prospective-snapshot-comparisons-2026-11-01.sqlite`.
Validation finale au 1er novembre : **295 tests Python réussis**, soit 51
nouveaux cas pour les plans, l'évaluateur et l'intégration. Les cinq erreurs
Java observées appartiennent aux tests étudiés et restent dans les données.

## Répétitions et diagnostic des délais

Le [lot du 2 novembre](docs/data-diagnostics/2026-11-02/report.md) conserve le
commit 43ee962 et les mêmes cinq classes. Trois répétitions de référence ont
rapporté respectivement **1, 0 et 0 erreur**, sans changer le code ni le délai
JUnit de 5 secondes. La même méthode varie donc d'issue dans ces conditions.
Un contrôle où DirectRequestTest passe réellement en dernier rapporte environ
0,40 seconde pour sa première méthode, contre 4,8 secondes dans les références
réussies. Ce petit lot soutient une sensibilité au contexte de démarrage,
sans établir une cause précise ni un gain TestRank.

Le runner propose `--full-test-stacktraces` et `--surefire-run-order`. Un ordre
Surefire explicite est incompatible avec `--record-decision` ; le simulateur
exclut aussi ces contrôles. `ml/scripts/audit_timeout_repeats.py` vérifie les
archives XML et distingue baseline, traces complètes et contrôle d'ordre.
Le [guide](docs/data-diagnostics/README.md) donne les commandes et limites.

Ces cinq captures et leurs **25 XML / 75 exécutions de méthodes** sont dans
un registre de diagnostic séparé sous
`data/processed/timeout-diagnostics/2026-11-02/registry.sqlite`.
Au 2 novembre, le registre principal reste à sept captures ; les résultats antérieurs et
leurs simulations n'ont pas été réécrits. Aucun modèle n'est entraîné.
Validation finale au 2 novembre : **327 tests Python réussis**, dont 32 cas
supplémentaires pour les diagnostics et la séparation des contrôles d'ordre.

## Mesures détaillées et deuxième projet

Le [bilan du 4 novembre](docs/data-expansion/2026-11-04/report.md) explique deux
nouvelles étapes. Une sonde Java mesure le corps et des appels internes de
DirectRequestTest sur huit essais contrebalancés, au même commit : 40 XML et
120 exécutions de méthodes, tous sans erreur. La médiane du corps de sa première
méthode est 2,724 s quand la classe passe en premier, contre 0,170 s en dernier.
Ces diagnostics restent dans un registre séparé. La sonde peut préchauffer
la recherche du nom de machine ; la cause des anciens timeouts reste inconnue.
Le [guide des mesures](docs/data-profiling/README.md) décrit commandes et limites.

Sur jade4j, la première tentative a compilé puis s'est arrêtée dans la JVM
Surefire avant les tests, sans XML. Elle reste conservée avec résultat de classe
inconnu. La reprise préenregistrée utilise `--surefire-fork-count 0`, sans modifier
le POM : trois versions, neuf observations et 21 exécutions de méthodes réussies.
Ce mode change le contexte d'exécution et ne prouve aucun gain de vitesse.

Le [guide d'expansion](docs/data-expansion/README.md) décrit le nouvel inventaire
de qualification. Sur 35 lignes candidates, 24 ont les éléments de préparation
requis, réparties sur six groupes projet/commit. Les trois lignes attendues
sans XML restent sans label. Aucune partition ni modèle n'est créé ; les échecs
observés restent principalement les anciens timeouts LittleProxy.
Validation finale au 4 novembre : **378 tests Python réussis**, soit 51 nouveaux
cas, et recoupements indépendants des XML, décisions, ordres et empreintes.

## Collecte élargie du 8 novembre

Le [nouveau bilan](docs/data-expansion/2026-11-08/report.md) décrit cinq captures
jade4j avec 21 classes, contre trois auparavant. Résultat : **105 XML et
610 cas rapportés, dont 10 ignorés**, un échec d'assertion et aucune erreur de
méthode dans ce nouveau lot. Les cinq populations sont complètes ; le lancement
Maven en erreur a été conservé avec ses rapports, conformément au protocole.

L'[analyse de l'échec](docs/data-expansion/2026-11-08/failure-analysis.md) montre
un scénario négatif recevant un répertoire existant au commit 12a7ee7. Le commit
suivant corrige uniquement l'entrée du test. Les trois classes du petit pilote
ne couvraient pas ce cas. La copie d'exécution sans espace est sous
`C:/testrank-workspaces/2026-11-08/jade4j` ; les preuves restent dans data/processed.

La qualification du lot du 8 novembre prépare 129 lignes sur 140, avec huit groupes
projet/commit disposant des éléments requis. Ce n'est pas un jeu d'entraînement
validé. **47 tests ciblés réussis** et une
[vérification indépendante](docs/data-expansion/2026-11-08/verification.json)
recoupant les 137 XML, les historiques 0→1→2→3→4, les anciennes lignes et les
groupes. Le code métier du pipeline était inchangé ; ce lot précédait la
validation complète du découpage décrite ci-dessous.

## Préparation du découpage temporel

`ml/scripts/prepare_temporal_split.py` refait la qualification d'une base figée,
rapproche les historiques contributifs et garde chaque projet/commit dans un
seul ensemble à travers les clones. Les intervalles des répétitions jade4j
du 4 au 8 novembre se chevauchent : ils forment un même bloc temporel avec les
deux autres versions. Les quatre blocs obtenus sont répartis 2/1/1, sans
consulter les labels pour l'allocation.

Le résultat conserve **10 observations train, 5 validation, 114 test** et les
11 anciennes exclusions. Les variables autorisées sont séparées du résultat
courant ; les sources historiques diagnostiques identifiées, exclues ou
futures sont refusées. Le mode historique progressif conserve les décisions
d'origine, avec paramètres d'un futur modèle figés pendant l'évaluation.

Ce découpage est rétrospectif, non aveugle, avec LittleProxy dans train/validation
et jade4j dans test. `technical_split_valid=true` ne signifie donc pas que
`training_ready` est vrai. Le [rapport](docs/data-splits/2026-11-08/report.md),
le [guide des commandes](docs/data-splits/README.md) et la
[vérification indépendante](docs/data-splits/2026-11-08/verification.json)
conservent les règles, supports et limites. Aucun modèle n'est entraîné.
Validation finale : **410 tests réussis**, dont 32 nouveaux. Un premier passage
avait rencontré un incident intermittent dans l'ancien test Windows d'arrêt
de processus ; le cas isolé puis la reprise complète passent, avec les
[journaux et résultats conservés](docs/data-splits/2026-11-08/validation.json).

## Collecte alternée du 9 novembre

Le [nouveau rapport](docs/data-expansion/2026-11-09-balanced/report.md) décrit
cinq versions LittleProxy et cinq jade4j encore absentes du registre, exécutées
en alternance selon un protocole fixé avant leurs résultats. Les dix captures
sont complètes : **125 XML, 655 cas rapportés dont dix ignorés**, deux erreurs
de délai LittleProxy et deux échecs de comparaison jade4j dans une même classe.
Les [analyses des échecs](docs/data-expansion/2026-11-09-balanced/outcome-annotations.json)
restent séparées des labels et variables : lecteur d'attendus sensible à
l'encodage pour jade4j, causes initiales des timeouts non établies pour LittleProxy.

La règle de nouveau découpage était engagée avant les captures, puis liée au
SHA réel du snapshot après réception. Les 14 blocs donnent 8/2/4 et
**179/25/50 observations**, avec les deux projets partout. L'ancien
validation/test entre dans le train de cette nouvelle fenêtre rétrospective ;
les anciens fichiers sont conservés. Les périodes validation/test sont sans
échec observé : `training_ready=false`, aucun score de détection inventé.

**79 tests ciblés réussis** le 9 novembre ; code métier inchangé depuis la
suite complète de 410 tests du 8 novembre. La
[vérification indépendante](docs/data-expansion/2026-11-09-balanced/verification.json)
recoupe les 262 XML, les anciennes lignes, les sources et le nouveau split.

## Suite prévue

La prochaine évaluation du modèle nécessite des échecs observés dans une
campagne dont les versions et les règles sont fixées avant les résultats.
Un contrôle de la
sonde sans préchauffage du nom de machine et des références sans instrumentation
restent nécessaires pour le diagnostic. Les phases mesurées localisent des
coûts dans le lot actuel sans établir la cause des dépassements antérieurs.
Les conditions de
réutilisation, l'identité exécutée pour l'ancien dataset et la population
d'évaluation restent à confirmer.

## Licence

Le code de TestRank est distribué sous [licence MIT](LICENSE).
