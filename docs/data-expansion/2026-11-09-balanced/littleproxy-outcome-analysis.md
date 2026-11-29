# LittleProxy : qualification des résultats du lot alterné du 9 novembre 2026

Analyse terminée UTC : 2026-11-09T09:26:43.855840+00:00.

Cette analyse relit uniquement les cinq captures déjà achevées. Aucun Maven, aucune relance, aucune instrumentation ni modification de source, test ou POM n'a été effectué pour la produire. Le protocole et les revues antérieures restent figés.

## Résultat du sous-lot LittleProxy

**25 XML/observations de classes et 65 cas rapportés** : 63 cas sans échec signalé, deux `error`, zéro `failure`, zéro `skipped`. Il s’agit des mêmes treize méthodes sélectionnées exécutées sur cinq versions, pas de 65 méthodes distinctes. Les cinq captures sont complètes `finished_with_reports`. Les deux sorties Maven 1 sont conservées avec leurs XML.

Les deux erreurs portent exclusivement sur :

```text
org.littleshoot.proxy.DirectRequestTest.testAnswerBadRequestInsteadOfEndlessLoop
```

| Version | Sortie Maven | Résultat de cette méthode | Durée XML | Autres méthodes de la capture |
|---|---:|---|---:|---|
| `7bf4483` | 1 | TestTimedOutException, 5000 ms | 5,111 s | 12 sans échec rapporté |
| `098e16a` | 1 | TestTimedOutException, 5000 ms | 5,098 s | 12 sans échec rapporté |
| `904aea3` | 0 | Sans échec rapporté | 4,616 s | 12 sans échec rapporté |
| `27dc4f4` | 0 | Sans échec rapporté | 3,706 s | 12 sans échec rapporté |
| `b92ed54` | 0 | Sans échec rapporté | 3,932 s | 12 sans échec rapporté |

Un code Maven 1 ne signifie ici ni compilation impossible ni absence de rapports : il correspond aux erreurs des tests présents. La règle de poursuite sur population complète a été fixée avant les résultats.

## Ce que les XML établissent

Les deux rapports contiennent explicitement :

```text
error type="org.junit.runners.model.TestTimedOutException"
message="test timed out after 5000 milliseconds"
at org.littleshoot.proxy.DirectRequestTest.testAnswerBadRequestInsteadOfEndlessLoop(DirectRequestTest.java:47)
```

Le délai de 5000 ms est celui déclaré par `@Test(timeout = 5000)` dans les sources, conservé inchangé. Le superviseur global n’a pas déclaré de timeout : la collecte s’est achevée normalement avec une sortie Maven non nulle. La durée XML n’est pas un chronométrage des phases internes ni l’instant exact du déclenchement du délai.

La ligne 47 appelle `HttpClientUtil.performHttpGet` avec une URL locale visant le proxy lui-même. La trace abrégée ne montre pas les appels internes suffisants pour attribuer le coût à DNS, au démarrage Netty ou au client HTTP. Les options de traces complètes sont restées désactivées conformément au protocole.

Dans les cinq journaux `Running`, DirectRequestTest est annoncée en premier. Il s’agit de l’ordre observé, sans option Surefire explicite de contrôle. Les deux autres méthodes de cette classe et les quatre autres classes sélectionnées sont sans échec signalé dans chaque capture.

## Une nuance importante dans le premier journal

Le premier journal montre le début de l’arrêt immédiat du proxy par le thread `main`, puis des messages `NoHttpResponseException` et de nouvelle tentative HTTP dans le thread de test. Ces messages peuvent être une conséquence de la fermeture du proxy après expiration du délai. Leur présence après l’arrêt ne démontre pas qu’ils aient causé le dépassement initial.

Les horodatages du logger et sa numérotation relative ne donnent pas une borne certifiée du corps de méthode ou de l’initialisation préalable. On ne soustrait donc pas ces valeurs pour reconstituer artificiellement l’instant de timeout.

## Comparaison des versions : ce que cela ne prouve pas

Les cinq fichiers de tests sélectionnés sont identiques aux cinq commits. Le blob de DirectRequestTest est toujours `c5324e37c68190eb5942ab2dfd19e8b50f2c64cc`, SHA-256 `30766b9240cd89488192831fa789b19782e0c85c71ea5c9b6435c31c6f05a2c5`.

Entre le premier commit `7bf4483` et le quatrième `27dc4f4`, seuls `pom.xml` et `README.md` diffèrent ; les étapes comprennent des changements de version Maven et de documentation. Le dernier commit `b92ed54` ajoute un traitement des requêtes clientes mal décodées dans ClientToProxyConnection. Les trois dernières captures sans erreur ne sont pas une preuve que ce dernier changement ait corrigé les timeouts : la méthode passait déjà aux deux versions précédentes.

Nous observons une variation autour d’un budget de cinq secondes, avec deux dépassements puis trois résultats sans échec. Les commits restent différents : ce lot n’est pas une expérience de répétition au commit fixe et n’établit pas à lui seul un score d’instabilité. Il ne fournit pas davantage cinq modifications fonctionnelles indépendantes.

Les caches, la charge du PC, les initialisations de classes/bibliothèques et la résolution du nom de machine restent des influences possibles non isolées. Les destinations HTTP sélectionnées sont locales, mais cela n’élimine pas le coût éventuel d’une recherche de nom au démarrage. Aucune sonde n’a été ajoutée ; aucun résultat de la sonde précédente n’est utilisé pour écarter DNS dans ce lot. **La cause précise des deux dépassements reste indéterminée.**

## Contexte observé et prudence d’interprétation

- XML : Windows 11, Java `1.8.0_504`, encodage par défaut `Cp1252`, copie d’exécution `C:/testrank-workspaces/2026-11-09-balanced/LittleProxy`.
- Sources : JUnit 4.12, Surefire 2.19.1, cible Java 1.7 ; aucun agent, aucun ordre Surefire explicite, aucun forkCount ajouté à la commande. Le défaut du plugin est une JVM de tests séparée.
- Le runner demande 512 Mio via JAVA_TOOL_OPTIONS, mais le POM conserve `-Xmx1g`. La présence de la notice JAVA_TOOL_OPTIONS dans le log ne prouve pas un maximum effectif de 512 Mio dans la JVM de tests.
- Le test HTTPS possède déjà une limite d’assertion : il contrôle la cause SSL quand une exception est levée, sans échec explicite si aucune exception n’arrive. Un statut vert n’est pas une certification de couverture complète.
- StopProxyTest appelle stop/abort ; il ne prouve pas la disparition instantanée de tous les threads. Aucun essai supplémentaire n’a été ajouté pour modifier ces constats.

## Conséquence pour les données de TestRank

Le label observé de DirectRequestTest est conservé à 1 dans les deux premières captures et à 0 dans les trois suivantes. Les 20 autres observations de classes restent sans échec signalé. Cette qualification n’efface ni erreur ni durée et ne transforme pas un timeout en réussite.

Ces deux occurrences ne démontrent pas deux défauts logiciels distincts. Elles restent classées comme **dépassements de délai observés, cause non établie**. Elles peuvent servir à étudier le résultat de test dans son contexte déclaré, avec cette réserve, mais ne justifient ni APFD de fautes distinctes, ni précision de modèle, ni gain de CI. Les durées ci-dessus ne sont pas des mesures de temps gagné.

## Traçabilité

Les octets XML ont été relus depuis les archives du registre et contrôlés par SHA-256 et taille. Les compteurs, statuts, méthodes et versions ont été recoupés avec le registre ; les empreintes des logs concordent avec les métadonnées de capture.

| Run | SHA-256 du XML DirectRequestTest |
|---|---|
| `littleproxy-balanced-20261109-01-7bf4483` | `604129409b079a2aafcc39419fca04e62a0945f60cb3b49837840806be8100d7` |
| `littleproxy-balanced-20261109-02-098e16a` | `79ca324a8307f857f572546b59ac04584f0b19add27ed67de80e3cf236f878a0` |
| `littleproxy-balanced-20261109-03-904aea3` | `e4c304b0064e4715a760a920406163cf9b6d518485f86aaadb5a8bf1ece80109` |
| `littleproxy-balanced-20261109-04-27dc4f4` | `d56b9f251dd675fdc2c98f33c19b81b686d3ac4be0483f43ddbeafcb24bbc1f5` |
| `littleproxy-balanced-20261109-05-b92ed54` | `e5f2770cc7a4c791d92c89778ef457075a4e658cef4c7427cddd3c92c7f720aa` |

| Run | SHA-256 du journal Maven |
|---|---|
| `littleproxy-balanced-20261109-01-7bf4483` | `985a6a181f9ee0ad018e3e1112749c81d44cc3e87e1cf5a01d6987a73f6e2749` |
| `littleproxy-balanced-20261109-02-098e16a` | `799c9a133e1d61e3e904e14dcd030f3b7bb50ae6571784f42ea47a4f2dcb1c82` |
| `littleproxy-balanced-20261109-03-904aea3` | `9047f1d2af6fcca8b98b94a8bd953ab4b50c345d9ec82369db3b42f13e231114` |
| `littleproxy-balanced-20261109-04-27dc4f4` | `4f207a524f98650428cfee8528ded5bb9191d1ff0b74eede5dc3d7a0217ad4ef` |
| `littleproxy-balanced-20261109-05-b92ed54` | `49ed78866cf628180c9af557b76dec111e00d7d50bf8d80b7378a064ac6563c7` |

Les XML sont sous `data/processed/prospective.sqlite.reports/<run>/` ; les journaux et métadonnées sous `data/processed/expansion/2026-11-09-balanced/maven-runs/`. Les sources immuables, parents et empreintes figurent dans la [revue LittleProxy](../2026-11-08-balanced/littleproxy-source-review.json), avec son [explication lisible](../2026-11-08-balanced/littleproxy-source-review.md). Les paramètres exacts du lot sont dans le [protocole](protocol.json).
