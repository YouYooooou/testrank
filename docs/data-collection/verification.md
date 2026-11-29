# État vérifié du collecteur local — 26 octobre 2026

Le collecteur est implémenté et le registre local
`data/processed/prospective.sqlite` a été initialisé. **Il contient zéro run,
zéro rapport et zéro observation.** Aucune nouvelle exécution Maven n'a été
lancée pour remplir ce registre. Les données des tests sont synthétiques et
restent dans des répertoires temporaires séparés.

Le [constat JSON](verification.json) conserve la date réelle de création,
la politique `manual-local-surefire-v1` et les compteurs. L'intégrité SQLite,
les clés étrangères et l'index limitant les runs actifs ont été vérifiés en
lecture seule. Le registre est destiné à évoluer à chaque nouvelle collecte ;
il n'est donc pas présenté comme une capture figée identifiée pour toujours
par une empreinte unique du fichier SQLite.

## Ce qui est prêt

| Commande | Rôle |
|---|---|
| `init` | Créer un nouveau registre vide ; refuse tout fichier existant |
| `begin` | Enregistrer le code et les rapports déjà présents avant les tests |
| `finish` | Valider et copier les nouveaux XML, enregistrer leurs observations et leur heure réelle de réception |
| `abort` | Fermer une collecte abandonnée avec son motif, sans résultat de test ni date de disponibilité inventés |

Le [guide de collecte](prospective.md) donne les commandes complètes et les
conditions du premier lancement. Le registre par défaut existe déjà : pour
le réutiliser, commencer par `begin` après avoir adapté le chemin du dépôt
Maven de travail. Le dépôt Git bare archivé dans les données brutes ne constitue
pas un tel dossier de travail.

## Problèmes résolus pendant l'implémentation

- Le format NUL de `git check-ignore` exige `--stdin` ; le contrôle a été
  corrigé pour vérifier une exclusion issue d'un `.gitignore` suivi.
- Les rapports anciens, y compris renommés, sont refusés à partir de leurs
  empreintes de référence et de leur date de fichier. Le même contenu nouveau
  mais impossible à distinguer de l'ancien reste refusé de façon conservatrice.
- Deux collectes actives sur le même dépôt pourraient importer les mêmes
  rapports ; un index unique l'empêche dans un même registre.
- Les flags Git `assume-unchanged`, `skip-worktree` et le sparse checkout
  pouvaient masquer des modifications ; ils sont désormais refusés au début
  et à la fin.
- Les résultats de nouvelles tentatives Surefire (`flakyFailure`, `flakyError`,
  `rerunFailure`, `rerunError`) ne deviennent pas des succès : cette première
  version les refuse explicitement.
- Les compteurs déclarés dans les suites XML sont comparés aux testcases
  effectivement présents. Les DTD, entités, encodages non pris en charge et
  XML malformés ne sont pas importés.
- Un code de sortie nul n'efface pas les échecs de classes présents dans les
  XML. Un code non nul sans rapport est conservé séparément, sans lui attribuer
  automatiquement une cause comme une erreur de compilation.
- Le recul détecté de l'horloge locale bloque une finalisation. La date de
  réception est prise après la lecture et la copie des preuves.
- Une collecte qui ne peut pas être finalisée peut être abandonnée. Les
  preuves finalisées sont protégées par l'API et par les déclencheurs SQLite.

## Vérifications et limites

**Les 32 tests du collecteur passent. La suite complète de TestRank passe
avec 172 tests en 94,930 secondes.** Elle inclut 11 tests du nouvel audit Java
et les 129 tests des étapes antérieures. Aucun test préexistant n'a été modifié
pendant cette nouvelle étape. Une revue indépendante a également reproduit le
refus des flags Git masqués sur des dépôts temporaires.

Ce collecteur reçoit une déclaration manuelle de fin et un code de sortie
fourni par l'opérateur. Il ne supervise pas encore Maven et ne collecte pas
de prédiction avant exécution. Les entrées ignorées, dépendances, JDK et options
Maven ne sont pas toutes figées. Il ne constitue donc pas à lui seul une
évaluation prospective, une certification de fin CI ou un jeu d'entraînement.

Les transactions SQL et la publication des copies XML sont séparées. Une
interruption au mauvais moment peut laisser un dossier orphelin ; il est refusé
au prochain essai et doit être inspecté. Une validation ordinaire en erreur
annule toutes les insertions sans publier de dossier de run.

La prochaine opération réelle est un premier cycle `begin → Maven → finish`
sur un dépôt de travail Maven choisi, puis plusieurs versions successives.
Les heures de réception de ces nouveaux résultats pourront servir à des
décisions ultérieures. Elles ne remplacent pas les fins CI manquantes de
RTPTorrent : l'ancien historique certifié reste à zéro et aucun modèle n'a
encore été entraîné.
