# Cibles candidates au niveau classe / job

Politique `class-job-conservative-v1` ; capture UTC `2026-10-26T17:07:10.586802+00:00`.

Projets : `adamfisk@LittleProxy`.

**15799 observations → 15772 couples**, tous conservés.

| Résultat | Couples |
|---|---:|
| Labels candidats | 14726 |
| Label 0 : sans échec observé | 14539 |
| Label 1 : échec observé | 187 |
| À réviser, label NULL | 1046 |
| Candidats avec fin explicite utilisable | 0 |
| Candidats avec contexte pour une collecte future | 10211 |

Un label est proposé seulement pour une observation unique, des méthodes non ignorées déclarées et un nom ASCII qualifié. Une durée nulle conserve le label. Ces règles ne certifient ni l'identité Java, ni la population d'évaluation.

## Couverture selon le label

| Label | Candidats | Avec contexte build/début | Avec fin explicite utilisable |
|---|---:|---:|---:|
| 0 | 14539 | 10039 | 0 |
| 1 | 187 | 172 | 0 |

## Motifs de révision et limites temporelles

Les motifs se chevauchent et ne s'additionnent pas en couples distincts.

| Motif | Couples concernés |
|---|---:|
| policy:no_non_skipped_methods_reported | 1018 |
| policy:repeated_class_requires_review | 27 |
| policy:unqualified_name_requires_review | 7 |
| temporal:missing_build | 4798 |
| temporal:missing_build_finish | 15772 |
| temporal:missing_build_start | 4798 |
| temporal:observed_build_finish_incomplete | 10974 |

## Deux dates, deux usages

historical_available_at exige une fin explicite cohérente pour tous les jobs du build observés dans cette source. available_history utilise le début stocké de la cible, exige une fin strictement antérieure et exclut le même build et les autres projets.

observed_available_at indique quand ce pipeline avait lu ces données dans cette capture. future_history_seed concerne seulement de nouvelles décisions après capture ; elle ne recrée pas les features des décisions de 2012–2016. Aucun nouvel essai prospectif n'est encore enregistré.

Aucun entraînement activé. Les trois garde-fous supplémentaires restent la vérification des identités, la population d'évaluation et les conditions de réutilisation.

## Traçabilité

Source normalisée SHA-256 : `9302e4e17c9f65e198ddaee5032dfa41955750c41619684624e312b50bbc1ab4`.

Base produite SHA-256 : `90a79381173609f13cf177434534427f413d493a5d4510e3288d4f293885095b`.

Chaque cible conserve tous ses liens aux observations et leurs empreintes de fichier et numéros d'enregistrement. Le manifeste externe est vérifié par l'API d'historique. Les deux fichiers sont remplacés séparément : une paire incohérente est refusée.

- Les labels sont candidats : les noms qualifiés sont une heuristique, pas une identité Java vérifiée.
- Un label 0 signifie sans échec observé sur des méthodes déclarées non ignorées, pas une réussite complète démontrée.
- Toutes les répétitions restent à réviser, quel que soit leur résultat ; aucun label ni durée n'est agrégé.
- Ces filtres peuvent modifier la population étudiée ; la conservation du registre ne supprime pas le biais de sélection.
- La couverture des fins de build ne porte que sur les jobs présents dans cette source, pas sur tous les jobs Travis possibles.
- La capture est datée par l'horloge locale UTC et liée aux empreintes ; ce n'est pas un horodatage tiers certifié.
- future_history_seed concerne uniquement de nouvelles décisions après capture ; ce n'est pas un jeu d'entraînement historique.
- Aucune durée, aucun résultat ni motif du test courant n'est automatiquement une feature avant exécution.
