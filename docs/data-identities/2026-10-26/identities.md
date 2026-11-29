# Correspondances statiques des classes — adamfisk@LittleProxy

Capture UTC : `2026-10-26T17:33:58.476458+00:00`.

15772 groupes et 15799 observations conservés ; 225/264 commits d'origine lisibles localement.

**Une correspondance de source ne certifie pas la classe exécutée par CI. Aucun label précédent n'est modifié.**

| Statut | Groupes | Observations |
|---|---:|---:|
| missing_original_commit | 4798 | 4801 |
| original_object_missing | 3301 | 3307 |
| source_match | 7672 | 7690 |
| unqualified_or_unsupported_name | 1 | 1 |

## Méthode

Le nom rapporté est comparé au package et à une déclaration de classe de premier niveau, après masquage des commentaires et chaînes. Le chemin seul et l'import d'une classe ne suffisent pas. Aucune annotation @Test locale n'est exigée, car les tests peuvent être hérités.

Seul le commit au rôle original_commit est inspecté. Tous les commits inclus restent dans les relations avec leur source ; aucun ne remplace un original absent et le HEAD archivé n'est pas utilisé comme solution de repli.

## POM aux commits inspectés

| Forme statique | Commits |
|---|---:|
| single_root_pom_no_declared_modules | 225 |

Cette forme ne résout ni les parents ni les profils/plugins du POM effectif et ne démontre pas un build reproductible.

## Noms courts

| Job | Nom | Statut | Commit original |
|---|---|---|---|
| 10132517 | proxy | missing_original_commit | absent |
| 10132624 | proxy | original_object_missing | 73f07bd06e6f3b4fb35aab539dc9ccc583c82504 |
| 10132828 | proxy | missing_original_commit | absent |
| 10134077 | proxy | original_object_missing | ce2a5136be8707b2cd21c57b5e4d76203febf81b |
| 10184649 | proxy | unqualified_or_unsupported_name | eb69bad6fee8ba5fc1a54b84e244bb558a0fa6c6 |
| 10492667 | proxy | missing_original_commit | absent |
| 5777519 | proxy | missing_original_commit | absent |

## Traçabilité et limites

Source normalisée SHA-256 : `9302e4e17c9f65e198ddaee5032dfa41955750c41619684624e312b50bbc1ab4`.

Résumé JSON SHA-256 : `c64aecbb9dae046abe15abe639bf9932b27acf93ab3bb0e108092f215905a3ce`.

Preuves détaillées locales : `data/processed/test-identities-2026-10-26.json` ; SHA-256 `90cc9d46df7442ecca6f74110fd6dd732bde20d0398562240f27ff1b52f662f9`.

[identities.json](identities.json) fournit les compteurs et référence le fichier de preuves exclu de Git. Celui-ci conserve chaque contrôle, les groupes et comptages, les rôles des commits, les chemins et identifiants des blobs Git, leurs SHA-256, les déclarations, leurs lignes et les limites d'analyse.

- Une correspondance statique ne prouve ni le checkout CI, ni la compilation, ni l'exécution de cette classe.
- original_commit est le rôle donné par les métadonnées ; les commits inclus ne sont pas des snapshots de remplacement.
- Recherche limitée aux types de premier niveau des fichiers suivis sous src/test/java ; sources générées, dépendances et autres racines restent à examiner.
- Classes imbriquées, noms paramétrés et syntaxe non prise en charge restent inconclusifs, sans transformation du nom rapporté.
- L'absence d'annotation locale ne rejette pas une classe : ses méthodes de tests peuvent être héritées.
- Le POM est lu statiquement ; parents, profils, plugins et POM effectif ne sont pas résolus et aucun build n'est lancé.
- Les labels candidats précédents ne sont pas modifiés ; aucune autorisation d'entraînement ni preuve de disponibilité temporelle n'est produite.
