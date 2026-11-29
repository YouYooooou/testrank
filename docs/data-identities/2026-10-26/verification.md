# Comprendre la vérification des noms de classes

Cette étape concerne LittleProxy, le 26 octobre 2026. L'objectif est de relier
le nom rapporté par les tests à une déclaration présente dans une version de
code référencée par les métadonnées. Elle conserve les 15 799 observations et
les 15 772 groupes de la préparation précédente.

## Les mots à connaître

- **Commit** : version enregistrée dans Git, identifiée ici par un SHA complet.
- **Arbre Git** : liste des fichiers d'une version, sans avoir besoin de la
  copier dans un dossier de travail.
- **Blob Git** : contenu d'un fichier. Son identifiant Git et son SHA-256
  permettent de retrouver exactement le texte examiné.
- **Package** : espace de noms Java, par exemple `org.littleshoot.proxy`.
- **Déclaration** : texte qui introduit une classe, par exemple
  `class HttpProxyTest`. Le chemin du fichier et un `import` ne suffisent pas.
- **Correspondance statique** : nom du package et classe retrouvés dans les
  sources. Cela ne démontre pas que la CI a compilé ou exécuté cette classe.

## Comparaison avec ce qui était déjà préparé

La préparation précédente proposait 14 726 labels candidats, dont 187 avec
échec observé. Elle utilisait une heuristique sur la forme du nom ; cette
nouvelle étape apporte une preuve de présence dans une source référencée.

| Contrôle sur les 15 772 groupes | Groupes | Observations |
|---|---:|---:|
| Package et déclaration de classe retrouvés | 7 672 | 7 690 |
| Commit d'origine renseigné mais objet absent localement | 3 301 | 3 307 |
| Aucun commit d'origine renseigné | 4 798 | 4 801 |
| Nom court non résolu dans un commit lisible | 1 | 1 |
| Total conservé | 15 772 | 15 799 |

Les contrôles de nom et de label sont deux dimensions différentes. Leur
croisement donne **7 126 labels candidats avec correspondance source** :
6 964 sans échec observé et 162 avec échec. Parmi les autres labels candidats,
3 085 ont un objet de commit absent et 4 515 n'ont pas d'original renseigné.
Aucun des anciens labels n'a été changé par cet audit.

La couverture diffère selon le label : 162/187 avec échec contre
6 964/14 539 sans échec. Restreindre une évaluation aux correspondances
retrouvées peut donc changer sa population. Aucun de ces sous-ensembles
n'est déclaré prêt pour l'entraînement.

## Pourquoi des versions manquent

Les 581 jobs se répartissent ainsi :

| Situation | Jobs |
|---|---:|
| Commit d'origine présent dans l'archive locale | 332 |
| Commit d'origine renseigné mais objet absent | 99 |
| Aucun commit d'origine renseigné | 150 |

Les 431 jobs documentés utilisent 264 commits d'origine distincts. L'archive
locale en contient 225 ; 39 manquent. Cela décrit cette archive, sans conclure
que ces versions ont disparu de toutes les sources possibles.

Les métadonnées contiennent aussi des listes de **commits inclus** dans un
changement. Ces listes sont conservées avec leur source. Elles ne sont pas
traitées comme autant de versions exécutées par CI. L'audit ne choisit jamais
un commit inclus ou le HEAD actuel pour remplacer un original absent.
Même l'association `original_commit` reste un rôle de métadonnées : une
certification de l'arbre réellement exécuté demanderait une preuve CI supplémentaire.

## Le cas `proxy` et le cas des tests hérités

Les dix observations nommées `proxy` représentent sept groupes. Quatre n'ont
pas d'original, deux pointent vers des objets absents et un a un commit
lisible : `eb69bad6fee8ba5fc1a54b84e244bb558a0fa6c6`, job `10184649`.
Dans ses onze fichiers sous `src/test/java`, aucun type de premier niveau
nommé `proxy` n'a été trouvé. Les packages déclarés sont
`org.littleshoot.proxy`. Le nom court n'est pas automatiquement transformé
en un nom qualifié. Des sources générées, des dépendances ou un nom issu du
reporting restent des explications à vérifier.

À l'inverse, une classe peut exister sans déclarer de méthode `@Test` locale.
Au commit `7c6107119cc20ff22dc5302b4f4853b7924d3a28`,
`UnencryptedTCPChainedProxyTest` hérite de `BaseChainedProxyTest` ; des méthodes
de test existent plus haut dans cette hiérarchie. L'audit n'exige donc pas
d'annotation de test dans chaque fichier correspondant.

## Méthode, difficultés et limites

Le script lit l'archive Git sans checkout, sans récupération réseau et sans
compiler le projet. Les corps des objets lus sont vérifiés contre leurs
identifiants Git ; les sources ont aussi un SHA-256. Les fichiers réguliers
sous `src/test/java` sont analysés une seule fois par contenu puis réutilisés
entre commits.

Le lecteur masque commentaires, chaînes et caractères avant de repérer package
et types de premier niveau. Les classes imbriquées ne sont pas promues en
classes de premier niveau. Des cas comme les échappements Unicode, les text
blocks ou une syntaxe non prise en charge restent inconclusifs. Un inventaire
partiellement analysé n'est pas déclaré complet. Sur ce pilote, aucun fichier
du périmètre n'a produit d'analyse incomplète.

Une revue a identifié un problème de fins de lignes : un commentaire `//`
suivi d'un retour CR seul pouvait masquer la classe suivante. Le lecteur
normalise désormais CR, LF et CRLF pour l'analyse uniquement, tout en gardant
les empreintes des octets originaux. Un test couvre les trois variantes.

Les 225 POM examinés ont un seul POM racine sans module déclaré, comme indice
favorable au périmètre. Le POM effectif, ses parents, profils et plugins ne
sont pas résolus. Cette lecture ne démontre pas un projet compilable.

## Où lire les résultats

- `ml/scripts/audit_test_identities.py` : programme de vérification.
- `ml/tests/test_audit_test_identities.py` : cas isolés avec dépôts Git temporaires.
- [identities.md](identities.md) : résumé produit par le programme.
- [identities.json](identities.json) : totaux, source et référence aux preuves.
- `data/processed/test-identities-2026-10-26.json` : preuves détaillées locales,
  avec chaque groupe, les relations de commits, les arbres, chemins, blobs,
  déclarations et lignes. Ce fichier volumineux reste exclu de Git.
- [checks.json](checks.json) : recoupements avec les bases précédentes et empreintes.

Commande de reproduction :

```powershell
.\.venv\Scripts\python.exe ml\scripts\audit_test_identities.py --output-dir docs\data-identities\2026-10-26 --details data\processed\test-identities-2026-10-26.json
```

Choisir de nouveaux noms de sortie pour conserver une capture antérieure.
La preuve détaillée et le résumé doivent être recoupés par leur SHA-256.
Les labels précédents, le CSV brut et les bases CI et normalisée sont préservés.

Validation finale : **172 tests réussis en 94,930 secondes**, comprenant les
129 tests précédents, 11 tests de correspondance Java et 32 tests du collecteur.
Les dix premiers tests d'identité étaient déjà verts ; la revue indépendante
a ajouté le cas CR/LF/CRLF. Les empreintes de la base CI et du CSV brut sont
également identiques à celles consignées lors de la normalisation.

Les fins CI restent absentes : **0 historique temporel certifié**, même pour
une classe retrouvée dans les sources. Le collecteur local de prochaines
exécutions est documenté séparément dans
[le guide de collecte](../../data-collection/prospective.md). Il ne remplit pas
artificiellement les dates manquantes de cet ancien dataset.
