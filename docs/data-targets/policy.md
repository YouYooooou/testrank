# Comprendre les cibles classe / job de TestRank

Politique : `class-job-conservative-v1`. Document du 26 octobre 2026.

Cette étape transforme les observations normalisées de LittleProxy en un
registre de labels candidats. Elle précise ce que les résultats permettent de
dire, tout en conservant les cas à examiner. Elle ne produit aucun modèle,
aucune prédiction et aucun jeu d'entraînement validé.

## Une observation, un groupe, un label

Une **observation** correspond à un enregistrement valide du CSV source : une
classe de tests rapportée dans un job CI, avec ses compteurs, sa durée et sa
position. Une classe peut apparaître plusieurs fois dans le même job.

Un **groupe** rassemble les observations du même triplet
`(projet, job, nom de test)`. La cible envisagée est donc une classe dans un
job, pas une méthode, un build entier ou un bug distinct. Plusieurs jobs peuvent
appartenir au même build.

Le champ `candidate_label` prend trois valeurs :

| Valeur | Signification |
|---|---|
| `1` | Au moins un échec ou une erreur est rapporté dans l'observation admissible : `failures > 0 or errors > 0`. |
| `0` | Aucun échec ni erreur n'est observé, avec des méthodes déclarées non ignorées. Cela ne démontre pas une réussite complète de la suite. |
| `NULL` | Aucun label automatique n'est proposé ; les observations et les motifs restent consultables. |

Le mot **candidat** est essentiel : un label proposé ne certifie ni l'identité
de la classe Java, ni la qualité de son historique, ni son admissibilité à
l'entraînement.

## Les règles v1

Un label est proposé seulement lorsque le groupe comporte une observation
unique, des méthodes déclarées non ignorées et un nom qualifié conforme à
l'heuristique ASCII.

1. **Toutes les répétitions demandent une révision.** Deux observations d'une
   même classe dans un job donnent un label `NULL`, même si leurs résultats
   concordent. Aucun résultat n'est choisi et aucun « OU des échecs » n'est
   appliqué. La règle porte sur la répétition, indépendamment de son label ;
   elle ne retire donc pas uniquement les cas aux résultats opposés.
2. **L'absence de méthodes non ignorées ne devient pas un label 0.** Le nombre
   `reported_non_skipped_count` vaut `count - skipped`. Si ce nombre est nul
   dans toutes les observations du groupe, le motif
   `no_non_skipped_methods_reported` est conservé. Les données validées ne
   permettent pas de valeur négative. Si un groupe répété mélange une
   observation entièrement ignorée et une autre non ignorée, il reste à
   réviser pour répétition, sans recevoir ce motif d'absence pour tout le groupe.
3. **Les noms restent à vérifier.** Un nom court comme `proxy` reçoit le motif
   `unqualified_name_requires_review`. Un nom hors de l'heuristique ASCII
   reçoit `atypical_name_requires_review`. Une classe Java valide peut avoir
   un nom Unicode ou appartenir au package par défaut : ces signalements
   demandent une révision et ne prouvent pas une erreur du dataset.
4. **Une durée nulle conserve le label candidat.** Elle reste signalée dans
   les observations. Elle limite les conclusions sur le temps économisé,
   sans effacer un résultat d'échec observé.

`count - skipped` est un compteur déclaré ; il ne prouve pas que le corps de
chaque méthode a réellement été exécuté. Une observation partiellement ignorée
peut recevoir un label candidat si des méthodes non ignorées sont rapportées,
avec cette limite d'interprétation.

## Résultat du pilote LittleProxy

Le [rapport de la reconstruction du 26 octobre](2026-10-26/targets.md) et son
[JSON](2026-10-26/targets.json) donnent les résultats suivants :

| Étape | Nombre |
|---|---:|
| Observations normalisées conservées | 15 799 |
| Groupes classe / job conservés | 15 772 |
| Labels candidats | 14 726 |
| Dont labels 0 | 14 539 |
| Dont labels 1 | 187 |
| Groupes à réviser, avec label `NULL` | 1 046 |

Les 27 groupes répétés représentent 54 observations. Les 15 799 observations
restent accessibles : le registre des groupes ne les fusionne pas en une
nouvelle observation.

Les motifs de révision ne sont pas exclusifs :

| Motif | Groupes concernés |
|---|---:|
| Aucune méthode non ignorée rapportée dans l'ensemble du groupe | 1 018 |
| Classe répétée dans le même job | 27 |
| Nom non qualifié | 7 |

Ces nombres ne s'additionnent pas pour obtenir 1 046 : un groupe peut avoir
plusieurs motifs. De même, les 1 025 observations entièrement ignorées et les
10 observations à nom court de la normalisation ne sont pas des compteurs
de groupes. Une observation et un groupe sont deux unités différentes.

## Deux dates pour deux questions différentes

### Quand le résultat pouvait-il être connu dans l'ancien historique CI ?

`historical_available_at` exige une fin de build explicite, avec fuseau,
cohérente avec son début et la capture. Les jobs frères observés dans la source
doivent être cohérents entre eux. Une fin manquante chez un de ces frères
empêche de certifier la disponibilité historique de leur build.

La fonction `available_history` prend le début CI stocké du job cible comme
instant de décision. Elle ne renvoie que des candidats du même projet,
appartenant à d'autres builds, dont la fin est **strictement antérieure** à
ce début. Une fin exactement égale est exclue. Aucun paramètre ne permet de
remplacer librement l'instant de décision.

Sur le pilote, aucune fin explicite utilisable n'est disponible :
**0 candidat historique**. Une durée, une date de commit ou la capture locale
ne sert jamais à inventer cette fin. Ce contrôle ne garantit pas que tous les
jobs possibles du build sont représentés dans le dataset.

### Quand notre pipeline a-t-il effectivement lu ce snapshot ?

`observed_available_at` décrit une autre preuve : le pipeline avait lu les
observations et calculé l'empreinte de leur source à cette capture locale.
Pour la reconstruction du 26 octobre, cette date est
`2026-10-26T17:07:10.586802+00:00`. Elle est datée par l'horloge locale UTC,
sans certification d'horodatage par un tiers.

La vue `future_history_seed` contient **10 211 candidats** avec contexte CI
utilisable : **10 039 labels 0 et 172 labels 1**. Ces données peuvent préparer
un historique pour de nouvelles décisions prises après capture. Elles ne
permettent pas de recréer les features de décisions de 2012–2016 à partir des
résultats connus aujourd'hui.

Il faudrait ensuite enregistrer un nouveau build, figer la décision et le
modèle avant ses résultats, puis collecter ceux-ci séparément. Il n'existe
encore aucun collecteur de cette évaluation future ni aucune prédiction
prospective enregistrée. La vue ne déclenche aucun entraînement ni export ML.

La capture antérieure du 24 octobre reste conservée séparément dans
[targets.md](targets.md) et [targets.json](targets.json). Sa date n'est pas
remplacée par celle du 26, et la nouvelle capture n'est pas antidatée.

## Tables et traçabilité

La source normalisée reste dans
`data/processed/test-executions.sqlite`. Ses tables `test_executions`,
`source_files` et `rejected_rows` conservent les observations, les fichiers
sources et les éventuels rejets. Les valeurs textuelles originales et les
compteurs numériques y restent disponibles. Les relations multiples vers les
commits restent dans sa table `job_commits`, avec leurs sources.

La nouvelle base contient :

| Table ou vue | Rôle |
|---|---|
| `jobs` | Identifiants de build, dates sources, dates contrôlées et état du contexte temporel. |
| `class_targets` | Un groupe classe / job, son nombre d'observations, son label candidat ou `NULL`, et ses deux dates de disponibilité. |
| `target_observations` | Tous les liens vers les observations normalisées, avec fichier CSV, SHA-256, numéro d'enregistrement et ligne physique de fin. |
| `target_reasons` | Motifs de politique et de temporalité, non exclusifs. |
| `provenance` | Rapport de construction, politique, source et empreintes. |
| `historical_candidates` | Candidats avec contexte et fin historique explicite utilisables ; l'API filtre ensuite par rapport au début de la cible. |
| `future_history_seed` | Candidats avec contexte et capture locale, pour préparer un usage prospectif distinct. |

Le numéro d'enregistrement CSV est distinct de la ligne physique de fin,
notamment pour les cellules contenant plusieurs lignes. Un `execution_id`
se lit dans la source normalisée identifiée par son empreinte ; ce n'est pas
un identifiant universel indépendant du snapshot.

Les chemins de cette exécution, relatifs à la racine du dépôt, sont :

- Source : `data/processed/test-executions.sqlite`.
- Nouvelle base : `data/processed/class-targets-2026-10-26.sqlite`.
- Manifeste externe : `data/processed/class-targets-2026-10-26.manifest.json`.
- Rapports : `docs/data-targets/2026-10-26/targets.md` et
  `docs/data-targets/2026-10-26/targets.json`.
- Construction : [ml/scripts/prepare_targets.py](../../ml/scripts/prepare_targets.py).
- Lecture et publication vérifiées : [ml/scripts/target_snapshot.py](../../ml/scripts/target_snapshot.py).

Le manifeste lie le fichier SQLite produit à son SHA-256 et à sa provenance.
La base et le manifeste sont remplacés séparément ; si une interruption laisse
une paire incohérente, l'API d'historique la refuse.

## Ce qui reste à établir avant d'entraîner

La conservation du registre rend les décisions vérifiables, mais n'annule pas
le biais des filtres. Il faut examiner la couverture des labels et des jobs,
les noms, les répétitions, les suites incomplètement observées et les conditions
de réutilisation des données. Le nom qualifié reste une heuristique, pas une
identité Java certifiée.

Les résultats du test courant, sa durée, ses compteurs et leurs indicateurs ne
deviennent pas automatiquement des features disponibles avant son exécution.
Un futur entraînement devra établir la disponibilité de chaque label et de
chaque feature avant sa propre date de coupure, puis définir une évaluation
adaptée. Les 14 726 labels candidats constituent une avancée de préparation ;
ils ne constituent pas 14 726 exemples déjà validés pour le ML.
