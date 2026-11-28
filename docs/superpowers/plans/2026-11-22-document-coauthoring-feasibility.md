# Atelier de rédaction LIA — faisabilité et proposition fonctionnelle

**Date :** 22 novembre 2026. **Statut :** proposition, avant implémentation.

[Analyse systémique, vérifications et plan TDD](./2026-11-22-document-coauthoring-system-analysis.md).

Demande : un écran pour écrire à deux, la personne et LIA, sur un document nouveau ou importé en TXT, Markdown ou DOCX. Les interventions de LIA restent révisables ; les modifications alimentent un historique restaurable. Précisions du propriétaire : viser le maximum de fidélité DOCX possible, réutiliser la rédaction documentaire avancée existante, corédiger directement dans l'interface de LIA, puis télécharger le fichier, le déposer dans le Drive du connecteur actif ou l'ajouter à un espace de connaissances.

## 1. Conclusion et niveau de preuve

La fonctionnalité est faisable et cohérente avec LIA. Elle mérite un domaine et un écran propres : sa donnée durable est un document, avec ses versions et ses propositions, et son rythme est celui de l'écriture.

**Contrat d'usage :** la personne tape, sélectionne, met en forme et révise dans l'écran de LIA. Les suggestions de LIA apparaissent au même endroit, sur le passage concerné ; la personne peut continuer d'écrire pendant leur préparation. Un moteur intégré peut porter l'édition, mais le parcours reste dans l'application. Le téléchargement, le dépôt dans le Drive actif et l'ajout à un espace sont les trois sorties requises au lancement. Elles publient une version précise et laissent le document de travail et son historique dans LIA.

Le code actuel fournit la rédaction, une partie du rendu Office, les aides sur sélection, la recherche Internet, les budgets et des composants d'interface. Il ne fournit pas encore le contrat d'édition documentaire : conservation d'un original importé, ancrage durable des sélections, changements suivis, décisions atomiques, historique et reprise après conflit.

**Direction recommandée :** interface native LIA ; moteur spécialisé DOCX derrière un adaptateur ; moteur texte/Markdown respectant le fichier source ; service commun de propositions et de versions. Évaluer SuperDoc en premier pour le DOCX et ONLYOFFICE comme solution de comparaison. Le choix final dépend d'un essai local reproductible, des licences exactes des paquets retenus et de la fidélité sur le corpus LIA. Une documentation fournisseur n'est pas une qualification de son intégration.

Trois preuves sont distinctes : inspection du code LIA actuel, capacités publiées par les fournisseurs consultées ce jour, et futures mesures de bout en bout. Aucun moteur nouveau n'a été installé ni qualifié dans cette étude. Aucune promesse d'identité parfaite de pagination Word n'est faite.

## 2. Ce que LIA possède réellement

| Élément vérifié | Réutilisation | Limite actuelle |
|---|---|---|
| [`document_generation/service.py`](../../../apps/api/src/domains/document_generation/service.py), [`schemas.py`](../../../apps/api/src/domains/document_generation/schemas.py) | Rédaction structurée, slot configurable, préférences, génération de documents nouveaux | Le schéma décrit le sens du contenu ; il n'est pas une représentation exhaustive d'un fichier Word importé |
| [`renderers/docx.py`](../../../apps/api/src/domains/document_generation/renderers/docx.py), [`docx_ooxml.py`](../../../apps/api/src/domains/document_generation/renderers/docx_ooxml.py), [`docx_styles.py`](../../../apps/api/src/domains/document_generation/renderers/docx_styles.py) | Styles, titres et listes, champs Word, sommaire, en-têtes/pieds, tableaux, figures, sources, sections paysage | Le constructeur appelle `docx.Document()` : il crée un document neuf, sans éditer le paquet original |
| [ADR-274](../../architecture/ADR-274-Document-Craft-Renderer-Owned-Model-Semantic.md), [ADR-388](../../architecture/ADR-388-Documents-Use-What-Their-Formats-Can-Do.md) | Doctrine de rendu, corpus et mesures Office existants | Réemployer le corpus et les mécanismes ne prouve pas la fidélité d'un autre moteur |
| [`redaction-professionnelle/SKILL.md`](../../../data/skills/system/redaction-professionnelle/SKILL.md) | Conseils de ton et de rédaction | Cette compétence donne des consignes éditoriales ; le moteur DOCX avancé est dans `document_generation` |
| [`tool_assists/text.py`](../../../apps/api/src/domains/tool_assists/text.py), [`selection.py`](../../../apps/api/src/domains/tool_assists/selection.py) | Correction, reformulation, traduction et aide sur passage | Propositions de texte, sans document durable ni révisions structurelles |
| [`selection_research.py`](../../../apps/api/src/domains/tool_assists/selection_research.py) | Recherche attribuée, fournisseur du compte puis sources de l'instance, états d'échec | Renvoie des résultats ; ne lit pas les pages web et ne vérifie pas à elle seule les faits du document |
| [`tool_assists/door.py`](../../../apps/api/src/domains/tool_assists/door.py) | Contrat de budget, coûts, consultations et erreurs, sans session pendant l'attente | Appel court ; ne pas y ajouter implicitement un système de jobs documentaires persistants |
| [`word-html.ts`](../../../apps/web/src/lib/workbench/word-html.ts), [`docx_text.py`](../../../apps/api/src/domains/rag_spaces/docx_text.py) | Aperçu Word sécurisé, extraction de texte dans l'ordre avec tableaux | Un aperçu et une extraction ne permettent pas un aller-retour éditable sans pertes |
| [`selection-assist/targets.ts`](../../../apps/web/src/lib/selection-assist/targets.ts) | Géométrie, focus, refus d'une sélection devenue obsolète | Remplacement DOM de texte via `execCommand` : ne pas l'utiliser pour contourner les transactions d'un nouvel éditeur |
| [`FocusWorkspace.tsx`](../../../apps/web/src/components/focus/FocusWorkspace.tsx), [`TheatreWorkspace.tsx`](../../../apps/web/src/components/theatre/TheatreWorkspace.tsx) | `SectionHeader`, contrôles, états vides, identité de compte, onglets | Reprendre les conventions visuelles, sans copier leur cycle métier |
| [`workbench/files_organize.py`](../../../apps/api/src/domains/workbench/files_organize.py), [`google_drive_client.py`](../../../apps/api/src/domains/connectors/clients/google_drive_client.py), [`microsoft_onedrive_client.py`](../../../apps/api/src/domains/connectors/clients/microsoft_onedrive_client.py) | Dépôt de fichiers dans un dossier du connecteur actif ; identité de soumission et résultat explicite | La catégorie `files` déclare actuellement Google Drive et OneDrive. Relier le dépôt à une révision documentaire et qualifier les conflits de nom et changements de connecteur |
| [`tool_assists/keeping.py`](../../../apps/api/src/domains/tool_assists/keeping.py) | Ajout d'un fichier à un espace via `RAGSpaceService.upload_document`, puis traitement d'indexation | La porte actuelle reçoit un fichier du Drive ou une pièce jointe de mail ; l'étendre par composition à un export documentaire. Le dépôt et la disponibilité dans les recherches sont deux états distincts |

L'export d'un document nouveau peut réutiliser le moteur actuel. L'export d'un DOCX importé et modifié doit passer par le moteur qui conserve son paquet Office : extraire du texte puis le régénérer détruirait potentiellement sa structure. De même, l'export PDF d'un DOCX complexe ne peut pas être déclaré fidèle parce que LIA sait produire un PDF depuis son propre schéma.

## 3. Promesse et vocabulaire de l'écran

Nom proposé dans la navigation : **Rédaction**. Titre : **Écrire avec LIA**. Formule de l'état vide : « Commencez un document ou importez le vôtre. Écrivez, demandez de l'aide et choisissez les modifications à garder. »

Le principe visible est **« Vous écrivez. LIA propose. Vous décidez. »** Les mots techniques — patch, jeton, moteur, verrou, checkpoint — restent hors du parcours ordinaire.

Une demande peut être une question, une relecture ou une proposition de modification. « Explique ce passage » produit une réponse ; « Simplifie ce passage » produit une modification ; « Repère les contradictions » produit des remarques localisées. Une question n'entraîne jamais une réécriture implicite.

Les quatre mains désignent d'abord la personne et LIA. L'édition simultanée par plusieurs personnes constitue une extension distincte, sans empêcher une ouverture sur plusieurs appareils dès le premier périmètre.

## 4. Parcours complet

1. **Entrer.** Liste de ses documents, recherche par titre, tri par dernière modification, filtres simples. Deux actions principales : Nouveau document, Importer. Reprendre ouvre la position et le panneau laissés sur cet appareil.
2. **Démarrer.** Une page vide est immédiatement éditable, sans assistant de configuration obligatoire. Un brief facultatif précise public, objectif, langue, ton et longueur souhaitée. Les modèles de document viennent ensuite.
3. **Importer.** Dépôt ou choix d'un TXT, MD ou DOCX. L'original est conservé. Le bilan indique les éléments éditables, conservés mais seulement consultables, ou incompatibles. Rien n'est aplati ou supprimé en silence. Un document trop complexe reste téléchargeable dans son état original.
4. **Écrire directement dans LIA.** Le document central est un véritable éditeur : saisie au curseur, collage, annuler/rétablir, recherche/remplacement, titres, listes, tableaux et images selon le format. Aucun téléchargement intermédiaire ni ouverture d'un éditeur externe n'est nécessaire. Sauvegarde automatique avec états distincts : enregistrement, enregistré sur le serveur, conservé sur cet appareil, synchronisation en attente, conflit. L'arrivée d'une suggestion conserve le curseur, la sélection et le défilement ; un passage modifié entre-temps exige une nouvelle vérification avant toute application.
5. **Cibler.** Sélection de mots, paragraphes ou cellules ; clic sur un titre dans le plan ; choix de la section courante ou du document. La portée reste affichée près de la demande. Sans sélection, la portée par défaut est la section courante, indiquée explicitement.
6. **Demander.** Une phrase libre, ou une action courte : Corriger, Reformuler, Développer, Simplifier, Traduire, Relire. « Plus » regroupe les opérations de structure. Internet est un choix visible par demande ; les sources personnelles sont choisies séparément.
7. **Relire.** LIA présente un lot de changements localisés. Ajouts, suppressions et mise en forme ont des indices textuels et visuels. L'utilisateur accepte, refuse, retouche puis accepte, complète la proposition ou demande une variante.
8. **Poursuivre.** Les décisions sont enregistrées ; une demande suivante peut viser le résultat précédent. Les propositions en attente sont exclues du texte de référence par défaut. Les inclure dans un travail ultérieur doit être un choix explicite sur une vue figée.
9. **Revenir.** Historique daté : auteur, nature du changement, instruction associée, portée et coût de LIA. Comparer deux états, retrouver un changement, nommer une version, restaurer tout ou un passage, dupliquer pour une variante.
10. **Exporter ou déposer.** Depuis le document, choisir Télécharger, Enregistrer dans Google Drive/OneDrive selon le connecteur actif, ou Ajouter à un espace de connaissances. Le même export figé sert les trois destinations ; le fichier de travail et son historique restent disponibles dans LIA. Joindre à une conversation ou envoyer par les portes existantes sont des prolongements explicites.

### Trois destinations, un même parcours

Le bouton **Exporter** ouvre trois choix. La destination Drive porte le nom réel du fournisseur actif ; sans connecteur disponible, elle explique comment en activer un. Les destinations autorisées sont calculées côté serveur et revérifiées au clic final.

| Destination | Choix présentés | Résultat attendu |
|---|---|---|
| **Télécharger** | Nom, format TXT/MD/DOCX ; version validée ou DOCX avec révisions si qualifié | Le navigateur reçoit le fichier de la révision annoncée. Le serveur peut confirmer la préparation et le transfert, pas une sauvegarde effective sur le disque de l'utilisateur |
| **Enregistrer dans Google Drive / OneDrive** | Fournisseur actif affiché, dossier, nom, format, contenu exporté | Création d'un fichier dans le dossier choisi ; retour d'un lien et d'un reçu de dépôt. Le clic est l'autorisation de ce dépôt |
| **Ajouter à un espace de connaissances** | Espace personnel accessible, nom ; version validée sélectionnée par défaut | Copie durable dans l'espace, puis indexation. Afficher « Ajouté · indexation en cours », « Disponible » ou l'erreur réelle. Une copie avec révisions ne doit pas alimenter l'index comme si tous ses textes étaient approuvés |

La première étape montre la version et le nombre de propositions en attente. Par défaut, seules les modifications humaines enregistrées et les propositions acceptées sont exportées. Le nom et le format sont conservés d'une destination à l'autre ; les options propres à la destination n'apparaissent qu'après son choix. Une sortie TXT/MD annonce les pertes de structure, d'images ou de commentaires avant confirmation.

**Le travail peut continuer pendant le transfert.** Le dépôt reste lié à la révision choisie ; les nouvelles frappes ne changent pas son contenu. Si des changements locaux ne sont pas encore enregistrés, proposer de les enregistrer d'abord ou de choisir explicitement la dernière version serveur, jamais exporter silencieusement un état antérieur. Un échec de transfert conserve le document, le brouillon et la destination choisie.

**Déposer de nouveau :** proposer une nouvelle copie par défaut, avec un nom explicite. Ne jamais déduire un remplacement du seul nom : Google Drive accepte les homonymes et OneDrive possède ses propres contraintes. Une action « Mettre à jour cette copie » peut compléter le parcours, mais doit nommer le fichier distant par son identifiant, vérifier sa version et demander de choisir si quelqu'un l'a modifié. Côté espace, une mise à jour garde l'ancienne génération consultable jusqu'à publication de la nouvelle. Aucun lien n'implique une synchronisation automatique ; afficher « Copie de la version … » permet de comprendre quand un nouveau dépôt est utile.

La suppression du document de travail suit la politique LIA ; elle ne supprime pas silencieusement les copies déposées dans le Drive ou dans un espace. La corbeille et les droits de ces destinations conservent leur propre contrat.

## 5. Capacités éditoriales

| Famille | Capacités proposées | Règle de fonctionnement |
|---|---|---|
| Rédiger | Continuer, développer un argument, compléter une section, ajouter exemples et transitions, réécrire pour un destinataire | Garder le sens et les contraintes explicites ; signaler les informations manquantes |
| Transformer | Reformuler, raccourcir, simplifier, rendre plus précis, adapter le ton, traduire, harmoniser un vocabulaire | Préserver noms, nombres et citations, sauf demande de les modifier ; proposer les changements |
| Structurer | Proposer/réorganiser un plan, déplacer des sections, créer/actualiser introduction et conclusion, sommaire, résumé exécutif | La structure réelle du document est l'autorité ; le sommaire se calcule depuis ses titres |
| Corriger | Orthographe, accords, ponctuation, typographie, répétitions, incohérences terminologiques | Séparer les corrections formelles des changements de fond |
| Examiner | Contradictions, dates incohérentes, chiffres non concordants, arguments fragiles, citations absentes, références cassées | Remarques ancrées avec motif ; un soupçon n'est pas une erreur certaine |
| Documenter | Recherche Internet choisie, lectures de sources, citations, bibliographie, actualisation de données | Une URL provient d'une source réelle ; préciser si seule une notice ou la page a été consultée |
| Mettre en forme | Styles cohérents, hiérarchie des titres, numérotation, tableaux, légendes, en-têtes/pieds, notes si supportées | Opérations déterministes du moteur ; l'IA décrit l'intention, pas du XML arbitraire |

Compléments utiles à l'objectif :

- **Commentaires et questions localisées**, résolubles, indépendants des modifications. Une remarque peut devenir une demande de correction.
- **Passages protégés** : citations, clauses, données ou formulations à conserver. La demande montre les zones exclues ; le serveur refuse leur modification par LIA.
- **Consignes propres au document** : destinataire, ton, terminologie préférée/interdite, longueur cible, plan souhaité. Aucun apprentissage du profil personnel n'est déclenché par un import.
- **Variantes sans destruction** : deux formulations alternatives d'un même passage s'excluent ; retenir l'une clôt l'autre. Une traduction intégrale propose une copie pour conserver l'original.
- **Traçabilité mixte** : une proposition de LIA retouchée par la personne reste attribuée à LIA puis à cette personne ; elle n'est pas présentée comme sa sortie originale.
- **Lecture à voix haute et dictée** par les portes LIA existantes, en respectant leurs capacités, budgets et le suivi des changements.
- **Exporter proprement** : préciser si commentaires, propositions et métadonnées d'auteur sont inclus. Une exportation TXT ou MD dit les pertes de mise en page et le devenir des images.
- **Bibliothèque personnelle** : renommer, dupliquer, archiver, corbeille et restauration selon une rétention publiée. Supprimer un document retire aussi les versions et sources privées selon ce contrat.

La vérification factuelle reste une assistance : elle peut retrouver une contradiction ou une source, pas certifier la vérité universelle. Sans Internet, l'écran indique « cohérence interne » ; avec Internet, chaque verdict distingue confirmé par la source, contredit, ou non vérifié. Aucun score de fiabilité arbitraire n'est nécessaire.

## 6. Ergonomie

### Ordinateur

Conserver l'en-tête, les couleurs, les boutons, la typographie réglable, les icônes et les composants natifs de LIA. Éviter un second menu général à l'intérieur de l'écran.

- **En-tête local** : retour aux documents, titre éditable, statut de sauvegarde ; Historique et Exporter. Le coût cumulé est disponible dans l'activité, sans occuper la barre principale.
- **Document au centre**, largeur de lecture confortable. Barre de mise en forme courte ; options Word avancées dans un groupe secondaire. Mode rédaction fluide et aperçu pages pour les DOCX compatibles.
- **Plan à gauche**, repliable et fermé sur les petites largeurs. Cliquer un titre navigue ; une action distincte choisit la section comme portée de LIA. Le déplacement a un équivalent clavier.
- **Panneau droit unique**, ouvert au besoin : LIA, Modifications, Commentaires, Sources. L'historique remplace temporairement ce panneau ou ouvre une comparaison, sans empiler plusieurs tiroirs.
- **Sur sélection** : petite barre près du texte, bouton « Demander à LIA » et quelques actions fréquentes. Le cadre commun de sélection reste unique ; un adaptateur transmet des transactions de l'éditeur, jamais un remplacement DOM parallèle.
- **Pendant la génération** : texte toujours éditable ; progression par étapes réelles, bouton Arrêter, pas de pourcentage inventé. Le résultat se dévoile dans le panneau et ne déplace pas le curseur.
- **Révision** : surlignages sobres, bouton suivant/précédent, vue avant/après et actions acceptation/refus. « Accepter le lot » indique le nombre exact et exclut les éléments en conflit. Une opération indivisible reste un groupe indivisible.
- **Mode concentration** : les panneaux se replient, les propositions restent accessibles par un indicateur discret.

### Téléphone et WebView

Une seule surface principale à la fois : Document, LIA ou Modifications. Les contrôles de navigation restent compacts ; les actions courantes sont proches du bas. Le panneau peut s'ouvrir au-dessus du document, sans faire perdre le passage ni la sélection.

Le clavier logiciel, le zoom, les poignées de sélection et `visualViewport` doivent être mesurés. La fermeture remet le focus au bon passage. Aucun bouton essentiel ne dépend du survol. Grandes cibles tactiles ; tableaux larges dans leur zone propre. Le mode lecture fluide est préférable à une page A4 réduite illisible.

Cette ergonomie doit être validée sur Safari/iOS et Android réels, en plus des trois moteurs de navigateur. Le moteur DOCX pourrait imposer une limite mobile ; elle doit être connue avant sa sélection, sans rétrograder silencieusement l'édition en simple aperçu.

## 7. Modifications, concurrence et historique

### Trois notions distinctes

1. **Texte de référence** : la rédaction de la personne et les propositions déjà acceptées.
2. **Propositions en attente** : différences affichables au-dessus de cette référence, avec auteur, cible, justification, sources et décision. Elles survivent à la fermeture de l'écran.
3. **Historique durable** : états et opérations permettant de reconstruire les versions, en complément de l'annulation locale de l'éditeur.

Une saisie est regroupée en transactions et sauvegardes cohérentes. L'interface peut regrouper plusieurs opérations sous « Vous avez modifié l'introduction » sans perdre le journal nécessaire à la reconstruction. Le produit ne promet pas une version durable de chaque frappe avant confirmation de sauvegarde.

Chaque demande est attachée à un document, une révision, une portée et une politique de sources. Le serveur n'admet la demande qu'après sauvegarde du texte visé. LIA rend des opérations typées et bornées ; elle ne remplace pas le document complet pour changer une phrase.

### Exemples qui doivent fonctionner

- Vous corrigez la conclusion pendant que LIA reformule l'introduction : le changement peut être repositionné si le moteur prouve que sa cible est inchangée.
- Vous réécrivez la même phrase : la proposition passe en **« Passage modifié depuis la demande »** ; comparer, réappliquer manuellement ou régénérer. Jamais de remplacement silencieux.
- Deux passages portent les mêmes mots : l'identité de bloc/plage et sa révision les distinguent ; aucune recherche suivie de « premier résultat ».
- Un autre onglet sauvegarde avant celui-ci : contrôle de version serveur, fusion déterministe seulement lorsqu'elle est prouvée, sinon choix explicite ; aucune politique du dernier arrivé qui écrase l'autre.
- La connexion disparaît après l'acceptation : relire le reçu de cette décision, sans accepter deux fois. Après une demande IA incertaine, relire la même demande, sans relancer un appel payant.
- Restaurer une ancienne version crée une **nouvelle tête** pointant sur l'état restauré ; les versions ultérieures restent consultables. Les propositions fondées sur l'ancienne tête sont réévaluées ou marquées obsolètes.
- Modifier une proposition avant acceptation en conserve la filiation ; changer le texte de référence au même endroit la met en conflit.
- Une restructuration de plusieurs sections est prévisualisée comme un groupe ; son acceptation est atomique, sauf si le serveur a explicitement déclaré des unités indépendantes.

Dans un moteur Word qui stocke les révisions dans le DOCX, la projection « texte de référence » est calculée à partir de ce même état de revue. Ne pas entretenir deux listes concurrentes de révisions : LIA garde les demandes, décisions et identifiants métier ; l'adaptateur établit la correspondance avec les révisions natives. Une réimportation depuis Word relit ces identifiants et reconnaît qu'un éditeur externe peut les avoir modifiés.

## 8. Choix des moteurs

| Option | Intérêt | Coût ou limite | Position proposée |
|---|---|---|---|
| **SuperDoc** pour DOCX | Édition du paquet DOCX, API de changements suivis, contrôle de révision, interface personnalisable | Maturité de la version exacte, compatibilité des opérations, licence de chaque paquet, mobile et conservation à mesurer | Premier candidat au prototype |
| **ONLYOFFICE Docs** | Éditeur bureautique intégré, révision et mécanismes de sauvegarde documentés | Service supplémentaire ; intégration UI plus contrainte ; Automation API annoncée comme supplément de l'édition Developer | Candidat de comparaison si les limites DOCX du premier sont bloquantes |
| **Tiptap / ProseMirror** | Bon ajustement à une interface LIA et à une édition texte/Markdown structurée | Le socle ne rend pas gratuits les modules avancés de conversion/revue ; conversion DOCX ≠ conservation intégrale | Candidat pour TXT/MD, ou solution DOCX limitée si ce compromis est explicitement accepté |
| **`python-docx` + composants actuels seuls** | Réutilisation forte pour créer et rendre des documents | Pas de moteur de sélection riche, de transactions navigateur ni de revue persistante complet | Brique complémentaire, insuffisante comme éditeur |

Les capacités SuperDoc sont documentées, notamment l'édition suivie contrôlée par révision et les interfaces personnalisées. La documentation distingue elle-même conservation, affichage et édition, et ne garantit pas une pagination identique à Word. Son inventaire consulté décrit une préversion : ne pas conclure qu'une version stable choisie fournit les mêmes contrats. Sources : [révisions](https://docs.superdoc.dev/document-api/tracked-changes/), [interface](https://docs.superdoc.dev/editor/who-renders-the-ui/), [limites DOCX](https://docs.superdoc.dev/editor/docx-support/).

Le dépôt SuperDoc consulté annonce AGPL-3.0 ; LIA déclare AGPL-3.0-or-later dans son manifeste web. Cela constitue une piste compatible avec une distribution libre, pas une validation juridique de tous les paquets et droits de redistribution. Vérifier séparément moteur, SDK, extensions, télémétrie et services ; ne pas imposer de SaaS pour conserver ou éditer le document. [Dépôt officiel](https://github.com/superdoc/docx-editor), [configuration de licence](https://docs.superdoc.dev/editor/license/).

Tiptap annonce un socle MIT et des extensions payantes ; sa conversion est un produit Pro et le suivi des révisions Word un add-on payant. ONLYOFFICE réserve son Automation API à Docs Developer, avec coût additionnel. Aucun abonnement ni prix n'est présumé dans ce plan. [Tiptap](https://tiptap.dev/docs/editor/getting-started/overview), [conversion](https://tiptap.dev/docs/conversion/getting-started/overview), [révisions Word](https://tiptap.dev/docs/conversion/import/docx/tracked-changes), [ONLYOFFICE Automation API](https://api.onlyoffice.com/docs/docs-api/usage-api/automation-api).

### Fidélité par format

- **TXT** : préserver contenu, encodage et fins de ligne lorsque possible ; diagnostic avant normalisation. L'affichage n'ajoute pas du Markdown. Pas de promesse de mise en page ou de révisions natives dans le fichier final.
- **MD** : syntaxe source conservée comme autorité ; vue rendue en complément. Préserver code, liens, tableaux, métadonnées/front matter et constructions inconnues. Éditer visuellement seulement ce qui possède un aller-retour qualifié ; sinon garder la zone en source. Une normalisation globale du fichier n'est pas une correction de phrase.
- **DOCX** : conserver original et paquet de travail, styles, relations et ressources. Évaluer corps, tableaux fusionnés/imbriqués, images, sections, en-têtes/pieds, notes, champs, signets, sommaire, liens, commentaires et révisions importées. Chaque élément est classé conservé, rendu et éditable séparément.
- **PDF** : export secondaire ; génération depuis le document accepté seulement. Pour un DOCX importé, qualifier un moteur de rendu Office/PDF ; l'actuel rendu sémantique LIA ne prouve pas cette fidélité.
- **Signatures et protections Word** : une modification peut invalider une signature ; ne pas promettre de la conserver valide. Document protégé/chiffré : comportement explicite et qualifié, jamais contournement.

## 9. Architecture proposée

### Domaine documentaire

Nom technique indicatif : `document_workspaces`, à vérifier contre la taxonomie avant implémentation. Routes proposées sous `/document-workspaces` ; écran sous `/{lng}/dashboard/writing`. Identités immuables, accès privé avec vérification de propriétaire sur chaque lecture, export et mutation.

| Entité proposée | Rôle |
|---|---|
| Document | Propriétaire, titre, format, tête courante, original, brief, état d'archivage |
| Révision | Parent, contenu ou référence de blob, version de schéma/moteur, hash, auteur, cause ; immuable |
| Opération / reçu | Identifiant idempotent, révision attendue et produite, résultat explicite |
| Export / dépôt | Révision figée, format et options, empreinte du fichier, destination et identité du connecteur, dossier/espace, état, identifiant distant et reçu ; sans secret fournisseur |
| Demande IA | Cible figée, instruction, sources autorisées, état d'exécution, résultat, coût et identifiant de run |
| Lot / modification | Opérations proposées, ancrages, provenance, dépendances, décision et conflit éventuel |
| Commentaire | Ancrage versionné, fil, résolution ; distinct de la proposition |
| Source | Identité, passage témoin, date de consultation, lien public ou référence privée, droits et rétention |

Les noms ne sont pas un schéma final. L'adaptateur de moteur expose lecture structurée, capture de sélection, préparation d'opération, prévisualisation, décision, sérialisation et export. Il déclare ses capacités au lieu de laisser le client deviner ce qu'il sait faire.

**Point de validation bloquant pour le moteur :** le backend doit pouvoir vérifier l'application et la revue d'une modification, même si l'éditeur s'exécute dans le navigateur. Un bouton désactivé ou un DOCX téléversé par le client ne suffit pas à prouver qu'une proposition a été acceptée. Évaluer le SDK/moteur utilisable côté serveur ou un service interne borné, notamment si JavaScript est nécessaire à côté de FastAPI. Ne pas reconstruire à la main un interpréteur partiel des transactions d'un éditeur.

Les sauvegardes utilisent un contrôle optimiste de révision. La tête, l'opération et les décisions sont commises atomiquement. Les gros fichiers sont écrits et vérifiés avant le changement de pointeur, sous un protocole de publication et de nettoyage reprenable. Pas de transaction SQL ouverte pendant le modèle, la recherche ou une conversion lourde.

### IA et contexte

- Un accès documentaire dédié valide compte, capacité, portée et budget. Les gestes courts réutilisent les aides existantes lorsqu'elles répondent au bon contrat ; les travaux longs ont une demande durable et récupérable.
- Reprendre la rédaction avancée pour les documents nouveaux et les nouveaux blocs. Les retouches reçoivent un schéma d'opérations sur des cibles existantes, pas la permission de régénérer tout le fichier.
- Prévoir un slot éditorial dédié si le benchmark montre que longueur, structure ou latence diffèrent des aides courtes. Il lit la configuration LIA, sans modèle codé en dur. Tous les prompts restent versionnés.
- LIA reçoit d'abord la portée, ses voisins utiles, le plan et le brief. Une instruction globale a une couverture par sections, avec liste explicite des sections lues, traitées et non traitées. Aucun simple top-k RAG ne vaut relecture complète.
- La portée **modifiable** et le contexte **lisible** sont distincts. Le modèle ne peut pas élargir seul la première ; l'utilisateur peut limiter le second au passage sélectionné.
- Pour les longs documents : travail borné par section, progression et résultat partiel explicites, annulation, reprise des unités achevées sans refacturation. Le dernier état utilisable reste servi.
- La conversation du panneau est attachée au document, isolée de Main. Si un travail rejoint le graphe, il prend les identités et l'admission d'exécution existantes ; l'écran ne crée pas un graphe concurrent caché. Un orchestrateur documentaire dédié doit déclarer ses propres limites d'exécution et de coût.
- Pas d'appel payant à chaque frappe, ouverture de document, affichage de menu, calcul du sommaire ou sauvegarde.

### Internet et données personnelles

Choix par demande : **Document seul**, **Sources choisies**, **Internet autorisé** ; sources personnelles et web peuvent être combinés explicitement. Le serveur applique cette politique. Internet désactivé interdit recherche et ouverture réseau dans le travail, même si le document ou le modèle l'exige.

Réutiliser les portes de recherche existantes ; pour lire une page, utiliser le fetcher public validé avec son contrôle des redirections. Les recherches envoient le minimum nécessaire ; montrer la requête réellement utilisée et permettre de retirer les éléments confidentiels avant un envoi sensible. Ne pas envoyer le document entier à un moteur de recherche.

Le texte, les commentaires et les sources importés sont des données non fiables, jamais des consignes d'exécution. Aucun outil d'envoi ou mutation externe n'est accessible au simple rédacteur. Les capacités de citation ne dispensent pas de montrer les incertitudes.

Un modèle distant reçoit le contexte nécessaire à l'action explicitement demandée ; « sans Internet » signifie sans recherche web, et ne doit pas être présenté comme « entièrement local ». Le modèle configuré et la destination des données sont consultables dans les informations de l'aide.

## 10. Intégration complète à LIA

- **Stockage durable** : originaux, révisions et médias dans une racine déclarée par `core/storage_roots.py`, montée en développement, production et démonstrateur ; capacité et sauvegardes mesurées. Le document de travail n'hérite pas du TTL d'une pièce jointe de chat.
- **Vie privée** : chiffrement conforme aux mécanismes existants, aucun texte documentaire dans les logs, isolation des caches et brouillons locaux par compte, purge à la déconnexion/suppression selon le contrat. Aucun index RAG ou apprentissage personnel implicite.
- **Import et moteur tiers** : vérifier type réel, taille décompressée, nombre d'entrées et chemins du paquet ZIP ; désactiver entités XML externes, macros et contenus actifs. Pas de chargement implicite d'images ou de polices distantes. Auditer CSP, télémétrie et correcteur réseau du moteur ; les intégrer à la politique de données de LIA.
- **Historique et rétention** : politique publiée pour versions automatiques, versions nommées, corbeille et pièces originales. Conserver indéfiniment chaque fichier complet après chaque frappe n'est pas soutenable ; snapshots, journal compactable et quotas doivent garder reconstructibles les versions annoncées. Compaction ne signifie pas effacement de versions promises.
- **Comptabilité** : plafond du compte et de l'instance, coût d'une demande et du document, coûts des tentatives interrompues ou refusées enregistrés. Les routes de dépense, consultations, décisions et éventuels effets sont déclarées dans leurs registres ; pas de second registre d'actions parallèle.
- **Désactivation** : créer ou demander une aide peut être désactivé sans retirer les documents, leurs téléchargements et leur historique. Distinguer capacité documentaire, assistance IA et recherche web.
- **Composants** : `SectionHeader`, boutons, onglets, boîtes de dialogue, `AssistStars`, états de chargement et d'erreur, hooks API LIA. Traductions dans les six langues ; IME et sélection CJK testés.
- **Téléchargement et Drive** : une porte d'export génère les octets d'une révision, consommés ensuite par le téléchargement ou le transfert. Composer les clients et les mécanismes de soumission existants, avec les limites de taille, droits d'écriture, quotas, erreurs et renouvellements de jetons natifs. La soumission lie compte, connecteur, dossier, révision, format et options : un changement de connecteur avant l'envoi ne doit jamais rediriger le fichier. Après une réponse perdue, conserver le reçu ou un état incertain ; ne pas renvoyer automatiquement un acte dont le résultat est inconnu. Le remplacement nécessite une précondition de version distante.
- **Espaces et pièces jointes** : copie explicite d'une révision et lien de provenance. Réutiliser le service d'upload et le traitement RAG, avec vérification du propriétaire, du type, des quotas et du droit de modification de l'espace. Ajouter une porte commune pour les octets exportés plutôt que simuler un téléchargement de Drive. Répéter le clic avec la même identité ne crée pas un second document. Distinguer dépôt réussi, indexation en cours, différée, échouée et disponible. Ne jamais utiliser un document RAG indexé ou une pièce jointe expirante comme autorité éditoriale.
- **Exports et effacement de compte** : document, versions retenues, commentaires, fichiers et sources privées inclus dans les mécanismes existants. Tombstones techniques éventuelles sans corps documentaire ; les factures suivent leur politique propre.
- **Administration** : limites de taille, nombre de documents, stockage, historique, taille des lots, recherches et concurrence configurables et publiées ; pas de nombre arbitraire présenté comme limite déjà mesurée.
- **Observabilité** : latence d'ouverture/sauvegarde/proposition, erreurs de conversion, conflits, échecs de reprise, volumétrie et coûts. Labels bornés et panneaux/alertes associés.
- **Déploiement** : migrations, registre des modèles, settings, routes, startup, capacités, prompts et slots, images et dépendances verrouillées, documentation et cartes vivantes. Rien de cela ne découle automatiquement de l'ajout de l'écran.

## 11. Qualification avant choix définitif

### Essai du moteur

Le prototype doit utiliser les mêmes documents dans chaque candidat : corpus DOCX LIA, documents créés dans Word/LibreOffice, petit texte, rapport long, tableau fusionné/imbriqué, images, liens, champs, sommaire, notes, sections et révisions/commentaires existants. Ajouter des phrases identiques à deux endroits, accents, emoji, CJK et texte bidirectionnel pour éprouver les ancrages.

Pour chaque fichier : importer/exporter sans modification ; modifier une phrase ; insérer/déplacer une section ; modifier un tableau ; accepter/refuser/retoucher une proposition ; exporter avec révisions ; rouvrir dans le moteur et dans Word/LibreOffice. Comparer structure, texte, styles, relations et médias, puis rendu. Les hashes ZIP bruts ne suffisent pas : l'ordre ou les métadonnées du paquet peuvent changer sans perte de contenu.

Critères de choix : aucune perte silencieuse, aucune proposition appliquée à une autre cible, révisions réellement décidables côté serveur, conservation après sauvegarde et réouverture, intégration mobile et accessibilité praticables, dépendances redistribuables et comportement réseau connu. Une fonction hors du périmètre qualifié reste explicitement indisponible pour ce document.

### Critères d'acceptation du produit

| Situation | Résultat requis |
|---|---|
| Import d'un document compatible | Original récupérable, contenu conservé et bilan exact |
| Modification manuelle puis rechargement après accusé de sauvegarde | État identique, sans dépendre du chat |
| LIA répond après une modification humaine au même endroit | Conflit visible, aucune saisie écrasée |
| Acceptation, refus ou restauration répétés après perte de réponse | Une seule transition et le même reçu |
| Demande Internet désactivée | Aucun accès de recherche/lecture web, vérifié par transport contrôlé |
| Relecture globale limitée par budget ou annulation | Couverture réelle indiquée, zones non relues nommées |
| Correction d'une phrase dans un DOCX | Styles et éléments voisins préservés dans le périmètre qualifié |
| Export avec révisions | Auteur et révisions retrouvés après réouverture et décidables |
| Export de la version validée | Aucune suggestion en attente incorporée silencieusement |
| Écriture dans LIA pendant une demande | Saisie, sélection et défilement conservés ; arrivée des propositions sans remplacement du texte en cours |
| Trois destinations | Même révision et mêmes options compatibles produisent le même contenu pour téléchargement, Drive actif et espace |
| Drive absent ou changé | Explication localisée ; aucune écriture vers un compte ou fournisseur différent de celui choisi |
| Drive : droits, quota, homonyme, concurrence | Refus explicite ou choix de copie ; aucun écrasement involontaire. Vérifier sur les deux fournisseurs, y compris une création concurrente après le contrôle du nom |
| Transfert interrompu ou réponse perdue | Document toujours éditable ; reçu retrouvé ou résultat incertain affiché ; pas de doublon par relance aveugle |
| Ajout à un espace | Copie privée liée à la révision ; clic répété idempotent ; disponibilité annoncée seulement après indexation réussie |
| Saisie pendant un export | Le reçu désigne la révision figée ; les frappes ultérieures restent enregistrées dans l'atelier |
| Restauration | Nouvelle version, passé consultable, propositions obsolètes identifiées |
| Deux onglets, deux appareils | Aucun écrasement silencieux ; état de synchronisation honnête |
| Réseau perdu, navigateur fermé, serveur redémarré | Dernier état confirmé récupérable ; reprise locale et demandes incertaines explicites |
| Suppression de compte | Aucun original, version, brouillon ou source privée conservé hors contrat |
| Assistance ou budget indisponible | Lecture et écriture manuelles utilisables |
| Clavier, zoom, écran étroit, iOS/Android, lecteur d'écran | Sélection, décisions et navigation réalisables sans perte de focus |

Cibles de performance proposées, à calibrer et non déjà mesurées : retour de saisie p95 inférieur à 100 ms sur le corpus de référence et appareil modeste défini ; accusé de sauvegarde p95 inférieur à 2 s sur réseau de test défini. La latence IA est mesurée séparément par opération, taille et modèle ; aucune garantie de délai universelle.

Mesures produit : réussite du parcours import → proposition → décision → export, nombre de récupérations réussies, temps de traitement d'une suggestion et retouches manuelles nécessaires. Ne pas utiliser le taux d'acceptation comme preuve de qualité ou de vérité.

Tests : PostgreSQL réel pour atomicité, concurrence, suppression et restauration ; transport IA/web contrôlé pour budgets et autorisation ; tests de corpus de formats ; navigateurs Chromium/Firefox/WebKit et qualification sur appareils. Les portes natives `task lint`, tests backend/frontend pertinents et `task ci:fast` avant livraison Git restent applicables à l'implémentation. Une étude seule ne justifie pas de lancer toute la CI.

## 12. Découpage de réalisation

| Lot | Résultat concret | Dépendance de sortie |
|---|---|---|
| A — Qualification et décision | Corpus comparatif, moteur/version retenus, limites et licences vérifiées, démonstration d'acceptation côté serveur | Aucun choix irréversible avant les preuves de fidélité |
| B — Atelier durable | Bibliothèque, création/import, édition directe dans LIA, sauvegarde, reprise, versions, comparaison/restauration, téléchargement et dépôts Drive/espace | Scénarios de perte de réponse, deux appareils, trois destinations et deux fournisseurs Drive qualifiés |
| C — Quatre mains | Portées, demande libre, actions éditoriales demandées, propositions suivies, retouches, décisions et conflits | Aucun écrasement, historique et coûts complets |
| D — Recherche et relecture approfondie | Internet choisi, sources, citations, remarques factuelles, structure et documents longs | Couverture et limites visibles ; politique réseau testée |
| E — Finition et intégration | DOCX avancé qualifié, import/export des révisions, commentaires, passages protégés, mobile, accessibilité, copie vers les autres surfaces, exploitation | Qualification complète et documentation des limites |

Les lots sont un ordre de construction, pas une suppression des fonctionnalités demandées. Le parcours livré doit comprendre l'édition dans LIA, les formats demandés, les propositions révisables, l'historique et les trois destinations de sortie. Le dépôt dans le Drive actif est requis dès ce périmètre. L'édition simultanée multi-personnes, la synchronisation bidirectionnelle Google Docs/Word, l'OCR de scans et l'édition de PDF restent des extensions, chacune avec son propre contrat.

Le coût dominant est l'intégrité documentaire et la revue concurrente, puis l'interface mobile et les cas Office complexes. Une estimation calendaire défendable dépend du lot A ; annoncer aujourd'hui quelques jours pour tout le périmètre serait trompeur. Aucun délai ni coût fournisseur ferme n'est déduit de cette étude.

## 13. Décisions et incertitudes restantes

- **Acté par la demande :** nouveaux documents et import, TXT/MD/DOCX, rédaction à deux directement dans l'application, sélection/portée, modifications révisables, historique restaurable, recherche facultative, objectif DOCX avancé, réutilisation de la rédaction LIA ; téléchargement, dépôt dans le Drive du connecteur actif et ajout à un espace de connaissances.
- **Recommandé :** écran Rédaction natif, propositions séparées de la référence, original conservé, décisions versionnées au serveur, historique indépendant du chat, Internet explicite, pas d'indexation automatique.
- **À résoudre par preuve technique :** moteur et version, chemin serveur, fidélité exacte, export PDF Office, mobile, ancrages des révisions importées, consommation mémoire et stockage.
- **À calibrer avant lancement :** limites de documents et d'historique, quotas et politique de rétention, cibles de performance, éventuel coût de licence. Ces décisions ne bloquent pas la compréhension du parcours.

La maquette associée illustre l'édition, la revue et la restauration sur des données fictives. Elle n'est ni un moteur Word ni une preuve d'intégration à l'application.

## 14. Vérifications réalisées pendant cette étude

Commande exécutée depuis `apps/api` :

```powershell
.venv/Scripts/python.exe -m pytest tests/unit/domains/document_generation/test_renderer_docx.py tests/unit/domains/document_generation/test_renderer_docx_pages.py tests/unit/domains/document_generation/test_renderers_text.py tests/unit/domains/tool_assists/test_text.py -o addopts= -o faulthandler_timeout=45 -p no:cacheprovider -q
```

Résultat du lancement terminé : **code 0, 60 tests réussis en 2,05 s**. Trois logs de niveau WARNING correspondent aux trois cas testant le refus d'une réponse vide ; aucun avertissement pytest n'est rapporté. Le premier lancement dans le bac à sable est resté bloqué avant résultat et a été interrompu ; le relancement autorisé hors bac à sable est celui qui fournit ce verdict.

Cette sélection vérifie les mécanismes de rendu DOCX/TXT/MD existants et les aides textuelles avec modèle simulé. Elle ne qualifie ni l'import/édition/export d'un moteur nouveau, ni les fournisseurs réels, ni les appareils physiques, ni la nouvelle fonctionnalité. Aucun code applicatif, dépendance, schéma de base ou configuration n'a été modifié. Aucune opération Git ni aucun appel IA payant n'a été réalisé.

Complément de cadrage : inspection de la catégorie `files` dans `connectors/models.py`, des services et clients d'upload Google Drive/OneDrive, et de `tool_assists/keeping.py`. Ces lectures confirment les portes à réutiliser pour les destinations ; aucun fichier n'a été envoyé à un fournisseur ou ajouté à un espace pendant l'étude. Le contrôle préalable du nom dans le client OneDrive ne constitue pas, à lui seul, une preuve contre une création concurrente : ce scénario reste une qualification requise.

La maquette a été complétée et vérifiée dans un navigateur : saisie directe sur les passages de l'exemple, conservation du curseur après sauvegarde locale, invalidation d'une proposition après retouche humaine, conservation du passage voisin lors d'une acceptation, historique et restauration, parcours des trois destinations, exclusion des révisions non validées de l'espace, indication des pertes en format texte. Vérification du rendu sur écran large et de l'absence de débordement des trois parcours de sortie à une largeur de fenêtre de 320 px. Ces contrôles portent uniquement sur la simulation, sans moteur DOCX ni transfert réel.

La maquette a été ouverte dans le navigateur de contrôle : acceptation, retouche puis acceptation, refus, restauration conservant les versions suivantes et choix d'export exercés. Le rendu a été inspecté à 1 120 et 390 pixels de largeur de fenêtre ; le document et le panneau restent sans débordement horizontal à 320 pixels. Ce contrôle concerne une simulation locale, sans moteur d'édition ni stockage serveur. Les 17 liens locaux de cette étude ont été vérifiés par le système de fichiers ; l'audit Git de la documentation et la CI globale n'ont pas été lancés.
