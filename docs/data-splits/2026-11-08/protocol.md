# Politique du premier découpage temporel

Politique : `prospective-temporal-components-v1`.
Le [JSON figé](protocol.json) a été enregistré le **8 novembre 2026 à
11:46:17 UTC**, après la collecte et l'examen des résultats. Ce n'est pas un
protocole d'évaluation aveugle : les issues ont déjà été vues.

## Trois ensembles et leur rôle

- **Apprentissage / train** : exemples pour apprendre les paramètres d'un futur modèle.
- **Validation** : période suivante pour comparer les choix sans apprendre sur le test.
- **Test** : période suivante pour examiner le modèle une fois les choix fixés.

Cette étape prépare ces ensembles ; elle ne réalise aucun de ces apprentissages.
Le snapshot source est celui du lot élargi, SHA-256
`b7ed922f35c33829e863a899ba9a2632ab8fc03efb5f041b946eb281a3db1c44`.

## Règles fixées sans allocation d'après les labels

1. Refaire la qualification depuis la base figée. Conserver les exclusions et
   l'origine de chaque observation.
2. Regrouper par **projet + commit complet**, à travers tous les clones et runs.
   Le début est le plus ancien début réel ; la fin la dernière réception connue,
   en incluant aussi les membres inéligibles. Une fin inconnue exclut le groupe.
3. Fusionner les intervalles qui se chevauchent, transitivement. Une fin égale
   au début suivant est aussi fusionnée, car les résultats utilisés doivent être
   strictement antérieurs aux décisions suivantes.
4. Allouer les composantes par ordre temporel, avec une cible 60/20/20 en
   **nombre de composantes**. Train et validation utilisent l'arrondi inférieur
   avec minimum un ; on réserve au moins une composante au test et lui donne
   le reste. S'il faut réduire, train est réduit d'abord. Moins de trois
   composantes donne un manifeste sans partitions, avec un motif explicite.
5. Vérifier que la dernière réception train précède le premier début validation,
   puis que la dernière réception train+validation précède le premier début test.
6. Garder les variables préexécution enregistrées, avec une liste autorisée
   excluant tous les résultats du run courant.

Les deux dates de coupure résultent de ces règles ; elles ne sont pas choisies
pour distribuer les échecs entre ensembles. Les tailles réelles peuvent être
très différentes des pourcentages cibles, notamment quand des répétitions tardives
réunissent beaucoup de données dans une composante.

## Historique progressif, explicite

Les décisions existantes utilisent les résultats antérieurs reçus au moment
du lancement. Un run de test peut donc utiliser un résultat de test précédent,
déjà disponible, pour mettre à jour ses variables historiques. Cela n'autorise
pas l'entraînement des paramètres sur les réponses de test. Un futur modèle
doit rester figé pendant la période évaluée.

Cette étape vérifie les dates et l'inventaire des contributions, refuse les
diagnostics identifiés et les sources dans une partition future ou exclue.
Elle ne fabrique pas un régime d'historique gelé en réécrivant les anciennes
décisions. Les anciennes preuves supervisées sans marqueur diagnostique explicite
sont admises par une option déclarée du protocole et signalées comme telles.

## Limites et seuils de support

Le protocole fixe des planchers techniques : trois groupes train, deux groupes
validation/test, deux groupes positifs par ensemble et au moins une ligne négative.
Ce sont des contrôles minimaux de support, pas une preuve de puissance statistique.
Les nombres sont calculés **après** l'allocation, sans changer le découpage
lorsqu'un plancher échoue.

Le manifeste est une préparation rétrospective. Il indique toujours cette
restriction et n'autorise pas à annoncer une évaluation aveugle, un modèle
entraîné, une APFD ou un gain de CI. Le [rapport](report.md) expose les supports
effectifs, les changements de projet et les contrôles.
