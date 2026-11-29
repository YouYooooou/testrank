# Revue statique jade4j avant le lot alterné — 8 novembre 2026

Cette revue précède les issues des nouveaux essais. Elle lit les objets Git et
le registre local sans checkout, Maven, compilation ou test. Le clone source
est resté propre avant et après lecture. Les protocoles précédents sont intacts.

## Cinq versions encore non capturées

Les cinq HEAD ci-dessous étaient tous absents des runs jade4j du registre au
moment de la revue. Ils sont consécutifs par premier parent ; les autres parents
des fusions restent conservés dans le JSON.

| HEAD | Premier parent |
|---|---|
| `f2e2d5f56e502bed11c72318446abcc1dbabcb3e` | `58c61f75a9aea9821413d505c5b2bca96fe0d7c4` |
| `b91f08a89c1c89d8227a580bac3cfceedfd10098` | `f2e2d5f56e502bed11c72318446abcc1dbabcb3e` |
| `b92f37817be3f6fab43be71ed9d492dfe56c5076` | `b91f08a89c1c89d8227a580bac3cfceedfd10098` |
| `5a7f2c7f666c218b5d1439fe492c30fbde72917e` | `b92f37817be3f6fab43be71ed9d492dfe56c5076` |
| `ea6ef5b047fe29241d57e810424d8150b67c115d` | `5a7f2c7f666c218b5d1439fe492c30fbde72917e` |

Le choix prend les cinq ancêtres immédiatement avant dd99bc8, déjà collecté.
Il utilise leur structure et leur disponibilité locale, pas les résultats des
nouveaux tests. Ce sont d'anciens commits exécutés aujourd'hui, pas de nouveaux
commits de développement ni une reconstitution certifiée d'anciens jobs Travis.

## Population fixe de vingt classes

Les vingt classes sont celles du lot précédent, **moins ReaderTemplateLoaderTest**.
Ce fichier n'existe dans aucun des cinq commits ; il est ajouté à dd99bc8,
juste après cet intervalle. Cette exclusion est donc décidée avant les issues,
pour une population constante, sans retirer un test selon son succès ou échec.
Les trois petites classes du premier pilote restent incluses.

Chaque version contient **118 annotations @Test, dont 2 méthodes @Ignore**
(conditionalComment et expressionLenientVariableEvaluation dans CompilerTest).
Aucune classe choisie n'utilise de runner paramétré. Si la collecte aboutit et
JUnit les rapporte normalement, on attend 100 observations de classes et
590 cas sur les cinq versions, dont 10 ignorés et 580 non ignorés. Ce sont des
comptes statiques indicatifs, pas 590 méthodes distinctes ni une suite complète.

- `de.neuland.jade4j.compiler.CompilerTest`
- `de.neuland.jade4j.compiler.CompilerIndentationErrorTest`
- `de.neuland.jade4j.compiler.CompilerTagErrorTest`
- `de.neuland.jade4j.exceptions.JadeExceptionTest`
- `de.neuland.jade4j.model.JadeModelTest`
- `de.neuland.jade4j.parser.AssignmentParserTest`
- `de.neuland.jade4j.parser.ComplexIndentOutdentParserTest`
- `de.neuland.jade4j.parser.DoctypeParserTest`
- `de.neuland.jade4j.parser.FileNameBuilderTest`
- `de.neuland.jade4j.parser.IncludeParserTest`
- `de.neuland.jade4j.parser.JadeParserTest`
- `de.neuland.jade4j.parser.LargeBodyTextParserTest`
- `de.neuland.jade4j.parser.PathHelperTest`
- `de.neuland.jade4j.parser.expression.BooleanUtilTest`
- `de.neuland.jade4j.parser.node.TagNodeTest`
- `de.neuland.jade4j.template.JadeConfigurationTest`
- `de.neuland.jade4j.template.JadeRunFullTemplateTest`
- `de.neuland.jade4j.util.ArgumentSplitterTest`
- `de.neuland.jade4j.util.CharacterParserTest`
- `de.neuland.jade4j.util.JadeEscapeTest`

## POM identique, contexte explicite

Les cinq POM Git sont identiques : version1.2.8-SNAPSHOT, source/target1.6,
Compiler3.7.0, Surefire2.20.1 et JUnit4.12. SHA-256 :
`7f23fb005aaa3dd42bf656f22e05276f18ec38b069ff7616486efe207cfd21e9` ;
blob Git `873a157e22fc8b2c3877fe151c38d6877bd71196`.

Le plan conserve JDK8, forkCount0 et tas demandé512Mio. L'encodage par défaut
Cp1252 relevé par l'orchestrateur est conservé, sans option file.encoding
supplémentaire. Cette revue Git ne mesure pas elle-même l'encodage de la JVM.
Une nouvelle copie d'exécution sans espaces évite le risque connu %20 des
ressources ; aucun fichier source, test, assertion ou POM n'est adapté.

## Changements et précautions d'interprétation

- f2e2d5 ajoute le contrôle de répertoire de base et modifie Parser ; les tests
  de configuration sélectionnés comprennent déjà sept cas.
- b91f08 modifie CompilerTest.readFile : la lecture avec l'encodage par défaut
  devient explicitement UTF-8. Il s'agit d'un changement du lecteur de résultats
  attendus dans le test. Les issues de la première version peuvent donc être
  sensibles au contexte d'encodage ; elles devront être expliquées sans changer
  ce contexte après observation.
- b92f378 modifie la production JexlExpressionHandler/JadeModel pour propager
  des variables non locales lors d'une sortie de portée.
- 5a7f2 et ea6ef5 modifient surtout IssuesTest et ses fixtures. La suite
  paramétrée IssuesTest reste hors du présent périmètre fixe.
- Les ressources ont des arbres Git différents selon la version. Le JSON
  conserve les identifiants, SHA-256 des octets d'arbre et des listes récursives.
- Les risques Windows (séparateurs, LF/CRLF, chemins encodés) restent documentés.
  Les tests sélectionnés lisent des fichiers locaux/en mémoire ; Maven peut
  toujours résoudre des dépendances en ligne. Pas de garantie globale de réseau.
- Une assertion en échec reste une observation ; elle ne prouve pas un défaut
  fonctionnel distinct. Ni gain CI, modèle entraîné, licence certifiée, ni jeu
  aveugle tenu à l'écart n'est annoncé.

Les SHA-256 des classes et du POM portent sur leurs octets de blobs Git. Le
checkout peut convertir les fins de ligne ; l'orchestration doit vérifier ses
entrées effectives séparément. La réception locale des résultats, et non la
chronologie des commits Git, déterminera le découpage temporel.
