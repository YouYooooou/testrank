# Bilan vérifié du pilote LittleProxy

Date : 24/10/2026. Ce bilan porte sur la normalisation de LittleProxy uniquement.

## Résultat réel

| Mesure | Valeur |
|---|---:|
| Lignes du CSV | 15 799 |
| Observations conservées dans test_executions | 15 799 |
| Lignes invalides mises à part | 0 |
| Jobs | 581 |
| Jobs avec build renseigné, hors conflits | 431 |
| Builds distincts correspondants | 271 |
| Observations avec échec enregistré | 187 |
| Couples de classe répétés | 27 |
| Observations de ces couples | 54 |
| Couples à labels opposés | 0 |
| Observations entièrement ignorées | 1 025 |
| Durées nulles | 806 |
| Noms courts signalés | 10 |
| Observations distinctes avec au moins un indicateur | 1 452 |
| Relations job/commit, sources comprises | 1 537 |
| Couples distincts (job, commit), sources confondues | 652 |
| Jobs avec date de fin de build explicite | 0 |

La base locale `data/processed/test-executions.sqlite` occupe 12 128 256 octets
pour cette exécution. Elle est exclue de Git. Les comptes d'indicateurs se
chevauchent : leur somme n'est pas le nombre d'observations concernées.

## Difficultés et décisions

### Une classe peut apparaître plusieurs fois dans un job

Une clé unique `(job, classe)` aurait supprimé ou empêché d'importer les
27 occurrences supplémentaires du pilote. L'identité utilisée est donc le
fichier versionné par son empreinte et le numéro d'enregistrement CSV.

Par exemple, les lignes physiques 3091 et 3108 décrivent
`org.littleshoot.proxy.RegexHttpRequestFilterTest` dans le job `6029914`, aux
positions 0 et 17. Les deux observations restent présentes, sans agréger leurs
durées ni choisir un résultat arbitraire.

### Un résultat sans échec ne prouve pas une exécution réussie

Les 1 025 observations entièrement ignorées gardent leurs compteurs et leur
label d'échec observé égal à zéro. Leur statut devient
`no_non_skipped_methods_reported`, distinct de `no_failure_observed` sur des
méthodes déclarées non ignorées. Aucun de ces états n'est une preuve de
l'exécution effective de tous les corps de méthodes.

### Les jointures peuvent multiplier les observations

Une jointure gauche directe entre `test_executions` et toutes les relations
`job_commits` produit **42 871 lignes** au lieu de 15 799. Certains jobs ont
plusieurs commits et plusieurs provenances pour une même relation.

Les relations sont donc conservées séparément. La vue `execution_context`
relie seulement une observation à son job et sa source : elle conserve
exactement **15 799 lignes**. Les 1 537 relations ne sont pas présentées comme
1 537 commits distincts.

### Les conversions ne doivent pas effacer les valeurs sources

Les durées numériques servent aux requêtes, tandis que le texte d'origine est
également conservé. `0.60` et `0.600` peuvent ainsi être distingués dans un audit.
Le numéro d'enregistrement est distinct de la ligne physique de fin pour
prendre en charge les cellules CSV multilignes.

### Un remplacement SQLite demande des précautions

La base se construit dans un fichier provisoire. Les contrôles d'intégrité et
de cardinalité passent avant sa publication. Les connexions sont explicitement
fermées avant remplacement sous Windows. Les journaux SQLite source et
destination sont refusés ; une destination modifiée pendant la construction
n'est pas remplacée. Les erreurs de fichier ou d'import préservent une base
antérieure.

### Les fins de CI ne sont pas retrouvées dans le sondage

Trois builds ont été choisis parmi les 271 builds documentés : ancien, médian
et récent. Sur ces trois identifiants, les API publiques `.org` et `.com` ont
répondu HTTP 404 en V3 et dans le format historique V2.1, soit 12 réponses.

Les difficultés initiales d'accès de l'outil web et du réseau restreint ont
été distinguées des vraies réponses HTTP obtenues ensuite. Aucune identité
build/dépôt ni date de fin n'a pu être validée. Ce résultat ne prouve pas que
toutes les archives sont indisponibles ; la réponse V3 `.com` indique notamment
une ambiguïté entre absence du build et droits insuffisants.

Les détails, URL, versions et horaires figurent dans le
[rapport du sondage](ci-end-probe.md). Aucune fin n'a été déduite de la durée,
aucune date n'a été importée et la base CI source reste inchangée.

## Vérifications effectuées

- 96 tests automatisés réussis, dont 19 portant sur la normalisation.
- Comparaison des 15 799 valeurs sources avec les cellules JSON conservées,
  ainsi que des identifiants, noms, positions, durées et labels normalisés.
- Comptages cohérents avec l'audit précédent ; indicateurs attendus retrouvés.
- Empreintes SHA-256 du CSV et de la base CI identiques à celles de l'audit.
- `PRAGMA integrity_check` : `ok` ; `PRAGMA foreign_key_check` : aucun résultat.
- Cardinalité de `execution_context` identique au nombre d'observations.
- Rapport sauvegardé dans `provenance` identique au JSON exporté.

## Ce que cette étape permet

Les observations peuvent maintenant être interrogées dans un format commun et
retrouvées dans les sources. Les cas ambigus restent visibles, sans être
considérés automatiquement comme des erreurs à éliminer.

La préparation d'un jeu d'apprentissage demande encore la vérification des
identités Java et des commits, les règles de traitement des répétitions et des
méthodes ignorées, les conditions de réutilisation et la disponibilité temporelle
des résultats. Les indicateurs du résultat courant ne sont pas des features
disponibles avant l'exécution. Aucun modèle n'est entraîné par cette étape.

