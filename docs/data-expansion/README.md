# Expansion de la collecte prospective

Le suivi du 12 novembre reproduit un échec LittleProxy mesurable par les cinq
règles de classement et un échec de test jade4j confirmé directement avec JUnit.
[Rapport du suivi ciblé](2026-11-12-followup/report.md)

La [collecte alternée du 9 novembre](2026-11-09-balanced/report.md) apporte dix
groupes projet/commit, 125 XML et 655 cas rapportés dont dix ignorés. À la fin de
ce lot, le registre comptait 26 tentatives, 262 observations et 1 362 cas rapportés. La qualification
prépare 254 lignes sur 265 ; le nouveau découpage donne 179/25/50 observations,
avec les deux projets dans chaque ensemble, mais aucun échec en validation/test.
Les anciens snapshots et splits restent inchangés.

Pour rejouer cette qualification avec une nouvelle sortie :

```powershell
.\.venv\Scripts\python.exe ml\scripts\qualify_prospective.py --database data\processed\expansion\2026-11-09-balanced\prospective-snapshot-balanced-2026-11-09.sqlite --expected-sha256 e67b0f8ca33a4daf7393395eb97f19d9a35458db11d9ab75aad967ca47d156cc --output data\processed\my-nov9-qualification-replay.json
```

Le protocole fixe l'alternance, les populations et la règle de découpage avant
les issues. Le SHA du snapshot est lié après collecte avec la date réelle de
finalisation. Les [preuves](2026-11-09-balanced/verification.json) et
[contrôles finaux](2026-11-09-balanced/validation.json) conservent les recoupements.
Les paragraphes ci-dessous décrivent les versions antérieures de la préparation.

Les données du lot du 8 novembre alimentaient une
[préparation du découpage temporel](../data-splits/2026-11-08/report.md) :
10 observations d'apprentissage, 5 de validation et 114 de test, sans séparer
les répétitions de versions. C'est une préparation rétrospective, avec un
support encore insuffisant pour entraîner ou annoncer une performance.

La [collecte élargie du 8 novembre](2026-11-08/report.md) ajoute cinq captures
sur 21 classes jade4j, avec 105 XML, 610 cas rapportés dont 10 ignorés, et un
[échec de scénario de test analysé](2026-11-08/failure-analysis.md).
Au terme de ce lot, le registre principal totalisait 16 tentatives, 137 observations et 707 cas
rapportés. Les [preuves indépendantes](2026-11-08/verification.json) et les
[contrôles finaux](2026-11-08/validation.json) conservent les recoupements.

Pour rejouer la qualification de cette nouvelle copie figée, en lecture seule
et avec un nouveau chemin de sortie :

```powershell
.\.venv\Scripts\python.exe ml\scripts\qualify_prospective.py --database data\processed\expansion\2026-11-08\prospective-snapshot-expanded-2026-11-08.sqlite --expected-sha256 b7ed922f35c33829e863a899ba9a2632ab8fc03efb5f041b946eb281a3db1c44 --output data\processed\my-nov8-qualification-replay.json
```

Ce snapshot prépare 129 lignes sur 140, réparties sur huit groupes admissibles,
avec `training_ready=false`. Les paragraphes et commandes suivants conservent
le contexte de la capture précédente du 4 novembre.

Le [bilan expliqué du 4 novembre](2026-11-04/report.md) réunit le diagnostic
LittleProxy et le premier lot jade4j. La [revue des sources](2026-11-04/source-review.md)
précède les exécutions. Le [plan initial](2026-11-04/protocol.md) est conservé ;
la [reprise séparée](2026-11-04/retry-protocol.md) décrit le changement de contexte.

## Capture jade4j

La première tentative s'est arrêtée sans XML dans la JVM Surefire séparée.
Elle reste enregistrée sans résultat de classe. La reprise utilise l'option
`--surefire-fork-count 0`, qui ajoute `-DforkCount=0` à Maven. Le runner accepte
uniquement 0 ou 1 ; sans option, il conserve sa commande antérieure.
Le choix est conservé dans les métadonnées et la provenance.

Cette option ne modifie ni le POM ni le plugin Surefire. Elle change le contexte
des tests en les exécutant dans la JVM Maven ; aucune équivalence avec un ancien
job Travis ni amélioration de vitesse n'est déduite de la reprise.
Le script local `tmp/nov4/run_jade_retry.py` a orchestré les trois captures
préenregistrées ; leurs commandes, versions et décisions sont archivées sous
`data/processed/expansion/2026-11-04-retry/`.

## Rejouer la qualification

Depuis la racine du dépôt :

```powershell
.\.venv\Scripts\python.exe ml\scripts\qualify_prospective.py --database data\processed\expansion\2026-11-04-retry\prospective-snapshot-expansion-2026-11-04.sqlite --expected-sha256 a719f48aa42536846ef6d3a0bba1f20000db54316ba9e0662190261948938c1d --output data\processed\my-new-qualification.json
```

La sortie doit être nouvelle. Le script ne modifie pas la base. Il contrôle les
décisions et leurs empreintes, la chronologie avant processus, les variables
historiques recalculées et la population commune du plan de changement.
Il expose séparément label, exclusions, variables et contexte d'exécution.
Les répétitions ou classes entièrement ignorées restent sans label automatique.

Le résultat du 4 novembre prépare 24 lignes sur 35, avec 6 groupes admissibles ; il
conserve aussi toutes les lignes exclues. Les 3 lignes attendues du run sans
XML n'ont pas de label. Ce n'est pas encore un jeu d'entraînement validé :
`training_ready=false`, aucune partition ni modèle créé.

Les groupes rassemblent tous les runs et clones d'un même projet/commit.
Un futur découpage devra garder le groupe entier dans une seule partition
et vérifier que chaque label d'entraînement était reçu avant les décisions
évaluées. Le contexte `forkCount=0` doit être pris en compte. Les labels
d'erreur ne constituent pas un inventaire de défauts logiciels distincts.

Les groupes du JSON sont triés par projet/SHA, **pas chronologiquement**.
Le qualificateur n'ouvre pas les archives XML ; leur vérification indépendante
est conservée dans le rapport. Le calcul historique partagé filtre projet,
dépôt et date de réception, mais ne filtre pas lui-même la provenance diagnostique.
L'isolation des registres et clones est donc importante : avant d'importer
des diagnostics dans un même historique, il faudra renforcer cette politique.
Les données actuelles respectent cette séparation.

## Rejouer les comparaisons enregistrées

```powershell
.\.venv\Scripts\python.exe ml\scripts\evaluate_comparisons.py --database data\processed\expansion\2026-11-04-retry\prospective-snapshot-expansion-2026-11-04.sqlite --expected-sha256 a719f48aa42536846ef6d3a0bba1f20000db54316ba9e0662190261948938c1d --output data\processed\my-new-expansion-comparisons.json
```

Le simulateur n'évalue que les ordres enregistrés avant les tests. Les essais
instrumentés ou avec ordre Surefire explicite sont exclus. Les trois reprises
jade4j n'ont aucune classe en échec : leur rappel reste `NULL`. L'APFD reste
`NULL`, faute d'identification de défauts distincts. Aucune vitesse réelle du
classement n'est mesurée. Voir les [preuves indépendantes](2026-11-04/verification.json)
et les [contrôles finaux](2026-11-04/validation.json).
