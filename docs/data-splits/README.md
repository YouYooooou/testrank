# Préparer un découpage temporel local

`ml/scripts/prepare_temporal_split.py` prépare des partitions de données et
leur provenance, sans entraîner de modèle ni calculer de performance prédictive.
Le [rapport du premier découpage](2026-11-08/report.md) explique la politique.
La [collecte alternée du 9 novembre](../data-expansion/2026-11-09-balanced/report.md)
la réapplique sur une nouvelle version de données : 179 lignes train,
25 validation et 50 test, deux projets par ensemble, aucun positif dans les
deux derniers. Le [nouveau protocole](2026-11-09-balanced/protocol.md) est lié
à la règle engagée avant la collecte. L'ancien holdout n'est pas conservé
comme tel dans cette fenêtre élargie, mais ses fichiers restent inchangés.

Depuis la racine du dépôt, avec une nouvelle sortie :

```powershell
.\.venv\Scripts\python.exe ml\scripts\prepare_temporal_split.py --database data\processed\expansion\2026-11-09-balanced\prospective-snapshot-balanced-2026-11-09.sqlite --protocol docs\data-splits\2026-11-09-balanced\protocol.json --output data\processed\my-temporal-split-replay.json
```

La base est lue en lecture seule et doit correspondre à l'empreinte du
protocole. Une sortie existante, la base, son protocole, ses fichiers de journal
SQLite et les sources brutes/archives XML ne peuvent pas être écrasés.
Le calcul refait la qualification et contrôle les historiques contributifs.

## Regroupement et allocation

Le couple projet/commit rassemble toutes ses répétitions, même dans plusieurs
clones. Son intervalle inclut tous les runs connus, y compris les membres dont
les lignes sont inéligibles. Une disponibilité inconnue exclut ce groupe du
découpage. Les groupes avec des lignes admissibles sont fusionnés lorsque
leurs intervalles se chevauchent ou se touchent, transitivement.

L'unité d'allocation est cette composante temporelle, et non la ligne. La règle
60/20/20 prend la partie entière du nombre de composantes pour train/validation,
avec minimum un chacun et une composante réservée au test. S'il faut libérer
une place pour le test, train est réduit d'abord ; le reste va au test.
Avec quatre composantes, le résultat est 2/1/1, soit 50/25/25 % des composantes.
Avec moins de trois, aucune partition n'est créée. Aucun label n'intervient
dans cette allocation et aucun déplacement n'est fait pour obtenir des échecs.

## Variables et résultats

Les partitions exportent des lignes avec `identity`, `features`, `label` et
`lineage`. La liste `feature_names` autorise dix variables historiques et deux
variables de changement, sans durée ni résultat du run courant. Les valeurs
inconnues restent `null`. Les observations exclues gardent leurs motifs.

Les décisions et leurs variables ne sont pas réécrites. L'inventaire historique
contributif est rapproché de la base ; les diagnostics marqués, groupes exclus,
dépendances futures et résultats non encore reçus provoquent un refus.
Deux anciens exécutants du pilote n'ont pas les marqueurs diagnostiques
explicites ajoutés ensuite : le protocole autorise ces sources supervisées
anciennes, les signale et ne les présente pas comme une attestation d'environnement.

Le régime est **historique progressif avec paramètres figés** : pour un futur
modèle fixé pendant l'évaluation d'une partition, les résultats antérieurs
déjà reçus peuvent nourrir les variables des décisions suivantes. Ils ne
doivent pas entraîner ou ajuster les poids sur les labels de test.
Ce régime diffère d'un historique entièrement gelé au dernier run train.

Le jeu a déjà été inspecté. Ce découpage est rétrospectif, sans test aveugle,
sans transformations ajustées globalement et sans modèle entraîné.
`technical_split_valid` et `training_ready` sont des indicateurs distincts.

## Vérification

Les tests du module couvrent notamment les répétitions entre clones, la fusion
transitive, l'égalité des bornes, les inconnues, les historiques progressifs,
les diagnostics contributifs, la séparation des variables et labels et les
sorties exclusives. Le [recoupement indépendant](2026-11-08/verification.json)
et la [validation finale](2026-11-08/validation.json) accompagnent le lot.
