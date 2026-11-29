# Projets à examiner pour le premier lot TestRank

Date : 24/10/2026. Cette proposition oriente la préparation des données ; elle
ne constitue pas une sélection validée pour l'entraînement.

## Comment comparer les projets

Le volume de lignes seul n'est pas un critère suffisant. Il faut croiser :

1. Le nombre de jobs contenant au moins une classe en échec, puis le nombre de
   builds distincts associés : plusieurs jobs d'un build ne sont pas des
   changements de code indépendants.
2. Les répétitions, copies identiques, labels opposés et collisions de positions.
3. Les durées nulles, méthodes non exécutées et noms de tests à vérifier.
4. La couverture des métadonnées CI, séparément pour les jobs avec et sans échec.
5. Le périmètre Maven mono-module aux commits effectivement étudiés.

L'[audit comparatif](audit.md) et son [JSON](audit.json) fournissent les mesures
des 20 projets. L'[examen des dépôts](repository-heads.md) fournit des preuves
sur les manifestes des HEAD archivés ; il ne certifie pas les anciens commits.
Les noms atypiques sont signalés par une heuristique de forme ASCII. Un nom
court peut aussi désigner une classe valide du package par défaut ; ces
signalements demandent une vérification, sans exclusion automatique.

## Trois pistes prioritaires, une réserve

Les quatre projets ci-dessous présentent au HEAD archivé un seul `pom.xml`
et aucun module déclaré. Les colonnes de répétitions concernent les couples
`(job, classe)` ; les copies comparent les huit valeurs textuelles du CSV.

| Projet | Jobs | Jobs avec échec | Couverture job/build | Couples répétés | Labels opposés | Durées nulles |
|---|---:|---:|---:|---:|---:|---:|
| dynjs | 1 020 | 55 | 91,67 % | 0 | 0 | 4,80 % |
| LittleProxy | 581 | 77 | 74,18 % | 27 | 0 | 5,10 % |
| jade4j | 932 | 96 | 99,89 % | 0 | 0 | 31,70 % |
| HikariCP, réserve | 1 662 | 132 | 94,89 % | 16 251 | 63 | 4,57 % |

Aucune copie textuelle identique ni collision de positions n'est observée sur
ces quatre projets. Les dénominateurs des durées nulles sont les lignes valides.
Le nombre de jobs avec échec ne représente pas un nombre de bugs distincts.

La couverture globale peut masquer une couverture différente des échecs :

| Projet | Jobs avec échec couverts | Couverture avec échec | Couverture sans échec observé | Builds identifiés avec échec de test |
|---|---:|---:|---:|---:|
| dynjs | 41 / 55 | 74,55 % | 92,64 % | 25 |
| LittleProxy | 62 / 77 | 80,52 % | 73,21 % | 62 |
| jade4j | 96 / 96 | 100,00 % | 99,88 % | 59 |
| HikariCP, réserve | 125 / 132 | 94,70 % | 94,90 % | 125 |

Un build est compté ici dès qu'au moins une classe observée y est en échec.
Ce compteur ne provient pas du statut global CI et ne prouve pas que tous les
jobs du build ont été récupérés.

### dynjs

Piste à vérifier pour un premier traitement : aucun couple répété, nom atypique
ou conflit de positions observé. La couverture globale de 91,67 % masque une
couverture de seulement 41/55 jobs avec échec (74,55 %), contre 92,64 % des jobs
sans échec. Restreindre l'étude aux métadonnées retrouvées pourrait donc biaiser
les résultats. Seuls 25 builds distincts avec échec de test sont identifiés :
ce faible volume et leur répartition temporelle devront être examinés avant
de définir les découpages.

### LittleProxy

Piste prioritaire comme pilote déjà exploré. Les 27 répétitions ont des labels
cohérents mais des positions et durées différentes ; aucune fusion n'est
décidée. Dix lignes portent un nom court, dont `proxy`, à identifier avant de
les assimiler à des classes Java. La couverture CI de 74,18 % impose d'examiner
les jobs absents et le biais éventuel d'un sous-ensemble documenté.

### jade4j

Piste prioritaire pour comparer les classements par nombre de tests : aucune
répétition de classe, nom atypique ou collision de positions observé et une
couverture CI presque complète. Les 31,70 % de durées nulles empêchent de
considérer les mesures de temps comme fiables sans traitement supplémentaire.
Les observations entièrement ignorées sont à traiter séparément avant de
construire les labels d'entraînement.

### HikariCP

Réserve à examiner avant inclusion : la structure du HEAD est favorable au
périmètre et le nombre de jobs avec échec est intéressant, mais 16 251 couples
sont répétés. Parmi eux, 63 ont des observations avec et sans échec, réparties
sur 44 jobs. Il faut vérifier leur origine et leur granularité ; ni un label
unique arbitraire ni un diagnostic de test instable ne sont justifiés.

## Pourquoi les autres restent à examiner

Des volumes importants d'échecs existent dans jOOQ, Cloudify ou Wicket, mais les
HEAD inspectés déclarent plusieurs modules Maven. jsprit est aussi multi-module.
DSpace déclare ses modules dans les profils de son POM : l'absence de modules
directs ne suffit pas à le considérer mono-module.

SonarQube et OkHttp utilisent Gradle au HEAD archivé. Cela ne prouve pas leur
configuration à l'époque du dataset. jcabi-github garde une piste ouverte :
son POM racine ne déclare pas de module, mais ses autres POM sont des exemples
et tests d'intégration à examiner, et sa couverture CI est plus faible.

Ces constats évitent une sélection sur le seul nombre d'échecs ; ils ne
constituent pas une exclusion définitive des données historiques.

## Décisions prises et travaux restants

- Toutes les observations sources sont conservées. Les cas ambigus sont
  signalés ; aucune règle automatique de suppression ou de fusion n'est appliquée.
- Aucune table d'entraînement, feature ou prédiction n'est produite par cet audit.
- Les quatre pistes ont encore besoin d'une vérification des commits réellement
  associés, de l'identité des classes, des observations sans méthode exécutée
  et des conditions de réutilisation des sources.
- Les dates de fin de CI explicites restent absentes. Aucun projet n'est donc
  déclaré prêt pour un historique garantissant la disponibilité des résultats
  avant chaque prédiction.
- La prochaine préparation doit conserver la traçabilité vers le fichier et la
  ligne source, puis définir les règles de normalisation à partir de ces constats.

