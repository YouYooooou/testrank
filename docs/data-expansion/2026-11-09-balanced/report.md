# TestRank — collecte alternée et nouveau découpage, 9 novembre 2026

J'ai réalisé les étapes suivantes : collecter **dix versions supplémentaires**
encore absentes du registre, expliquer les nouveaux échecs, puis préparer un
nouveau découpage où **LittleProxy et jade4j figurent dans chaque ensemble**.

Le lot apporte **125 rapports de classes et 655 cas rapportés, dont 10 ignorés**.
Les dix captures sont complètes. Le registre contient maintenant **26 tentatives,
262 observations de classes et 1 362 cas rapportés**. Aucun modèle n'a été entraîné.

## 1. Le problème que nous voulions traiter

Dans le découpage précédent, l'apprentissage et la validation contenaient
seulement LittleProxy, tandis que le test contenait seulement jade4j. Il était
difficile de distinguer un effet du temps d'un effet du changement de logiciel.

J'ai donc préparé cinq versions pour chaque projet, exécutées en alternance :

```text
LittleProxy 1 → jade4j 1 → LittleProxy 2 → jade4j 2 → … → LittleProxy 5 → jade4j 5
```

Ce sont d'anciens commits Git exécutés localement aujourd'hui, pas de nouvelles
versions publiées ni une reproduction des anciens jobs Travis. Chaque couple
projet/commit était absent du registre au début de cette campagne. Plusieurs
commits LittleProxy modifient surtout le POM ou la documentation : dix nouveaux
identifiants ne représentent pas dix modifications fonctionnelles indépendantes.

LittleProxy reste notre logiciel de proxy web ; jade4j fabrique du HTML à partir
de patrons de page. Nous utilisons leurs propres tests pour développer TestRank.

## 2. Préparation avant les résultats

Les revues de sources ont été réalisées le 8 novembre et conservées sans
modification. Le [protocole de collecte](protocol.md) a été figé le **9 novembre
à 09:11:14 UTC**, avant le premier lancement de ce lot.

| Projet | Population constante | Attente de sources par version |
|---|---:|---:|
| LittleProxy | 5 classes | 13 méthodes, aucune ignorée |
| jade4j | 20 classes | 118 méthodes, dont 2 déjà ignorées |

La classe jade4j ReaderTemplateLoaderTest n'existe pas encore dans les versions
retenues ; elle est donc absente de toute cette sélection. Ce choix a été fait
d'après les sources avant les nouveaux résultats. Les totaux réellement observés
ont été vérifiés dans les XML, sans être forcés à partir des annotations.

Les deux copies d'exécution sont neuves, sans espace dans le chemin :

```text
C:\testrank-workspaces\2026-11-09-balanced\LittleProxy
C:\testrank-workspaces\2026-11-09-balanced\jade4j
```

Le JDK 8 et Maven 3.9.10 sont conservés. LittleProxy garde le fork configuré
par son POM ; jade4j garde `forkCount=0`. Le tas demandé via l'environnement
est 512 Mio, tandis que LittleProxy conserve son `Xmx1g` explicite : il ne
faut pas assimiler la demande au maximum effectif du fork.

L'encodage par défaut est conservé et relevé dans les XML : **Cp1252**, sur
Windows. Le protocole avait signalé qu'un ancien lecteur d'attendus jade4j
dépend de cet encodage. Les retours à la ligne des fichiers Git sont conservés
avec `core.autocrlf=false` seulement dans ces clones. Les sources, tests, POM
et délais JUnit ne sont pas modifiés.

Chaque décision et ses cinq ordres simples sont enregistrés avant Maven.
Les historiques de chaque nouveau clone commencent à zéro, puis utilisent
1, 2, 3 et 4 résultats antérieurs du même projet. Les anciens clones et les
diagnostics restent hors de ces variables. Chaque dossier `target` a été
archivé entièrement après sa capture, y compris les deux derniers.

Revues figées : [LittleProxy](../2026-11-08-balanced/littleproxy-source-review.md)
et [jade4j](../2026-11-08-balanced/jade-source-review.md).

## 3. Résultats réels des dix captures

| Ordre | Projet / commit | XML | Cas rapportés | Ignorés | Échecs de vérification | Erreurs de méthode | Sortie Maven |
|---|---|---:|---:|---:|---:|---:|---:|
| 1 | LittleProxy `7bf4483` | 5 | 13 | 0 | 0 | 1 | 1 |
| 2 | jade4j `f2e2d5f` | 20 | 118 | 2 | 2 | 0 | 1 |
| 3 | LittleProxy `098e16a` | 5 | 13 | 0 | 0 | 1 | 1 |
| 4 | jade4j `b91f08a` | 20 | 118 | 2 | 0 | 0 | 0 |
| 5 | LittleProxy `904aea3` | 5 | 13 | 0 | 0 | 0 | 0 |
| 6 | jade4j `b92f378` | 20 | 118 | 2 | 0 | 0 | 0 |
| 7 | LittleProxy `27dc4f4` | 5 | 13 | 0 | 0 | 0 | 0 |
| 8 | jade4j `5a7f2c7` | 20 | 118 | 2 | 0 | 0 | 0 |
| 9 | LittleProxy `b92ed54` | 5 | 13 | 0 | 0 | 0 | 0 |
| 10 | jade4j `ea6ef5b` | 20 | 118 | 2 | 0 | 0 | 0 |
| **Total** | | **125** | **655** | **10** | **2** | **2** | — |

Les 645 cas non ignorés comprennent 641 cas sans échec rapporté, deux échecs
de comparaison et deux erreurs de délai. Ils ne représentent pas 645 méthodes
différentes : nous avons exécuté les mêmes populations sur plusieurs versions.

Une sortie Maven 1 a été conservée dès lors que les rapports et la population
étaient complets. Aucun run n'a été remplacé pour masquer un échec, et aucun
arrêt pour absence de rapports n'a été nécessaire dans ce lot.

## 4. Les échecs, expliqués simplement

### LittleProxy : deux dépassements de délai

La méthode `testAnswerBadRequestInsteadOfEndlessLoop` dépasse le délai JUnit
de cinq secondes dans les deux premières captures. Elle rapporte ensuite :

```text
5,111 s avec timeout → 5,098 s avec timeout → 4,616 s → 3,706 s → 3,932 s
```

Les cinq fichiers de tests sont identiques sur ces versions. La trace abrégée
pointe vers l'appel HTTP local. Les changements de POM, les caches, les
initialisations, DNS et la charge du PC ne sont pas isolés : nous ne pouvons
pas attribuer la variation à une correction précise ou compter cinq défauts.
Ce n'est pas non plus une répétition à commit fixe permettant de mesurer un
taux d'instabilité. L'[analyse détaillée](littleproxy-outcome-analysis.md)
conserve les XML, les journaux et les limites.

### jade4j : les textes attendus sont mal décodés

Au premier commit, deux méthodes de CompilerTest échouent : `reportedIssue90`
et `mixinWithComplexParameter`. Leur texte attendu est stocké en UTF-8 mais lu
avec l'encodage Windows par défaut, Cp1252. Par exemple, le signe euro `€`
est interprété comme plusieurs caractères dans l'attendu. La sortie réelle
du générateur conserve le signe correct ; la comparaison du test échoue.

Au commit suivant, le lecteur du test indique explicitement UTF-8. Le code
de production et les ressources de ces cas restent identiques entre ces deux
versions. Les quatre captures suivantes passent, avec un encodage JVM toujours
Cp1252. La modification est celle déjà présente dans le dépôt historique ;
notre campagne a conservé le contexte prévu.

L'[analyse jade4j](jade-outcome-analysis.md) recoupe les octets, sources et XML.
Elle explique aussi pourquoi afficher un journal Cp1252 comme de l'UTF-8 peut
inverser visuellement l'impression de corruption : le XML est la référence
utilisée pour examiner les chaînes.

Les quatre cas problématiques correspondent à **trois observations de classes
en échec**, car les deux comparaisons jade4j appartiennent à la même classe
dans la même capture. Les labels observés restent 1. Les explications sont
conservées séparément dans [outcome-annotations.json](outcome-annotations.json),
sans être ajoutées aux variables d'entrée du futur modèle.

## 5. Nouveau découpage : les deux projets sont présents partout

La règle de découpage était incluse dans le protocole avant les captures.
Après réception, son protocole complet a été finalisé à **09:23:57 UTC** avec
l'empreinte réelle du nouveau snapshot et un lien vers le plan initial.
Cette finalisation n'est pas antidatée : le SHA du fichier final ne pouvait
pas être connu avant de produire les données.

Les dix nouveaux groupes sont séquentiels et ne recouvrent pas les quatre
anciens blocs. Nous obtenons 14 blocs ; la règle existante les répartit en
8 pour train, 2 pour validation et 4 pour test. Ses pourcentages cibles
concernent les blocs, pas les lignes.

| Ensemble | LittleProxy | jade4j | Total | Observations de classes en échec |
|---|---:|---:|---:|---:|
| Apprentissage / train | 25 | 154 | **179** | 7 |
| Validation | 5 | 20 | **25** | 0 |
| Test | 10 | 40 | **50** | 0 |
| **Total** | **40** | **214** | **254** | **7** |

Une observation correspond à une classe dans une capture. Les sept lignes
positives du registre préparé concernent trois classes distinctes : la même
classe LittleProxy est en échec dans cinq captures, et deux classes jade4j
ont chacune une capture en échec.

![Présence de LittleProxy et jade4j avant et après dans chaque partition](figures/repartition-projets.png)

Le problème « LittleProxy seulement dans le passé, jade4j seulement dans le
test » est corrigé pour cette nouvelle préparation. Les quantités restent
différentes, car jade4j fournit davantage de classes par capture ; cela ne
constitue pas un échantillon statistiquement équilibré ni un test sur un
projet jamais vu.

**C'est une nouvelle version du découpage.** Les anciennes 114 observations
de test et cinq de validation passent dans le train de cette fenêtre élargie.
L'ancien snapshot, son protocole et son split restent inchangés, consultables.
Nous ne prétendons pas conserver leur ancien rôle de test à l'écart.

Le mode reste un historique progressif : un résultat antérieur déjà reçu
peut servir aux variables d'une décision suivante, sans entraîner les paramètres
sur les réponses de test. La [politique liée au nouveau snapshot](../../data-splits/2026-11-09-balanced/protocol.md)
décrit le lien avec le préenregistrement.

## 6. Pourquoi ne pas annoncer un score de modèle ?

Les périodes de validation et de test sont **entièrement sans échec observé**.
Nous avons gardé l'allocation fixée, sans déplacer des exemples pour y placer
des échecs. Sans classe en échec, le rappel des échecs n'a pas de dénominateur
utilisable dans ces ensembles : nous le laissons inconnu.

Les échecs connus sont concentrés dans le train et restent peu variés :
timeouts d'une même classe, scénario de test incorrect et problème de lecture
d'attendus. Ils ne constituent pas un inventaire de défauts fonctionnels
distincts. L'APFD n'est donc pas calculée. Le manifeste indique
`technical_split_valid=true` et `training_ready=false` ; aucun modèle entraîné,
aucun gain CI ni généralisation n'est annoncé.

## 7. Ce que les cinq règles simples avaient enregistré

Les cinq ordres de référence ont été enregistrés avant chaque Maven. Nous
avons ensuite simulé leurs rangs sur les résultats reçus. Pour les trois
captures ayant une classe en échec :

| Capture | Rang de la classe échouée dans la liste déclarée | Règle échecs passés d'abord | Aléatoire préenregistré |
|---|---:|---:|---:|
| LittleProxy 1 | 3 | 3 | 1 |
| jade4j 1 | 1 | 1 | 10 |
| LittleProxy 2 | 3 | 1 | 1 |

La règle historique retrouve donc la classe LittleProxy après son premier
échec. Ces rangs restent des simulations, avec une seule graine aléatoire.
DirectRequestTest était déjà annoncée première par Surefire dans les cinq
captures réelles LittleProxy. Ces tableaux ne démontrent aucun temps gagné.
Le [résumé des cinq règles](recorded-baselines.json) garde aussi les captures
sans échec avec leurs métriques inconnues.

## 8. État des données et contrôles

| Registre principal | Avant | Après |
|---|---:|---:|
| Tentatives | 16 | **26** |
| XML / observations de classes | 137 | **262** |
| Cas de méthodes rapportés | 707 | **1 362** |
| Décisions préexécution | 13 | **23** |
| Lignes avec éléments préparatoires requis | 129 | **254** |

Les 1 362 cas comprennent 20 ignorés. La qualification garde 265 lignes :
262 observations réelles et les trois classes attendues sans résultat dans
l'ancienne tentative jade4j du 4 novembre. Onze lignes restent exclues.
Il y a 21 groupes projet/commit, dont 18 avec lignes préparées.

**79 tests ciblés passent** en 26,780 secondes le 9 novembre. Le code métier
du pipeline est inchangé ; la dernière suite complète reste celle du
8 novembre, avec 410 tests réussis. Les scripts de campagne, revues, preuves,
exports, annotations et documentation sont les ajouts de cette étape.

La [vérification indépendante](verification.json) recoupe tous les 262 XML,
les 1 362 cas, le schéma et les anciennes lignes, les sources Git et POM,
les historiques séparés 0→1→2→3→4, les dix archives target et le nouveau split.
Les [contrôles finaux](validation.json) consignent les empreintes et rejeux.

```text
Snapshot : data/processed/expansion/2026-11-09-balanced/prospective-snapshot-balanced-2026-11-09.sqlite
SHA-256 : e67b0f8ca33a4daf7393395eb97f19d9a35458db11d9ab75aad967ca47d156cc
Split : data/processed/temporal-splits/2026-11-09-balanced/split.json
```

Les données détaillées restent locales sous data/processed. Les scripts de
préparation commencés le 8 novembre sont dans tmp/balanced_nov8 ; le protocole,
les captures et les sorties du 9 novembre portent leur date réelle.

La suite doit viser des observations ultérieures et des échecs qualifiés
permettant réellement d'évaluer la détection. Le nouveau découpage résout
la séparation totale des projets, mais ne suffit pas à mesurer cette capacité.
