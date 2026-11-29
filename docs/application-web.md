# Consulter TestRank dans l’application web

L’application permet de voir les exécutions déjà collectées, leurs résultats
et les classements du modèle. Son interface React appelle un backend Spring
Boot. Ce backend lit une copie SQLite du registre et demande les classements
au service FastAPI existant.

Une **interface** est la partie visible dans le navigateur. Un **backend**
reçoit ses demandes et prépare les réponses. Une **API** est l’ensemble des
adresses utilisées pour échanger ces informations. **SQLite** conserve les
données dans un fichier, sans serveur de base de données à installer.

```mermaid
flowchart LR
    U["Navigateur · interface React"] -->|"Demandes /api"| B["Spring Boot · port 8091"]
    B -->|"Lecture des résultats"| S["Snapshot SQLite"]
    B -->|"Rejeu demandé par l’utilisateur"| F["FastAPI · port 8765"]
    F -->|"Variables scellées avant les tests"| S
    F --> M["Modèle logistique pilote"]
```

Un **snapshot** est une copie figée des données à un instant donné.
Par défaut, l’application consulte celui de la campagne du 13 novembre.
Le backend ouvre ce fichier en lecture seule. La page **Lancer des tests**
permet aussi de démarrer de nouvelles captures sur des profils locaux
configurés. Leurs résultats sont conservés séparément du snapshot historique.
[Lancer, suivre et annuler une exécution](lancer-depuis-interface.md)

## Démarrer sur Windows

Ouvrir PowerShell à la racine de TestRank. Pour le premier démarrage, préparer
l’interface et le backend avec cette commande.

La préparation utilise Java 17, Maven et Node.js/npm, ainsi que
l’environnement Python du service de classement. Le script accepte aussi
`-JavaHome`, `-Python` et `-Maven` pour préciser leurs emplacements.

```powershell
.\scripts\start-app.ps1 -Build
```

Le lanceur prépare les composants, démarre les deux services et ouvre le
navigateur. L’interface est disponible à l’adresse `http://127.0.0.1:8091`.
`127.0.0.1` désigne cette machine. Un **port**, ici `8091`, permet de joindre
un service précis sur cette machine.

Pour un démarrage suivant, utiliser la même commande sans `-Build`.
Le terminal reste ouvert pendant l’utilisation. `Ctrl+C` arrête les services
supervisés par le lanceur.

```powershell
.\scripts\start-app.ps1
```

Le port `8091` est le choix par défaut, car `8090` est déjà utilisé sur ce
poste. Ces paramètres permettent d’adapter le démarrage.

| Paramètre | Utilisation |
|---|---|
| `-Build` | Préparer le backend et la version compilée de l’interface |
| `-NoBrowser` | Démarrer les services en laissant l’ouverture du navigateur à l’utilisateur |
| `-Port 8091` | Choisir le port du backend et de l’interface |
| `-RankingPort 8765` | Choisir le port du service de classement |
| `-Registry 'chemin\snapshot.sqlite'` | Choisir le fichier SQLite à consulter |

Par exemple, pour ouvrir soi-même le navigateur après le démarrage.

```powershell
.\scripts\start-app.ps1 -NoBrowser -Port 8091 -RankingPort 8765
```

La version compilée de React est servie par Spring Boot. Le développement de
l’interface utilise aussi Vite, un outil qui met rapidement à jour la page
pendant l’édition. Ce serveur de développement utilise le port `5173` et
transmet ses appels `/api` au backend sur `8091`.

## Comprendre les données affichées

Une **exécution**, ou **run**, est une tentative enregistrée de lancement
des tests d’un projet. Un **commit** identifie une version du code dans Git.
Une **classe de tests** regroupe des méthodes de test Java. Une
**observation de classe** est le résultat de cette classe pendant une
exécution donnée. La même classe peut donc produire plusieurs observations
au fil des exécutions.

Un rapport **Surefire** est un fichier XML produit par l’outil Maven qui
exécute les tests. **XML** est un format de texte structuré. Ses compteurs
décrivent les cas exécutés, les échecs, les erreurs et les tests ignorés.

Le snapshot par défaut a été vérifié directement dans SQLite.

| Mesure | Valeur |
|---|---:|
| Projets | 2 |
| Tentatives enregistrées | 36 |
| Tentatives avec rapports XML | 31 |
| Tentatives terminées sans rapport XML | 5 |
| Observations de classes | 286 |
| Cas rapportés | 1 438 |
| Cas ignorés | 20 |
| Cas avec `failure` | 4 |
| Cas avec `error` | 7 |
| Exécutions avec un échec ou une erreur dans leurs tests | 8 |
| Décisions enregistrées | 33 |

Les onze cas avec `failure` ou `error` appartiennent à huit observations
de classes. Les cinq tentatives sans XML ont un code de sortie non nul et
restent identifiées séparément. Leur absence de rapport ne permet pas
d’attribuer un résultat aux classes attendues.

Une **failure** correspond généralement à une vérification du test qui
échoue. Une **error** correspond généralement à une exception ou un autre
problème pendant le test. TestRank considère une observation comme positive
si elle contient au moins une `failure` ou une `error`.

| Projet | Tentatives | Observations | Cas | Cas ignorés |
|---|---:|---:|---:|---:|
| `adamfisk@LittleProxy` | 16 | 60 | 179 | 0 |
| `neuland@jade4j` | 20 | 226 | 1 259 | 20 |

Les **durées XML cumulées** sont des sommes de durées rapportées par les
tests. La durée complète d’un build comprend aussi la compilation, le
démarrage de Maven, les installations éventuelles et d’autres opérations.
Le tableau de bord présente les durées avec leur origine XML.

## Consulter les résultats et rejouer un classement

La vue d’ensemble présente les compteurs et les dernières exécutions.
La liste des projets permet de retrouver leurs exécutions. Les filtres de
la liste portent sur le projet, le statut et une recherche textuelle.
Le détail d’une exécution présente la version du code, les classes observées
et les méthodes rapportées.

Une **décision** est un document scellé avant les tests. Elle contient la
liste des classes candidates et leurs variables, calculées à partir des
informations disponibles à ce moment. Une **empreinte SHA-256** identifie
les octets de ce document et permet de vérifier leur intégrité.

Le bouton de rejeu transmet l’identifiant de l’exécution au backend.
Celui-ci retrouve l’empreinte de sa décision puis appelle FastAPI.
Le modèle produit un score par classe et classe les scores du plus grand
au plus petit. Le premier élément de la liste est la première classe
suggérée par le modèle. Ces scores proviennent d’un modèle pilote.

Le clic dans le tableau de bord recalcule aujourd’hui un classement pour
une ancienne décision. Les variables utilisées restent celles qui avaient
été scellées avant ses tests. Lors d’une collecte prospective, le plugin
enregistre au contraire le classement avant de lancer les tests du nouveau
changement. Ces deux moments sont identifiés séparément dans TestRank.

Certaines anciennes tentatives ne possèdent aucune décision préexécution.
Leur résultat peut être consulté. Le rejeu nécessite une décision compatible
avec le modèle et disponible dans le snapshot chargé par FastAPI.
Un message d’erreur signale une décision absente ou l’indisponibilité du
service de classement.

## Comprendre l’état du modèle

Le modèle affiché est une régression logistique pilote entraînée sur
179 observations de classes, dont sept positives, issues de douze groupes
projet/commit. Un groupe rassemble les répétitions d’une même version du
même projet. Ses variables décrivent notamment l’historique des tests et
la proximité entre leur nom et les fichiers Java modifiés.

La validation contient 25 lignes et le test 50 lignes. Aucun de ces deux
ensembles ne contient de résultat positif. Le rappel des échecs sur ces
ensembles reste donc inconnu. Le **rappel** mesure la proportion des échecs
retrouvés parmi ceux observés. Son évaluation demande de nouveaux échecs
réels dans une cohorte indépendante.

Le modèle et ses partitions restent ceux des campagnes existantes.
L’application apporte leur consultation et le rejeu des scores. Les
fonctions de collecte, de réentraînement et de publication de nouveaux
modèles continuent à être exécutées par les outils dédiés du projet.

## Vérifier l’intégration HTTP

Une fois les services démarrés, ouvrir un second terminal à la racine de
TestRank et lancer le vérificateur avec l’environnement Python du service.

```powershell
& .\data\processed\tools\rank-api-venv\Scripts\python.exe -B .\backend\tests\dashboard_smoke.py
```

Le vérificateur compare les compteurs de l’API aux requêtes SQLite,
contrôle la pagination et les détails des exécutions, puis compare quatre
rejeux récents à FastAPI. Il contrôle également les empreintes des fichiers
après ces consultations. Son résultat est imprimé dans le terminal.

| Adresse du backend | Données |
|---|---|
| `GET /api/health` | État du registre et du service de classement |
| `GET /api/overview` | Vue d’ensemble et compteurs |
| `GET /api/projects` | Projets disponibles |
| `GET /api/runs` | Liste filtrée et paginée |
| `GET /api/runs/{id}` | Résultats et décision d’une exécution |
| `GET /api/model` | Modèle, entraînement et limites |
| `POST /api/runs/{id}/ranking` | Rejeu d’un classement |

Les adresses de ce tableau concernent la consultation et le rejeu des données
historiques. Les demandes de nouvelles exécutions utilisent les adresses
`/api/execution-profiles` et `/api/jobs`, décrites dans le
[guide du lancement depuis l'interface](lancer-depuis-interface.md).
L'écran **Configurer un projet** gère les profils locaux et leur vérification ;
son [guide détaillé](configurer-un-projet.md) présente les champs et les
sauvegardes.

## Validation du 18 novembre

Le premier démarrage a révélé un problème de communication interne Java
lié au chemin temporaire Windows abrégé au format 8.3. Le lanceur fixe
désormais le dossier des sockets internes de Java vers
`backend/target/jvm-tmp`. Les onze tests du backend, les cinq de l’interface
et les six du lanceur passent, et le contrôle d’intégration vérifie
32 appels HTTP au backend, les compteurs SQLite et quatre rejeux FastAPI,
avec conservation des empreintes des fichiers sources.

```text
data/processed/application-web/2026-11-18/http-verification.json
```
