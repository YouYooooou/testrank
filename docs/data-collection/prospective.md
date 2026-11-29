# Collecte locale des prochaines observations Maven

`ml/scripts/collect_prospective.py` conserve des preuves locales autour d'une exécution Maven lancée manuellement. Il ne lance aucun programme Maven, ne contacte aucun service et ne produit ni label ML, ni prédiction, ni entraînement, ni évaluation prospective.

La fin enregistrée est une **complétion déclarée par l'opérateur**, distincte d'une fin CI certifiée. `observed_available_at` est l'heure UTC réelle de réception locale, après lecture, validation et copie des rapports. Aucune date de fin n'est calculée depuis Git, la durée ou les attributs XML.

## Utilisation manuelle

Depuis la racine de TestRank, adapter le chemin du dépôt Maven. Le registre et son archive doivent être **hors de ce dépôt**. Le répertoire Maven doit être un dépôt de travail, avec un `pom.xml` racine suivi par Git ; un dépôt Git bare ne convient pas.

```powershell
# Crée uniquement un registre vide ; refuse tout fichier existant.
& '.\.venv\Scripts\python.exe' ml/scripts/collect_prospective.py --database data/processed/prospective.sqlite init

# À exécuter avant les tests, puis attendre sa réussite.
& '.\.venv\Scripts\python.exe' ml/scripts/collect_prospective.py --database data/processed/prospective.sqlite begin --repository 'C:\work\LittleProxy' --project 'adamfisk@LittleProxy' --run-id 'lp-local-001'

# Étape humaine : ce collecteur n'exécute pas ces commandes.
Push-Location 'C:\work\LittleProxy'
mvn test
$declaredMavenExit = $LASTEXITCODE
Pop-Location

# Après l'arrêt effectif de Maven, transmettre son code de sortie.
& '.\.venv\Scripts\python.exe' ml/scripts/collect_prospective.py --database data/processed/prospective.sqlite finish --run-id 'lp-local-001' --exit-code $declaredMavenExit --reports-dir 'C:\work\LittleProxy\target\surefire-reports'
```

Il faut poursuivre seulement si `init` puis `begin` ont réussi. Le registre est également interdit dans `data/raw` de TestRank et ses descendants. Chaque exécution utilise un nouvel identifiant, composé de 1 à 100 lettres ASCII, chiffres, points, tirets ou underscores, en commençant par une lettre ou un chiffre. L'option globale `--database` se place avant `init`, `begin`, `finish` ou `abort`.

Dans le dépôt Maven, les sorties doivent être exclues par un fichier d'exclusion Git **suivi et inchangé**, généralement un `.gitignore` contenant `target/`. Une exclusion globale propre à la machine ou `.git/info/exclude` ne suffit pas. Cette configuration doit être faite avant `begin`.

## Ce que capture begin

- L'identifiant Git complet de `HEAD`, le chemin et le nom du projet.
- L'empreinte SHA-256 du `pom.xml` racine suivi.
- Un inventaire des fichiers non suivis et non ignorés, avec leurs tailles et empreintes. Cet inventaire devra être identique à la fin.
- Les chemins, tailles, dates de modification et empreintes de tous les `TEST-*.xml` déjà présents sous les répertoires standard `target/surefire-reports` du dépôt, y compris ceux des modules.
- Une heure de début locale UTC, sans argument permettant de fournir une date arbitraire.

Les modifications de fichiers suivis ou de l'index sont refusées. Les modes Git `assume-unchanged`, `skip-worktree` et le sparse checkout sont également refusés : ils pourraient masquer des changements au contrôle ordinaire de Git. Les fichiers ignorés autres que les rapports ne sont pas inventoriés. Cette collecte ne certifie donc pas la totalité des entrées du build : dépendances, JDK, options Maven, environnement et fichiers ignorés restent hors de ce contrat minimal.

## Ce que contrôle finish

`HEAD`, le POM, l'état propre des fichiers suivis et l'inventaire non suivi doivent correspondre à `begin`. Le répertoire demandé doit se trouver dans le dépôt et porter le chemin standard `target/surefire-reports`. Ses fichiers `TEST-*.xml` directs sont collectés ; les liens symboliques et les chemins sortant du dépôt sont refusés.

Un rapport doit avoir un contenu différent de **tous** les rapports de référence, même s'il a été renommé. Sa date de modification doit être au moins celle de `begin`, avec une tolérance fixe de deux secondes pour la précision du système de fichiers. Les dates de fichier de plus de deux secondes dans le futur sont également refusées. La tolérance ne dispense jamais du contrôle de nouveau contenu. Un fichier inchangé après une nouvelle exécution réelle est donc refusé de façon conservatrice.

Les empreintes, le jeu de rapports et l'identité Git sont revérifiés avant finalisation. Il faut arrêter les écritures de Maven avant d'appeler `finish`.

## Lecture des rapports et granularité

Le parseur accepte des rapports UTF-8, éventuellement avec BOM, ou ASCII, avec racine `testsuite` ou `testsuites`. Les DTD et déclarations d'entités sont interdites. Les limites sont de 8 Mio par fichier, 128 Mio par collecte et 1 000 rapports. Un XML malformé, un `classname` absent ou des issues incompatibles sur un même testcase font échouer toute la finalisation.

Les comptes sont calculés depuis les enfants `testcase` directs des suites et leurs enfants `failure`, `error` ou `skipped`. Lorsqu'une suite fournit `tests`, `failures`, `errors` ou `skipped`, chaque compteur doit être un entier non négatif et correspondre exactement aux testcases directs calculés. Une suite vide déclarant des tests est donc refusée. Les conteneurs de suites imbriquées déclarant des totaux agrégés sur leurs descendants ne sont pas pris en charge par cette règle conservatrice. Les noms de classe proviennent de `testcase@classname`, jamais du nom du fichier XML ou de celui de la suite.

Les éléments Surefire `flakyFailure`, `flakyError`, `rerunFailure` et `rerunError` sont explicitement refusés. Ces résultats de nouvelles tentatives exigent une politique distincte ; ce collecteur minimal ne les transforme pas en résultats sans échec.

Une observation correspond à **une occurrence de suite XML et un classname**. Les testcases de cette classe sont comptés ensemble dans cette suite. La même classe dans une autre suite ou dans un autre fichier reste une observation distincte. Les noms, issues et durées de chaque testcase restent conservés en JSON, et le XML original complet est archivé. La durée de classe est une somme uniquement si toutes les durées de ses testcases sont connues et valides ; sinon elle reste `NULL`.

Le code de sortie du processus reste séparé des résultats de classes. Un code `0` peut accompagner des éléments `<failure>` lorsque Maven est configuré pour ignorer les échecs. Il ne crée donc aucun label de réussite.

| Situation | Enregistrement |
|---|---|
| Rapports valides présents | `finished_with_reports`, avec les observations réellement lues |
| Aucun rapport et code non nul | `no_reports_nonzero_exit`, sans observation de classe |
| Aucun rapport et code nul | Finalisation refusée ; le run reste `begun` |
| Rapport valide sans testcase | Rapport conservé, zéro observation ; aucune réussite de classe déduite |

Un code non nul sans rapport peut correspondre à une erreur de compilation, de configuration ou à un arrêt prématuré. Le collecteur ne prétend pas déterminer la cause.

## Stockage et transactions

Le registre SQLite comprend quatre tables :

| Table | Rôle |
|---|---|
| `runs` | Identité Git, inventaires initiaux, état et heures locales de l'exécution |
| `run_reports` | Chemin d'origine, empreinte, taille, date de fichier et copie archivée |
| `observations` | Comptes de testcases par suite/classe, sans label ML |
| `provenance` | Politique de collecte et limites de chaque déclaration |

Les copies XML se trouvent dans `<nom-du-registre>.reports/<run-id>`, à côté de la base. Le répertoire d'archives ne peut pas être un lien symbolique ni se trouver dans le dépôt ou dans `data/raw`. Les empreintes portent sur les octets exacts, sans réécriture du XML. `init` ne remplace jamais un registre existant. `begin` et `finish` utilisent des transactions SQLite avec clés étrangères ; un XML invalide annule toutes les insertions de cette finalisation. Le registre reste mutable pour de nouveaux runs, mais un run finalisé et ses preuves ne peuvent plus être modifiés par l'API ; les déclencheurs SQLite empêchent également les modifications directes ordinaires de ses lignes.

Un index unique partiel limite à **un run `begun` par dépôt dans un même registre**. Une seconde commande `begin` pour ce dépôt est refusée sans modifier la première. Cette protection ne constitue pas un verrou global entre plusieurs registres indépendants : utiliser un seul registre et un seul collecteur pour une même exécution.

### Abandonner une tentative

Si le code a changé, si l'exécution n'a pas eu lieu ou si la collecte est abandonnée, on peut libérer le run actif sans modifier la base manuellement :

```powershell
& '.\.venv\Scripts\python.exe' ml/scripts/collect_prospective.py --database data/processed/prospective.sqlite abort --run-id 'lp-local-001' --reason 'Code modifié après begin ; nouvelle tentative nécessaire'
```

`abort` ne revérifie pas le dépôt, précisément parce qu'il peut avoir changé. La transaction passe le run de `begun` à `aborted`, consigne l'heure UTC locale et la raison, puis rend cet état immuable. Elle ne crée ni rapport, ni observation, ni `observed_available_at`, ni preuve de résultat. Un second abandon du même run est refusé. Après remise au propre du code, un nouvel identifiant peut commencer une autre tentative. Un éventuel dossier orphelin d'une collecte interrompue reste à inspecter ; l'abandon ne le supprime pas.

La publication du dossier d'archives et le commit SQLite ne constituent pas une transaction atomique unique. Un arrêt entre la publication du dossier et le commit peut laisser un dossier orphelin et un run encore `begun`. Sa présence bloque une nouvelle finalisation automatique : inspecter cette situation avant toute réparation, sans écraser les preuves. Une erreur de validation ordinaire ne publie aucun dossier de run.

## Portée des dates et limites

La personne qui lance `finish` déclare elle-même que le processus est terminé et fournit son code de sortie. Le collecteur ne l'a pas supervisé et ne prouve ni la commande réellement exécutée, ni l'exhaustivité des tests, ni l'absence de rapports d'autres modules. Pour un projet multi-module, le chemin demandé ne couvre que ce répertoire de rapports.

Les attributs XML de date restent du texte archivé : ils ne sont jamais importés comme fin CI. Les heures locales dépendent de l'horloge de la machine ; un retour en arrière détecté est refusé. La capture ne constitue pas un horodatage tiers certifié.

Ces observations peuvent servir à des décisions **postérieures** à leur réception locale, selon la [politique de variables historiques](../data-features/policy.md). Le runner peut désormais enregistrer un journal de variables avant les tests avec --record-decision. Le collecteur seul conserve son rôle de réception des observations, sans modèle ni prédiction.

Ces nouvelles observations ne comblent pas les fins historiques manquantes de RTPTorrent et ne permettent pas de rejouer des décisions anciennes avec ce qui vient d'être capturé. Le journal de variables ne constitue pas à lui seul une évaluation prédictive.

## Vérifications automatisées

```powershell
& '.\.venv\Scripts\python.exe' -m unittest ml.tests.test_collect_prospective -v
```

Les tests créent uniquement des dépôts Git et registres temporaires, avec des XML synthétiques. Ils ne lancent pas Maven, n'accèdent pas au réseau et n'initialisent aucune capture réelle du projet.
