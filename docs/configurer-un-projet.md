# Configurer un projet local depuis l'interface

TestRank possède maintenant un écran **Configurer un projet**. Il permet
d'enregistrer les informations nécessaires au lancement Maven, sans écrire
manuellement le fichier de configuration du serveur.

Un **projet** est le logiciel que tu veux tester. Un **dépôt** est son dossier
Git sur ton ordinateur. Un **profil d'exécution** décrit comment TestRank doit
tester ce dépôt : quel Java, quel Maven et quelles classes utiliser. Un même
projet peut posséder plusieurs profils, par exemple pour des sélections de
tests différentes.

```mermaid
flowchart LR
    A["Dépôt Git local"] --> P["Profil d'exécution"]
    B["JDK et Maven"] --> P
    C["Classes de tests"] --> P
    P --> V["Vérifier la configuration"]
    V --> S["Enregistrer dans TestRank"]
    S --> L["Lancer des tests"]
    L --> R["Journal, classement et résultats"]
```

## Ouvrir et remplir le formulaire

Depuis la racine de TestRank, démarrer l’application dans PowerShell :

```powershell
.\scripts\start-app.ps1
```

Dans l'application sur `http://127.0.0.1:8091`, choisir **Configurer un
projet**. Créer un profil ou modifier un profil existant. Copier un profil
permet de réutiliser les chemins Java/Maven et de choisir un nouvel
identifiant.

| Champ | Ce qu'il signifie | Exemple |
|---|---|---|
| Identifiant | Nom court et unique utilisé par l'application ; il reste fixe après création | `mon-projet-local` |
| Nom du profil | Nom lisible affiché dans les écrans | `Mon projet · tests du service` |
| Description | Une phrase expliquant la sélection de tests | `Vérification du calcul des tarifs` |
| Projet | Identité logique enregistrée dans les captures | `equipe@mon-projet` |
| Dépôt local | Dossier racine Git contenant le `pom.xml` | `C:\projets\mon-projet` |
| Dossier du JDK | Dossier contenant `bin\java.exe` et `bin\javac.exe` | `C:\Program Files\Java\jdk-17` |
| Exécutable Maven | Chemin du programme Maven, sans arguments ajoutés | `C:\outils\apache-maven\bin\mvn.cmd` |
| Classes de tests | Un nom Java complet par ligne | `com.exemple.TarifServiceTest` |
| Mode hors ligne | Demande à Maven d'utiliser les dépendances déjà présentes dans son cache | Activé si le cache est prêt |

Le **JDK** contient Java et son compilateur. Le projet doit utiliser une
version compatible : un ancien projet peut nécessiter Java 8 alors que
l'application TestRank utilise Java 17. Les deux choix sont indépendants.

**Maven** lit le `pom.xml`, prépare les dépendances, compile et lance les
tests. Son **cache** contient les bibliothèques déjà téléchargées. Le mode
hors ligne échouera au lancement s'il manque une bibliothèque.

Une **classe de tests** regroupe des méthodes qui vérifient un comportement.
`com.exemple.TarifServiceTest` est un nom Java complet, comprenant son
**package**, c'est-à-dire son espace de noms. Saisir un nom par ligne, sans
ajouter `.java` ou le chemin du fichier.

## Vérifier avant d'enregistrer

Cliquer sur **Vérifier le profil**. TestRank contrôle les informations
saisies et lit l'état du dépôt. Cette action ne lance ni compilation ni
tests. Les contrôles indiquent ce qui est correct et les problèmes à
résoudre.

Le dépôt doit notamment avoir son POM à la racine Git, des fichiers suivis
propres, un commit possédant un parent et une règle Git suivie excluant les
rapports sous `target/surefire-reports`. Un **commit** est une version
enregistrée par Git. Son **parent** est la version précédente utilisée pour
calculer le changement de code.

Des fichiers **suivis** sont connus de Git. Un état **propre** signifie que
ces fichiers et l'index n'ont pas de modification en attente. TestRank utilise
cette condition pour pouvoir expliquer précisément quelle version a été
testée. Il ne réalise pas de commit et ne restaure pas les fichiers à ta
place.

Un **verrou de capture** indique qu'une autre collecte peut utiliser le
dépôt. Il faut comprendre et terminer cette collecte avant de recommencer ;
le formulaire ne retire pas ce verrou.

La vérification confirme les préconditions examinées à cet instant. Elle ne
prouve pas que les dépendances sont disponibles, que les classes saisies
compilent ou que leurs tests réussiront. Maven vérifiera cela au lancement.

Après toute modification du formulaire, vérifier de nouveau. Le serveur
refait ses contrôles au moment de l'enregistrement, car les fichiers locaux
peuvent avoir changé entre-temps.

## Enregistrer, modifier et retirer un profil

L'enregistrement modifie la configuration locale de TestRank. Le nouveau
profil est disponible dans **Lancer des tests** sans redémarrer l'application.
Le formulaire ne lance pas automatiquement Maven.

Chaque modification utilise une **révision** : l'empreinte de la
configuration lue au départ. Une **empreinte SHA-256** est une valeur calculée
à partir du contenu d'un fichier, permettant de détecter un changement. Si
une autre fenêtre a enregistré entre-temps, TestRank refuse l'ancienne
révision pour éviter d'écraser ce changement. Recharger la configuration,
relire les valeurs et vérifier à nouveau.

Avant chaque remplacement, les octets de l'ancienne configuration sont
conservés dans le sous-dossier `backups` voisin du fichier de profils. Une
**écriture atomique** prépare le nouveau fichier puis le remplace en une
opération, pour éviter de présenter un JSON à moitié écrit au lecteur.

Retirer un profil enlève son entrée de la configuration. Les anciennes
demandes gardent leur nom, leur configuration et leurs résultats archivés.
Une demande en cours empêche de modifier ou de retirer le profil qu'elle
utilise.

## Rôle des fichiers

| Emplacement | Rôle |
|---|---|
| `dashboard/src/profiles.tsx` | Formulaire React, contrôles affichés et actions de configuration |
| `backend/src/main/java/io/testrank/backend` | API Spring Boot, vérifications et sauvegarde des profils |
| `data/processed/application-web/execution-profiles.json` | Liste locale des profils autorisés |
| `data/processed/application-web/backups` | Versions précédentes de ce fichier |
| `data/processed/web-jobs/<identifiant>/request.json` | Copie de la configuration utilisée par une demande précise |
| `data/processed/web-runs` | Décisions, classements et résultats des nouvelles captures |

Le parcours de lancement utilise toujours une liste explicite de classes en
mode **observation**, aussi appelé `shadow`. Le classement est calculé avant
les tests et Maven conserve son ordre habituel. Les options du plugin Maven
pour découvrir ou réordonner les classes ne sont pas encore proposées dans
ce formulaire.

Cette étape facilite l'utilisation de l'application. Elle n'entraîne pas de
nouveau modèle et ne mesure pas encore le temps gagné en intégration continue.
Le [guide du lancement](lancer-depuis-interface.md) explique la suite du
parcours, le journal, l'annulation et les résultats.

## Adresses de l'API

React transmet les informations à Spring Boot au format JSON. Les adresses
suivantes constituent le contrat de gestion des profils.

| Adresse | Rôle |
|---|---|
| `GET /api/execution-profile-configuration` | Lire les profils avec leur révision et les chemins des outils |
| `POST /api/execution-profiles/validate` | Contrôler un profil en lecture seule et expliquer chaque résultat |
| `POST /api/execution-profiles` | Créer un profil avec la révision courante |
| `PUT /api/execution-profiles/{id}` | Modifier un profil avec la révision courante |
| `DELETE /api/execution-profiles/{id}` | Retirer un profil avec la révision courante |

Le code HTTP `201` signifie qu'un profil a été créé. Le code `409` signale
un conflit, par exemple une ancienne révision ou un profil utilisé par un
travail en cours. Le code `422` indique que les vérifications du profil
empêchent son enregistrement. Le formulaire conserve les valeurs saisies
pour permettre une correction.

Pour vérifier les opérations depuis un terminal, après démarrage des
services, le script d'intégration peut créer, modifier puis retirer son
propre profil temporaire dans la copie LittleProxy dédiée :

```powershell
& .\data\processed\tools\rank-api-venv\Scripts\python.exe -B .\backend\tests\verify_profile_management.py --exercise
```

Sans `--exercise`, le script réalise seulement ses contrôles de consultation.
Il vérifie aussi les sauvegardes et la conservation des profils existants,
des sources Git et des empreintes historiques. Il ne lance pas Maven.

## Résultats vérifiés le 19 novembre 2026

Les **32 tests backend et 25 tests React** passent. Le parcours réel a créé
un profil de démonstration depuis React, refusé une classe mal saisie,
enregistré une correction puis une modification. La révision et les profils
ont été conservés après redémarrage.

Le profil a déclenché deux Maven, chacun avec deux classes et huit cas
réussis. Il s'agit de deux passages des mêmes huit cas. Une modification ou
un retrait pendant une exécution a été refusé avec HTTP `409`. La garde a
été corrigée après un premier essai qui présentait à tort ce cas comme une
validation invalide.

Le profil temporaire a ensuite été retiré depuis le formulaire. Ses demandes
et résultats restent archivés, les deux profils initiaux sont conservés et
les sauvegardes possèdent les octets des versions précédentes. Le contrôle
historique recoupe encore 32 réponses HTTP et quatre classements rejoués,
sans changement du snapshot, du modèle ni du découpage.

Les preuves locales et la capture du profil enregistré sont dans
`data/processed/application-web/2026-11-19/profiles`, notamment
`http-crud-verification.json`, `ui-executions-final.json` et `validation.json`.
