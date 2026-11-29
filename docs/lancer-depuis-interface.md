# Lancer et suivre les tests depuis TestRank

La console React permet de demander une nouvelle exécution Maven, de lire
son journal pendant le travail, puis de consulter les résultats des classes
et méthodes. Spring Boot conserve la demande et lance le superviseur Python
déjà utilisé par TestRank.

Une **demande d'exécution**, appelée `job` dans l'API, suit le travail côté
application. Une **capture**, ou `run`, enregistre la décision et les résultats
des tests. Une demande annulée avant le lancement peut donc ne posséder aucune
capture.

```mermaid
flowchart LR
    A["Choisir un profil dans React"] --> B["Spring Boot · demande persistée"]
    B --> C["Superviseur Python"]
    C --> D["Décision et classement enregistrés"]
    D --> E["Processus Maven · tests sélectionnés"]
    E --> F["XML et résultats"]
    C --> G["Journal en continu"]
    G --> A
    F --> A
```

## Utiliser les profils locaux préparés

Ouvrir l'application avec le lanceur habituel, puis choisir **Lancer des
tests** dans le menu. La page permet de sélectionner un profil et de cliquer
sur **Lancer les tests**. Le détail de la demande s'actualise pendant son
exécution. Les autres pages de la console restent consultables.

Un **profil** décrit un dépôt local, son JDK, Maven et une liste explicite de
classes. Les profils sont configurés sur le serveur. Le navigateur transmet
uniquement l'identifiant du profil choisi.

Deux profils LittleProxy ont été préparés dans des copies dédiées.

| Profil | Contenu | Résultat déjà connu de cette version historique |
|---|---|---|
| LittleProxy · tests ciblés | Quatre classes, onze cas | Les onze cas réussissaient lors des essais précédents |
| LittleProxy · défaut historique | Deux classes, huit cas | Un échec de traitement d'en-tête est déjà documenté |

Le second profil sert à vérifier que l'application conserve et affiche un
échec réel. Il ne constitue pas une évaluation aveugle du modèle. Les sources
Java de ces copies sont celles des commits historiques, sans faute ajoutée.

Le script ci-dessous prépare les copies et leur fichier de configuration sur
ce poste si ceux-ci n'existent pas encore. Il utilise le dépôt LittleProxy
local des campagnes précédentes et conserve toute configuration existante.

```powershell
& .\data\processed\tools\rank-api-venv\Scripts\python.exe -B .\scripts\prepare_execution_profiles.py
```

La configuration locale est dans
`data/processed/application-web/execution-profiles.json`. Les copies sont sous
`C:/testrank-workspaces/2026-11-19-web`. Ce script n'intervient pas sur FF4N.

## Suivre une demande

| État affiché | Signification |
|---|---|
| En attente | La demande est enregistrée |
| Maven en cours | Le superviseur prépare ou exécute les tests |
| Tests réussis | La capture et les tests se sont terminés avec succès |
| Échec de tests | Les rapports ont été collectés et contiennent des échecs ou erreurs |
| Lancement en échec | Un problème a empêché un parcours complet |
| Annulation en cours | Le superviseur arrête ses processus et vérifie leur arrêt |
| Annulée | L'arrêt a été confirmé, ou la demande n'avait pas démarré |
| Interrompue | La demande nécessite une vérification après une interruption |

Une seule demande est lancée à la fois par cette instance du backend. Un
second lancement concurrent reçoit un message explicatif. Le verrou Git du
collecteur protège aussi la copie de travail contre une autre collecte
TestRank concurrente.

Le journal conserve la sortie du superviseur et de Maven. Après exécution,
la page présente les compteurs, les méthodes rapportées et le classement
enregistré avant le processus Maven. Un problème de classement ne crée pas
de scores fictifs.

## Comprendre le classement

Le premier parcours proposé dans l'interface utilise le mode **observation**,
appelé `shadow`. TestRank enregistre les scores avant les tests, puis Maven
exécute la sélection configurée avec son ordre habituel. Les tests ne sont
pas omis en fonction des scores.

Ce classement préexécution se distingue du bouton de **rejeu** des pages
historiques, qui recalcule un classement après les résultats. Les dates de
la décision, du classement et du processus sont conservées dans les preuves.

## Annuler et arrêter l'application

Le bouton **Annuler** crée une demande d'arrêt pour le superviseur. Celui-ci
arrête le processus Maven et ses descendants, puis finalise l'état de la
capture. L'interface conserve l'état d'annulation et le journal.

L'arrêt normal du lanceur par `Ctrl+C` demande également l'annulation des
travaux actifs avant d'arrêter les services. Si un arrêt ne peut pas être
confirmé, les preuves le signalent et le verrou est conservé. Après un arrêt
brutal du backend, une demande inachevée est marquée comme interrompue ; son
profil peut rester indisponible jusqu'à inspection des processus et du verrou.

## Où sont conservées les données ?

| Emplacement | Rôle |
|---|---|
| `data/processed/web-jobs/<identifiant>` | Demande, état persistant, journal et résultat |
| `data/processed/web-runs/shadow.sqlite` | Registre des nouvelles captures en observation |
| `data/processed/web-runs/evidence/<identifiant>` | Décision, reçu de classement, métadonnées et journaux Maven |
| Snapshot historique du 13 novembre | Source des anciennes pages de consultation |

Les nouvelles demandes apparaissent dans **Lancer des tests**. Le registre
historique figé et les fichiers du modèle restent distincts. Une nouvelle
construction du backend ou de React conserve les demandes déjà enregistrées.

## Ajouter un autre profil

L'écran **Configurer un projet** permet désormais d'ajouter, vérifier,
modifier et retirer un profil. Il enregistre la configuration locale et
conserve sa version précédente. Le profil devient disponible au lancement
sans redémarrage. Le [guide de configuration](configurer-un-projet.md)
explique chaque champ et les contrôles.

Le format ci-dessous reste utile pour comprendre le fichier conservé par
l'application.

La configuration est un document JSON avec `schemaVersion: 1` et une liste
`profiles`. Chaque profil possède les champs `id`, `label`, `description`,
`project`, `repository`, `javaHome`, `maven`, `classes` et `offline`.

Les chemins relatifs sont résolus depuis la racine de TestRank. Le dépôt
doit avoir son POM à la racine Git, une version précédente, des fichiers
suivis propres et des sorties `target` ignorées par une règle Git suivie.
Le JDK doit être compatible avec le projet. Le parcours configuré ne doit
pas modifier les sources pendant sa construction.

L'interface lance actuellement une liste explicite de classes en observation.
Elle ne propose pas encore la découverte automatique ni le réordonnancement
depuis son formulaire. Les options avancées du plugin restent disponibles
par les commandes décrites dans [le guide Maven](maven-plugin.md).

## Adresses de l'API

| Adresse | Utilisation |
|---|---|
| `GET /api/execution-profiles` | Lister les profils configurés |
| `POST /api/jobs` avec `{"profileId":"littleproxy-local"}` | Enregistrer et démarrer une demande |
| `GET /api/jobs` | Lister les demandes récentes |
| `GET /api/jobs/{id}` | Lire l'état, le journal et le résultat |
| `POST /api/jobs/{id}/cancel` | Demander une annulation |

Les requêtes de lancement utilisent le type `application/json`. La réponse
au lancement porte le code HTTP `202`, qui signifie que la demande a été
acceptée et que son résultat sera disponible ensuite.

## Résultats vérifiés le 19 novembre 2026

Le parcours a été exercé sur de vrais processus Maven. Le premier lancement,
demandé avec le bouton React, a collecté quatre classes et onze cas réussis.
Le profil du défaut historique a collecté deux classes et huit cas, dont un
échec attendu de cette version. Il est affiché comme **Échec de tests** et
conserve ses rapports. Un troisième lancement a été annulé depuis
l'interface pendant Maven ; l'arrêt des processus a été confirmé, la capture
abandonnée et le verrou libéré. Aucun résultat de test n'a été inventé pour
cette demande annulée.

Les classements des trois demandes ont été recoupés avec les décisions, les
empreintes et les heures enregistrées avant les tests. Un second lancement
simultané a bien été refusé avec le code HTTP `409`. Après un arrêt normal et
un redémarrage de l'application, les trois demandes et leurs résultats
étaient encore disponibles.

Les **95 tests automatisés ciblés** passent : 52 pour le pipeline Python,
21 pour Spring Boot, 13 pour React et neuf pour le lanceur. Le contrôle de
régression de consultation recoupe 32 réponses HTTP et quatre rejeux. Les
empreintes du registre historique, du modèle et du découpage restent
identiques. Ces vérifications valident le fonctionnement de l'application ;
elles ne mesurent pas un gain de classement ou de temps de CI.

Les preuves locales sont conservées sous
`data/processed/application-web/2026-11-19`, notamment
`execution-verification.json`, `restart-verification.json` et `validation.json`.
