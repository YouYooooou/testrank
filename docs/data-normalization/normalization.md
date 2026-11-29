# Normalisation des observations de tests

Exécution UTC : `2026-10-24T17:42:42.734940+00:00`. Base locale : `test-executions.sqlite`.

**15799 lignes sources**, **15799 observations conservées**, **0 lignes invalides mises à part**.

## Ce qui a été construit

Chaque observation valide conserve ses valeurs numériques, les huit valeurs textuelles de référence, toutes les cellules sources en JSON, le fichier, son empreinte SHA-256, le numéro d'enregistrement et la ligne physique de fin. Les lignes invalides restent dans rejected_rows avec leur motif.

| Table ou vue | Rôle |
|---|---|
| source_files | Identité et empreinte des CSV |
| test_executions | Une observation par enregistrement valide, même si classe ou ligne répétée |
| rejected_rows | Valeurs et motifs des enregistrements invalides |
| execution_flags | Indicateurs de qualité, tous les membres des groupes sont signalés |
| jobs | Relations build et dates au niveau build, sans inventer les manquantes |
| job_commits | Relations multiples vers les commits, avec leurs sources |
| job_issues | Correspondances absentes ou contradictoires, motifs de la source CI |
| execution_context | Une observation avec son contexte, sans joindre les commits multiples |
| provenance | Version du schéma et rapport de construction |

## Résultats

| Projet | Lignes sources | Conservées | Invalides | Jobs | Observations avec échec | Couples répétés | Labels opposés | Jobs avec build | Fin explicite |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| adamfisk@LittleProxy | 15799 | 15799 | 0 | 581 | 187 | 27 | 0 | 431 | 0 |

## Indicateurs des observations

| Indicateur | Observations concernées |
|---|---:|
| all_methods_skipped | 1025 |
| duration_zero | 806 |
| name_unqualified | 10 |
| repeated_class | 54 |

Les indicateurs se chevauchent. Une durée nulle n'efface pas le résultat observé. no_non_skipped_methods_reported distingue les compteurs sans méthode non ignorée d'un résultat sans échec sur des méthodes déclarées non ignorées.

## Validation et limites

Les contrôles de construction vérifient la conservation du nombre d'enregistrements, la cardinalité de la vue de contexte, les clés étrangères et l'intégrité SQLite. Une base provisoire n'est publiée qu'après ces contrôles ; une erreur préserve la base précédente.

Les répétitions ne deviennent pas automatiquement une seule classe à classer. La granularité et les règles de normalisation des cibles ML restent à établir. Aucune table d'entraînement ni prédiction n'est produite.

- Une ligne valide représente une observation ; aucune répétition n'est fusionnée ou supprimée.
- L'identité traçable est empreinte du CSV + numéro d'enregistrement ; source_line_end est la fin physique, pas le numéro d'enregistrement.
- Les valeurs textuelles sont conservées en JSON ; les types numériques servent aux contrôles et requêtes.
- Les indicateurs peuvent se chevaucher : leurs compteurs ne s'additionnent pas en un nombre de lignes distinctes.
- count - skipped est un nombre déclaré de méthodes non ignorées, pas une preuve d'exécution de leurs corps.
- Un label sans échec, une observation entièrement ignorée et une réussite démontrée ne sont pas assimilés.
- Les indicateurs de nom sont heuristiques ; les résultats opposés ne prouvent pas une instabilité.
- Les valeurs duration, failures, errors, skipped et les indicateurs dérivés des résultats courants ne sont pas des features disponibles avant exécution.
- Les dates copiées sont au niveau build ; aucune date manquante n'est inventée et aucun historique temporel n'est certifié.
- Les relations job/commit restent séparées ; une jointure n:m ne doit pas multiplier les observations dans les statistiques.
- metadata_present signale une ligne dans la base CI, qui inventorie aussi les jobs sans correspondance build ; utiliser jobs_with_build pour la couverture.
- Les bases source et destination doivent rester statiques et fermées aux écritures concurrentes ; les journaux SQLite présents sont refusés.

## Exemple conservé sans fusion

Les lignes suivantes concernent le premier couple répété rencontré. Les enregistrements CSV et les lignes physiques sont distingués.

| Enregistrement CSV | Ligne physique de fin | Job | Classe | Position | Durée, s | Méthodes déclarées | Échecs | Erreurs | Ignorées |
|---:|---:|---|---|---:|---:|---:|---:|---:|---:|
| 3090 | 3091 | 6029914 | org.littleshoot.proxy.RegexHttpRequestFilterTest | 0 | 0.608 | 8 | 0 | 0 | 0 |
| 3107 | 3108 | 6029914 | org.littleshoot.proxy.RegexHttpRequestFilterTest | 17 | 0.047 | 8 | 0 | 0 | 0 |

La vérification séparée des sources publiques de dates de fin est décrite dans [le rapport d'échantillonnage](ci-end-probe.md).
