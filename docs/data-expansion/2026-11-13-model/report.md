# TestRank — premier modèle de classement, 13 novembre 2026

TestRank peut maintenant attribuer un score aux classes de tests d’un changement
Java avant que Maven les lance. Le prototype utilise une **régression
logistique**. Elle combine les informations disponibles pour produire un score
entre 0 et 1. Les classes au score le plus élevé passent en tête de l’ordre
proposé. Dans cette expérience, Surefire conserve son ordre habituel.

## Ce que le modèle apprend

Une ligne représente une classe lors d’une exécution. Le résultat à apprendre
vaut 1 si cette classe a rapporté au moins un échec ou une erreur, et 0 sinon.
Le modèle utilise les 12 variables du découpage du 9 novembre. Elles décrivent
les résultats et durées déjà reçus, le temps écoulé depuis ces résultats et
les fichiers modifiés. Le nom du projet et celui de la classe servent à
retrouver les lignes. Le calcul du score utilise uniquement les 12 variables.

| Ensemble du 9 novembre | Lignes | Avec échec ou erreur | Usage |
|---|---:|---:|---|
| Apprentissage | 179 | 7 | Calcul des coefficients |
| Validation | 25 | 0 | Contrôle de la production des scores |
| Test | 50 | 0 | Contrôle de la production des scores |

Quand une valeur manque, le modèle utilise la médiane de cette variable sur les
lignes d’apprentissage. Il apprend aussi sur ces seules lignes les paramètres
qui remettent les variables sur des échelles comparables. La pénalité L2, fixée
à 0,1, limite la taille des coefficients. J’ai choisi ces réglages pour ce
premier essai et effectué un seul entraînement. Les sept observations positives
concernent seulement trois classes distinctes, dont cinq pour la même classe
LittleProxy. Un score élevé mérite donc d’être interprété comme une proposition
de rang, avec un niveau de confiance encore à établir.

Le rappel mesure la proportion des classes en échec trouvées dans les premières
positions. Les 75 lignes de validation et de test ont toutes un score. Elles
ne contiennent aucune classe en échec, donc leur rappel est indéfini. Le score
de Brier, la moyenne des erreurs quadratiques entre scores et résultats, est
de 0,0147 en validation et de 0,0513 en test. Une règle constante à 7/179 obtient
0,00153 sur les deux ensembles. Les 75 réussites favorisent les petits scores.
Cette mesure renseigne sur les scores attribués aux réussites. La capacité à
repérer des échecs doit être vérifiée sur des captures qui en contiennent.

Le score le plus élevé du test atteint 0,931 pour `CompilerTest`, qui réussit.
Le temps depuis son dernier échec observé est de 332 secondes. Cette variable
n’est renseignée que sur six lignes d’apprentissage, toutes à 145 secondes
ou moins. Avec le coefficient appris, cette valeur hors de la plage
d’apprentissage augmente fortement le score. Elle illustre la fragilité des
scores quand les conditions s’écartent des quelques exemples disponibles.

Le cas LittleProxy du 12 novembre donne un exemple de lecture du classement.
À partir des variables archivées, le modèle place `ProxyUtilsTest` au rang 1
sur 2. Deux règles simples obtiennent aussi ce rang. Ce résultat est calculé
après avoir consulté le résultat Maven. Il sert d’illustration.

## Scores enregistrés avant quatre nouvelles exécutions

J’ai fixé deux commits LittleProxy et deux commits jade4j, la liste des classes
et l’empreinte du modèle avant de lancer Maven. Les quatre versions étaient
absentes du registre. Pour chaque projet, la sélection suit la chaîne de premier
parent de Git. Le lot LittleProxy couvre quatre classes et écarte
`DirectRequestTest` dès la préparation, en raison des délais variables
observés auparavant. Le lot jade4j couvre six classes. Les deux commits jade4j
ont le même code et diffèrent par les métadonnées de version.

Dans les nouvelles copies de travail, le premier lancement commence sans
historique propre à la copie. Le suivant peut exploiter le premier résultat
du même projet. Le modèle reste figé. TestRank écrit un reçu contenant
l’empreinte du modèle, celle de la décision et la liste des scores avant que
Maven lance les tests. Si le reçu échoue, la collecte s’arrête avant le
lancement. Après réception, le même rapport de tests sert aux six classements.
[Protocole de collecte](protocol.json)

| Projet et commit | Classes notées avant Maven | Cas rapportés | Échecs |
|---|---:|---:|---:|
| LittleProxy `d1dffa8` | 4 | 11 | 0 |
| jade4j `4d5dacb` | 6 | 19 | 0 |
| LittleProxy `070e6c1` | 4 | 11 | 0 |
| jade4j `8ba7aa4` | 6 | 19 | 0 |
| **Total** | **20** | **60** | **0** |

Les quatre exécutions produisent tous les rapports attendus. Sur le premier
commit jade4j, les six classes ont le même score. Le POM a changé, aucune
classe ne dispose d’un résultat précédent dans cette copie et leurs variables
sont identiques. En cas d’égalité, l’ordre proposé reprend l’ordre de
déclaration. Les exports rétrospectifs, qui n’ont pas cette liste de
déclaration, utilisent le nom complet de la classe pour les égalités. Les
75 résultats rétrospectifs sont des réussites, donc ce détail ne modifie
aucune métrique de détection publiée.

Le premier échec et le rappel restent indéfinis pour les quatre captures.
Le registre contient désormais 36 tentatives, 286 observations de classes
et 1 438 cas rapportés, dont 20 ignorés. La qualification dispose de 278
lignes utilisables sur 301. Les nouvelles observations de cette campagne
restent hors du découpage utilisé pour ajuster le modèle.

Les 83 tests ciblés passent sous Python 3.13. Deux tests du lanceur vérifient
que la décision est déjà dans le registre au moment du calcul des scores et
qu’une erreur d’enregistrement empêche le lancement de Maven.
[Résultats des quatre exécutions](results.json) · [Vérification indépendante](verification.json)

## Reproduire l’entraînement

La commande utilise Python 3.13 et la bibliothèque standard. Depuis la racine
du dépôt, utiliser des chemins de sortie libres. L’empreinte du fichier source
identifie précisément le découpage utilisé.

```powershell
py -3.13 -B ml\scripts\rank_tests.py --split data\processed\temporal-splits\2026-11-09-balanced\split.json --expected-sha256 657564601f6dff1f5ca6966142cd9493fdf64628b17faee2761bfe4072030f7b --model data\processed\my-logistic.json --checks data\processed\my-logistic-checks.json
```

Le fichier `logistic.json` contient les coefficients et les paramètres de
transformation. Le fichier de contrôle contient les scores et les métriques
disponibles sur les lignes de validation et de test. L’empreinte du modèle
utilisé dans cette expérience est
`7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df`.
