# Diagnostiquer des résultats variables à code fixe

Cette étape distingue un résultat de test observé d'une faute fonctionnelle
démontrée. Un timeout est une méthode qui dépasse un délai ; il peut dépendre
du code, de l'état partagé, du démarrage et de l'environnement.

Le [bilan du 2 novembre](2026-11-02/report.md) décrit les premières répétitions.
Le [protocole](2026-11-02/protocol.md) a été fixé avant les cinq lancements.

## Deux options de diagnostic du runner

- `--full-test-stacktraces` ajoute `-DtrimStackTrace=false` : Surefire conserve
  les frames internes d'une erreur au lieu de limiter sa pile aux lignes du test.
- `--surefire-run-order` accepte seulement `filesystem`, `alphabetical` ou
  `reversealphabetical`. Il demande un **ordre réel** à Surefire. Les lignes
  `Running ...` du journal servent à vérifier ce qui a été annoncé.

Ces options sont conservées dans les métadonnées et la provenance. Le
comportement par défaut du runner conserve la commande antérieure.
Elles ne changent ni le code Java, ni le POM, ni les délais JUnit.

Les traces complètes seules sont compatibles avec `--record-decision`.
Un ordre Surefire explicite est **incompatible** avec `--record-decision` et
donc avec `--change-base`. Le journal historique v1 décrit un contexte sans
contrôle d'ordre ; le runner refuse leur combinaison avant les sondages ou
la création de fichiers. Le simulateur de comparaisons exclut également les
captures portant un contrôle Surefire explicite.

Exemple pour un **nouveau** diagnostic, dans le clone déjà au commit exact :

```powershell
$diagnosticClasses = 'org.littleshoot.proxy.impl.ProxyUtilsTest,org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest,org.littleshoot.proxy.StopProxyTest,org.littleshoot.proxy.DirectRequestTest,org.littleshoot.proxy.ProxyHeadersTest'
.\.venv\Scripts\python.exe ml\scripts\run_maven_capture.py --database data\processed\timeout-diagnostics\2026-11-02\registry.sqlite --repository data\processed\workspaces\2026-11-02-diagnostics\LittleProxy --project 'adamfisk@LittleProxy' --run-id 'my-new-unique-order-diagnostic' --java-home data\processed\tools\temurin8\jdk8u504-b01 --java-max-heap-mb 512 --tests $diagnosticClasses --full-test-stacktraces --surefire-run-order reversealphabetical --timeout-seconds 300 --output-dir data\processed\timeout-diagnostics\my-new-order-diagnostic
```

Cette commande lance réellement Maven ; elle n'ajoute pas cet essai au protocole
déjà figé. Il faut préparer les sorties pour éviter les anciens rapports et
choisir des identifiants/dossiers nouveaux, conformément au
[guide du collecteur](../data-collection/prospective.md).

## Auditer une expérience définie à l'avance

`ml/scripts/audit_timeout_repeats.py` lit un protocole JSON et une copie figée
du registre. La source reste en lecture seule. Exemple sur le lot terminé :

```powershell
.\.venv\Scripts\python.exe ml\scripts\audit_timeout_repeats.py --database data\processed\timeout-diagnostics\2026-11-02\registry-snapshot.sqlite --protocol docs\data-diagnostics\2026-11-02\protocol.json --expected-sha256 4e29dd284eaf3cfdf11a4a23700d945f00d839fda638d6256569f769eb8948b1 --output data\processed\timeout-diagnostics\my-new-audit.json
```

La sortie doit être nouvelle. Les archives XML référencées doivent rester
disponibles près de la base, aux chemins relatifs conservés par le collecteur.

Le module vérifie les compteurs, les méthodes, leurs issues et durées contre
les XML archivés, dont les octets et SHA-256 sont contrôlés. Le drapeau timeout
exige un élément XML error de type TestTimedOutException ; ni un nom de test,
ni une durée proche de cinq secondes, ni un code de sortie ne suffisent.

Chaque run prévu reste visible, même absent, abandonné ou incomplet. Une
population exploitable exige les classes attendues exactement une fois,
aucune classe inattendue ou entièrement ignorée et des méthodes nommées sans
répétition ambiguë. Les inconnues ne deviennent pas des succès inventés.

Les modes sont `baseline`, `full_stacktrace` et `order_control`. Les options
et le sélecteur réels enregistrés par l'exécuteur doivent correspondre au
protocole. Les contrôles restent séparés de la variabilité des baseline.

`outcome_variation` compare les **statuts** observés par méthode. Il ne permet
pas, seul, de distinguer plusieurs types d'error. `timeout_count` conserve
séparément le nombre de timeouts établis par XML. Une variation à code fixe
ne prouve ni un bug précis ni la stabilité future ; trois répétitions ne donnent
pas un taux d'erreur fiable. Aucun modèle, score de classement ou gain CI
n'est calculé par cet auditeur.
