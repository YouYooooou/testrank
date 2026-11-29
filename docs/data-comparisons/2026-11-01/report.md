# TestRank : premiers classements de comparaison — 1er novembre 2026

Cette étape est terminée : TestRank sait maintenant décrire un changement de
code, enregistrer **cinq classements simples avant les tests**, puis comparer
leurs rangs par simulation avec les résultats reçus. Trois nouveaux lancements
Maven ont été collectés. Aucun modèle n'est encore entraîné.

## Ce qui a changé depuis la dernière étape

Avant, nous avions quatre lancements, deux classes sélectionnées, huit
observations de classes et 32 exécutions de méthodes. Nous savions enregistrer
un historique avant Maven, mais ne comparions aucun classement.

| Élément | Avant ce lot | Après ce lot |
|---|---:|---:|
| Lancements locaux conservés | 4 | 7 |
| Rapports XML et observations de classes | 8 | 23 |
| Exécutions de méthodes rapportées | 32 | 76 |
| Décisions enregistrées avant les tests | 1 | 4 |
| Lancements avec cinq classements préenregistrés | 0 | 3 |

Une **observation de classe** est le résultat d'une classe pendant un lancement.
La même classe exécutée trois fois produit trois observations. Les 76
exécutions ne désignent donc pas 76 méthodes différentes. Le nouveau lot
ajoute à lui seul 15 observations et 44 exécutions de méthodes.

## Le travail effectué, dans l'ordre

1. **Fixer l'expérience avant de voir ses résultats.** Le [protocole](protocol.md)
   fixe cinq classes, trois commits, leurs premiers parents et la graine du
   classement aléatoire. Le JSON conserve les identifiants complets et les
   lectures des sources. Aucun test n'a été retiré après avoir échoué.
2. **Créer un nouveau clone de LittleProxy.** Un clone est une autre copie de
   travail du dépôt Git. Celui du 31 octobre est resté intact. L'archive locale
   ne contenait pas de descendants du dernier commit utilisé ; nous avons
   retenu trois versions antérieures consécutives, puis les avons exécutées
   maintenant. Ce ne sont pas de nouveaux jobs Travis historiques.
3. **Décrire chaque changement.** Un commit est une version enregistrée par
   Git ; son premier parent est la version de référence choisie, y compris
   pour une fusion. Le diff est la liste de leurs différences. Le nouveau
   programme conserve les fichiers modifiés, les fichiers Java, les lignes
   ajoutées/supprimées connues et une proximité entre noms.
4. **Enregistrer les cinq classements avant Maven.** Une décision contient les
   classes, leur historique disponible, le diff, les scores et les cinq ordres.
   Sa transaction SQLite est terminée avant le démarrage du processus de test.
   SQLite est le petit fichier de base de données qui relie ces preuves.
5. **Exécuter réellement les cinq classes sur les trois versions.** Maven
   compile et lance les tests ; Surefire est son composant produisant les
   rapports XML. Le collecteur archive les rapports et conserve aussi les
   erreurs. Une sortie Maven non nulle n'efface pas une collecte valide.
6. **Figer les données et simuler les classements enregistrés.** Une copie
   séparée de la base empêche d'évaluer une source qui continue à changer.
   L'évaluateur lit les ordres déjà enregistrés, puis calcule leurs métriques.
   Un autre contrôle recalcule les résultats indépendamment du code évalué.

Les anciennes captures portent sur des commits Git plus récents. Elles sont
exclues de l'historique de ce lot par le filtre existant exigeant le même
chemin de dépôt. Le nouveau clone utilise le même chemin pour ses trois
lancements : chaque classe dispose donc de **0, puis 1, puis 2 observations
antérieures**. Les dates utilisées sont les réceptions locales de novembre
2026, jamais des fins Travis inventées.

## Les cinq règles simples

Une **baseline** est une règle de comparaison facile à expliquer. Elle servira
plus tard à vérifier qu'un modèle apporte quelque chose.

| Règle | Comment elle choisit les premières classes |
|---|---|
| Ordre déclaré | Garde la liste des cinq noms fournie au programme. |
| Aléatoire reproductible | Mélange déterministe à partir de la graine 20261101. |
| Échecs passés d'abord | Place d'abord les classes ayant au moins un échec antérieur admissible. |
| Durées historiques courtes d'abord | Trie par durée moyenne connue, puis les inconnues. |
| Noms proches du changement d'abord | Compare les mots des noms de classes et des fichiers Java modifiés. |

La **graine** est une valeur fixée permettant de retrouver le même ordre
aléatoire. La **proximité de noms** est une heuristique, c'est-à-dire un indice
simple : elle ne prouve pas qu'un test exécute le fichier modifié. Par exemple,
ProxyHeadersTest partage des mots avec ProxyHeadersTest.java. Le score Jaccard
divise le nombre de mots partagés par le nombre total de mots différents.

Ces règles sont figées sans lire les résultats du lancement courant. Il
n'existe encore ni prédiction d'un modèle ni configuration imposant l'un de
ces ordres à Surefire. L'ordre déclaré est notre référence choisie, pas une
mesure de l'ordre réel de Surefire.

## Les résultats réellement obtenus

Les cinq classes sont ProxyUtilsTest, ProxyToServerConnectionUtilsTest,
StopProxyTest, DirectRequestTest et ProxyHeadersTest. Leurs noms complets
avec package figurent dans le protocole. Ce périmètre sélectionné ne représente
pas la suite complète de LittleProxy. StopProxyTest contient notamment deux
tests de cycle de vie sans assertion explicite ; un résultat sans erreur
ne certifie donc pas une couverture fonctionnelle exhaustive.

| Version | Changement principal depuis le premier parent | Méthodes rapportées | Erreurs | Rapports reçus |
|---|---|---:|---:|---:|
| dfdb375 | Correction du traitement de sdch dans Accept-Encoding | 14 | 2 | 5/5 |
| 2371cd7 | Ajout du contrôle des requêtes directes au serveur d'origine | 15 | 1 | 5/5 |
| 43ee962 | Netty 4.0.42 → 4.0.44 et adaptation de ProxyHeadersTest | 15 | 2 | 5/5 |

Les trois processus Maven se terminent avec le code 1, cohérent avec les
erreurs de tests. Le collecteur atteint finished_with_reports pour chacun.
Les cinq classes attendues sont présentes exactement une fois. Aucun test
ignoré et aucun échec d'assertion déclaré dans ce lot : les cinq issues
négatives sont des **errors** dans DirectRequestTest. Les quatre autres
classes ne rapportent ni failure ni error.

Chaque erreur est un TestTimedOutException : une méthode a dépassé le délai
JUnit de **5 secondes**. Le délai global du superviseur, fixé à 300 secondes,
n'a pas été atteint. Les détails par méthode sont conservés dans le
[contrôle XML](xml-verification.json).

Un dépassement de délai indique une exécution qui n'a pas terminé à temps.
Il peut dépendre du code, du démarrage de services, de la machine ou de
ressources partagées. Sa cause n'est pas établie ici. Nous ne disposons pas
de la preuve de cinq bugs distincts, ni d'un diagnostic de test flaky — un test
qui change de résultat à code et conditions comparables. Les sources n'ont
pas été modifiées pour faire disparaître ces résultats.

## Ce que montre la simulation

Le tableau donne la **position de la première classe en échec** : 1 signifie
première classe, 5 dernière classe. Chaque lancement n'a qu'une classe en
échec, DirectRequestTest, même lorsqu'elle contient deux méthodes en erreur.

| Ordre simulé | dfdb375 | 2371cd7 | 43ee962 |
|---|---:|---:|---:|
| Ordre déclaré | 4 | 4 | 4 |
| Aléatoire reproductible | 1 | 1 | 1 |
| Échecs passés d'abord | 4 | 1 | 1 |
| Durées historiques courtes d'abord | 4 | 5 | 5 |
| Proximité des noms | 5 | 1 | 5 |

Exemple : avant le deuxième lancement, la première capture avait déjà signalé
DirectRequestTest en erreur. La règle historique l'a placée première. Elle
aurait été quatrième dans notre liste déclarée. Au premier lancement, aucune
classe n'avait d'historique : cette règle conservait simplement la liste.

Le **rappel à k** est la proportion des classes en échec présentes parmi les
k premières. Au deuxième lancement, le rappel à 1 vaut 100 % pour la règle
historique et 0 % pour l'ordre déclaré. Il s'agit toujours des résultats
réutilisés dans ces ordres simulés.

Le bon rang de l'ordre aléatoire sur ces trois captures vient du même nom
tiré en tête avec la graine fixée. Ce très petit lot répète surtout une seule
classe en erreur ; il ne prouve pas la supériorité générale d'une règle.
La proximité des noms vise la classe modifiée au deuxième lancement mais
place une autre classe en tête au troisième. C'est une illustration de ses
limites, pas une raison de régler la règle après lecture des issues.

L'évaluateur calcule aussi la somme des durées XML jusqu'à la première classe
en échec incluse. Certaines préparations et certains nettoyages peuvent
appartenir à ces durées. La simulation suppose que changer l'ordre ne change
ni les issues ni les durées ; cela n'a pas été vérifié. **Aucun gain de temps
réel Maven/CI n'est mesuré.** L'APFD, une métrique de détection de fautes
distinctes, reste vide car nous ne savons pas relier ces erreurs à des bugs
distincts. La [clarification datée](interpretation-note.md) conserve ces réserves.

## Problèmes rencontrés et décisions prises

- **Pas de versions locales plus récentes disponibles** : sélectionner des
  versions antérieures consécutives, les annoncer comme nouvelles exécutions
  locales et isoler leur historique dans un autre clone.
- **Rapports ou classes compilées d'une version précédente** : après collecte,
  déplacer tout target des deux premières versions dans un dossier d'archives
  vérifié. Le chemin target est ainsi absent avant la compilation suivante.
  Les XML du collecteur et les sorties de compilation restent conservés.
- **Méthodes dépassant 5 secondes** : conserver les erreurs et la population
  initiale. Aucune augmentation opportuniste du délai ni suppression de classe.
  Le diagnostic de leur cause constitue la prochaine expérience.
- **Mélanger durée XML et temps complet** : préciser le périmètre non certifié
  des fixtures et l'hypothèse de simulation, sans réécrire le protocole ni les
  décisions. Seuls les textes de limites de l'évaluateur ont changé après le lot.

Le JDK 8 portable et Maven 3.9.10 sont réutilisés. L'option enfant demande
512 Mio de tas ; le POM conserve un -Xmx1g explicite pour Surefire, donc cette
demande ne certifie pas un plafond de 512 Mio pour toutes les JVM. Le cache
Maven partagé empêche de supposer des conditions de téléchargement identiques.

## Où se trouvent les nouveaux éléments

| Fichier ou répertoire | Rôle |
|---|---|
| ml/scripts/comparison_plan.py | Diff exact, variables de changement, cinq ordres avant tests. |
| ml/scripts/prospective_features.py | Historique admissible et décision persistée, désormais avec plan optionnel. |
| ml/scripts/run_maven_capture.py | Supervision Maven ; nouvelles options --change-base et --comparison-seed. |
| ml/scripts/evaluate_comparisons.py | Lecture stricte des plans et simulation après réception. |
| ml/tests/test_comparison_plan.py | Vérification du diff, des règles et des cas refusés. |
| ml/tests/test_comparison_runner.py | Intégration : décision commitée avant le lancement, préparation invalide bloquée. |
| ml/tests/test_evaluate_comparisons.py | Couverture, chronologie, empreintes, métriques et refus. |
| docs/data-comparisons/ | Protocole, guide, explications et contrôles de cette étape. |
| data/processed/comparisons/2026-11-01/ | Départ figé, évaluation JSON, sorties et log des tests Python. |
| data/processed/maven-runs/2026-11-01-comparisons/ | Journaux Maven et métadonnées des trois lancements. |
| data/processed/prospective.sqlite.reports/ | Copies XML reliées au registre. |
| data/processed/build-output-archives/2026-11-01/ | Anciens dossiers target conservés entre versions. |

Les fichiers volumineux sous data/processed restent locaux et exclus de Git.
La nouvelle base figée est prospective-snapshot-comparisons-2026-11-01.sqlite,
SHA-256 **28beb1f4bd01e626d346388b8107e1a33520f3dd5e471f7906680ec1d449c665**.
Une empreinte SHA-256 sert à vérifier que les octets d'un fichier n'ont pas
changé ; ce n'est pas une certification externe de son contenu ou de son heure.

Le [guide](../README.md) explique les commandes et règles exactes.
L'[audit indépendant](verification.json) vérifie les anciennes lignes,
les empreintes, les chronologies, l'historique 0/1/2, les scores, les cinq
permutations et les métriques. Les deux anciennes bases figées et l'ancien
clone sont préservés. Les quatre anciennes captures restent sans plan de
comparaison rajouté rétrospectivement.

## Validation du code

La suite complète finale passe **295 tests Python en 404,126 secondes**,
contre 244 à l'étape précédente : 16 nouveaux cas pour le plan, 30 pour
l'évaluateur et 5 pour leur intégration au runner. Les anciens tests n'ont
pas été modifiés. Les nouveaux cas vérifient notamment un mauvais parent
Git, les empreintes incohérentes, une décision trop tardive, les populations
incomplètes et l'absence de métriques de détection en l'absence d'échec.

Ces tests Python utilisent des dépôts et rapports temporaires, ainsi qu'un
faux processus Maven pour l'intégration. Ils se distinguent des trois vrais
lancements Java décrits plus haut, qui ont rapporté les cinq erreurs conservées.
La syntaxe Python, les JSON, les liens locaux et git diff --check sont aussi
vérifiés. Le [résultat final de validation](validation.json) conserve la commande,
le nombre de tests et l'empreinte de son journal.

## Ce qu'il reste à faire

La prochaine étape est de **diagnostiquer les délais de DirectRequestTest** :
définir des répétitions contrôlées à commit fixe, conserver les mêmes paramètres,
examiner les traces et ressources locales, puis distinguer un problème du code
d'une limite d'environnement ou de délai. Cette étape doit précéder toute
affirmation de faute réelle ou de gain de classement.

Il faudra ensuite élargir la collecte à davantage de commits et de projets,
définir des ensembles temporels d'apprentissage et d'évaluation sans partager
les mêmes commits, puis comparer un premier modèle aux règles simples. Plus
tard viendront l'application effective d'un ordre, une mesure de temps réel,
le service et le plugin Maven. Les anciennes fins CI manquent toujours pour
un backtest certifié de RTPTorrent ; les nouvelles captures ne les remplacent pas.
