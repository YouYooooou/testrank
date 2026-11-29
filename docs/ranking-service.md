# Service local de classement TestRank

Le modèle du 13 novembre est accessible via une API locale FastAPI. Une API
permet à un autre programme de demander un classement et de recevoir une
réponse JSON. Dans cette version, le programme donne la référence d’une décision
TestRank déjà enregistrée. Une décision contient la liste des classes candidates
et les variables calculées avant un lancement Maven.

Au démarrage, le service charge le modèle et les décisions d’une copie figée
du registre SQLite. Les deux fichiers doivent correspondre aux empreintes
SHA-256 indiquées. Une empreinte identifie précisément le contenu d’un fichier.
Le service ouvre la base en lecture seule et réutilise le calcul de
`score_decision`. Le client reçoit les scores et toutes les classes classées,
avec les empreintes du modèle, de la copie du registre et de la décision.

## Démarrer sur Windows

Depuis la racine du dépôt, installer les dépendances du service dans un
environnement Python 3.13 dédié. Les autres scripts Python du dépôt restent
utilisables avec leur interpréteur habituel.

```powershell
py -3.13 -m venv data\processed\tools\rank-api-venv
$rankPython = '.\data\processed\tools\rank-api-venv\Scripts\python.exe'
& $rankPython -m pip install -r .\ml\requirements-ranking.txt
```

Pour démarrer sur le port 8765 avec les fichiers locaux du 13 novembre,
lancer cette commande et garder le terminal ouvert. `Ctrl+C` arrête le service.

```powershell
$rankPython = '.\data\processed\tools\rank-api-venv\Scripts\python.exe'
& $rankPython -B -m ml.ranking_service --model .\data\processed\models\2026-11-13\logistic.json --model-sha256 7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df --snapshot .\data\processed\expansion\2026-11-13-model\prospective-snapshot-model-2026-11-13.sqlite --snapshot-sha256 6b9d64cc0c69ce2032eedd48e308a009e942dc16a3230b548cf7de5ff30d7f81
```

Les fichiers sous `data/processed` proviennent des campagnes locales et sont
ignorés par Git. La commande suppose que le modèle et la copie figée du 13
novembre sont présents. On peut fournir d’autres fichiers et leur empreinte
avec les mêmes options.
[Rapport du premier modèle](data-expansion/2026-11-13-model/report.md)

## Demander un classement

Dans un deuxième terminal PowerShell, vérifier que le service est prêt avec
`/health`, puis rejouer une des décisions du 13 novembre avec `/rank`.

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:8765/health'
$decisionReference = @{
    run_id = 'LittleProxy-model-20261113-03-070e6c1'
    decision_sha256 = 'aeab6c70e914e802b2440e28742c293506ab1d9eed2368aeed453e4b72da22d8'
} | ConvertTo-Json -Compress
$ranking = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8765/rank' -ContentType 'application/json' -Body $decisionReference
$ranking.scores | Format-Table
```

Dans cet exemple, la première ligne est `ProxyHeadersTest` avec un score
d’environ 0,076. Le score sert à classer les candidats. Sa correspondance avec
une probabilité d’échec reste à évaluer. Pour une autre décision, utiliser
l’identifiant et l’empreinte de son reçu préexécution. FastAPI publie également
le contrat interactif sur [la page locale de documentation](http://127.0.0.1:8765/docs)
pendant que le service tourne.

| Code HTTP | Signification |
|---:|---|
| 200 | Santé du service ou classement disponible |
| 400 | Le corps contient du JSON invalide ou des clés en double |
| 404 | Décision absente du registre chargé |
| 409 | L’empreinte donnée diffère de celle de la décision enregistrée |
| 413 | Le corps dépasse 2 048 octets |
| 415 | Le corps doit être transmis en `application/json` |
| 422 | Référence invalide, plan de comparaison absent ou décision trop ancienne pour le modèle |

## Vérifier le service

```powershell
& '.\data\processed\tools\rank-api-venv\Scripts\python.exe' -B -m unittest ml.tests.test_ranking_service -v
```

Les quatre décisions du 13 novembre, soit 20 scores de classes, reproduisent
exactement les reçus de classement. Ces appels rejouent des décisions connues.
Le plugin Maven peut appeler cette API en mode observation à partir d’une
décision enregistrée. La capacité de détection reste à mesurer sur des
exécutions contenant des échecs. [Essayer le plugin Maven](maven-plugin.md)
