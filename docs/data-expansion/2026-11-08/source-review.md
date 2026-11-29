# Revue des sources avant élargissement jade4j — 8 novembre 2026

Cette revue statique précède tout nouvel essai. Le JSON conserve les classes,
commits, blobs, empreintes SHA-256 et commandes exactes. Aucun Maven ni test
n'a été lancé. Le clone source du 4 novembre est resté propre.

## Périmètre proposé

**21 classes existantes, 122 annotations @Test par version**, dont deux méthodes
CompilerTest déjà ignorées par l'auteur. Ce sont des attentes de sources, pas
des résultats. Un lot complet de cinq versions pourrait rapporter 105 observations
de classes et 610 cas, dont 10 ignorés ; ce ne sont pas 610 méthodes distinctes
et ce n'est pas la suite entière du projet.

Les anciennes classes ArgumentSplitterTest, JadeEscapeTest et BooleanUtilTest
restent incluses. S'ajoutent compilation HTML, parser/chemins, chargeurs de patrons,
modèle de données, exceptions et analyse de caractères. Les classes paramétrées
ou entièrement @Ignore sont hors de ce premier élargissement pour garder une
population fixe, choisie par structure et non résultat. Les deux @Ignore de
méthodes CompilerTest restent intacts. OGNLExpressionTest contient seulement
des faux @Test commentés ; ParserTest est un support sans test actif.

## Versions consécutives et justification

| Commit | Premier parent | Changement |
|---|---|---|
| dd99bc817ab563df93fab38e177ee2524f5829c6 | ea6ef5b047fe29241d57e810424d8150b67c115d | ReaderTemplateLoader et ses tests ; second parent de fusion conservé. |
| b1b95a403c12d41ead35e9c050d1336f313d6dbc | dd99bc817ab563df93fab38e177ee2524f5829c6 | Historique documentaire seul. |
| 12a7ee75382229da9019c878e821189a73c56a3f | b1b95a403c12d41ead35e9c050d1336f313d6dbc | Refactorisation BasePathHandling : Jade4J, JadeConfiguration, Parser, Lexer, PathHelper et FileTemplateLoader ; cinq classes sélectionnées changent. |
| 5ec464dce5a6850cce9d764d65a463a42ca90be2 | 12a7ee75382229da9019c878e821189a73c56a3f | Correction d'un appel dans JadeConfigurationTest. |
| bb914e57b23e0fd5485f5b971a711fe103839335 | 5ec464dce5a6850cce9d764d65a463a42ca90be2 | Retrait BasePathHandling de JadeConfiguration, documentation, version 1.3.0-SNAPSHOT. |

Les 21 classes et les 122 annotations ont été recoupées aux cinq commits.
Les six descendants premier-parent accessibles sur master sont seulement des
préparations de release/reverts de métadonnées : ce lot couvre davantage de
changements fonctionnels. Le choix précède les résultats des nouveaux essais.

## Contexte et risques

- POM 1.2.8-SNAPSHOT sur les quatre premiers commits, puis 1.3.0-SNAPSHOT ;
  source/target 1.6, Compiler 3.7.0, Surefire 2.20.1, JUnit 4.12, sourceEncoding UTF-8.
- **Chemins avec espaces :** TestFileHelper appelle getResource(...).getFile sans
  décodage ; FileTemplateLoader fait new File sans décoder %20. La nouvelle copie
  `C:/testrank-workspaces/2026-11-08/jade4j`, sans espaces, est une précaution de
  compatibilité environnementale. Aucun code, test ou POM n'est corrigé pour cela.
- **Windows :** PathHelperTest vérifie disque et séparateurs Windows ;
  FileNameBuilderTest attend includes/layout.jade. Les ressources HTML peuvent
  dépendre de LF/CRLF. Conserver contexte et erreurs sans les attribuer d'emblée
  au dernier changement.
- **Encodage :** la plupart des lectures fixent UTF-8 ; certaines lectures de
  CompilerIndentationErrorTest utilisent l'encodage par défaut. Le relever.
- **JVM :** JDK 8, tas demandé 512 Mio et forkCount 0 explicitement conservés,
  suite au problème Surefire précédent ; pas d'équivalence CI ni gain revendiqué.
- **Expressions :** JsExpressionHandler existe, mais les chemins sélectionnés
  utilisent JEXL. Aucun test sélectionné ne vise expressément Nashorn.
- **Réseau :** les cas sélectionnés lisent des fichiers locaux ou des valeurs
  en mémoire, sans appel HTTP/socket explicite trouvé. Les URL de doctypes sont
  des chaînes ; Maven peut résoudre ses dépendances en ligne. Cette lecture n'est
  pas une garantie de confinement de toutes les dépendances.
- **Assertions :** certaines exceptions sont attendues ou interceptées upstream.
  Un succès ne certifie pas une couverture complète ; un échec local ne démontre
  pas un défaut logiciel distinct.

Les empreintes du JSON portent sur les **octets exacts des blobs Git**. Le
checkout Windows peut convertir LF/CRLF ; son POM sera contrôlé séparément.
Aucun entraînement, résultat de test, licence certifiée ou métrique de performance
n'est produit ici. La liste intégrale des 21 classes figure dans le JSON.
