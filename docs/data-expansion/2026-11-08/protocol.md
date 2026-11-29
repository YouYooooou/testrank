# Extension jade4j — 8 novembre 2026

Préenregistrement UTC : **2026-11-08T11:26:27.266280+00:00**.
Le JSON fixe les cinq identifiants et parents complets avant tout Maven.

## Population choisie d'après les sources

Cinq commits successifs : dd99bc8 → b1b95a4 → 12a7ee7 → 5ec464d → bb914e5.
Les descendants disponibles de bb914 portent surtout des versions/reverts de POM ;
la chaîne choisie comprend des changements de traitement des chemins.
**21 classes** non paramétrées, comprenant les trois classes du lot précédent.
La lecture indique 122 annotations Test et 2 méthodes Ignore par version ; les
comptages exécutés seront ceux des XML, pas une supposition issue des annotations.
Ce n'est pas la suite complète du projet. Aucune sélection d'après les résultats.

## Contexte et précautions

JDK 8 et Maven 3.9.10, tas demandé 512 Mio, forkCount 0 comme la reprise du 4 novembre.
Pas d'agent ni d'ordre Surefire explicite. Décision et cinq ordres simples
enregistrés avant chaque processus. Nouveau clone réservé à la collecte ordinaire,
historique initial 0 puis 1/2/3/4 si les observations précédentes sont admissibles.

Clone neuf **C:/testrank-workspaces/2026-11-08/jade4j**, sans espace : le helper de ressources
du projet utilise getResource(...).getFile() puis new File sans décodage d'URL.
Ce choix prévient un risque de chemin %20, sans corriger le code du projet.
core.autocrlf=false dans ce clone seulement conserve les octets des objets Git,
pour ne pas convertir les retours à la ligne des ressources sous Windows.
Les sources, tests et POM ne seront pas modifiés. Pas de Docker revendiqué.
Targets archivés entiers entre versions ; caches Maven et système partagés,
pause 5 s et mémoire avant/après relevée sans imposer la charge du PC.

## Continuer ou arrêter

Un échec de test avec XML et population complète reste une donnée : continuer
même avec sortie Maven 1, en conservant failure/error/skipped. Arrêter sur
absence de rapports, population manquante/inattendue/répétée/entièrement ignorée,
timeout, interruption ou erreur de collecte. Garder chaque tentative et préciser
les identifiants non tentés. Aucune reprise sous le même ID ni réécriture du plan.

Les cinq versions sont d'anciens codes exécutés aujourd'hui. Trois versions
figurent aussi dans l'ancien clone : elles devront rester groupées projet/commit
dans un futur découpage. Aucun entraînement, gain CI ou jeu temporel validé.

[Revue des sources](source-review.md) · [Paramètres exacts](protocol.json)
