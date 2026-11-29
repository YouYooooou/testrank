# TestRank — première préparation du découpage temporel

Le 8 novembre 2026, j'ai ajouté un programme qui prépare trois ensembles :
**apprentissage, validation et test**. Il utilise le snapshot déjà vérifié
de la collecte élargie, sans modifier les résultats ni lancer de nouveaux tests
Maven. Le résultat conserve les **129 lignes préparées** et les **11 exclusions**.

Cette étape produit un découpage technique vérifiable. Aucun modèle n'est
entraîné et aucune performance prédictive n'est annoncée.

## 1. Pourquoi séparer les données ?

Un futur modèle aurait besoin de trois rôles distincts :

| Ensemble | Rôle |
|---|---|
| **Apprentissage / train** | Apprendre les paramètres à partir d'exemples passés. |
| **Validation** | Comparer les choix ou réglages sur une période suivante. |
| **Test** | Examiner le modèle sur une période ultérieure, une fois les choix fixés. |

Utiliser le résultat futur d'un test pour décider dans le passé serait une
**fuite temporelle**. Utiliser la même version du code dans plusieurs ensembles
pourrait aussi rendre l'évaluation trompeuse. Il faut donc vérifier à la fois
les dates et les versions.

Le jeu actuel a déjà été examiné pendant les étapes précédentes. Ce découpage
est **rétrospectif** : il vérifie la mécanique sur des résultats connus, et
ne constitue pas un nouveau test aveugle dont personne n'aurait vu les réponses.
Le protocole le déclare explicitement.

## 2. Le problème concret trouvé dans nos données

Trois versions de jade4j ont été exécutées le 4 novembre puis de nouveau le
8 novembre, dans une autre copie du dépôt. Trier seulement les lignes par
date aurait pu envoyer une première exécution dans l'apprentissage et sa
répétition dans le test.

J'ai donc regroupé toutes les observations portant le même couple
**projet + commit complet**, à travers les clones. Un groupe reste dans un
seul ensemble. Son intervalle va du plus ancien début à la dernière réception
connue de ses résultats. Même les membres inéligibles sont pris en compte
pour ces bornes ; leurs lignes restent exclues des données exportées.

Les intervalles jade4j répétés du 4 au 8 novembre recouvrent aussi les deux
versions nouvelles exécutées le 8 novembre. Pour respecter l'ordre temporel,
ces cinq groupes doivent rester dans un même **bloc temporel**, appelé
composante d'intervalles. Si deux intervalles se touchent exactement, ils sont
aussi réunis : un résultat doit précéder strictement la décision suivante.

Une disponibilité inconnue mettrait tout son groupe à l'écart. Avec moins de
trois blocs, le programme indiquerait qu'il ne peut pas créer trois ensembles.

![Huit versions regroupées en quatre blocs temporels, avec deux échelles UTC distinctes](figures/groupes-temporels.png)

## 3. Règle d'allocation et résultat

Le [protocole](protocol.md) fixe une cible 60/20/20 en nombre de blocs,
sans utiliser les labels pour les distribuer. L'arrondi et la réservation
d'au moins un bloc par ensemble sont explicités dans cette politique.
La cible ne porte pas sur le nombre de lignes.

Notre jeu possède quatre blocs : trois versions LittleProxy distinctes dans
le temps, puis le bloc rassemblant les cinq versions jade4j. La règle donne
deux blocs d'apprentissage, un de validation et un de test.

| Ensemble | Blocs | Versions projet/commit | Captures avec lignes retenues | Observations de classes | Labels 1 observés |
|---|---:|---:|---:|---:|---:|
| Apprentissage | 2 | 2 | 2 | **10** | 2 |
| Validation | 1 | 1 | 1 | **5** | 1 |
| Test | 1 | 5 | 8 | **114** | 1 |
| **Total** | **4** | **8** | **11** | **129** | **4** |

Les blocs représentent donc 50/25/25 % après arrondi. Les proportions de
lignes sont très différentes : nous n'avons pas cassé des groupes ou déplacé
des échecs pour obtenir artificiellement une répartition équilibrée.

Les versions LittleProxy `dfdb375` et `2371cd7` sont dans l'apprentissage ;
`43ee962` est dans la validation. Les cinq versions jade4j sont dans le test.
Les répétitions restent des observations visibles ; elles ne deviennent pas
des défauts indépendants ni des versions supplémentaires.

## 4. Vérification des dates

Les dates utilisées sont celles de nos débuts et réceptions locales, pas
les dates de commit Git ni des fins Travis inventées.

| Contrôle UTC | Dernier résultat du passé | Premier début de l'ensemble suivant |
|---|---|---|
| Apprentissage → validation | 1 novembre, 12:30:22.208398 | 1 novembre, 12:31:55.264647 |
| Apprentissage + validation → test | 1 novembre, 12:32:55.716425 | 4 novembre, 17:19:01.821066 |

Les deux comparaisons sont strictes. La borne du test prend aussi en compte
le premier run jade4j sans XML, membre du même groupe ; ses trois lignes sans
résultat restent exclues. La précision nanoseconde stockée par le registre
est conservée sans arrondir le début vers le futur.

## 5. Ce que signifie « historique progressif »

Les décisions précédentes utilisaient les résultats déjà reçus avant chaque
lancement. Nous conservons ces décisions et leurs valeurs exactes.

Dans la période test, une capture jade4j du 8 novembre peut donc utiliser
un résultat jade4j antérieur déjà reçu pendant cette même période. C'est un
**historique progressif**, qui ressemble à une utilisation séquentielle réelle.
Un futur modèle garderait ses paramètres fixes pendant cette évaluation ;
les réponses de test ne doivent pas servir à l'entraîner ou à régler ses poids.

Cela diffère d'une expérience où tout l'historique serait gelé à la fin de
l'apprentissage. Présenter nos variables existantes comme cet autre régime
serait incorrect. Le programme vérifie les dates de chaque contribution et
refuse une source située dans un ensemble futur ou dans un groupe exclu.

Les contributions historiques sont tracées ligne par ligne, avec **234 liens
au total** conservant leurs identifiants : un même résultat ancien peut contribuer aux variables de
plusieurs classes/décisions, ce ne sont pas 234 nouvelles exécutions.

## 6. Séparer les entrées de la réponse

Chaque ligne exportée contient :

- une identité : projet, version, capture et classe ;
- `features` : les informations autorisées connues avant le lancement ;
- `label` : le résultat observé à prédire ;
- `lineage` : empreinte de décision, références XML et sources historiques.

La liste autorisée comporte dix variables historiques et deux variables de
changement. Elle ne contient ni la durée courante, ni les erreurs courantes,
ni l'analyse de la cause de l'échec. Les informations inconnues restent `null`,
et aucun prétraitement n'est ajusté sur toutes les partitions.

Le programme refait la qualification et rapproche aussi l'inventaire des
historiques des observations du registre, au-delà des seuls agrégats calculés.
Une contribution explicitement marquée comme diagnostic ou contrôle d'ordre
provoque un refus, au lieu de réécrire silencieusement les variables enregistrées.

Deux anciennes captures LittleProxy contributrices précèdent l'ajout des
marqueurs diagnostiques explicites. Le protocole autorise leur provenance
supervisée ancienne et les signale. L'absence de ces champs ne constitue pas
une attestation complète de leur environnement. Les nouvelles preuves restent
séparées des diagnostics instrumentés.

## 7. Pourquoi les données ne sont-elles pas encore prêtes pour un modèle ?

Le découpage respecte ses règles mécaniques, mais le support reste faible :

- seulement deux versions d'apprentissage et une de validation ;
- une seule version positive dans le test ;
- des échecs LittleProxy liés à des timeouts, puis un échec jade4j lié au
  scénario de test incorrect étudié dans le rapport précédent ;
- LittleProxy seul dans l'apprentissage/validation et jade4j seul dans le test :
  on confondrait l'effet du temps et celui du changement de projet ;
- des résultats déjà consultés, donc aucune évaluation aveugle.

Les planchers techniques déclarés dans le protocole ne sont pas tous atteints.
Ils sont des minima de support, pas une garantie statistique. Le programme
signale donc **`technical_split_valid=true` et `training_ready=false`**.
Il ne calcule ni précision de modèle, ni APFD, ni gain de CI.

## 8. Fichiers et contrôles

Le nouveau programme est `ml/scripts/prepare_temporal_split.py`, accompagné
de tests automatisés dédiés. Les [commandes et le contrat](../README.md)
expliquent comment rejouer la préparation avec une nouvelle sortie.

Les **32 nouveaux tests dédiés** passent. Le premier passage de la suite
complète a toutefois rencontré un échec dans un ancien test Windows d'arrêt
de processus : `taskkill` a renvoyé 255 en signalant qu'un enfant avait déjà
disparu. Le superviseur a conservé son état prudent « arrêt non confirmé ».
Ce test est ensuite passé isolément en 3,246 secondes, sans modification du
superviseur ni des anciens tests. Les journaux du premier passage et des
reprises sont conservés. **La reprise complète passe : 410 tests réussis
en 328,440 secondes**, dont les 32 nouveaux. Cet incident concernait les tests
du code TestRank, pas une nouvelle observation LittleProxy ou jade4j.

Le manifeste local est conservé sous :

```text
data/processed/temporal-splits/2026-11-08/split.json
```

Le [recoupement indépendant](verification.json) reconstruit les composantes
avec un graphe d'intervalles et contrôle les variables, labels, exclusions,
bords temporels et historiques. La [validation finale](validation.json)
consigne les tests et les empreintes. Le registre principal reste à
16 tentatives, 137 observations et 707 cas rapportés ; aucun nouveau Maven
ni aucune écriture dans les sources de données n'a été nécessaire.

La prochaine progression consiste à collecter de nouveaux groupes sous un
protocole fixé avant leurs résultats, avec davantage de cas d'échec qualifiés
et des projets mieux représentés à travers les périodes. Le préparateur pourra
alors être rejoué pour contrôler le nouveau découpage avant l'apprentissage.
