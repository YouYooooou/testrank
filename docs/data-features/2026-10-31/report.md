# Premières variables historiques et première décision avant tests

Étape réalisée le 31 octobre 2026. Le
[contrat détaillé](../policy.md) fixe la politique
prospective-class-history-v1. Le [JSON de vérification](verification.json)
conserve les dates, empreintes, compteurs et résultats de validation.

## Ce qui change par rapport à l'étape précédente

Avant, nous pouvions recevoir les résultats des tests et conserver leurs XML,
mais nous ne calculions aucune information pour préparer une décision.

Maintenant, prospective_features.py calcule, pour chaque classe, les nombres
de résultats et d'échecs antérieurs, leur proportion, les durées connues,
le dernier résultat et les délais depuis les dernières réceptions.
Une seule fonction réalise le calcul utilisé par le rejeu et par le runner.

Le runner peut en plus enregistrer ces informations **avant de lancer les
tests**, avec --record-decision. Il conserve les classes envisagées, le cutoff,
les valeurs calculées et les références aux sources. La table decisions et
ses déclencheurs empêchent de réécrire ou supprimer cette décision.

Aucun modèle n'a été entraîné. L'ordre déclaré des noms du sélecteur n'est pas
un ordre d'exécution imposé à Surefire ; ordering_applied et model_used restent
false. Cette étape prépare l'apprentissage et les futures comparaisons.

## Exemple sur les trois captures déjà reçues

Le rejeu utilise seulement la copie figée des trois premiers runs, dont le
SHA-256 reste 33ce185a8f7f99eb402bf5d6abe0484426ed3b6c734288c9fe1f8f555bf54ec9.
Il ne modifie aucun ancien run et n'y ajoute aucune décision.

| Début reconstitué | Résultats antérieurs par classe | Moyenne ProxyUtilsTest | Moyenne ProxyToServerConnectionUtilsTest |
|---|---:|---:|---:|
| Premier run | 0 | Inconnue | Inconnue |
| Deuxième run | 1 | 0,295 s | 2,739 s |
| Troisième run | 2 | 0,2325 s | 2,1845 s |

Les six lignes de variables ont été recalculées indépendamment en SQL/Python,
sans appeler le nouveau programme : concordance des comptes, moyennes, derniers
résultats, proportions et délais.

Au premier run, « zéro échec sur zéro résultat » donne une proportion inconnue,
pas zéro. Pour les suivants, la proportion constatée est zéro parce que les
résultats antérieurs sont sans échec. Elle ne garantit pas la prochaine réussite.

La liste des classes de ce rejeu provient des XML anciens, déjà reçus. Ce sont
des **reconstructions rétrospectives**, pas des prédictions enregistrées à l'époque.
Le détail reste local dans data/processed/features/2026-10-31/replay.json.

## Première utilisation réelle avant une nouvelle exécution

Un quatrième lancement du même commit
70edbe1c502d79449fb5ceb9d00cca6a0759d56f a ensuite utilisé le nouveau journal.
Il porte l'identifiant lp-20261031-04-history-heap512.

| Classe demandée avant les tests | Historique admissible | Échecs antérieurs | Moyenne historique |
|---|---:|---:|---:|
| org.littleshoot.proxy.impl.ProxyUtilsTest | 3 résultats | 0 | 0,333 s |
| org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest | 3 résultats | 0 | 2,65 s |

Ces valeurs utilisent uniquement les trois premières captures. Les nouveaux
résultats du quatrième lancement n'en font pas partie.

Le journal a été enregistré à **19:05:42.186552 UTC**, avant le lancement
observé du processus à **19:05:42.211452 UTC**. Une lecture indépendante l'a
également retrouvé pendant que le run était encore begun et Maven en cours.
La sortie du processus est observée à 19:06:57.100596 UTC ; les nouveaux
rapports sont reçus à 19:06:59.370426 UTC.

Résultat : **deux XML, deux observations de classes et huit exécutions de
méthodes**, sans échec, erreur ou méthode ignorée. Il s'agit des deux mêmes
classes sélectionnées ; la suite complète n'est pas annoncée.

Le registre contient désormais **quatre runs, huit observations et 32
exécutions des mêmes huit méthodes**, avec une seule décision préexécution.
Les trois premiers runs restent inchangés et sans décision ajoutée après coup.
Une nouvelle copie figée est conservée dans
data/processed/prospective-snapshot-features-2026-10-31.sqlite.

## Les problèmes rencontrés et leur solution

**Le résultat futur pouvait contaminer un calcul.** Le cutoff est le début
stocké du run, pas une date fournie librement. La réception doit être
strictement antérieure ; les résultats du run courant sont exclus.
La décision contient une capture logique cohérente des lignes effectivement
lues et son empreinte, avant le lancement.

**Une classe peut avoir plusieurs observations.** Tous les groupes répétés
restent à réviser. Les observations entièrement ignorées ne deviennent pas
des réussites. Une valeur manquante n'est pas remplacée par zéro.

**Une décision devait rester figée même pendant Maven.** La protection du
collecteur ne concernait initialement que les runs finalisés. L'extension
interdit désormais modifications, suppressions et remplacements de décision
dès l'insertion. Un garde supplémentaire bloque INSERT OR REPLACE du contexte
du run, qui aurait sinon pu contourner un déclencheur DELETE.

**Java 8 ne démarrait pas dans la mémoire disponible.** La première tentative
lp-20261031-04-history a échoué aux sondages de version, avant begin, avant
toute décision et avant les tests. Le diagnostic JVM mentionnait une allocation
automatique correspondant à un tas d'environ 4 Go et des bitmaps GC impossibles
à allouer. Ses journaux/JSON ont été conservés.

Une option --java-max-heap-mb permet maintenant de passer -Xmx512m aux JVM
enfants via JAVA_TOOL_OPTIONS. Le nouvel identifiant évite de remplacer les
preuves de l'essai interrompu. Le processus parent, Java global, le POM et
les sources de tests n'ont pas été modifiés. Ce réglage concerne le tas Java,
pas une limite universelle de mémoire ; certaines options explicites peuvent
avoir priorité.

**Les tests Windows dépendent aussi du contexte d'exécution.** Une revue dans
un contexte agent restreint a encore rencontré taskkill « Accès refusé » dans
deux anciens tests d'arrêt de processus. Les nouvelles vérifications de
variables, journal et mémoire y passent. La validation principale et son
résultat exact sont consignés dans verification.json. La logique d'arrêt
Windows n'a pas été modifiée par cette étape ; la réserve déjà documentée
sur les arrêts non confirmés reste applicable.

## Vérifications et limites

La première suite complète a passé 240 tests avant l'ajout de l'option mémoire.
La **suite complète finale passe 244 tests en 226,450 secondes**, dont
55 nouveaux cas au total : 42 de variables/journal, 9 d'intégration du journal
et 4 de mémoire Java. Les anciens tests n'ont pas été modifiés.
Les nouvelles vérifications portent notamment sur le cutoff strict, les
projets/dépôts distincts, les répétitions, les durées NULL/zéro, les réceptions
exaequo, les transactions annulées et l'immuabilité avant lancement.
Les tests de l'option mémoire vérifient aussi la conservation de l'environnement
parent et de ses options. La suite finale est archivée dans
data/processed/features/2026-10-31/tests-final.log.

Les empreintes XML et leurs compteurs sont vérifiés indépendamment, ainsi que
les anciens enregistrements, la base figée et les deux hashes du journal.
La validation temporelle confirme décision avant processus avant réception.

Le lot reste petit, sans échec et concentré sur le même projet. La quatrième
exécution répète un commit déjà testé : elle vérifie l'intégration, pas une
généralisation statistique. Aucun rappel, APFD, gain de temps ou score appris
n'est annoncé. Les fins historiques RTPTorrent restent manquantes.

## Prochaine étape

Élargir les classes et changements étudiés, avec des échecs exploitables ;
ajouter les variables liées au diff Git ; définir les méthodes simples de
comparaison et les périodes d'évaluation. La sélection des projets, les
identités et les conditions de réutilisation restent à consolider avant
un entraînement utile.
