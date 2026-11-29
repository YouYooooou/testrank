# Premières variables historiques locales

Politique : **prospective-class-history-v1**, implémentée dans
ml/scripts/prospective_features.py. Elle utilise uniquement le registre de
collecte prospective, jamais les anciens labels RTPTorrent.

Une variable, ou feature, est une information calculée **avant** de lancer les
tests. Le label que l'on voudrait ensuite prédire est un résultat reçu **après**.
Ce composant ne contient ni modèle, ni score prédictif, ni entraînement.

## 1. Périmètre et date limite

Une décision désigne un run déjà ouvert par begin, une liste explicite de
classes qualifiées et les valeurs de leurs variables historiques.

Le cutoff est le début enregistré de ce run. L'appelant ne peut pas donner une
date passée à record_decision. Le calcul prend la borne la plus conservatrice
entre begun_at sérialisé et begun_at_ns ; ils doivent différer d'au plus une
microseconde, précision des dates textuelles du collecteur. Les timestamps
doivent être explicitement UTC.

Un résultat historique doit satisfaire toutes les conditions :

- même nom de projet et **même chemin de dépôt déclaré** ;
- autre run que celui de la décision ;
- état finished_with_reports ;
- date de réception locale explicite, cohérente avec début et déclaration de fin ;
- réception **strictement antérieure** au cutoff, sans égalité.

Le chemin du dépôt est comparé exactement comme conservé par le collecteur.
Une autre copie du même projet n'est donc pas fusionnée automatiquement. Des
classes renommées ne sont pas rapprochées : seul leur nom qualifié exact sert.
Ce choix limite le périmètre sans certifier l'identité de la classe exécutée.

Le code de sortie Maven n'est pas un filtre d'admissibilité. Un code non nul peut
accompagner des résultats de classes valides ; un code nul ne prouve pas leur
réussite. Un run sans rapport ou abandonné ne crée aucun résultat de classe.

## 2. Une observation admissible par classe et run

Le groupe (run_id, classname) doit avoir une seule observation et déclarer
testcase_count - skipped > 0. Tous les groupes répétés sont à réviser, même
s'ils ont des résultats identiques. Le programme ne choisit ni le premier ni
le dernier et ne fusionne pas les échecs par un OU.

Une observation entièrement ignorée n'est pas un exemple sans échec. Une durée
zéro est conservée. Une durée absente reste NULL. Les compteurs incohérents,
durées invalides et chronologies malformées provoquent un refus explicite.

Pour une observation admissible : le résultat vaut 1 si failures > 0 ou
errors > 0, sinon 0. Ici, 0 signifie « aucun échec observé dans cette
observation admissible », jamais « cette classe réussira toujours ».

## 3. Variables calculées

| Variable | Définition | Sans historique |
|---|---|---|
| history_count | Nombre de groupes antérieurs admissibles | 0 |
| failed_history_count | Nombre de ces groupes avec échec ou erreur | 0 |
| failure_rate | failed_history_count / history_count | NULL |
| duration_count | Nombre de durées connues parmi les groupes admissibles | 0 |
| mean_duration_seconds | Moyenne de ces durées connues | NULL |
| last_label | Résultat du groupe reçu en dernier | NULL |
| last_duration_seconds | Durée de ce dernier groupe, même si elle est inconnue | NULL |
| last_observation_ambiguous | Plusieurs groupes partagent la dernière réception | false |
| seconds_since_last_observation | Cutoff moins dernière réception admissible | NULL |
| seconds_since_last_failure | Cutoff moins dernière réception avec échec | NULL |

Si les dernières réceptions sont à égalité, les comptes restent calculables,
mais last_label et last_duration_seconds sont NULL, avec ambiguïté signalée.
L'identifiant lexical du run ne sert jamais à inventer leur chronologie.

La durée est la **somme des durées déclarées des testcases** par le collecteur.
Ce n'est pas le temps mural Maven. La moyenne ne transforme pas une mesure
inconnue en zéro et ne l'utilise pas dans son dénominateur.

## 4. Journal avant Maven

Le runner propose une option explicite --record-decision :

1. begin enregistre le contexte Git/POM et le début.
2. Une transaction BEGIN IMMEDIATE lit une vue cohérente de l'historique.
3. Le calcul conserve une capture **logique** des lignes utilisées : runs,
   groupes, observations, compteurs, durées, identifiants et empreintes XML.
4. Cette capture canonique et son SHA-256 sont inclus dans la décision.
5. L'heure réelle de fin de lecture/enregistrement est prise, puis la décision
   est commitée dans SQLite.
6. Le marqueur executor est commité avant le lancement du processus Maven.
7. La collecte existante reçoit ensuite les nouveaux résultats.

La capture logique n'est pas une copie du fichier SQLite. Elle permet de
recalculer les valeurs conservées à partir des références et valeurs réellement
lues. Son hash, comme celui du payload complet, détecte un changement d'octets ;
ce n'est pas une attestation d'horodatage par un tiers.

Le filtre sur observed_available_at est complété par la lecture effective et
cohérente avant le lancement. C'est important : le collecteur fixe son heure de
réception juste avant son commit. Une heure seule ne prouve pas qu'une ligne
était déjà lisible à une autre transaction. La décision n'affirme pas une
disponibilité antérieure à sa propre lecture. Son cutoff reste conservateur.

La population de classes provient du sélecteur explicite fourni **avant** les
tests. Les noms doivent être qualifiés et uniques, sans motif ni méthode.
L'ordre de cette liste est conservé comme déclaration. **Surefire n'est pas
configuré pour respecter cet ordre** : ordering_applied=false, model_used=false.
L'exhaustivité de la suite complète n'est pas certifiée.

Le sélecteur de noms qualifiés est documenté par Apache à partir de Surefire
2.19.1, version du pilote LittleProxy :
[Running a Single Test](https://maven.apache.org/surefire-archives/surefire-2.22.2/maven-surefire-plugin/examples/single-test.html).
Cette capacité de sélection ne garantit pas un ordre d'exécution.

## 5. Stockage et immuabilité

L'extension ajoute la table decisions et ses triggers lors du premier
enregistrement autorisé. Les quatre tables du collecteur et user_version=1
restent compatibles. Un ancien registre sans cette extension reste lisible ;
le mode par défaut du runner reste inchangé.

Chaque run a au plus une décision. INSERT de remplacement, UPDATE et DELETE
sont refusés, même pendant Maven. Le contexte du run et le marqueur executor
lié sont protégés contre modification, suppression et remplacement.

Une première décision après executor/process_exit ou après finalisation est
refusée. Dans le flux supervisé, le marqueur représente l'intention de lancer,
pas la preuve que le processus a effectivement démarré. Une erreur de spawn
peut donc conserver une décision et un run abandonné sans résultat.

Si la préparation échoue, Maven test n'est pas lancé. Les sondages de versions
peuvent avoir eu lieu auparavant. Si l'exécution échoue ensuite, sa décision
reste conservée. Aucun résultat ni succès de classe n'est déduit de cet abandon.

Ces garanties couvrent les opérations ordinaires de l'application et les
écritures SQL protégées. Le propriétaire du fichier peut supprimer la base ou
ses triggers ; il ne s'agit pas d'un système résistant à un administrateur
malveillant. L'horloge locale et l'environnement complet restent des limites.

## 6. Rejeu des anciennes captures

Le mode audit lit une base fermée avec contrôle d'empreinte attendu. Il
recalcule les variables aux débuts stockés des anciens runs, sans les modifier.
Sa liste de classes vient des rapports déjà reçus : elle est **rétrospective**.

Il ne crée aucune décision et n'affirme pas qu'une prédiction existait avant
ces anciens tests. Les trois captures initiales du 31 octobre restent donc
sans journal préexécution. Elles peuvent servir d'historique à une nouvelle
décision réelle.

## 7. Ce qu'il reste à faire

Élargir les classes, versions et projets ; collecter des échecs exploitables ;
définir les variables liées aux changements ; vérifier les identités et
conditions de réutilisation ; préparer les baselines et le découpage temporel.
Un même commit répété n'est pas un nouvel exemple indépendant pour l'évaluation.

Les observations de cette première politique constituent des informations
disponibles, pas encore un jeu d'entraînement validé ou une mesure de classement.
