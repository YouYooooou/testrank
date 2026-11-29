# TestRank : comprendre les délais variables — 2 novembre 2026

La prochaine étape a été réalisée : **répéter les tests sur une seule version
de LittleProxy pour examiner les dépassements de délai**. Le même premier
test dépasse cinq secondes dans le premier essai, puis réussit dans les deux
répétitions suivantes sans changement de code. Un contrôle d'ordre soutient
une sensibilité au contexte de démarrage. La cause exacte reste à établir.

## Pourquoi cette étape était nécessaire

Le lot du 1er novembre avait cinq erreurs JUnit réparties sur trois versions,
toutes dans DirectRequestTest. Nous avions simulé cinq classements à partir
des issues reçues. Or un test qui échoue pendant un démarrage lent n'établit
pas automatiquement une faute du code métier.

Nous devions donc garder **le même commit**, c'est-à-dire la même version Git,
et répéter l'exécution. Les trois anciennes versions différentes ne suffisaient
pas pour observer une variation à code fixe.

## Ce que j'ai fait

1. Lu les sources et les traces existantes. Les tests imposent eux-mêmes
   `@Test(timeout = 5000)` : le temps de démarrage du proxy compte dans ce budget.
   Les requêtes visent des adresses locales, mais la création du proxy peut
   aussi résoudre le nom de la machine et initialiser des ressources Netty.
2. Préenregistré cinq essais au commit **43ee962b0bb8f107409943670d49def683c2c082**.
   Les mêmes cinq classes, JDK 8, Maven et paramètres mémoire sont conservés.
   Le [protocole](protocol.md) et son JSON sont restés figés.
3. Créé un clone et une base de diagnostic séparés. Le registre principal de
   sept captures n'a pas changé. Entre les essais, chaque ancien dossier target
   a été déplacé entier dans des archives pour repartir sans classes compilées
   ni rapports périmés. Les dépendances Maven sont restées en cache.
4. Effectué trois répétitions de référence, appelées **baseline**, avec la même
   commande. Ajouté ensuite un essai demandant les traces d'erreurs complètes,
   puis un essai demandant l'ordre réel inverse des noms de classes.
5. Ajouté un auditeur Python qui vérifie les XML et résume les résultats par
   méthode, en séparant les répétitions de référence des essais de contrôle.
   Les compteurs et traces ont aussi été vérifiés indépendamment de ce module.

Les tests de référence conservent leur délai de **5 secondes**. Le superviseur
Maven possède un autre délai, global, de **300 secondes**. Celui-ci n'a pas été
atteint. Ni les sources de LittleProxy ni son POM n'ont été modifiés.

## Les résultats

Chaque essai a livré cinq rapports, cinq observations de classes et quinze
exécutions de méthodes. Au total : **5 lancements, 25 XML, 75 exécutions de
méthodes, une erreur de timeout, aucun failure ni skipped**.

| Essai | Conditions | Erreurs | Première méthode de DirectRequestTest, durée XML |
|---|---|---:|---:|
| 01 | Référence, ordre par défaut | 1 | 5,109 s, timeout |
| 02 | Même référence | 0 | 4,805 s, sans erreur rapportée |
| 03 | Même référence | 0 | 4,828 s, sans erreur rapportée |
| 04 | Traces complètes, ordre par défaut | 0 | 4,759 s, sans erreur rapportée |
| 05 | Traces complètes, ordre inverse des classes | 0 | 0,396 s, sans erreur rapportée |

La méthode concernée s'appelle
`testAnswerBadRequestInsteadOfEndlessLoop`. Son timeout du premier essai est
signalé à la ligne 50, pendant l'appel HTTP, après le démarrage du proxy et
avant la vérification du code de réponse attendu. Les quatre autres classes
et les autres méthodes ne rapportent aucune erreur dans ce lot.

Ces temps sont ceux rapportés par XML pour une méthode. Ils peuvent inclure
certaines préparations ou nettoyages ; ils ne représentent pas le temps complet
de compilation ou d'intégration continue. Le budget JUnit ne peut pas être
recalculé exactement à partir d'eux seuls. Un résultat à 4,805 secondes est
néanmoins proche du délai déclaré, contrairement au contrôle à 0,396 seconde.

Les lignes `Running ...` confirment que DirectRequestTest est **première**
dans les essais 01 à 04 et **dernière** dans l'essai 05. Le dernier ordre est :
ProxyUtilsTest, ProxyToServerConnectionUtilsTest, StopProxyTest,
ProxyHeadersTest, puis DirectRequestTest. D'autres tests ont donc déjà utilisé
le proxy et Netty avant elle dans ce contrôle.

## Ce que nous avons appris, et ce qui reste incertain

La même méthode présente une **variation de statut observée** dans les trois
baseline : error, puis deux résultats sans échec rapporté. Aucun changement
de commit ne l'explique. Les trois répétitions ne permettent pas de conclure
qu'elle échoue une fois sur trois en général.

Le contrôle où DirectRequestTest passe après les autres montre une durée
beaucoup plus courte pour sa première méthode. Cela soutient l'hypothèse d'un
coût initial ou d'un effet de contexte partagé. Mais un seul contrôle, placé
après les autres essais, ne distingue pas à lui seul chargement de classes,
initialisation Netty, résolution de noms, état partagé ou charge de la machine.
Un nouvel exécutable Java repart aussi avec une nouvelle JVM : les répétitions
ne prouvent pas que son compilateur JIT interne est déjà réchauffé.

Les anciens logs montrent aussi deux démarrages de proxys qui se chevauchent
après un timeout. Le code de démarrage attend un bind réseau avec
`awaitUninterruptibly()` : une interruption du thread ne garantit pas l'arrêt
du travail. Le nettoyage du test utilise une référence affectée après le retour
de `.start()` ; si ce retour tarde, ce nettoyage peut manquer cette instance.
C'est une piste de perturbation des méthodes suivantes, à vérifier davantage.

Un **thread** est une tâche exécutée dans la JVM ; un **bind** ouvre l'adresse
d'écoute du serveur. Une **pile d'appels**, ou stack trace, indique les fonctions
actives au moment de l'erreur. Une **fixture** est une préparation ou un nettoyage
autour d'un test. Un test dit **flaky** change d'issue à code et conditions
comparables ; ici, les conditions de la machine ne sont pas complètement
contrôlées, donc nous conservons un constat de variabilité plutôt qu'une cause
définitive ou une stabilité prouvée.

Le quatrième essai a réussi : demander les traces complètes n'a donc pas produit
de nouvelle pile d'erreur interne. La seule erreur de ce lot conserve une trace
abrégée. **L'expérience apporte une preuve de variation, pas un diagnostic
complet du composant responsable.**

## Problèmes rencontrés et solutions

- **Traces trop courtes** : Surefire 2.19.1 utilise trimStackTrace=true par
  défaut, limitant l'affichage aux lignes du test. Nouvelle option étroite
  `--full-test-stacktraces`, sans toucher aux sources Java ou au POM.
- **Besoin de tester réellement l'effet de contexte** : nouvelle option
  `--surefire-run-order`, avec trois valeurs autorisées. L'ordre est vérifié
  dans les logs ; ce n'est plus une permutation simulée.
- **Confondre une erreur observée avec un bug certain** : nouvel audit par
  méthode, avec preuves XML des timeouts et contrôles séparés des baseline.
  Les anciens résultats restent des observations valides dans leurs conditions.
- **Conflit entre journal et contrôle d'ordre** : lors de l'essai 05, le journal
  historique a conservé son ancien libellé « ordre Surefire non contrôlé »,
  alors que les métadonnées et les logs montrent explicitement l'ordre inverse.
  J'ai repéré ce conflit et ajouté après le lot un refus de combiner
  `--record-decision` avec un ordre Surefire explicite. Le simulateur exclut
  aussi ces contrôles. La ligne déjà enregistrée reste immuable et cet écart
  est documenté ; elle ne sert à aucune comparaison de classement.

Les empreintes du code réellement exécuté ont été contrôlées puis ses fichiers
archivés **avant** cette dernière correction. Le protocole, les paramètres
des essais, les XML et les anciennes décisions n'ont pas été réécrits.

## Les fichiers et leurs rôles

| Emplacement | Rôle |
|---|---|
| ml/scripts/run_maven_capture.py | Deux nouvelles options étroites et garde sur le journal avec ordre explicite. |
| ml/scripts/audit_timeout_repeats.py | Lecture seule du protocole et de la base figée, vérification XML, résultats et variabilité. |
| ml/scripts/evaluate_comparisons.py | Exclut les contrôles d'ordre explicites du simulateur existant. |
| ml/tests/test_timeout_runner_options.py | Vérifie options, provenance, valeurs refusées et incompatibilité du journal. |
| ml/tests/test_timeout_repeats.py | Vérifie résultats, archives, couverture, chronologie et séparation des modes. |
| docs/data-diagnostics/ | Guide, protocole et explications de cette étape. |
| data/processed/timeout-diagnostics/2026-11-02/ | Registre séparé, snapshot, logs Maven, XML, ressources et code exécuté archivé. |

Le registre principal reste à **7 captures, 23 observations et 76 exécutions**.
Le registre diagnostique séparé contient les **5 nouvelles captures, 25
observations et 75 exécutions**. Ces nombres ne sont pas fusionnés en un jeu
d'apprentissage. La copie figée diagnostique porte le SHA-256
**4e29dd284eaf3cfdf11a4a23700d945f00d839fda638d6256569f769eb8948b1**.
Cette empreinte identifie ses octets ; ce n'est pas une attestation externe.

Le nouvel auditeur a retrouvé les mêmes issues et compteurs que les deux
vérifications indépendantes. Il vérifie aussi que les options et la commande
réelles correspondent au mode annoncé : un essai avec ordre inverse ne peut
pas se faire passer pour une répétition de référence.

Le [guide](../README.md) donne les commandes actuelles. Le
[contrôle indépendant](verification.json) conserve les heures, options, ordres
réels et résultats. Le [recoupement XML indépendant](xml-verification.json)
vérifie les vingt-cinq archives et les détails des méthodes.

## Validation du travail

La suite complète finale passe **327 tests Python en 269,270 secondes**.
Elle contient 32 cas supplémentaires par rapport aux 295 précédents :
24 pour l'audit diagnostique, 7 pour les options/gardes du runner et un pour
l'exclusion des contrôles d'ordre par le simulateur. Les cinq vrais Maven
décrits plus haut sont distincts de ces tests Python sur fixtures temporaires.

Le [résultat de validation](validation.json) conserve la commande et l'empreinte
du journal, les contrôles de syntaxe, des JSON et des liens, ainsi que le rejeu
des anciennes comparaisons. Leurs résultats restent identiques ; le contrôle
05 est désormais explicitement non évaluable par ce simulateur. Aucun ancien
résultat n'a été réécrit pour obtenir cette validation.

## La prochaine étape

Il reste à localiser précisément le coût du premier test : par exemple des
captures ciblées des threads de la JVM de test à son démarrage, ou une mesure
séparée de l'initialisation, de la résolution du nom local et de la requête HTTP.
Il faudra définir un nouveau protocole, avec davantage de répétitions et des
ordres contrebalancés, pour distinguer effet d'ordre et évolution des caches.

Ce constat renforce aussi une limite de la simulation du 1er novembre : réutiliser
la même issue sous tous les ordres suppose qu'elle ne change pas avec le
contexte. Nous ne pouvons pas transformer les anciens rangs simulés en gain
réel. Avant un modèle, il faut enrichir la collecte, qualifier ces conditions
d'exécution et définir un jeu temporel. Aucun entraînement n'a été lancé ici.
