# Première collecte jade4j — 4 novembre 2026

Préenregistré à **2026-11-04T11:06:08.549337+00:00** UTC, avant tout Maven jade4j.
La [revue statique](source-review.md) et son JSON identifient les objets lus.

Trois commits premiers parents consécutifs :12a7ee7→5ec464d→bb914e5.
Trois classes fixées :ArgumentSplitterTest5méthodes, JadeEscapeTest1,
BooleanUtilTest1. Les packages, SHA complets, parents et identifiants sont
dans le JSON. Les sources de ces tests sont identiques sur les trois versions.

Nouveau clone isolé, même JDK8, Maven3.9.10, heap demandé512Mio,
délai global600secondes par tentative. Le cache de dépendances est incomplet :
téléchargements attendus, résultat de compilation non garanti. Le parent Maven
peut aussi exécuter Enforcer avant les tests. Aucun POM ou test modifié.

Avant chaque Maven : décision avec historique disponible, diff premier parent
et cinq classements simples enregistrés via --record-decision/--change-base.
Aucun ordre imposé et aucune instrumentation. Historique admissible attendu
0/1/2 par classe seulement si les captures précédentes sont complètes.

Le registre principal est étendu, jamais réinitialisé ; les sept captures
existantes et leurs décisions restent identiques. Target est archivé avant
chaque changement de commit, pause5s. Neuf observations et vingt-et-une
exécutions de méthodes sont indicatives jusqu'à lecture des XML.

Un échec de build ou une collecte refusée reste visible. Une éventuelle reprise
sera documentée sous un nouvel identifiant, sans retoucher ce plan. Les nouveaux
lancements ne reconstituent pas les fins Travis manquantes. La collecte sert
à vérifier le pipeline sur un second projet ; aucun modèle n'est entraîné.
