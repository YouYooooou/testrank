# Diagnostic des délais à version fixe — 2 novembre 2026

Préenregistré à **2026-11-02T11:32:13.678297+00:00**, avant tout Maven de ce lot.

Objectif : répéter les tests au commit 43ee962, puis recueillir des piles
d'appels complètes et un contrôle d'ordre. Aucune correction du code testé,
aucun changement du POM ou du délai JUnit de 5 secondes.

Les cinq classes sont les mêmes que le lot du 1er novembre. Le protocole JSON
énumère leurs noms complets, les identifiants des cinq runs et les paramètres.

| Essais | Mode | Variation prévue |
|---|---|---|
| 01, 02, 03 | baseline | Même commande Maven, même commit, mêmes cinq classes |
| 04 | full_stacktrace | Ajouter -DtrimStackTrace=false, ordre par défaut |
| 05 | order_control | Piles complètes et -Dsurefire.runOrder=reversealphabetical |

L'ordre réellement annoncé dans les logs sera vérifié. Le dernier essai doit
placer DirectRequestTest après des classes démarrant déjà le proxy. Ce contrôle
explore un effet de contexte/démarrage ; il n'est pas une mesure de gain TestRank.

JDK 8.0.504+1 et Maven 3.9.10 sont réutilisés. L'option enfant demande 512 Mio,
sans remplacer le -Xmx1g Surefire explicite du POM. Le délai global reste
300 secondes. Un clone et une base de diagnostic séparés préservent l'ancien
lot. Avant chaque version répétée, target est absent : le dossier précédent
est déplacé dans une archive vérifiée. Les dépendances Maven peuvent rester
en cache. Pause de cinq secondes entre les lancements.

Les résultats des trois baseline seront examinés par méthode : succès,
failure, error, skipped et preuve XML d'un timeout. Les résultats instrumentés
restent séparés. Toutes les tentatives prévues sont rapportées, y compris
absentes ou incomplètes, sans les remplacer silencieusement.

Trois répétitions ne prouvent pas une fréquence d'erreur fiable ni une stabilité.
Un changement d'issue à code fixe établit une variabilité observée ici ; il ne
suffit pas à désigner DNS, Netty ou la machine comme cause. Un ordre différent
change plusieurs aspects du contexte. Les traces pourront étayer une cause,
sans convertir automatiquement chaque timeout en bug distinct.

La charge de la machine n'est pas imposée. La mémoire disponible est relevée
avant/après les runs, sans test de charge concurrent. Le registre diagnostique
ne remplace pas les données du 1er novembre et n'alimente aucun entraînement.

Les deux fichiers de protocole resteront figés ; les écarts seront consignés
dans un bilan séparé après exécution.
