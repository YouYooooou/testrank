# Cibles candidates au niveau classe / job

Politique `class-job-conservative-v1` ; capture UTC `2026-10-24T18:07:30.049848+00:00`.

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

Un label est attribué seulement à un couple sans répétition, avec méthode non ignorée déclarée et nom Java qualifié selon notre heuristique. Une durée nulle ne supprime pas le label.

## Couverture selon le label

| Label | Candidats | Avec contexte build/début | Avec fin explicite utilisable |
|---|---:|---:|---:|
| 0 | 14539 | 10039 | 0 |
| 1 | 187 | 172 | 0 |

## Motifs de révision et limites temporelles

Les motifs se chevauchent : leurs nombres ne s'additionnent pas en couples distincts.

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

historical_available_at exige une fin de build explicite et cohérente. available_history utilise uniquement le début stocké du job cible, exige une fin strictement antérieure et exclut le même build et les autres projets.

observed_available_at signifie que le pipeline disposait des observations à la fin de cette capture locale. La vue future_history_seed peut préparer de nouvelles décisions après cette date. Elle ne permet pas de reconstituer les features de décisions de 2012–2016 à partir de ce qui est connu aujourd'hui.

Aucun entraînement n'est activé. Aucun nouveau build futur ni aucune prédiction prospective ne sont encore collectés.

## Traçabilité

Empreinte de la source normalisée : `9302e4e17c9f65e198ddaee5032dfa41955750c41619684624e312b50bbc1ab4`.

Empreinte de la base produite : `ced2f3e0be422ff200ce16f2e8c74f112bcded24585c2bfeed2091be1981bdf7`.

Chaque couple renvoie vers toutes ses observations, leur fichier CSV, son empreinte et ses numéros d'enregistrement et de ligne physique. La source normalisée est lue sans modification. Un manifeste externe lie la base produite à son empreinte ; l'API d'historique refuse une base modifiée. Les deux fichiers sont remplacés séparément : en cas d'interruption entre eux, la lecture refuse la paire incohérente.

- Les labels sont candidats : les noms qualifiés sont une heuristique, pas une identité Java vérifiée.
- Un label 0 signifie sans échec observé sur des méthodes déclarées non ignorées, pas une réussite complète démontrée.
- Toutes les répétitions restent à réviser, quel que soit leur résultat ; aucun label ni durée n'est agrégé.
- Ces filtres peuvent modifier la population étudiée ; la conservation du registre ne supprime pas le biais de sélection.
- La couverture des fins de build ne porte que sur les jobs présents dans cette source, pas sur tous les jobs Travis possibles.
- La capture est datée par l'horloge locale UTC et liée aux empreintes ; ce n'est pas un horodatage tiers certifié.
- future_history_seed concerne uniquement de nouvelles décisions après capture ; ce n'est pas un jeu d'entraînement historique.
- Aucune durée, aucun résultat ni motif du test courant n'est automatiquement une feature avant exécution.
