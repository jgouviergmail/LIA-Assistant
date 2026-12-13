# ADR-289 — Un brouillon et son résultat sont décrits une fois, dessinés par surface : carte `lia-card` dans le chat, Markdown sur le ticket

- **Statut** : Accepté
- **Date** : 2026-09-16
- **Amende** : ADR-276 lot 13 (le Markdown reste la forme d'une surface qui ne
  rend aucun balisage ; il n'est plus la SEULE forme), ADR-276 lot 14 (une
  seule autrice de la forme — c'est désormais la DESCRIPTION, et non plus un
  renderer Markdown, que toute surface dessine), ADR-274 (le renderer possède
  la forme, le modèle le sens), ADR-288 (la suite de brouillons s'ouvre sur ce
  que le tour a préparé), ADR-185 (un compte rendu dit ce qui a été fait, à
  qui, avec quoi — pas seulement un libellé)
- **Périmètre** : `domains/agents/drafts/card_spec.py` (nouveau),
  `domains/agents/drafts/card_html.py` (nouveau),
  `domains/agents/drafts/preview_renderer.py`,
  `domains/agents/drafts/result_renderer.py`,
  `domains/agents/services/hitl/interactions/draft_critique.py`,
  `domains/agents/nodes/hitl_dispatch_node.py`,
  `domains/agents/nodes/response_node.py`, `core/i18n_hitl.py`,
  `core/constants.py` (`DRAFT_RESULT_EXCERPT_MAX_CHARS`)

## Contexte

Trois retours du propriétaire sur la première suite de brouillons (ADR-288,
captures du 2026-09-16) :

1. **L'aperçu avait disparu.** La question groupée d'avant listait les deux
   e-mails avant de montrer le premier ; la suite ouvrait directement sur
   « Brouillon 1 sur 2 » et sa carte.
2. **La carte de brouillon était plate.** Titre gras, puces, paragraphes : du
   Markdown, alors que le chat dessine chaque donnée — e-mail, événement,
   contact — en carte `lia-card` avec en-tête, illustration, sections. Le
   lot 13 avait choisi le Markdown pour qu'un commentaire de ticket, texte
   échappé, puisse l'aplatir ; ce choix de surface était devenu la forme
   unique.
3. **Le compte rendu d'un lot ne disait que les libellés.** « ✅ Tout va bien »,
   « ✅ Penser à appeler Hua demain » : la personne qui venait d'approuver deux
   envois ne lisait, dans la réponse, ni à qui ni quoi. Le résultat d'un
   brouillon SEUL montrait déjà ses champs (destinataire, objet, corps, lien) ;
   celui d'un lot, non.

Les 27 renderers par type produisaient des lignes Markdown : la forme était
décidée là où le contenu l'était, et une seconde forme aurait été une seconde
autrice — exactement ce que le lot 14 interdit.

## Décision

1. **Une description, deux formes.** Les renderers par type décrivent la carte
   (`card_spec.py` : `Row`, `Note`, `Block`, `CardSpec`) ; `to_markdown_lines`
   la dessine dans la grammaire du lot 13, **au caractère près** — le filet
   « golden » `test_detailed_preview_characterization.py` n'a pas été
   régénéré, c'est la preuve ; `card_html.to_html_card` la dessine en
   `lia-card` avec les classes que les cartes de données utilisent déjà
   (`lia-card-top`, `lia-illus`, `lia-d-row`, `lia-sec`, `lia-desc-block`),
   chaque valeur échappée, les paragraphes d'un corps en `<br>`, une seule
   ligne pour voyager en un seul fragment de flux. Une `Row` porte la clé de
   son champ pour qu'une surface qui dessine des icônes en choisisse une.
2. **La surface est décidée par le run, jamais devinée par un appelant.**
   `card_surface()` rend sans balisage (`PLAIN`, la forme Markdown) dans trois
   cas : un run de ticket (son origine hors-tour le dit ; le commentaire est
   aplati ensuite par `markdown_to_plain_text`), un canal externe (le
   gestionnaire Telegram déclare `plain_surface_ctx` autour de tout le flux —
   son formateur coupe tout HTML dès le premier `<div`, une carte y aurait
   tronqué la question et vidé le compte rendu), et une personne qui a choisi
   l'affichage `markdown` (elle a demandé du texte). Tout le reste est le chat
   (`CHAT`). La question de critique et le nœud de réponse la demandent ; le
   défaut de `render_confirmation_card` et de `render_execution_result` reste
   `PLAIN`.
3. **La suite s'ouvre sur ce que le tour a préparé, sans clic de plus.** La
   première présentation du premier brouillon porte `sequence_drafts` (tous
   les brouillons, dans l'ordre) ; la question s'ouvre sur « N brouillons à
   relire » (six langues) et une ligne par brouillon, chacune dans le
   vocabulaire de SON type (`format_hitl_item_preview`), puis la position et
   la carte. Une re-présentation après une modification ou une clarification,
   et les interruptions suivantes, ne répètent rien. La confirmation
   reste une par brouillon : la v1.14.5 avait retiré l'approbation de plan
   parce qu'elle doublait les confirmations, et « ne jamais poser deux fois la
   même question » est écrit.
4. **Le résultat est décrit lui aussi** (`describe_execution_result` →
   `ResultSpec`, `ResultItem`) et dessiné par surface (`to_html_result`).
   Chaque entrée d'un lot porte les champs clés que le registre d'affichage
   déclare pour son type (`detail_fields`), moins ce que la ligne dit déjà
   (son libellé, sa date), le premier champ texte devenant un **extrait** d'une
   ligne, borné par `DRAFT_RESULT_EXCERPT_MAX_CHARS`, entre « ». Un e-mail dit
   son destinataire et le début de son corps ; un événement son lieu et sa
   date ; un contact son e-mail et son téléphone. Le résultat d'un brouillon
   seul est inchangé en Markdown (mêmes lignes, décrites) et devient une carte
   dans le chat. L'extrait est cité avec les guillemets de la langue
   (`EXCERPT_QUOTES` : « » en français, espagnol et italien, “ ” en anglais et
   en chinois, „ “ en allemand).

5. **Le modèle garde les mots d'une carte de brouillon.** Le filtre de
   contexte réduit une réponse HTML à sa prose d'en-tête pour que le modèle ne
   ré-émette jamais de balisage ; appliqué à la question et au compte rendu,
   il aurait effacé de la mémoire de la conversation ce qui a été envoyé et à
   qui (une carte de résultat s'ouvre sur son balisage : sa prose est vide).
   `message_filters._prose_of_html_answer` aplatit une carte `lia-draft*` en
   texte ; une carte de donnée garde la réduction historique.

## Conséquences

- Dans le chat, un brouillon à confirmer et le résultat de son exécution
  ressemblent enfin à la carte de donnée qu'ils annoncent — tous domaines,
  d'un coup, sans CSS ni front nouveaux : la feuille de style et le
  sanitiseur connaissaient déjà ces classes.
- Sur un ticket, rien ne change : le commentaire reste le Markdown aplati.
- Ajouter un type de brouillon reste un renderer qui DÉCRIT ; il obtient les
  deux formes.
- Les tests qui appelaient les renderers privés sérialisent désormais la
  description avant d'affirmer sur du texte.

## Ce que ce n'est pas

- La carte d'action du front (`HitlActionCard`, boutons et aperçu compact
  e-mail) n'a pas bougé : elle est un composant, pas une surface de rendu du
  serveur.
- L'extrait ne remplace pas le corps : le résultat d'un brouillon seul montre
  toujours le texte entier ; l'extrait est la forme d'une LIGNE de lot.

## Amendement — une icône, pas un emoji, dans la forme HTML (2026-11-24, propriétaire)

Mesuré dans le navigateur le 24/11 : la carte de confirmation et la carte de
résultat portaient l'emoji de la famille (📧, 📅, 🗑️📧…) dans leur vignette, la
marque d'issue (✅ ⚠️ 🚫 ❌) dans leur titre, l'emoji d'un champ dans l'intitulé d'un
bloc et devant un lien. Un emoji n'est pas une icône d'interface : il ne suit pas
le style d'icônes que la personne a choisi, et les cartes de données n'en portent
pas. La description reste une ; chaque forme y lit ce qui lui revient :

1. **L'icône est déclarée, jamais devinée.** Le registre d'affichage
   (`drafts/display.py`) déclare pour chaque type, à côté de son `emoji`, une
   `icon` (nom Material Symbols) : la famille pour une création, `edit` pour une
   modification, `delete` pour une suppression. Le contrôle de complétude du
   démarrage refuse un type sans icône. La table emoji → icône existante
   (`get_icon_for_emoji`) ne sert pas : elle ignore les emoji composés.
2. **`CardSpec.icon`** porte l'icône jusqu'à la forme HTML ; **`Block`** porte,
   comme `Row`, sa `key` (l'icône HTML) et son `emoji` (la forme Markdown). La
   forme Markdown est inchangée, caractère pour caractère.
3. **Un résultat est titré par son issue** : la vignette porte l'icône de l'issue
   (`check_circle`, `warning`, `block`, `error`) dans sa couleur, le titre la dit en
   mots ; une ligne de lot porte la même icône dans son en-tête de section. Un
   lien porte l'icône `link`.
4. **Chaque icône dessinée est connue de la façade d'icônes du chat**
   (`material-symbol-icons.ts`), donc dessinée dans le style de la personne ;
   `test_card_html.py` le vérifie sur le registre, les issues et les lignes.

Le titre de ces deux cartes prend la taille commune des titres de cartes
(ADR-332, amendement du 2026-11-24).

**Suite du même jour.** Sous son titre, la carte de confirmation ne répète plus la
ligne qui le dit déjà (« Réunion de lundi », puis « Objet : Réunion de lundi ») :
`card_spec.without_title_row` retire la première ligne dont la valeur EST le titre,
dans les deux formes ; une note ou un bloc n'est jamais retiré, et l'aperçu détaillé
d'un commentaire de ticket, sans titre au-dessus, garde toutes ses lignes.

## Amendement — le résultat EST la carte du brouillon (2026-12-08, propriétaire)

« Header et corps du brouillon et de la confirmation doivent être homogènes (prendre
en référence le brouillon). » Le point 3 de l'amendement du 24/11 (un résultat titré
par son issue, sur un bandeau teinté, au-dessus d'une feuille sans cadre) est remplacé :

1. **Un brouillon seul a pour résultat sa carte de confirmation, fermée par son
   issue.** `describe_execution_result` redécrit la carte depuis ce qui a été approuvé
   (`preview_renderer.confirmation_card_spec`, la description même de la carte
   confirmée ; la tête vient de `drafts/card_head.py`, une pour les deux) : même
   vignette, même titre, même feuille encadrée, mêmes lignes. La dernière ligne dit
   l'issue là où la carte disait jusqu'à quand l'approbation valait : l'icône de
   l'issue dans la couleur sémantique du thème, la phrase en gras
   (`lia-draft-outcome--success|warning|error|muted|pending`).
2. **Une opération d'application** (ADR-410) garde ses faits et perd ce qu'elle
   annonçait (conséquences, échéance) : dit d'un acte refusé ou échoué, un
   avertissement prétendrait ce qui n'a pas eu lieu.
3. **Un brouillon classique** garde toutes les lignes de sa carte — le texte entier
   d'un message compris, qui n'est plus coupé à 200 caractères — puis ce que
   l'exécution seule connaît : les liens que le registre déclare (`is_link`,
   l'adresse de visioconférence créée) et `html_link`.
4. **Tout résultat confirmé porte ce qui a été approuvé** (`draft_executor._approved`,
   tous types) : l'échec d'un brouillon classique ne portait rien, sa carte ne
   nommait rien, et une entrée de lot échouée n'avait pas de nom.
5. Sans brouillon connu — contenu absent, ou carte que son renderer ne peut
   redessiner (au mieux, comme la carte de confirmation) — et pour un lot, l'issue
   reste en tête. La forme Markdown suit la même règle : l'en-tête du brouillon
   (`card_spec.card_heading`, une écriture pour les deux), ses lignes, puis l'issue.

Ce qui est perdu : le bandeau teinté qui annonçait l'issue avant tout le reste ;
l'issue reste visible, en couleur, en pied de la carte.
