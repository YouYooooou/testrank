# Premières captures Maven réelles — 31 octobre 2026

La chaîne a été exécutée sur trois versions de LittleProxy dans une copie de
travail séparée. **Trois lancements Maven ont réussi, avec huit méthodes
exécutées chacun, aucun échec, aucune erreur et aucun test ignoré.** Les six
rapports XML ont été copiés et vérifiés ; six observations de classes sont
enregistrées dans le registre local.

## Ce qui change par rapport au 26 octobre

| Élément | Au 26 octobre | Maintenant |
|---|---:|---:|
| Exécutions Maven réellement collectées | 0 | 3 |
| Rapports XML archivés | 0 | 6 |
| Observations de classes | 0 | 6 |
| Exécutions de méthodes de test | 0 | 24 |

Ce sont les **mêmes huit méthodes exécutées sur trois versions**, soit deux
classes par lancement. Ce ne sont pas 24 méthodes différentes ni la suite
complète de LittleProxy. Les méthodes proviennent des tests du projet, sans
ajout de faute ni modification de leur résultat.

## Résultats vérifiés

| Lancement | Commit | Méthodes | Échecs / erreurs / ignorés | Rapports |
|---|---|---:|---|---:|
| `lp-20261031-01-47bee7b` | `47bee7b5e44b9ec514cd55be919aa3512abb74dc` | 8 | 0 / 0 / 0 | 2 |
| `lp-20261031-02-ac8a466` | `ac8a466f6ca9db64efecbc72972502cfe6ec19d5` | 8 | 0 / 0 / 0 | 2 |
| `lp-20261031-03-70edbe1` | `70edbe1c502d79449fb5ceb9d00cca6a0759d56f` | 8 | 0 / 0 / 0 | 2 |

Classes réellement présentes dans chaque XML :

- `org.littleshoot.proxy.impl.ProxyUtilsTest` : sept méthodes, sur les URI
  et les en-têtes HTTP manipulés en mémoire.
- `org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest` : une méthode,
  avec un résolveur simulé.

Les noms et compteurs ont été relus depuis les XML originaux et comparés à
la base, indépendamment du seul code de sortie Maven. Les empreintes SHA-256
de tous les XML archivés concordent. Le registre ne contient aucun lancement
encore actif. Les détails machine sont dans [report.json](report.json).

## Préparation et problèmes rencontrés

Le Java actif sur la machine était Java 21, alors que ce POM cible Java 7 et
utilise d'anciens plugins et options JVM. Un **JDK 8 portable** a été téléchargé
depuis les publications officielles Eclipse Temurin. Son empreinte et sa taille
ont été contrôlées avant extraction. Son usage est limité au processus Maven ;
aucune configuration Java globale n'a été remplacée.

Les métadonnées de téléchargement, l'URL exacte, la version `8.0.504+1` et le
SHA-256 `ea43d46ede95b51e44a12c66711706cddc762e0a766c54bccea18954e902b2aa`
restent dans `data/processed/tools/temurin8/runtime.json`. Sources :
[publications officielles Temurin](https://adoptium.net/temurin/releases/?version=8&os=windows&arch=x64)
et [API de distribution](https://api.adoptium.net/v3/assets/latest/8/hotspot?architecture=x64&image_type=jdk&os=windows&vendor=eclipse).

Le cache Maven ne contenait pas la majorité des anciennes dépendances. Le
premier lancement les a téléchargées, puis a compilé 38 fichiers de production
et 50 fichiers de tests. Seules les deux classes sélectionnées ont été exécutées.
Maven 3.9.10 et le POM d'origine ont été utilisés sans adaptation. Le message
JVM indiquant que `MaxPermSize` est ignoré sous Java 8 n'a pas empêché les tests.

La première capture a utilisé directement le collecteur existant, avec une
supervision locale de lancement et un journal. Les deux suivantes ont utilisé
le nouveau programme `ml/scripts/run_maven_capture.py`. Celui-ci enregistre
commande, version des outils, début et sortie observés du processus, journal
et résultat de collecte. La primitive du collecteur conserve sa valeur
`completion_kind=manual_local_declaration` ; les métadonnées `executor` et
`process_exit` distinguent la supervision locale supplémentaire. Aucune de
ces informations n'est présentée comme une attestation CI.

## Où se trouvent les fichiers

| Chemin depuis la racine TestRank | Rôle |
|---|---|
| `data/processed/workspaces/2026-10-31/LittleProxy` | Copie Git de travail, laissée au dernier commit du lot |
| `data/processed/tools/temurin8` | JDK portable et provenance du téléchargement |
| `data/processed/maven-runs/2026-10-31` | Journaux Maven et métadonnées de supervision |
| `data/processed/prospective.sqlite` | Registre vivant, maintenant rempli de trois captures |
| `data/processed/prospective.sqlite.reports` | Copies exactes des six rapports XML |
| `data/processed/prospective-snapshot-2026-10-31.sqlite` | Copie datée du registre après ces trois captures |
| `ml/scripts/run_maven_capture.py` | Commande reproductible de lancement et de collecte |

La copie datée est identifiée par le SHA-256
`33ce185a8f7f99eb402bf5d6abe0484426ed3b6c734288c9fe1f8f555bf54ec9`.
Le registre vivant pourra recevoir d'autres captures ; sa taille et son
empreinte changeront alors. Les données, outils téléchargés, journaux et copies
de travail restent exclus de Git via `data/processed/`.

L'intégrité SQLite et les clés étrangères de la copie datée sont valides.
Les empreintes du CSV brut LittleProxy, de la base CI, de la base normalisée et
de l'ancienne base de cibles restent inchangées.

Un contrôle du POM a révélé une différence d'octets attendue sous Windows :
Git conserve des fins de ligne LF dans les blobs et produit CRLF dans cette
copie de travail. Les empreintes du collecteur portent sur le fichier réellement
utilisé par Maven. Elles ont été comparées à `git cat-file --filters` pour
chaque commit ; le contenu correspond après la seule conversion des fins de
ligne. Les deux empreintes sont conservées dans le JSON. La copie de travail
est propre après les trois lancements.

## Dates et limites du résultat

Ces lancements ont exécuté **aujourd'hui un ancien code archivé**. Ils ne
reproduisent pas les anciens jobs Travis : environnement, dépendances résolues
et périmètre de tests ne sont pas certifiés identiques. Les heures de réception
sont celles du 31 octobre 2026 ; aucune date Git n'a été utilisée comme date
de disponibilité des résultats.

L'ordre de réception est vérifié : au début de la première capture, aucune
capture du lot n'était disponible ; à la deuxième, la première l'était ; à la
troisième, les deux précédentes l'étaient. Cette propriété permettra de
construire des variables historiques sans utiliser les résultats du lancement
courant. Ce bilan ne construit pas encore ces variables.

Les durées des trois Maven ne mesurent pas un gain de TestRank. Le premier
prépare un cache froid ; le second change seulement un README ; le troisième
change Guava et du code. Les conditions de compilation et de cache diffèrent.
Voir [les versions et le périmètre](versions-and-scope.md).

**Aucun modèle ni classement prédictif n'a été utilisé.** Toutes les méthodes
observées étant sans échec, les métriques de détection d'échecs, de rappel et
d'APFD ne sont pas évaluables sur ce lot. Il valide l'intégration de la collecte
et prépare le travail sur les variables historiques, avec un périmètre encore
très petit. Les fins historiques RTPTorrent restent absentes.

Le [guide du superviseur](../runner.md) donne les commandes et les cas d'arrêt.

## Validation du code de TestRank

La commande `.venv/Scripts/python.exe -m unittest discover -s ml/tests` a
terminé avec **189 tests réussis en 129,813 secondes** : les 172 tests des
étapes précédentes et 17 cas supplémentaires du superviseur et des chemins.
Ces tests utilisent des dépôts et programmes Maven factices isolés ; ils sont
distincts des 24 exécutions de méthodes Java réelles décrites plus haut.

La revue a corrigé deux cas : conserver l'heure de sortie déjà observée si
l'import XML échoue ensuite, et garder le run actif si l'arrêt de tous les
processus enfants ne peut pas être confirmé. Les tests de délai dépassé et
d'interruption ont vérifié l'arrêt du parent et des enfants sous Windows.
Une revue parallèle disposait de droits plus restreints et obtenait « accès
refusé » pour `taskkill` ; le comportement prudent conservait alors le verrou.
Les mêmes cas ont réussi dans le contexte autorisé de l'exécution principale,
puis dans la suite complète. Aucun XML partiel n'a été importé dans ces cas.

Un test supplémentaire refuse de lancer Maven dans `data/raw` avant même les
contrôles de version ou la création de sorties. Les fichiers de sortie existants,
les arguments de commande, le JDK enfant, les XML invalides et les sorties sans
rapport sont également couverts. Aucun test préexistant n'a été modifié pour
obtenir ce bilan. Syntaxe Python, JSON, liens locaux et `git diff --check`
ont été vérifiés.
