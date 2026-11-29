# Revue LittleProxy avant collecte alternée — 8 novembre 2026

Cette lecture statique précède les nouvelles exécutions. Aucun Maven ni test Java n'a été lancé. Les cinq commits sont absents du registre principal de 16 tentatives au moment de la revue. Le clone source est resté propre au même HEAD.

## Cinq versions et population fixe

| Commit | Premier parent | Nature du changement | POM |
|---|---|---|---|
| `7bf4483b98e55f9b2dfecc9072fbb9f3632943cd` | `ee7c934145af5f0164128890c15cd28e4d20a1ba` | Retrait du parent OSSRH et réorganisation du POM. | 1.1.1-SNAPSHOT |
| `098e16a3b1f65e4f9843a2fcef3cf083666c210c` | `7bf4483b98e55f9b2dfecc9072fbb9f3632943cd` | Préparation de la release : POM. | 1.1.1 |
| `904aea3f7a9841b9c35f335cee6495686b7e2689` | `098e16a3b1f65e4f9843a2fcef3cf083666c210c` | Itération de développement suivante : POM. | 1.1.2-SNAPSHOT |
| `27dc4f448a5afa53656f8445edc7efe1f71e9e14` | `904aea3f7a9841b9c35f335cee6495686b7e2689` | Documentation README seulement. | 1.1.2-SNAPSHOT |
| `b92ed54a99cc18125cf074d803aac511ba9216c9` | `27dc4f448a5afa53656f8445edc7efe1f71e9e14` | Traitement de requête client invalide dans ClientToProxyConnection. | 1.1.2-SNAPSHOT |

**Cinq nouveaux SHA ne signifient pas cinq changements fonctionnels indépendants.** Les fichiers des cinq classes sélectionnées sont strictement identiques entre ces versions. Le choix suit les premiers parents immédiats avant dfdb375, sans sélection selon les issues des nouveaux essais.

| Classe qualifiée | Méthodes annotées | Ignorées |
|---|---:|---:|
| `org.littleshoot.proxy.impl.ProxyUtilsTest` | 6 | 0 |
| `org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest` | 1 | 0 |
| `org.littleshoot.proxy.DirectRequestTest` | 3 | 0 |
| `org.littleshoot.proxy.ProxyHeadersTest` | 1 | 0 |
| `org.littleshoot.proxy.StopProxyTest` | 2 | 0 |

**13 annotations par version**, et non les 15 méthodes des versions LittleProxy plus récentes : ProxyUtilsTest n’en comporte ici que six et DirectRequestTest trois. Aucune classe sélectionnée n’hérite de méthodes de test et aucun paramétrage/Ignore n’est déclaré. Les compteurs exécutés devront être confirmés dans les XML : 25 observations de classes et 65 cas sont seulement des attentes indicatives.

## Configuration envisagée

- JDK 8, compilation source/target 1.7 ; POM sans parent. Surefire 2.19.1, Compiler 3.6.0, JUnit 4.12, Netty 4.0.42.Final, Guava 18.0.
- Nouveau clone prévu : `C:/testrank-workspaces/2026-11-08-balanced/LittleProxy`, avec `core.autocrlf=false` dans cette copie seulement ; octets Git conservés, aucune source/POM/test corrigé.
- Maven 3.9.10, tas demandé de 512 Mio par environnement enfant, aucun `forkCount` ajouté à la commande. Le plugin local déclare un défaut 1 avec `${forkCount}` ; le POM conserve `-Xmx1g -XX:MaxPermSize=256m`. Le maximum effectif de la JVM de tests ne doit donc pas être présenté comme 512 Mio.
- Aucun agent de mesure ni ordre Surefire explicite. Le profil `release` contient skipTests=true mais ne possède pas d’activation automatique ; il ne doit pas être activé par la commande de collecte. La revue ne résout pas les settings/profils effectifs.

## Réseau, arrêts et limites

- Les URL exécutées par DirectRequestTest ciblent `127.0.0.1` ou `localhost`; la classe conserve ses trois délais JUnit de 5000 ms. Les proxies demandent le port 0, donc un port choisi par le système.
- ProxyHeadersTest utilise un MockServer local à port 0, puis un client via le proxy local. Les méthodes StopProxyTest démarrent aussi à port 0 et appellent stop/abort ; elles ne prouvent pas l’arrêt immédiat de tous les threads.
- ProxyUtilsTest manipule des chaînes/adresses/en-têtes en mémoire. ProxyToServerConnectionUtilsTest remplace le résolveur par un mock Mockito ; les noms de sites publics sont des données de parsing, pas des requêtes HTTP prévues.
- L’initialisation du proxy peut rechercher le nom de machine. Ce périmètre n’est pas un confinement réseau : résolution, bibliothèques et Maven peuvent faire des entrées/sorties. Les anciens timeouts variables restent un risque à conserver, sans augmenter les délais.
- Le helper HTTP ferme son client sur retour normal ; le chemin d’exception HTTPS peut contourner cette fermeture. Le test HTTPS vérifie la cause SSL quand une RuntimeException est levée, mais ne contient pas de fail explicite si aucune exception ne survient.
- Les ressources locales et l’ensemble des tests sont compilés par Maven même si seules cinq classes sont sélectionnées. Un échec de préparation ne doit pas être transformé en résultat de classe.
- Les JAR directs et plugins principaux examinés sont présents dans le cache, avec leurs empreintes dans le JSON. Cela ne certifie ni chaque dépendance transitive ni une exécution offline prête.

## Preuves

Le JSON conserve les cinq commits, tous leurs parents, les sources et POM par chemin/blob/SHA-256, les déclarations/méthodes, les ressources, les versions/configurations, les commandes Git neutralisées et le contrôle d’absence des HEADs dans le registre. Les objets commit, arbres racine et blobs sélectionnés ont été rehashés avec leur en-tête Git.

Aucun résultat de test, label, licence complète, modèle ou gain de CI n’est produit par cette revue. Les véritables issues restent à collecter sous le protocole fixé ensuite.
