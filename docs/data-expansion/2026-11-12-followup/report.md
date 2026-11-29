# TestRank — suivi ciblé du 12 novembre 2026

Le découpage du 9 novembre contient 254 observations utilisables. La validation
et le test contiennent uniquement des classes qui passent. Pour vérifier le
calcul du rang sur de nouveaux échecs, j’ai choisi deux paires de versions dans
l’historique Git. Chaque paire contient une version avec un test actif et sa
version suivante avec un correctif déjà présent dans le dépôt.

J’ai fixé les versions, les classes et la règle de mesure avant d’exécuter Maven.
Le classement déclaré suit l’ordre alphabétique des noms complets de classes.
Les autres règles exploitent selon le cas un tirage reproductible, les résultats
précédents ou les noms des fichiers modifiés. TestRank enregistre les cinq ordres
avant chaque exécution. Les clones démarrent avec un historique vide. Une fois
la première capture du projet reçue, ses résultats peuvent servir à la suivante.
[Protocole de collecte](protocol.json)

## Le défaut LittleProxy reproduit

`Accept-Encoding` est la liste des formats de compression qu’un client HTTP
annonce pouvoir lire. Dans le test `testRemoveSdchEncoding`, LittleProxy doit
enlever `sdch` de `sdch, gzip`. La version `7062538` produit `, gzip` au lieu
de `gzip`. Le code retire bien `sdch`, puis cherche le motif de la virgule
comme du texte ordinaire. Le commit `faba98f` utilise une expression régulière
pour traiter la virgule en début de liste. Il corrige aussi une faute de frappe
dans une autre donnée du même test.

Le rapport XML de `7062538` contient cette comparaison en échec, et les sept
autres cas passent. Les huit cas passent sur `faba98f`. Les deux captures ont
produit les deux rapports attendus, avec le même POM et le même périmètre de
classes. Le POM est le fichier qui définit la configuration Maven du projet.
[Résultats du premier lot](results.json)

## Reprise de jade4j

Les deux premières tentatives jade4j s’arrêtent avant les tests, pendant le
téléchargement de `maven-source-plugin:2.4`. Un arrêt de Maven à cette étape
laisse le résultat de chaque classe inconnu. J’ai conservé ces deux tentatives
et enregistré deux reprises avec de nouveaux identifiants. Maven a utilisé
un relais local temporaire pour télécharger les dépendances officielles.
La reprise de `24eb359` rencontre encore des téléchargements bloqués dans le
compilateur. Celle de `20f39c5` compile le projet et les tests. Surefire 2.19
signale ensuite qu’il n’a exécuté aucun test avec cette sélection. Les quatre
tentatives Maven jade4j restent sans résultat de classe.
[Protocole de reprise](jade-retry-protocol.json) · [Résultats Maven](jade-retry-results.json)

J’ai donc exécuté directement les trois classes avec JUnit 4.12. J’ai repris
les classes de production compilées par Maven. L’écart entre les deux commits
se limite au fichier `PathHelperTest.java`. J’ai recompilé les trois classes
de tests à partir des sources exactes de chaque commit.

Sur `24eb359`, le test `shouldResolvePathWindows` attend `C:/_layout.jade` et
reçoit `C:\_layout.jade`. Sous Windows, le programme produit le séparateur
attendu par le système. Le correctif adapte l’attente du test au système.
La première version rapporte un échec sur 11 cas et la version corrigée
réussit les 11. Les journaux JUnit documentent le problème. Ils restent des
preuves de diagnostic hors du registre de collecte Maven.
[Protocole JUnit](jade-junit-protocol.json) · [Résultats JUnit](jade-junit-results.json)

## Comparaison des cinq ordres sur LittleProxy

Le premier commit LittleProxy fournit une classe en échec parmi deux classes.
Le rang indique à quelle position chaque ordre aurait rencontré cette classe
en réutilisant les résultats observés.

| Règle enregistrée | Rang du premier échec sur 2 | Échec trouvé dès la première classe |
|---|---:|---|
| Ordre déclaré | 2 | Non |
| Tirage aléatoire fixé | 1 | Oui |
| Échecs passés d’abord | 2 | Non |
| Tests historiquement courts d’abord | 2 | Non |
| Noms proches des fichiers modifiés d’abord | 1 | Oui |

`ProxyUtilsTest` correspond au nom du fichier modifié `ProxyUtils.java`, ce
qui fait remonter la classe dans le cinquième ordre. Les deux règles basées
sur l’historique départagent par l’ordre déclaré au premier lancement, faute
de résultats antérieurs dans ce clone. Sur la version corrigée, le rang du
premier échec reste indéfini puisque les huit cas passent.

J’ai choisi les versions en consultant les correctifs. Ce cas mesure le rang
simulé sur une sélection ciblée. La performance d’un modèle et le temps gagné
en intégration continue restent à établir.

## Vérification et état des données

Les six tentatives Maven ajoutent quatre rapports, 16 cas et quatre lignes
utilisables. Le registre compte maintenant 32 tentatives, 266 observations et
1 378 cas rapportés. La qualification produit 258 lignes utilisables. Le
découpage figé du 9 novembre reste la référence des périodes d’apprentissage,
de validation et de test.

Le lanceur Python du projet pointait vers une installation Python 3.11 absente.
J’ai utilisé `py -3.13`. Les 79 tests ciblés de qualification, de comparaison,
de configuration Surefire et de découpage temporel passent avec cet interpréteur.

Le vérificateur indépendant relit les rapports XML et recalcule les rangs,
contrôle les dates et la conservation des anciennes lignes, puis recoupe les
journaux du diagnostic JUnit. [Vérification](verification.json)

Pour rejouer le calcul des rangs depuis la racine du dépôt, choisir un nouveau
fichier de sortie.

```powershell
py -3.13 -B ml\scripts\evaluate_comparisons.py --database data\processed\expansion\2026-11-12-followup\jade-retry\prospective-snapshot-followup-retry-2026-11-12.sqlite --expected-sha256 f4854aa43e94bb272054f7a7882fa357e00c920ec8eafb3f5b00a61efcea98e0 --output data\processed\my-nov12-comparisons-replay.json
```
