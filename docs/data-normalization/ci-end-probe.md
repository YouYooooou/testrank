# Sondage des dates de fin CI : LittleProxy

Rapport finalisé le **24 octobre 2026 à 17:46:01 UTC**, sur `adamfisk/LittleProxy`. **Douze réponses HTTP 404 observées sur V3 et V2.1 ; aucune date de fin vérifiée ni importée.**

La [documentation officielle V3 des builds](https://developer.travis-ci.com/resource/build) décrit `GET /build/{build.id}` et les champs explicites `repository`, `started_at` et `finished_at`. La [référence historique officielle](https://docs.travis-ci.com/api/) documente `GET /builds/{build.id}` et prescrit désormais `Accept: application/vnd.travis-ci.2.1+json`. Elle présente V2.1 comme une évolution de V2 conservant les données et ajustant certains statuts HTTP. Ce format V2.1 documenté a été testé ; l'ancien type littéral `application/vnd.travis-ci.2+json` n'a pas été utilisé.

## Échantillon

La base locale `data/processed/ci-metadata.sqlite` a été ouverte avec SQLite en mode lecture seule. Parmi **271 builds distincts sans conflit avec un début connu**, le sondage prend le premier, le médian (indice 135 sur 271) et le dernier dans l'ordre des dates de début, puis des identifiants numériques.

| Position | Build | Début connu localement, UTC | Jobs représentés |
|---|---:|---|---:|
| Ancien | 1053608 | 2012-04-10 01:37:30 | 1 |
| Médian | 11687985 | 2013-09-23 13:10:31 | 1 |
| Récent | 150456525 | 2016-08-07 18:04:04 | 3 |

Ces débuts servent uniquement à choisir l'échantillon ; ils n'ont pas été revérifiés auprès de l'API.

## Étapes d'accès V3

1. **Outil web, 17:31 UTC** : les six ouvertures ont renvoyé « URL … is not accessible via this tool », sans statut HTTP ni corps API exposé.
2. **HTTP direct dans le sandbox, départs à 17:34:05–06 UTC** : les six tentatives ont échoué avec `URLError / WinError 10051`, réseau inaccessible. Aucune réponse HTTP n'a été observée à ce stade.
3. **Reprise HTTP directe autorisée hors sandbox, départs à 17:34:30–31 UTC** : les mêmes six URL ont répondu **HTTP 404**, avec un contenu JSON.

La reprise V3 a utilisé `Travis-API-Version: 3` et `Accept: application/json`.

| Build | API V3 historique .org | API V3 .com |
|---|---|---|
| 1053608 | [URL interrogée](https://api.travis-ci.org/build/1053608) : HTTP 404, corps `{}` | [URL interrogée](https://api.travis-ci.com/build/1053608) : HTTP 404, `not_found` |
| 11687985 | [URL interrogée](https://api.travis-ci.org/build/11687985) : HTTP 404, corps `{}` | [URL interrogée](https://api.travis-ci.com/build/11687985) : HTTP 404, `not_found` |
| 150456525 | [URL interrogée](https://api.travis-ci.org/build/150456525) : HTTP 404, corps `{}` | [URL interrogée](https://api.travis-ci.com/build/150456525) : HTTP 404, `not_found` |

Les trois réponses V3 .com portent exactement le message : `build not found (or insufficient access)`. Le résultat ne distingue donc pas à lui seul un build absent d'un accès insuffisant.

## Vérification historique V2.1

Six GET supplémentaires ont interrogé les mêmes identifiants avec le chemin historique `/builds/{id}`, `Accept: application/vnd.travis-ci.2.1+json` et aucun en-tête V3. Le réseau autorisé a été utilisé directement, la restriction du sandbox ayant déjà été constatée. Les départs s'étalent du **24 octobre 2026 à 17:44:59–17:45:00 UTC**, avec des fins de requêtes à 17:45:00 UTC.

| Build | API V2.1 historique .org | API V2.1 .com |
|---|---|---|
| 1053608 | [URL interrogée](https://api.travis-ci.org/builds/1053608) : HTTP 404, corps `{}` | [URL interrogée](https://api.travis-ci.com/builds/1053608) : HTTP 404, corps `{"file":"not found"}` |
| 11687985 | [URL interrogée](https://api.travis-ci.org/builds/11687985) : HTTP 404, corps `{}` | [URL interrogée](https://api.travis-ci.com/builds/11687985) : HTTP 404, corps `{"file":"not found"}` |
| 150456525 | [URL interrogée](https://api.travis-ci.org/builds/150456525) : HTTP 404, corps `{}` | [URL interrogée](https://api.travis-ci.com/builds/150456525) : HTTP 404, corps `{"file":"not found"}` |

Cette vérification évite de fonder le constat uniquement sur les chemins V3 pour des builds anciens. Aucun objet build ni date n'a été renvoyé non plus sur V2.1.

## Bornes, vérification et limites

Toutes les requêtes étaient des GET publics sans authentification, avec un User-Agent explicite. Chaque lot comprenait au maximum trois requêtes simultanées et un délai de 10 secondes par opération réseau. La lecture était limitée à 8 193 octets, avec des extraits de 300 caractères maximum. Les douze réponses HTTP reçues sont complètes dans cette limite ; le JSON conserve leurs petits corps, empreintes SHA-256, statuts et heures de départ. Les fins des requêtes V2.1 y figurent également.

Aucun objet build n'a été renvoyé. Il était impossible de contrôler l'identifiant demandé, le [slug du dépôt](https://developer.travis-ci.com/resource/repository) `adamfisk/LittleProxy` et un `finished_at`. Les espaces d'identifiants des deux hôtes pourraient différer : un numéro identique ne suffirait pas.

Une future date ne sera acceptée qu'après vérification du build, du dépôt et d'un `finished_at` explicite avec fuseau horaire, cohérent avec son début. Une fin de build et une fin de job décrivent des niveaux différents. La durée et les dates de commit ne servent pas à inventer une fin.

Ce sondage démontre seulement l'échec de ces douze accès publics V3 et V2.1 pour les trois builds choisis à cette date. Il ne démontre **ni une disparition des données, ni une indisponibilité générale des dates Travis**. Aucune authentification ni recherche massive n'a été tentée. La base CI reste inchangée.
