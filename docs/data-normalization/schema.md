# Contrat de normalisation des observations

Version du schéma : 1. Premier périmètre exécuté : LittleProxy, le 24/10/2026.

## Unité et identité

Une ligne de `test_executions` est un enregistrement CSV valide représentant
une observation de classe dans un job. Ce n'est pas une classe distincte, ni un
bug, ni nécessairement une exécution unique du corps de chaque méthode déclarée.
Plusieurs observations d'une même classe dans un job restent séparées.

L'identité traçable est **empreinte SHA-256 du fichier + record_number**.
`record_number` commence à 1 après l'en-tête. `source_line_end` est la ligne
physique de fin lue par le parseur : un enregistrement CSV avec une cellule
multiligne peut occuper plusieurs lignes physiques. `execution_id` est une clé
locale de la base ; il ne remplace pas cette identité de source.

## Valeurs conservées et conversions

| Champs | Règle |
|---|---|
| project, job_id | Projet exact du dossier ; identifiant du job stocké comme chaîne décimale canonique |
| test_name | Nom dépouillé des espaces externes ; l'original reste dans raw_values_json |
| position | Entier non négatif issu de index ; pas un timestamp |
| duration_seconds | Nombre flottant fini non négatif ; texte original également conservé |
| method_count, failures, errors, skipped | Entiers non négatifs ; leur cohérence reprend le validateur de l'inspection |
| reported_non_skipped_count | method_count - skipped, dérivé des compteurs déclarés |
| failed_observed | 1 si failures > 0 ou errors > 0 ; 0 sinon |
| raw_values_json | Liste JSON des couples colonne/valeur, y compris cellules manquantes et colonnes excédentaires pour les rejets |
| raw_signature | Les huit valeurs textuelles obligatoires dans un ordre fixe, sans convertir 0.60 en 0.600 |

Les entiers dépassant la capacité signée 64 bits de SQLite sont mis à part avec
`integer_out_of_sqlite_range`. Ils ne sont ni tronqués ni arrondis. Aucun cas
de ce type n'est observé sur LittleProxy ; les tests couvrent cette limite.

Les enregistrements invalides vont dans `rejected_rows`, avec leur source,
numéro, ligne de fin, valeurs et motif. Le fichier original reste inchangé.
L'absence de colonnes obligatoires ou les en-têtes dupliqués provoquent une
erreur de fichier et préservent une ancienne base normalisée.

## États observés

| observation_status | Condition |
|---|---|
| no_non_skipped_methods_reported | count - skipped = 0, y compris count = 0 |
| failure_observed | Une méthode non ignorée est déclarée et failures > 0 ou errors > 0 |
| no_failure_observed | Des méthodes non ignorées sont déclarées, sans échec enregistré |

Ces états ne sont pas les statuts `passed`/`failed` de CI. Un nombre déclaré de
méthodes non ignorées ne prouve pas que tous leurs corps ont été exécutés.
Une préparation de test en erreur peut aussi produire un résultat.

## Indicateurs de qualité

| Code | Règle |
|---|---|
| duration_zero | Durée enregistrée égale à zéro, sans imputation |
| no_methods_reported | count = 0 |
| all_methods_skipped | count > 0 et skipped = count |
| name_atypical | Nom hors de l'heuristique ASCII de forme Java utilisée dans l'audit |
| name_unqualified | Nom de forme compatible mais sans point ; une classe du package par défaut peut être valide |
| repeated_class | Plusieurs observations pour le même projet, job et nom de classe |
| opposing_observed_labels | Ce groupe contient au moins un échec et une observation sans échec |
| position_repeated | Plusieurs observations pour le même projet, job et index |
| position_collision | Plusieurs classes différentes dans ce groupe de position |
| exact_text_copy | Plusieurs observations avec les mêmes huit valeurs textuelles obligatoires |

Tous les membres d'un groupe sont signalés ; le programme ne choisit pas une
ligne à garder. Deux copies identiques produisent deux indicateurs et une seule
copie excédentaire dans le rapport. Les indicateurs se chevauchent et ne prouvent
pas à eux seuls une erreur de données ou une instabilité de test.

## Relations et dates

`jobs` a pour clé `(project, job_id)`. Les dates copiées sont nommées
`build_started_at` et `build_finished_at` pour conserver leur niveau build.
`NULL` signifie absent ; aucune fin n'est déduite de la durée ou d'une date Git.
Les contradictions et correspondances absentes restent dans `job_issues`.

`metadata_present = 1` signifie qu'une ligne existe dans la base CI locale,
qui inventorie aussi des jobs sans build retrouvé. La couverture exploitable
est comptée séparément par `jobs_with_build`, hors conflits.

Les relations `job_commits` sont multiples, avec leurs sources. Le nombre de
relations n'est pas un nombre de commits distincts. Elles ne sont pas jointes
dans `execution_context` : cette vue conserve exactement une ligne par
observation, avec son contexte de job et de fichier.

## Protection et reproductibilité

La source CI est ouverte en lecture seule avec une transaction de lecture.
Les journaux SQLite source et destination (`-wal`, `-shm`, `-journal`) sont
refusés ; les bases doivent rester statiques pendant l'opération. Un changement
de la destination pendant la construction bloque son remplacement.

La nouvelle base est construite dans un fichier provisoire. Les connexions
sont explicitement fermées avant remplacement, notamment sous Windows. Les
contrôles vérifient l'intégrité SQLite, les clés étrangères, l'équilibre
sources = observations + rejets et la cardinalité de la vue. Les empreintes des
sources et le rapport de construction sont conservés dans `provenance`.

Ce mécanisme ne remplace pas encore DVC ou une version Git publiée. La base
locale est exclue de Git ; seuls les scripts, contrats et rapports sont suivis.

## Limite ML

Cette base ne fournit aucune sélection de lignes approuvée pour l'apprentissage.
Les durées, résultats et indicateurs dérivés du résultat courant ne deviennent
pas des features disponibles avant exécution. L'identité Java des noms, les
répétitions, les échantillons absents et les conditions de réutilisation restent
à traiter. Sans dates de fin explicites fiables, aucun historique disponible
avant chaque prédiction n'est certifié.

