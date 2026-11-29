# Audit des répétitions et positions : LittleProxy

Date : 24/10/2026. Périmètre : fichier brut `adamfisk@LittleProxy.csv` uniquement.

## Objectif

Vérifier les répétitions d'une classe dans un même job et les collisions de
positions avant de décider comment normaliser les observations de tests.
Cet audit ne modifie pas les données et ne construit pas de jeu d'entraînement.

## Reproduire le contrôle pédagogique

Depuis la racine du dépôt, dans PowerShell :

```powershell
.\.venv\Scripts\python.exe .\ml\scripts\check_duplicates.py
```

Le [script](../../ml/scripts/check_duplicates.py) est volontairement limité au
projet LittleProxy. Il reprend les petits blocs écrits pendant l'apprentissage ;
il relit le petit CSV pour chaque contrôle et conserve des compteurs en mémoire.
Ce n'est pas encore un auditeur adapté à tous les grands fichiers du dataset.
Il ne remplace pas la validation des lignes du premier script d'inspection.

## Résultats

| Mesure | Valeur |
|---|---:|
| Lignes lues | 15 799 |
| Couples distincts `(job, classe)` | 15 772 |
| Couples répétés | 27 |
| Occurrences supplémentaires | 27 |
| Lignes appartenant à ces couples répétés | 54 |
| Jobs contenant ces répétitions | 7 |
| Copies supplémentaires strictement identiques | 0 |
| Couples répétés sans échec dans toutes leurs observations | 27 |
| Couples répétés en échec dans toutes leurs observations | 0 |
| Couples répétés avec des labels opposés | 0 |
| Positions occupées par plusieurs classes dans un même job | 0 |

Chaque couple répété apparaît exactement deux fois. Une vérification indépendante
confirme également qu'aucun couple `(job, index)` n'est répété dans ce fichier,
y compris pour une même classe.

Les copies identiques sont comparées sur les valeurs textuelles de toutes les
colonnes CSV : `0.60` et `0.600` resteraient différents. Le label est calculé par
`failures > 0 or errors > 0`. Une observation sans échec ne prouve pas que toutes
les méthodes ont été exécutées : les méthodes ignorées sont comptées séparément.

## Répartition et différences observées

| Job | Couples répétés |
|---|---:|
| 6029914 | 9 |
| 6029924 | 9 |
| 122135458 | 5 |
| 7582383 | 1 |
| 10132517 | 1 |
| 10492667 | 1 |
| 10132828 | 1 |

Pour les 27 couples, les deux observations diffèrent par leur position et leur
durée. Pour 12 couples, le nombre `count` diffère également ; pour 5 couples,
le nombre `skipped` diffère. `failures` et `errors` sont nuls dans les 54 lignes.
Ces détails ont été contrôlés par une lecture indépendante du fichier brut ;
le script pédagogique n'en affiche pas encore toute la synthèse.

Par exemple, `org.littleshoot.proxy.RegexHttpRequestFilterTest`, dans le job
`6029914`, apparaît aux lignes 3091 et 3108 : positions 0 et 17, durées 0,608 s
et 0,047 s, avec 8 méthodes et aucun échec, erreur ou méthode ignorée dans chaque
observation. Les numéros de lignes CSV sont distincts des positions `index`.

Trois couples répétés portent le nom court `proxy` (jobs `10132517`, `10492667`,
`10132828`). L'identification de ces entrées comme classes Java reste à vérifier.

## Interprétation et décision

La répétition d'une clé `(job, classe)` n'est pas une copie identique de ligne.
Les labels des répétitions sont cohérents pour cet audit, tandis que leurs
positions, durées et parfois leurs comptages diffèrent. Aucune collision de
positions entre classes n'est observée.

Aucune ligne n'est supprimée ou fusionnée. Le CSV ne suffit pas à établir la
cause des répétitions, ni à choisir une règle d'agrégation de leurs durées.
Ces contrôles ne certifient ni la stabilité des tests, ni la chronologie entre
builds, ni la compatibilité Maven. Ils ne s'étendent pas aux 19 autres projets.
Le problème des dates de fin de CI manquantes reste ouvert.

Suite : vérifier l'origine des répétitions et l'identification des noms de tests,
puis étendre un audit avec validation des lignes aux autres projets avant la
normalisation.

## Vérification de cette exécution

- Le script complété s'est terminé avec le code de sortie 0.
- Les compteurs principaux et les positions ont été recoupés indépendamment.
- L'empreinte SHA-256 du CSV est identique avant et après le contrôle :
  `4e41b18241133d877951eb32aa796898e6cb167cf6d3740e29996c8763824b95`.

