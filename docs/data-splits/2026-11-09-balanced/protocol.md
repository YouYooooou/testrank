# Nouveau découpage après collecte alternée

Le [plan de collecte](../../data-expansion/2026-11-09-balanced/protocol.json),
figé le 9 novembre 2026 à 09:11:14 UTC, contient déjà toutes les règles du
nouveau découpage dans `split_rule_before_capture`. Aucun classement des
issues n'a été utilisé pour changer cette allocation.

Le protocole complet de ce dossier est finalisé à 09:23:57 UTC, après collecte,
pour lier ces règles à l'empreinte réelle du snapshot :
`e67b0f8ca33a4daf7393395eb97f19d9a35458db11d9ab75aad967ca47d156cc`.
Son champ `collection_plan_sha256` pointe vers le plan figé
`82320167165d2d27e35ebbce509a5d778da0b087758fa7349a897d4fcd45e8a0`.
Cette finalisation est explicitement postérieure, sans antidatation.

La politique reste `prospective-temporal-components-v1` :

- regroupement projet/commit à travers les clones, bornes de tous les membres ;
- fusion transitive des intervalles chevauchants ou touchants ;
- allocation chronologique 60/20/20 par nombre de blocs, avec les arrondis
  définis dans la [politique initiale](../2026-11-08/protocol.md) ;
- variables historiques progressives, paramètres d'un futur modèle figés
  pendant chaque période évaluée, jamais entraînés sur les réponses du test ;
- mêmes exclusions, liste de variables autorisées et contrôles des historiques.

Les 14 blocs réels donnent 8/2/4 et 179/25/50 observations préparées. Les deux
projets figurent maintenant dans chaque ensemble. Cette nouvelle préparation
absorbe les anciens validation/test dans le train ; elle ne préserve pas leur
ancien rôle de holdout. L'ancien snapshot b7ed…, l'ancien protocole et le split
019a2… restent inchangés.

Les nouvelles captures ont été planifiées avant leurs résultats, mais aucun
modèle n'a été figé pour une évaluation aveugle et les résultats antérieurs
étaient connus. Le protocole garde donc `retrospective=true`, `heldout_blind=false`.
Validation et test n'ont aucune classe en échec observée : le rappel reste
inconnu et `training_ready=false`. Le [rapport de collecte](../../data-expansion/2026-11-09-balanced/report.md)
présente les chiffres et limites.
