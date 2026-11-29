# Vérification de la préparation des cibles — 26 octobre 2026

Le pilote porte sur `adamfisk@LittleProxy`. Cette étape transforme les
observations normalisées en propositions de labels au niveau `(projet, job,
classe)` et contrôle séparément leur disponibilité temporelle. Aucun modèle
n'a été entraîné.

## Ce qui existait et ce qui a été fait

Au début de cette intervention, `test_prepare_targets.py`, les rapports
`docs/data-targets/targets.*`, la base `class-targets.sqlite` et son manifeste
étaient déjà présents, avec une capture datée du 24 octobre. Le fichier
`ml/scripts/prepare_targets.py` manquait ; son import empêchait les tests
correspondants de démarrer. Le bytecode résiduel n'a pas été utilisé.

Le programme source a été rétabli à partir du contrat des tests, du schéma
SQLite et des rapports présents. `target_snapshot.py` centralise la lecture
en transaction seule, le contrôle des empreintes et la publication des sorties.
Une nouvelle capture a été créée dans
`data/processed/class-targets-2026-10-26.sqlite`, avec son manifeste. Les anciens
rapports et l'ancienne base sont conservés. Les données brutes et la base
normalisée ont gardé leurs empreintes.

## Résultat comparé à l'étape précédente

| Mesure | Observations normalisées | Cibles préparées |
|---|---:|---:|
| Observations conservées et traçables | 15 799 | 15 799 |
| Couples `(job, classe)` distincts | 15 772 | 15 772 |
| Couples avec label candidat | Pas encore défini à cette étape | 14 726 |
| Label 0 : sans échec observé | — | 14 539 |
| Label 1 : échec observé | — | 187 |
| Couples gardés pour révision, label vide | — | 1 046 |
| Candidats avec fin historique utilisable | 0 | 0 |

Les 27 groupes répétés restent à réviser, même lorsque leurs résultats
s'accordent. Les 1 018 groupes sans aucune méthode déclarée non ignorée et
les 7 groupes à nom non qualifié sont aussi signalés. Ces motifs se
chevauchent ; leur somme n'est pas le nombre de groupes à réviser.

La comparaison avec la capture existante du 24 octobre porte sur **chaque
couple, chaque label, chaque motif, chaque contexte de job et chaque lien
vers une observation**. Tous concordent. La date de lecture de la nouvelle
capture est réellement celle du 26 octobre ; elle n'a pas été antidatée.
Les résultats machine figurent dans [verification.json](verification.json).

## Difficultés et décisions

1. **Programme source absent malgré des sorties présentes.** Restaurer le
   programme, lancer ses tests et comparer tous les contenus permet d'obtenir
   une étape à nouveau reproductible. Le motif de cette absence n'est pas établi.
2. **Répétition ne signifie pas copie inutile.** Les observations peuvent
   avoir des durées et des comptages différents. Elles sont toutes gardées ;
   aucun choix arbitraire ni moyenne n'est appliqué.
3. **Observation ignorée ne signifie pas réussite.** Un label 0 suppose une
   observation unique avec au moins une méthode déclarée non ignorée et
   aucun échec observé. Cela ne prouve pas l'exécution réussie de tous les corps.
4. **Motif au niveau groupe.** La première reconstruction signalait 1 023
   groupes pour absence de méthode non ignorée : elle comptait aussi cinq
   répétitions contenant une observation ignorée et une autre non ignorée.
   Le contrat v1 utilise ce motif seulement si toutes les observations du
   groupe sont concernées : 1 018. Ces cinq groupes étaient déjà à réviser
   pour répétition ; aucun label n'a changé. Un test conserve cette distinction.
5. **Deux horloges différentes.** La fin CI décrit le passé de l'exécution ;
   la capture locale décrit quand notre pipeline a réellement lu les résultats.
   La seconde ne remplace jamais la première pour une simulation historique.
6. **Dates absentes malgré de nouvelles recherches.** Six requêtes ciblées
   vers GitHub et Wayback ont été réalisées sur les trois builds du sondage
   précédent. Elles n'ont apporté aucune preuve acceptée de fin. Les douze
   endpoints Travis déjà essayés n'ont pas été répétés. Voir le
   [sondage détaillé](temporal-probe.md) et ses limites.
7. **Base et manifeste publiés séparément.** Chaque fichier est remplacé
   après validation. Une interruption entre les deux remplacements laisse
   une paire que le lecteur vérifié refuse ; cette publication n'est pas
   présentée comme une transaction atomique sur deux fichiers.

## Contrôles effectués

- Recalcul indépendant de chaque label à partir des comptages normalisés.
- Conservation exhaustive des 15 799 liens : fichier, empreinte, numéro
  d'enregistrement et ligne physique de fin ; aucune multiplication par les commits.
- Concordance de tous les totaux et résultats par projet avec la capture précédente.
- Intégrité SQLite et clés étrangères valides sur les bases source, ancienne et nouvelle.
- Empreintes du CSV brut, de la source normalisée et de l'ancienne base inchangées.
- Vérification des deux manifestes ; contrôle de la provenance intégrée.
- Requête réelle d'historique pour le job `150456526` : aucun résultat admis.
- Tests des fins strictement antérieures, des jobs frères incohérents, des
  fuseaux équivalents, des dates invalides et des sources modifiées.
- Tests du refus des journaux SQLite actifs, des manifestes altérés et d'une
  interruption de publication.

Commande de la suite :

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s ml\tests
```

**129 tests réussis**, en 22,828 secondes : les 96 tests des étapes précédentes,
les 16 tests de cibles déjà présents, 12 tests de snapshots et 5 cas
complémentaires de cohérence ou de politique. Aucun test préexistant modifié.
Une première suite incluait un nouveau test fondé sur une hypothèse erronée
concernant `Path.with_suffix` ; ce test et sa garde inopérante ont été retirés,
puis toute la suite a été relancée avec succès. Le JSON de vérification contient
les empreintes exactes et la date de capture utilisée.

## Ce que cette étape permet ensuite

Les règles sont exécutables et les labels candidats sont inspectables. Parmi
eux, 10 211 ont aussi un contexte build/début cohérent : 10 039 sans échec et
172 avec échec. Ils peuvent initialiser un historique pour des décisions
postérieures à cette capture, après les autres vérifications. Ce nombre ne
représente ni de nouveaux builds collectés ni un jeu d'entraînement historique
validé. Aucune prédiction prospective n'est encore enregistrée.

La couverture est différente selon le label : 172/187 avec échec disposent du
contexte, contre 10 039/14 539 sans échec. Les exclusions et les données
manquantes peuvent donc biaiser l'évaluation. Il reste à vérifier les identités
des classes aux commits concernés, les conditions de réutilisation et la
population étudiée. Le prochain travail technique est de préparer une collecte
de nouveaux builds horodatés ou de trouver une preuve historique supplémentaire,
puis de construire les variables disponibles avant la décision.
