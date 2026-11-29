# Mesure des phases à commit fixe — 4 novembre 2026

Préenregistrement UTC : **2026-11-04T11:06:08.544860+00:00**. Le JSON fixe les
huit identifiants, les classes, les chemins et les paramètres exacts.

Même commit LittleProxy43ee962, cinq classes et quinze méthodes indicatives.
Séquence contrebalancée **A B B A B A A B** : A demande alphabetical (Direct
premier), B reversealphabetical (Direct dernier). Quatre essais par contexte,
position moyenne4,5 dans chacun. Les logs Running devront confirmer les ordres.

Un agent JVM local chronomètre le corps et des appels précis : démarrage du
proxy, hostname, construction du client HTTP, execute, consume et close.
Les fichiers source et le POM restent identiques ; le bytecode est transformé
en mémoire. Les données sont donc des diagnostics instrumentés séparés,
jamais une collecte ordinaire ni un entraînement. Aucune décision de classement
n'est enregistrée. Le délai JUnit5s reste inchangé ; délai Maven300s.

La sonde utilise nanoTime et un token d'invocation ; les événements sont
bufferisés et écrits à la fermeture de la JVM. Les retours manquants restent
inconnus. Un retour après timeout ne transforme pas un error XML en succès.
Les fixtures Before/After et l'instant exact du deadline JUnit ne sont pas mesurés.
Les phases peuvent s'emboîter : ne pas les additionner comme des coûts disjoints.

Même JDK8 et Maven3.9.10, tas demandé512Mio dans l'environnement enfant ;
le POM conserve son Xmx1g. Le tas maximum rapporté par la JVM sera conservé
si la sonde le fournit. Les dossiers target sont archivés entre essais,
les dépendances et caches système restent partagés. Pause5s, mémoire
avant/après relevée ; pas de charge machine imposée.

Les résultats seront descriptifs, groupés par méthode et contexte avec
effectifs, médianes, absences et intervalles incomplets. Ils n'établiront pas
un gain TestRank ou une causalité générale. Aucun scénario n'est remplacé
silencieusement s'il échoue. Tout écart sera consigné sans réécrire ce plan.
