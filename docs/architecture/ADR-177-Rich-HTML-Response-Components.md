# ADR-177 : Mode HTML enrichi — vocabulaire de composants et extension du schéma de sanitisation

**Statut**: ✅ IMPLEMENTED (2026-07-29)
**Date**: 2026-07-29
**Décideurs**: Équipe LIA (spec `docs/superpowers/specs/2026-07-29-html-enrichi-composants-design.md`)

## Contexte

Le mode d'affichage `html` (`User.response_display_mode`) fait produire au LLM une
réponse `<div class="lia-response">` via la directive `html_response_directive.txt`,
injectée sur les tours action (`_should_inject_html_directive` :
`display_mode == "html" and route_to == "planner"` — élargie le 2026-09-17 aux
tours conversationnels dès qu'aucune voix n'écoute, voir l'amendement), rendue
par le pipeline pinné
`[rehypeRaw, [rehypeSanitize, schema], rehypeMathInText, rehypeKatex]`.

La directive n'exploitait qu'une fraction des capacités déjà en place : callouts
success/error stylés mais non documentés, `details`/`dl`/`kbd` autorisés par le
schéma de sanitisation mais jamais proposés au modèle, aucune classe `language-*`
donc jamais de coloration syntaxique. La frontière XSS
(`apps/web/src/lib/markdown-sanitize-schema.ts`) est auditée et pinnée par tests ;
l'étendre — même par des tags inertes — est une décision à tracer.

## Décision

1. **Vocabulaire de composants** documenté dans la directive et stylé dans
   `lia-components.css`, scopé `.lia-response` : callouts ×4 (+ `.lia-callout__title`),
   chips (réutilisation de `.lia-chip` existante + icônes Material Symbols),
   `details.lia-collapsible`, `dl.lia-kv`, `div.lia-columns`, `ol.lia-steps`,
   `div.lia-stats`, code `language-*` (→ `CodeBlock` : Prism + bouton copier),
   accents inline `mark`/`kbd`/`abbr`. Règle de sobriété dans la directive
   (2-3 composants max par réponse) ; budget de la directive plafonné à 96 lignes.
2. **Schéma de sanitisation étendu de 6 tags inertes** : `mark`, `caption`, `abbr`,
   `time`, `figure`, `figcaption`. Aucun n'est scriptable ; aucun attribut nouveau
   (`title`/`dateTime` sont déjà dans la liste globale du defaultSchema).
   `script`/`iframe`/`form`/handlers restent interdits ; l'ordre des plugins est
   inchangé. Pinné dans les deux sens par `MarkdownContent.sanitize.test.tsx`.
3. **Garde de synchronisation** : `test_html_directive_css_sync.py` (backend, unit)
   échoue si la directive cite une classe `lia-*` absente de la CSS — une classe
   non stylée est une feature qui meurt invisiblement (doctrine ADR-085 appliquée
   au couple prompt/CSS). Le même garde plafonne la longueur de la directive.
4. **Préservation des classes par les overrides de rendu** : les composants `ol`/`ul`
   de `MarkdownContent` préservent désormais les classes `lia-*` (même contrat que
   `p`/`a`) — sans quoi `ol.lia-steps` perdait sa classe au rendu.
5. **Aplatissement client partagé** : `html-plain-text.ts` (multi-ligne, miroir des
   sémantiques de `html_to_text` backend) alimente la copie double-flavor
   (`text/html` + `text/plain`), le partage natif et l'export `.md` ;
   `notification-preview.ts` se refonde dessus sans changement de comportement.
6. **Surlignage de recherche × ligatures** : les spans `material-symbols-outlined`
   sont exclues du surlignage (`rehype-search-highlight`) — un `<mark>` inséré dans
   un nom de ligature cassait l'icône (bug latent pré-existant, rendu fréquent par
   les icônes du vocabulaire).
7. Le gate d'injection (TTS-safe) et le pipeline de rendu sont **inchangés**.

## Conséquences

- (+) Réponses sensiblement plus travaillées sans nouveau chemin de code : purement
  déclaratif (prompt + CSS + allowlist).
- (+) Dégradation propre : un composant mal formé rend comme du HTML simple ; un tag
  inconnu est « unwrapped » ; TTS/notifications aplatissent génériquement (détection
  par le wrapper porteur d'attribut, strip générique).
- (−) La directive coûte ~2× plus de tokens sur les tours action en mode html
  (≤96 lignes, plafonné par test).
- (−) `:has()` requis pour le scoping du `pre` legacy (baseline navigateurs 2023 ;
  dégradation = double boîte, l'état antérieur).
- (~) **Limite connue, mesurée le 2026-07-29** : sur un tour action dont le contenu
  provient d'une **skill** (ex. weather-dashboard), le LLM de synthèse ignore parfois
  la directive et répond en Markdown malgré son injection (loggée). Le rendu reste
  correct (ReactMarkdown) mais sans la mise en page `lia-response`. Comportement
  pré-existant à cette ADR, non aggravé par elle ; piste : renforcer l'autorité de
  la directive sur le chemin skill (hors périmètre ici).

## Amendement 2026-09-17 — la directive suit l'écoute, pas le type de tour

La garde `route_to == "planner"` avait été posée pour la voix : sans tour
planificateur, la réponse du chat est lue telle quelle par la synthèse vocale
progressive, et du HTML y ferait lire des balises. Mais elle ne lisait pas la
préférence vocale : un compte en mode `html` dont la voix est désactivée
recevait du Markdown sur chaque tour conversationnel (mesuré sur une instance
de dev : 30 % des tours d'une semaine), sans qu'aucune voix n'écoute jamais.

La garde devient `display_mode == "html" and (route_to == "planner" or not
voice_enabled)` : la directive n'est retenue que là où une voix lirait du
balisage — un tour conversationnel d'un compte dont les réponses parlées sont
actives. La préférence est celle que lit le coordinateur vocal pour démarrer
la synthèse progressive (`users.voice_enabled`, lue sur le profil chargé par
le flux), portée par le contexte d'exécution typé (`LiaRuntimeContext.voice_enabled`,
accesseur `runtime_voice_enabled`, ADR-231) : la garde d'affichage et le
déclencheur vocal lisent le même drapeau et ne peuvent pas diverger. Un tour
action reste en HTML quelle que soit la préférence, comme avant. Coût : la
directive (~1 500 jetons) est désormais payée sur les tours conversationnels
des comptes `html` sans voix — le choix explicite de ce mode.

## Amendement 2026-09-17 (b) — le mode HTML est une page composée, pas une prose balisée

Constat propriétaire, capture à l'appui : en mode `html`, des réponses outillées (agenda,
météo) rendues en `<p>` + `dl.lia-kv` seulement — un rendu « quasi identique au Markdown ».
Mesuré sur une instance de dev : 5 réponses HTML du jour, 0 callout, 0 stats, 0 chip, 0 `<h2>`,
4 `lia-kv` ; sur la production, 41 réponses HTML en 14 jours portaient 46 callouts, 34 tuiles,
19 chips. Deux causes, toutes deux dans la directive : l'heuristique 1 (« au plus 2-3
composants ; une réponse concise est un `<p>` sans widget ») autorisait la sobriété sur
toute réponse, et rien n'interdisait au modèle d'imiter la forme des réponses précédentes
de la conversation — mesuré : après une première réponse en `lia-kv`, les suivantes
reprennent `lia-kv` là où une conversation vierge donnait tuiles et colonnes.

**Quand une personne choisit le HTML, elle demande une mise en page soignée** : la
directive impose désormais une page COMPOSÉE pour toute réponse porteuse de données —
un `<p>` d'accroche avec le fait clé en `<strong>`, une section par facette (`<h2>` dès
deux facettes) chacune dans le composant qui lui va (chiffres → tuiles, statuts → chips,
métadonnées → `lia-kv` dans sa section jamais en corps entier, procédure → étapes,
comparaison → colonnes ou table), et un callout de clôture dès qu'il y a conseil, réserve
ou suite ; seule une salutation, une réponse d'une phrase ou une question en retour reste
un `<p>`. Une nouvelle heuristique 3 fixe que la forme suit LES DONNÉES de la réponse et
jamais la forme des réponses précédentes. L'exemple canonique est réécrit comme une page
composée. Le budget de lignes (≤ 96, `test_html_directive_css_sync.py`) et la garde
directive↔CSS tiennent. Mesuré après (instance de dev, compte de preuve, conversation
vierge puis suite salutation → fiche → météo → chiffres, en pipeline comme en ReAct) :
chaque réponse à données porte `<h2>` + callout + tuiles ou chips, la salutation reste un
`<p>`. Coût : la directive passe de 74 à 80 lignes (~+150 jetons par tour `html`).

## Amendement 2026-09-25 — un tableau garde des colonnes lisibles, et devient des cartes sur un écran étroit

Constat propriétaire : des tableaux trop larges pour l'écran, des colonnes trop étroites
pour leur contenu, sur ordinateur comme sur téléphone. **La cause était la feuille de
style, pas le modèle.** `globals.css` imposait `white-space: nowrap` aux trois premières
colonnes et n'autorisait le retour à la ligne qu'à partir de la quatrième, en coupant les
mots ; la règle `.lia-response table` (hors couche) imposait la largeur mais n'annulait
jamais ce `nowrap`. Mesuré au navigateur sur une comparaison à cinq colonnes : 908 px dans
une bulle de 341 px, « Prix » et « Avis » écrasées à 40 px, une ligne haute de 869 px ;
dans une bulle de bureau de 976 px, « Prix » encore à 42 px. La position d'une colonne ne
dit rien de son contenu.

- **Les cellules passent à la ligne aux frontières de mots** et aucune colonne n'est plus
  étroite que `8em` ; une URL ou un identifiant (`a`, `code`) peut se couper n'importe où
  plutôt que d'élargir sa colonne. La police des tableaux Markdown passe de 10 px à `0.9em`.
  Un garde de feuille de style (`styles/__tests__/chat-tables.guard.test.ts`) refuse tout
  retour du `nowrap` sur une cellule et toute règle décidée par la position d'une colonne.
- **Un tableau qui déborde un conteneur de moins de 480 px devient une pile de cartes**
  (arbitrage propriétaire) : une carte par ligne, chaque valeur sous le nom de sa colonne.
  `ResponsiveTable` décide (`data-stacked` sur le cadre, écrit avant la première peinture
  par un effet de mise en page) ; le plugin `rehype-table-labels`, après l'assainissement,
  écrit le nom de la colonne sur chaque cellule (`data-label`, `colspan`/`rowspan` suivis
  sur une grille bornée) et les rôles ARIA explicites, qu'un tableau `display: block` perd
  sous WebKit. La décision a une hystérésis : dessiné en cartes, le tableau tient, et le
  relire comme « il tient » le ferait clignoter — la largeur naturelle est celle mesurée
  quand il était encore un tableau. Au-delà de 480 px, un tableau qui déborde encore défile
  avec le repère du bloc de code (barre visible, fondu en bord).
- **La bulle d'un tableau a une largeur définie.** Elle est un élément transversal d'une
  colonne flex (`flex-col items-end`) : `flex: 0 0 95%` réglait sa HAUTEUR, sa largeur
  suivait son contenu, et un tableau empilé — étroit — gardait sa bulle étroite et restait
  empilé à toute largeur (mesuré : 381 px sur un écran de 1280 px après un aller-retour
  téléphone). La règle devient `width: 95%`.
- Au passage : les éléments de tableau transmettent enfin `colspan`, `rowspan`, la classe
  du modèle et l'alignement GFM (porté par `data-align`, jamais par un style inline, qu'une
  carte ne pourrait pas défaire) ; un `style` libre du modèle n'est pas transmis
  (`white-space: nowrap` inline recréerait le défaut). Ces éléments sont définis au niveau
  du module : dans la table `components` reconstruite à chaque rendu, un tableau changeait
  de type à chaque jeton streamé et se remontait. La légende (`caption`), titre du tableau,
  prend la couleur du texte : le ton secondaire mesurait 4,4:1 sous le plancher de 4,5:1.

Aucun jeton de plus : la directive n'a pas bougé. Vérifié dans l'application de dev à 360,
390 (clair et sombre), 768 et 1280 px : aucun débordement de page, aucune violation axe,
aucune colonne sous 94 px en tableau ; spec e2e `chat-html-mode-rendering.spec.ts` étendue
(bureau, téléphone, aller-retour).

## Amendement 2026-09-30 — une réponse qui quitte le chat en fichier est écrite en Markdown

Constat propriétaire : en mode `html` (avec ou sans cartes), le `.md` de « Télécharger »
et d'« Envoyer par e-mail » (ADR-321) était illisible. **Cause** : le point 5 faisait
passer l'export `.md` par `html-plain-text.ts`, un aplatisseur en TEXTE — conçu pour le
presse-papiers, le partage natif et la voix — qui n'émet aucun Markdown : titres, gras,
liens, blocs de code et en-têtes de tableau perdus (`•` et `|` bruts), et, sur les
cartes, les noms de ligature des icônes (« calendar_month ») et les libellés des boutons
(« Rép. », « Itinéraire ») écrits comme du contenu. Le même aplatissement réduisait en
texte un bloc de code Markdown qui CITE du HTML, dès qu'une balise y était reconnue.

- **Un fichier reçoit du Markdown, une copie reçoit du texte** : `lib/html-markdown.ts`
  écrit un fragment HTML en GFM (titres ATX, emphase, liens suivables seulement —
  `https:`, `mailto:`, `tel:`, listes imbriquées, tableaux, blocs de code clôturés avec
  leur langage, citations). Le document est lu par le `DOMParser` du navigateur, inerte :
  rien n'est rendu, ce n'est pas un assainisseur.
- **Le vocabulaire LIA a son équivalent** : callout → alerte GFM de même gravité
  (`> [!NOTE|TIP|WARNING|CAUTION]`, titre en gras), tuiles → tableau libellés/valeurs,
  `dl.lia-kv` → liste « **Libellé** : valeur » avec la ponctuation du lecteur
  (`common.label_separator`, espace insécable en français, « ： » en chinois), étapes →
  liste numérotée, pli rédigé → ligne en gras puis corps. Une carte s'ouvre sur son titre
  en `###` (lien conservé), ses puces sur une ligne séparées par « · », ses lignes de
  détail en liste ; ce qui n'existe qu'à l'écran — icônes, avatars, boutons d'action,
  « Voir plus », sentinelles de widget, images (URL proxifiée et expirante) — n'entre pas
  dans le fichier ; les deux puces dont le sens tient à l'icône seule reçoivent un glyphe
  texte (📎 pour un compteur de pièces jointes, ★ pour une note). Les séparateurs autour
  des cartes se réduisent à un seul `---` entre deux cartes.
- **Seul le HTML est réécrit** : `lib/message-markdown.ts` découpe la réponse selon la
  lecture CommonMark d'un bloc HTML (une ligne ouvrant une balise de bloc, hors d'une
  clôture de code, ouvre la région ; elle court tant qu'une balise ouverte reste ouverte ;
  un document tronqué court jusqu'à la fin). Le Markdown du modèle — sauts durs,
  indentation, bloc de code citant du HTML — atteint le fichier octet pour octet.
- Les trois exports écrivent ce même texte (« Télécharger », « Envoyer par e-mail », export
  d'un signet — ADR-282) ; le presse-papiers, le partage natif et le relais vers une
  connexion gardent l'aplatissement texte du point 5.
- Mesuré sur les 24 réponses HTML archivées de l'instance de dev (aucune balise ne fuit,
  aucune n'est vide), puis dans un vrai Chromium (`e2e/smoke/chat-answer-actions.spec.ts` :
  le fichier téléchargé d'une réponse `lia-response` suivie d'une carte est comparé octet
  pour octet) ; le corpus des tests unitaires (`lib/__tests__/fixtures/assistant-html-corpus.ts`)
  réunit une réponse archivée et les cartes rendues par les composants backend. Les
  échappements sont minimaux (début de ligne, balise citée, `*`/`_` littéraux hors formule
  `$…$`, `|` en cellule), pour qu'un `.md` reste lisible aussi en texte brut. Une liste
  imbriquée hors de son `li` — HTML invalide qu'un modèle écrit quand même — rejoint
  l'élément qui la précède, et des `dt`/`dd` groupés dans un `div` (HTML5) sont lus.
- Un antislash est échappé là où Markdown le lirait — devant une ponctuation ASCII — et
  jamais ailleurs (`C:\Users` voyage intact) ; les crochets du texte d'un lien le sont au
  moment où ce texte est écrit (`inLink`), dans la seule fonction qui échappe les marques :
  échappés après coup par un `replace` propre au lien, un antislash devant un crochet
  était doublé après l'échappement du crochet, et `a\]b` atteignait le fichier en `\\]` —
  un antislash littéral, puis le crochet qui ferme le lien (CodeQL
  `js/incomplete-sanitization`, revue du 2026-09-30 sous ADR-326).

## Amendement 2026-10-22 — sur un téléphone, une bulle large prend toute sa colonne

Constat propriétaire : en affichage mobile, les bulles de LIA n'occupaient pas toute la
largeur disponible à gauche, alors qu'elles touchaient le bord droit. **La cause était le
95 % de l'amendement du 2026-09-25**, appliqué à toutes les largeurs, et le même 95 % sur
la bulle d'une carte (`.message-bubble-assistant:has(.lia-card)`) et d'un bloc de code
(`min(95%, 56rem)`) : alignée à droite (`items-end`), une telle bulle laissait une bande
vide sur son seul bord gauche. Mesuré dans l'application de dev, dans un cadre de 388 px :
16 px d'une colonne de 328 px. Une bulle de texte longue prenait déjà toute la colonne.

- **Sous 880 px, sans colonne d'avatar, une bulle de tableau, de carte ou de code prend
  toute sa colonne** : `width: 100%` pour le tableau et la carte (la largeur reste définie,
  pour la raison du 2026-09-25), le plafond commun `max-width: 100%` pour le code.
- **À partir de 880 px, à côté de l'avatar, rien ne change** : 95 % pour le tableau et la
  carte, `min(95%, 56rem)` pour le code.
- Une réponse courte reste une bulle courte, alignée à droite.

Mesuré après : 0 px de chaque côté sur téléphone, 95 % de la colonne sur bureau. Un garde de
feuille de style (`styles/__tests__/chat-layout.guard.test.ts`) refuse, sous 880 px, toute
règle qui réduit une bulle sous sa colonne ; vu en échec contre l'ancienne feuille, puis
vert. Le parcours e2e n'a pas été relancé (il construit l'application).

## Amendement 2026-11-05 — un `<pre>` garde ses lignes, les mots d'une personne restent des mots

Constat en production ([ADR-370](ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md)) : une réponse HTML montrant le code d'une page
s'affichait coupée, alors que la réponse archivée était entière. Un `<pre>` vit dans un bloc HTML
de type 6 pour CommonMark, qui finit à la première ligne vide ; la suite devenait des paragraphes,
et `rehype-raw` sortait la fin du bloc de `<code>`. Le bouton Copier rendait un document au
`<script>` jamais fermé. Mesuré : 24 des 48 blocs de code stockés en production.

- **Un `<pre>` garde ses lignes** : `lib/markdown-source.ts` remplace chaque saut de ligne de son
  corps par `&#10;` avant Markdown, dans une réponse HTML seulement. Un bloc clôturé par des
  backticks n'est pas touché.
- **Ce qu'une personne tape n'est jamais du HTML** : `lib/remark-literal-html.ts` change chaque
  nœud `html` de son message en texte. `pas </script>, </body> et </html>` s'affiche tel quel.
- **Copier rend le fichier** : seul le dernier saut de ligne du bloc est retiré.

Toutes ces passes sont linéaires par construction (ADR-326), tenues par
`flatteners-linear.test.ts`.

## Amendement 2026-11-23 — le vocabulaire est déclaré, une réponse y est tenue, la page est habillée

Constat en production : le briefing quotidien du 23 novembre (routine, mode HTML + cartes)
était illisible sur ordinateur comme sur téléphone. Le modèle avait ouvert deux listes
clé-valeur sur `<div class="lia-kv">` et les avait fermées par `</dl>`. Un navigateur ignore
une balise de fin qui ne ferme rien : les deux `div` ne se fermaient jamais, et `.lia-kv` étant
une grille, tout le reste de la réponse devenait ses cellules. Mesuré dans le composant réel du
chat : 3 enfants à la racine au lieu de 26, 19 blocs avalés par la seconde liste (5 titres sur
6, les 2 tableaux) ; à 1280 px, des colonnes de 461/674 puis 244/413 px ; à 390 px, une piste
de 384 px dans une bulle de 325 px, 76 éléments coupés à droite sans défilement. Preuve à une
variable : la seule balise d'ouverture corrigée, la page est propre aux deux largeurs.

Fréquence, sur les 669 réponses HTML alors conservées : une classe de composant écrite sur la
mauvaise balise, 0 fois sur 184 listes avant le 12 octobre, 0 sur 43 jusqu'au 10 novembre, 5
sur 60 (et 2 `lia-steps`) depuis ; trois pages cassées en six jours. Le créneau `response`
avait changé de réglage le 10 novembre ; le même nom de modèle tournait alors à la température
par défaut du code (1.0, contre 0,3 à 0,5 auparavant) sur un prompt deux fois plus lourd. La
part de chaque facteur n'est pas isolée, et **aucun réglage d'échantillonnage n'est retenu
comme correction** : certains modèles n'en utilisent plus, une correction doit tenir quel que
soit le modèle. C'était le quatrième incident de la même classe (indentation, colonne écrasée,
`<pre>`), chacun corrigé pour une seule forme : rien ne vérifiait la structure qu'un prompt
demandait « 100 % valide ».

- **Le vocabulaire est déclaré une fois** : `display/response_vocabulary.py` dit, pour chaque
  composant, la balise sur laquelle il s'écrit et les blocs qu'il peut contenir. La directive
  l'enseigne et la feuille le dessine ; `test_html_directive_css_sync.py` tient les trois dans
  les deux sens (une classe enseignée est déclarée, un composant déclaré est enseigné, chaque
  composant y est écrit sur sa balise, chaque nom d'icône cité est au catalogue du chat), et
  chaque extrait de la directive passe le normaliseur sans un octet de changement (ADR-284).
- **Une réponse y est tenue par UN normaliseur, pour le flux et pour l'archive** :
  `display/response_structure.py`, assis à côté de `services/streaming/machine_tags.py` et sur
  sa doctrine. Le service de streaming y fait passer chaque jeton, le nœud de réponse y règle le
  texte final (`settle_response_structure`), avant d'ajouter les cartes. Ses règles ne nomment
  aucun incident : un composant s'écrit sur la balise de sa classe et sa fin suit ; un composant
  resté ouvert finit là où commence le premier bloc qu'il ne peut contenir ; un titre de section
  ferme tout composant resté ouvert (une simple enveloppe n'est pas un composant) ; un composant ouvert d'emblée dans son jumeau est écrit une fois ; ce
  qui est fermé par implication est fermé par écrit, une fin qui ne ferme rien est retirée.
  Hors d'une racine `lia-response`, rien n'est lu. Pas de jumeau dans le navigateur.
- **Trois propriétés tenues par les tests** : une réponse conforme ressort à l'octet près ;
  seules des balises changent, jamais un mot ; chaque caractère est lu un nombre borné de fois
  (ADR-326), seule une balise inachevée est retenue, jusqu'à `HTML_RESPONSE_TAG_MAX_CHARS`.
  Rejoué sur les 669 réponses de production : 660 inchangées, les 9 fautives réparées, 669 sur
  669 relues propres par l'analyseur du navigateur, flux et bloc identiques pour trois
  découpages aléatoires de chacune.
- **Une réparation se voit** : `html_response_structure_answers_total{verdict}` et
  `html_response_structure_repairs_total{kind}` (tableau « 07 - Agent Orchestration
  Pipeline »). La part réparée dit à quelle fréquence le modèle du créneau s'écarte du
  vocabulaire : elle bouge quand le créneau change.
- **Une réponse archivée avant cela se dégrade, elle n'explose plus** : la piste de valeur de
  `.lia-kv` est `minmax(0, 1fr)`, et un bloc qui n'est ni libellé ni valeur prend toute la
  ligne. Mesuré sur le message fautif : aucun élément hors de la bulle à 1280 et 390 px.
- **La page est habillée comme les cartes** : mêmes papier, encre, filet et police de titre
  (`--lia-craft-*`), la police de l'application pour le texte. Titres de section à filet,
  listes clé-valeur réglées, tuiles au libellé au-dessus du chiffre, tableaux à en-tête clair,
  encadrés avec leur signe (un disque et un caractère, ni police ni image à attendre). Une
  page COMPOSÉE est un conteneur de taille : sa bulle prend sa colonne, comme celle d'une
  carte, et ses composants se recomposent sur SA largeur, jamais celle de l'écran ; une réponse
  de simples paragraphes garde une bulle à la largeur de ses mots.
  `styles/__tests__/response-craft.guard.test.ts` mesure le confinement et, sur les cinq
  thèmes en clair, sombre et OLED, le contraste de chaque mélange, lu dans la feuille.
- **Le vocabulaire s'enrichit** : une accroche (`lia-lead`), une frise (`ol.lia-timeline`),
  des lignes (`ul.lia-rows`), un ton sur une tuile, une icône en tête de chaque `<h2>`, prise
  dans une liste que le chat sait dessiner. Mesuré sur le modèle et la température du créneau
  de production, 48 réponses par directive (96 appels, 0,079 $) : accroche sur 48/48, icône
  sur 130/130 titres, aucun nom d'icône inconnu (5 noms auparavant) ; 3 réponses réparées
  sur 48 contre 0, toutes trois sur les composants neufs (une liste écrite sur un `div`),
  toutes trois rendues propres ; 20 % de jetons de sortie en plus (846 contre 706).
- **Chaque surface qui aplatit la réponse la lit de même** : une heure est un mot à part
  (`html_flatten.py`, `html-plain-text.ts`, `html-markdown.ts`, tenus par le corpus partagé de
  la voix) ; le nom d'une icône et un chiffre collé à son libellé n'atteignent plus le
  Markdown d'une réponse conservée (`core/html_markdown.py`).

Limites dites : une valeur d'attribut contenant « > » trompe la lecture d'une balise, comme
le lecteur du navigateur ; la mesure de la directive porte sur des prompts courts, loin des
85 000 jetons du briefing réel ; la preuve navigateur est faite sous Chromium.

## Amendement 2026-11-26 — une réponse se recompose avec la fenêtre, jamais contre elle

Constat propriétaire, captures à l'appui : l'accroche d'une réponse tenait sur une ligne sur
une fenêtre large, passait sur deux en la rétrécissant, puis revenait sur une seule, plus
petite, sous 880 px ; le drapeau 🇯🇲 qui finissait le paragraphe (deux lettres sous Windows,
qui ne dessine pas les drapeaux) restait seul sur sa ligne. « Pourquoi ce n'est pas simplement
responsive ? »

Mesuré dans le chat réel (Chromium, la réponse telle qu'archivée, échelle de texte 1) : le
texte d'une réponse faisait 13 px sous 880 px et 14 px au-dessus, alors qu'à ce même seuil la
bulle perdait 119 px (la colonne de l'avatar, la marge du fil passant de 8 à 24 px, les 95 %
à côté de l'avatar) : à 880 px, 694 px et 14 px ; à 879 px, 813 px et 13 px. Les deux
réglages tiraient en sens contraire. La marge des pages montait en marches, 16, 24 puis 32 px
à 640 et 1024 px : élargir la fenêtre d'un pixel retirait 10 puis 14 px à la réponse. Aucun
seuil à « 1008 px » n'existe : c'est la largeur où cette phrase-là cesse de tenir.

- **Une seule taille de texte dans le chat, à toutes les largeurs** (`MarkdownContent`, le
  message système) : l'échelle de texte des réglages est le seul levier. Sur un téléphone, une
  réponse passe de 13 à 14 px ; les réponses conservées, le lecteur de documents et les
  démonstrations publiques, qui passent par le même composant, suivent.
- **Les marges d'un cadre croissent avec la fenêtre** : `gutter-page` (16 px jusqu'à 640 px,
  32 px dès 1024 px, en proportion entre les deux) pour chaque page, l'en-tête et les pages
  publiques ; `gutter-chat` (8 px jusqu'à 640 px, 24 px dès 880 px) pour la barre, le fil, les
  propositions et la saisie du chat. Leur pente reste loin de 1/2 : ce qu'un cadre contient ne
  rétrécit jamais quand la fenêtre s'élargit. Les cartes et les dialogues gardent leurs marges.
- **Un paragraphe ne finit pas sur un mot seul** : `text-wrap-style: pretty` sur les
  paragraphes et les items du rendu Markdown ; le titre d'une accroche garde son `balance`.
- **Un seul seuil reste, voulu** : à 880 px, l'avatar prend sa colonne à côté de la réponse
  (amendement du 2026-10-22). Une phrase plus courte que celle du constat peut encore y gagner
  une ligne en passant du téléphone au bureau, comme sous toute barre latérale qui apparaît.

Oracles : `e2e/smoke/chat-answer-reflow.spec.ts` (une taille à chaque largeur ; la bulle ne
rétrécit jamais quand la fenêtre s'élargit, le seuil de l'avatar excepté ; l'accroche ne
gagne que des lignes en rétrécissant et ne finit jamais sur un mot seul) et
`e2e/smoke/desktop-widths.spec.ts` (la marge des pages, largeur par largeur).

Mesuré après, sur un build de production, la réponse du constat parcourue de 320 à 1280 px
par pas de 4 px : une seule taille (14 px) ; la bulle ne rétrécit à aucun pas hors du seuil de
l'avatar ; le titre passe d'une à deux lignes vers 1050 px puis ne fait que gagner des lignes ;
la dernière ligne du paragraphe porte toujours au moins deux mots. L'ancien comportement,
réinjecté par une feuille de style, fait échouer les trois tests, le troisième à 876 px contre
880 px (une ligne contre deux), le symptôme du constat. Preuve sous Chromium seulement ;
Firefox n'implémente pas `text-wrap-style: pretty` et garde alors le mot seul.

## Amendement 2026-12-13 — un élément aux pistes nommées écrit ses mots dans ses parties

Production, routine de 06:30 : une liste `lia-rows` dont chaque rangée portait son titre, un
`<br>`, puis son détail en texte nu et en liens. Mesuré avec la vraie feuille (1 069 règles,
bulle de 760 et 340 px) : la piste du titre à 0 px, la rangée à 1 103 px, rognée par le bord
de la liste. Même famille, mesurée aussi : deux `<strong>` ou deux `lia-rows__meta` superposés,
un `<p>` de rangée réduit à 369 px au bureau et 0 px au téléphone, une frise sans `<time>` dont
la colonne des heures prenait 496 px, une entrée écrite en ligne éclatée en morceaux. La règle
« le contenu en ligne n'est jamais refusé » était fausse pour ces deux composants : leurs
éléments sont des grilles qui placent leurs parties par nom, et une feuille ne cible pas un
nœud texte, qui devient un élément de grille anonyme posé dans la première piste libre.

Décision : la page honore le vocabulaire sans rien choisir à la place du modèle.

- Le vocabulaire déclare, pour chaque composant aux pistes nommées, où un élément écrit une
  suite de mots placée hors de ses parties (`ItemRuns`) : dans une rangée, sa ligne de texte
  `lia-rows__text` (nouvelle partie, enseignée par la directive) tant qu'elle n'a pas de titre,
  puis sa ligne de détail ; dans une frise, un `<p>`.
- Le normaliseur, unique pour le flux et l'archive, y écrit chaque suite à son premier
  caractère visible (la décision ne dépend pas du découpage des jetons), renomme en partie un
  `<p>` de rangée (ses attributs gardés), retire un `<br>` posé directement dans l'élément (les
  pistes séparent déjà ses parties) et referme la suite devant une partie, un bloc ou la fin de
  l'élément. Une emphase dans la suite y reste. Aucune balise que le modèle écrit ne referme
  une suite ouverte par le normaliseur.
- La feuille dessine `lia-rows__text` sur la piste du titre et empile sous la première une
  seconde ligne de même nature, au lieu de la poser dessus.

Ce que l'amendement ne fait pas : les réponses déjà archivées ne sont pas réécrites ; le
message de la routine du 13 décembre reste tel quel dans l'historique.

Tests : `test_response_structure.py` (chaque forme mesurée, et les propriétés existantes :
découpage, coût linéaire, mots inchangés, réparation idempotente),
`test_html_directive_css_sync.py`, et `e2e/smoke/chat-html-page-craft.spec.ts` (aucune partie
de largeur nulle, aucun chevauchement, aucun débordement à 1280, 390 et 320 px).

## Alternatives considérées

- **Composants React interceptés** (tabs, accordéons animés — pattern
  `ContactPhotoGallery`) : gain maximal mais complexité streaming/a11y/sanitize
  élevée — différé (piste future).
- **Ne pas étendre le schéma** : `mark`/`caption`/`abbr` dégradaient en texte nu —
  coût de l'extension quasi nul, bénéfice sémantique et visuel réel.
- **`<progress>`/`<meter>` natifs** : stylage cross-browser pénible, aucun besoin
  mesuré — écartés (YAGNI).
