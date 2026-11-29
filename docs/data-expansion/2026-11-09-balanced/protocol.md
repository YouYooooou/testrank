# Collecte alternée LittleProxy/jade4j — 9 novembre 2026

Préenregistrement UTC : **2026-11-09T09:11:14.515971+00:00**.
Les revues statiques du 8 novembre sont conservées ; seuls les dossiers
d'exécution et sorties prennent la date du 9 novembre avant tout essai.

Dix captures : L1/J1/L2/J2/L3/J3/L4/J4/L5/J5. Chaque projet suit cinq premiers
parents consécutifs, tous absents comme groupes projet/HEAD du registre.
LittleProxy : cinq classes, 13 annotations par version, aucun Ignore.
jade4j : vingt classes, 118 annotations dont deux Ignore par version.
Attentes indicatives : 125 XML/observations, 655 cas dont dix ignorés ; les
résultats réels et populations seront contrôlés sans forcer le total de méthodes.

JDK 8, Maven 3.9.10, tas demandé 512 Mio. LittleProxy conserve le fork de son
POM (CLI None, argLine Xmx1g intact) ; jade4j conserve forkCount=0. Clones neufs
sans espace, core.autocrlf=false local, sources/tests/POM inchangés. Encodage
par défaut conservé et relevé : le premier commit Jade possède un lecteur
de fichier de test dépendant de cet encodage, corrigé en UTF-8 au suivant.
Les délais JUnit restent ceux du projet ; délai superviseur 600 s.

Décision avant processus, pas de sonde ni ordre Surefire explicite. Historiques
propres à chaque nouveau clone attendus 0/1/2/3/4. Targets archivés entiers
entre deux versions d'un projet ; caches et charge PC non contrôlés.
Continuer après un échec avec XML/population complète, y compris sortie1 ;
arrêter sur absence de rapports, population ambiguë, délai global ou interruption.
Conserver chaque tentative, aucun remplacement sous le même ID.

La règle du nouveau découpage est figée dans le JSON avant ces issues.
Si dix nouveaux blocs indépendants s'ajoutent aux quatre existants, l'allocation
60/20/20 par blocs donne 8/2/4, avec les deux projets dans chaque ensemble.
Les comptes seront recalculés, jamais imposés. L'ancien test/validation passera
alors dans le train de cette NOUVELLE préparation rétrospective ; l'ancien
snapshot/protocole/split restera inchangé. Le SHA final sera lié après collecte
à cette règle, avec date de finalisation réelle, sans antidatation.

Ce lot n'est pas une preuve de généralisation, de gain CI ou un entraînement.
Certains nouveaux SHA ne changent pas de fonction. Les échecs seront qualifiés,
sans confondre incident d'environnement, scénario incorrect et défaut du produit.

[Paramètres exacts](protocol.json)
