# Diagnostic des phases Java

Le [bilan du 4 novembre](../data-expansion/2026-11-04/report.md) explique les
résultats et les limites. Le [protocole figé](2026-11-04/protocol.md) définit les
huit essais ; la [vérification indépendante](2026-11-04/verification.json)
recoupe leurs XML, ordres réellement annoncés et traces.

## Construire une nouvelle sonde

Depuis la racine du dépôt, avec le JDK et ASM présents localement :

```powershell
$asmJar = Join-Path $HOME '.m2\repository\org\ow2\asm\asm\9.7.1\asm-9.7.1.jar'
.\.venv\Scripts\python.exe -m ml.instrumentation.phase_agent.build --java-home data\processed\tools\temurin8\jdk8u504-b01 --asm-jar $asmJar --output data\processed\my-new-phase-agent.jar
```

Le fichier de sortie doit être nouveau. Le constructeur ne télécharge rien ;
il compile les sources Java dans un répertoire temporaire, inclut ASM et ses
notices, puis retourne les empreintes des entrées et du JAR. L'artefact utilisé
le 4 novembre et son manifeste de construction restent dans
`data/processed/phase-diagnostics/2026-11-04/`.

## Options du runner

Ajouter ensemble `--phase-agent CHEMIN_JAR` et `--phase-events-dir NOUVEAU_DOSSIER`
à une capture diagnostique. Le dossier des événements doit être extérieur au
dépôt exécuté et aux sources brutes. Ces options sont incompatibles avec
`--record-decision`. L'agent est injecté via l'environnement des processus
enfants, en préservant les options existantes. Le JAR est contrôlé par empreinte
avant et après les processus.

Les quatre classes ciblées sont DirectRequestTest, HttpClientUtil,
ProxyUtils et DefaultHttpProxyServer$DefaultHttpProxyServerBootstrap.
Cette sonde est propre à ce diagnostic LittleProxy ; elle n'est pas un
profileur Java généraliste. Les horodatages utilisent `nanoTime`, une horloge
de durée monotone, et ne sont pas des dates UTC.

Les retours observés sont des retours normaux. Une exception peut laisser un
intervalle ouvert ; une phase absente ou ouverte reste sans durée complète.
Les fixtures JUnit et l'arrêt réel des threads Netty ne sont pas mesurés.
Le statut XML reste prioritaire pour établir une erreur ou un timeout.

## Rejouer l'audit existant

Cette commande est en lecture seule et exige une nouvelle sortie :

```powershell
.\.venv\Scripts\python.exe ml\scripts\audit_phase_timings.py --database data\processed\phase-diagnostics\2026-11-04\registry-snapshot.sqlite --expected-sha256 71b5f66603b4aaa74ab475fbdf498252dc1263217d993efeb8c505a0aa532ae3 --protocol docs\data-profiling\2026-11-04\protocol.json --events-root data\processed\phase-diagnostics\2026-11-04\phase-events --output data\processed\my-new-phase-audit.json
```

L'audit vérifie les empreintes XML, la population, la provenance de commande,
les paires d'événements, leur santé et leurs durées. Il ne remplace pas la
vérification indépendante des messages `Running` ni l'archivage du JAR injecté.
Les médianes par méthode utilisent au plus un échantillon par run et phase ;
les phases imbriquées ne doivent pas être additionnées.

**Limite importante du lot actuel :** récupérer le PID avec RuntimeMXBean
peut déjà résoudre le nom de machine avant les tests dans ce JDK 8. Les très
petites durées hostname observées ne permettent pas d'exclure DNS comme cause
des anciens coûts. Les timings et issues sont ceux d'exécutions instrumentées,
sans preuve de causalité ni gain de CI.
