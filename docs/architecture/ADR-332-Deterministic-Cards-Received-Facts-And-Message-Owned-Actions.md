# ADR-332 — Deterministic cards: received facts shown whole, actions owned by their message

**Status:** Accepted — 2026-10-04 (HTML cards modernisation, `cc20233a`, merged in
`b9495566`; CI follow-up `b1065e50`).

**Amends:** ADR-289 (one description, several surfaces — now for data cards too),
ADR-286 (what reaches the model is a projection, never the card), ADR-272 (a browser
map is a platform spend, admitted and recorded per account), ADR-185 (no figure
nobody measured), ADR-316 (a third party's words are quoted literally).

**Reference:** [docs/technical/HTML_CARDS.md](../technical/HTML_CARDS.md).

## Context

An answer that carries data (e-mails, events, contacts, places, routes, weather,
research, tickets, MCP results…) is rendered by the server as HTML cards, archived
with the message and re-rendered by the chat through a sanitiser. Before this change,
measured on the real producers:

1. **Received facts were lost on the way.** A card showed what its renderer happened
   to read: a contact's second organisation, a calendar's visible alias, a task's
   subtasks, a route's alternatives, a place's opening periods were received, paid
   for, and never drawn. Absence, zero and `false` were often the same blank.
2. **The display leaked into the model.** A probe on the real e-mail producer showed
   a body withheld under `detail=metadata` reaching the next ReAct turn through the
   card's HTML, which the history kept verbatim. The boundary "display-only" was not
   guaranteed by the registry alone.
3. **A card could not act safely.** Reply, forward or adjusting a reminder from a card
   needs a target. A global registry where the last writer wins can repaint an old
   card with a newer item of the same id, and an HTML class or `data-action` written
   by external text must never authorise anything.
4. **A map in the browser is a paid call.** Interactive route maps load Google's Maps
   JavaScript SDK on a key the browser necessarily sees.

## Decision

### 1. The server keeps rendering; the browser only enhances

Rendering stays deterministic and server-side (one renderer, independent of the model
and of the execution mode). Typed presentation adapters per family resolve provider
aliases, units and optional values into shared primitives (title, full text, facts,
disclosures); a small React layer adds what HTML cannot do (gallery, lightbox,
time-slot selection, composition). An archived answer opened again goes through the
same sanitiser and the same enhancements; without them it stays readable.

### 2. A received fact is shown whole, and never invented

Missing, zero and `false` are three states. A renderer does not infer a fact from an
absence, fabricate a default time, collapse a zero cost or use a provider identifier as
a human name. Complete received prose stays reachable behind a native disclosure
rather than silently cut. Source clocks go through ONE parser (`core/time_parsing.py`):
an explicit offset is authoritative, an unknown zone is never read as UTC, an all-day
date stays a civil date. Microsoft's native recurrence stays a native fact rather than
a lossy invented RRULE. This is a policy for what was **received**: no list endpoint
requests more fields, and opening a disclosure calls no provider, no model, no tool.

### 3. The model reads a semantic view, never the card

The assistant message carries a versioned semantic view of what the person was shown
(`display/model_history.py`); every later provider, history and compaction path reads
it through `infrastructure/llm/message_view.py`. Card HTML, images, private action
context and display-only trees never become recurring prompt content; authorised
facts keep their trust wrapper. A presentation change therefore buys no synthesis call
and no prompt growth.

### 4. An action belongs to the message that displayed its source

A composition affordance is selected by the server and bound to the assistant answer
that showed the source (`display/card_actions.py`). At click time
`card_composition_service.py` re-reads that answer — owned by the account, in the
current conversation, from its run — and the canonical source with its account grant.
Reply, forward, email deletion or a reminder adjustment PREPARES a request or a draft; nothing is sent
or executed by the click, and HITL, modification, resume and retries re-check the same
binding. A source whose account or mailbox cannot be bound structurally offers no
action (Apple Mail today: an IMAP uid carries no mailbox scope in the contract). The
model receives a versioned directive (`card_composition_context.txt`) naming the
verified target, never an instruction extracted from card HTML.

### 5. A browser map is admitted, budgeted and recorded

A route card can open an interactive map of the provider's exact geometry; selecting
an alternative never recomputes an itinerary. Activation is explicit and shows its
estimated unit cost first (amended 2026-11-23 by
[ADR-352](ADR-352-Position-Before-Places-In-Every-Display-Mode.md): the map comes by
itself once its card is looked at, its cost written beside it; the admission
described here is unchanged). The SDK key (`GOOGLE_API_KEY`, or the optional
`GOOGLE_MAPS_BROWSER_API_KEY`) is released only through authenticated admission under
the account and instance ceilings and a per-user rate limit, then bound by a
short-lived signed grant; each construction is recorded on the existing ledgers under
one durable run, with no schema change. The feature stays off until the
`maps_javascript` price exists in the catalogue: the seed declares it for a fresh
install, and migration `ef46f93d7745` adds it to an upgraded one, which never replays
the seed (it was missing there until 2026-10-04). What this records is the
browser-observed map construction, not Google's invoice: the key must also be
restricted and quota-capped in the Cloud console.

### 6. One material for overlays

Dialogs, menus, selects, tooltips, viewers and notifications share one glass material
(`lia-overlays.css`) built on the theme tokens; reduced transparency and forced colours
restore an opaque surface, reduced motion removes decorative transitions, and a manual
modal returns focus to the control that opened it.

## Consequences

- Every domain renderer is tested from its real producer through registry
  serialisation (`tests/helpers/card_reference_cases.py` generates the corpus the
  frontend and browser tests read; a test refuses drift), with explicit zero, false,
  empty, non-finite and hostile inputs.
- External text is escaped once (`display/escaping.py`), URLs validated, the chat
  sanitiser keeps an exact allowlist; MCP snapshots are bounded and credential-named
  fields redacted (`core/credential_fields.py`), which does not claim to detect a
  secret written in free prose.
- Media galleries load the visible image only, on the authorised proxy path, behind
  the shared admission.
- Limits stated, not hidden: a killed browser can lose a map report; a public SDK key
  cannot enforce LIA's per-account limits at Google; Apple Mail cards offer no action.

## Amendment — 2026-11-07: Enveloppes and the received-address map

The selected Enveloppes direction changes each family's composition without replacing
the deterministic rendering and message-owned interaction architecture. Email uses
an envelope, events an invitation, files a folder, articles a reading spread and
research a source-bearing brief. MCP results and execution results have a receipt
form; a proposal remains visibly distinct from an explicit outcome. The stylesheet
owners and family mapping are documented in
[HTML_CARDS.md](../technical/HTML_CARDS.md#enveloppes-compositions-and-collection-density):
[craft](../../apps/web/src/styles/lia-cards-craft.css),
[people](../../apps/web/src/styles/lia-cards-people.css),
[world](../../apps/web/src/styles/lia-cards-world.css),
[knowledge](../../apps/web/src/styles/lia-cards-knowledge.css) and
[location](../../apps/web/src/styles/lia-cards-location.css).

1. **One theme and one responsive UI.** Materials derive from the account's existing
   palette and the application's light/dark/OLED tokens. Body text retains the
   account's text scaling; the craft layer owns editorial headings (withdrawn
   2026-11-24, amendment below: no sheet chooses a typeface). The phone
   recomposes the same cards and specialized React modules at their container width,
   not a second native UI or a reduced payload.
2. **A fold changes density, never the selected set.** The invitation participant
   slice is declared by `HTML_EVENT_VISIBLE_PARTICIPANTS` (a collection no longer
   folds its cards: amendment 2026-11-25 below) in
   [core/constants.py](../../apps/api/src/core/constants.py). The
   [collection renderer](../../apps/api/src/domains/agents/display/card_collection.py)
   and [event presentation](../../apps/api/src/domains/agents/display/components/event_presentation.py)
   retain every remaining received entry behind a native disclosure with an exact
   remainder. Revealing stored text needs no provider or model request. The existing
   answer-level fold and lazy media lifecycle remain separate.
3. **Illustration cannot replace evidence.** Actual supplied thumbnails, photos,
   map/Street View previews, forecast slots and generated-format excerpts keep their
   existing renderers, links, attribution and controls. A missing RSVP or lamp state
   does not become a positive or negative fact. Generated-file lifetime checks,
   HITL targets and confirmation rules, and MCP redaction and display bounds remain
   authoritative; a visible MCP limit notice is not hidden inside its closed result.
4. **An address can use the existing admitted map.** A LOCATION card emits a bounded,
   typed [location projection](../../apps/api/src/domains/agents/display/components/location_map.py)
   from received finite coordinates, revalidated by the
   [browser decoder](../../apps/web/src/lib/location-map-data.ts). The
   [enhancement](../../apps/web/src/components/chat/markdown-location-map.tsx) keeps the
   static fallback and uses the existing paid-map admission, shared controller and
   reporting lifecycle once the card is looked at, its cost disclosed beside it
   (ADR-352, amendment of 2026-11-23; an explicit click before that). Its marker shows
   the supplied address and source link in the shared desktop/phone popup. It neither
   creates a PLACE registry entity nor requests geocoding, GPS, Places details or a
   route. Invalid or unavailable enhancement paths leave the original card readable.

The [existing qualification boundaries](../technical/HTML_CARDS.md#regression-strategy-and-operational-limits)
still apply: regenerated backend/browser fixtures, source-fact and action parity,
responsive reflow, keyboard/focus, theme/contrast and media lifecycle checks are
required for the implementation. This amendment records the architecture and
behavior; it does not claim completed test runs, production deployment or physical
WebView qualification.

## Amendment — a mail opens as the Tools show it (2026-11-14, owner)

A received mail's text, flattened from its sender's layout, read as a destructured
list of lines in the chat, where the Tools draw the same message in its original
layout. The mail card now keeps that text — the fallback of every surface that cannot
open the layout (a channel, an export, a share, a reader with the Tools switched off)
— inside a marker naming the message (`lia-email-original`, `data-message-id`). The
web chat replaces it, once the card's details are seen, with the Tools' own view
(`OriginalLayout`, ADR-369 D3): the layout read through
`GET /workbench/mail/message/html`, drawn in the same sandboxed frame, remote images
on a click, the message's own images read apart, the text a click away.

This is the one exception to « no provider fetch is caused by opening a disclosure »:
the read is the person's own, on opening, of a message the card already showed; it is
sent only under the card's signed source (`X-LIA-Card-Source`, so a replacement
mailbox is refused) and the Tools' door read where the reader is mounted, and a card
with no source proof stays text. A layout that cannot be read is said, and the text
stays. Nothing of the sender's markup enters the page or the conversation's record.

## Amendment — a card uses the width it is given (2026-11-18, owner)

On a desktop the place photo was zoomed and cut, the place title did not start where
the lines below it start, and the weather card left half its reading empty.

- **A frame keeps its ratio.** A height ceiling under a full width changes the
  frame, and `object-fit: cover` then cuts what the ceiling removed. A wide place
  card (from 42rem) puts its photo beside the sheet in a 4:3 frame. A narrower one
  keeps it above in 16:9. The photo stays first in reading order.
- **One edge.** The title's illustration hangs in a gutter, and the title and every
  line below share the sheet's content edge.
- **A decorative sky, never a fact** — withdrawn on 2026-11-20 (owner request): the
  sky drawn beside a current reading repeated what the card already writes (its
  condition, beside its glyph). The reading and its place now stand side by side as
  ONE centred pair, each as wide as its words (`lia-cards-world.css`); the scene's
  module, sheet and tests are deleted, the companion's sky files stay its own.
- `render_card_hero`, a hero helper with no caller left, is deleted. The place
  photo, its only `lia-card-hero`, is drawn by `place_photo.py`.

## Amendment — every card wears one shell (2026-11-23, owner)

The owner saw tasks, events « and others » with a small side on their left and corners
that were not rounded like the weather card's, the mail card being right. Measured in
a browser on the renderers' reference corpus: 21 card families, 12 different sets of
corners, 11 families with a thick side. Three causes: the historical sheet's state side
(`border-left: 4px`, whose COLOUR the craft layer had greyed without removing its
width, so a grey band said nothing), the silhouettes the Enveloppes amendment had let
each family choose (cut corners, a spine, a top band, a doubled foot, a clip, a ruled
margin, a tinted ground) and a selector that matched no element.

That amendment's « each family's composition » now stops at the card's edge:

1. **One door.** [lia-cards-craft.css](../../apps/web/src/styles/lia-cards-craft.css)
   declares the shell once: the same line on four sides, the same corners
   (`--lia-craft-radius`, the weather card's 20px), the same paper, no shadow and the
   same inset (`--lia-craft-pad`, 16px: families stood at 14, 16, 22.4 and 24px, so
   their contents did not start on one edge), for every card of the current markup
   and for the two confirmation cards, which stand outside its wrapper. The
   collection frame and the generated-file tiles read the same corner token.
2. **A family composes inside.** What it lays against the edge (a photo, a cover, a
   tinted band) is clipped to the shell's corners. It declares no edge, corner,
   ground, shadow or padding on a card and hangs no drawing on the card itself: the
   shell empties the card's own pseudo-elements, where the historical sheet drew a
   route's accent bar. A family whose bands reach the edge zeroes the padding, and
   only that, and gives each band the shell's inset.
3. **A state is said by a chip, never by a coloured side.** Unread, the reader's
   answer, open or closed, overdue: each already had its chip. The shell says one
   state itself, a card that could not be drawn (dashes).
4. **No decorative side rule inside either**: the subtask list, a route's endpoints, a
   search's answer, a ticket's steps, a file's disclosure and a description block lose
   theirs. `render_desc_block` writes one class: its `with_border` option, which no
   longer chose anything, is deleted with its three pinned corpora re-rendered (their
   only difference is that class); a stored card that still carries
   `lia-desc-block--no-border` reads the same. Grounds
   alternate from the paper inward: the folder and the clipping are flattened, a
   reminder stands on paper, a proposal lays what it asks on a soft framed sheet.
5. **Kept on purpose.** A status NOTICE keeps its coloured edge (a weather alert's
   level, an MCP limit notice): that is the design system's status device, on a panel
   inside a card. Illustrations keep their shapes (the envelope, the date sheet, the
   bookmark). The address card's stripe parts its media from its label and is not
   drawn when there is no media above it.
6. **A ring is never cut.** The address card's map link stands flush with the shell,
   so its focus ring is drawn inside the picture.

7. **A card arrives once, and at rest nothing runs** (owner request, same day: a
   discreet touch of motion that costs little).
   [lia-cards-motion.css](../../apps/web/src/styles/lia-cards-motion.css) is the only
   sheet that animates a card: it rises into place, the next one a beat later, its
   vignette settles a moment after it, and what a fold reveals fades in. Three
   keyframes, opacity, translate and scale only (no layout and no paint per frame),
   the product's one easing curve at its three durations, every animation ends, a
   keyframe names a start only (the end is the element as it stands), nothing under
   reduced motion. **At most the first six cards of a list arrive**, and the rest of a
   collection comes with its fold as one block: an animated card is a layer to draw.
   Read on a browser trace (eleven mounted cards, the rest of the page silenced, the
   second their motion starts in, medians of seven runs, each figure against the same
   run without card motion): this rule, where four cards arrive, adds 19 ms of main
   thread and 26 ms of raster, once (66 and 28 ms against 47 and 3); animating every
   card and vignette of the answer added 29 to 47 ms and 35 ms. Containing the layout
   of a card's wrapper, or fading without the rise, saved nothing measurable. A fold fades with opacity alone, since a
   map, a mail's frame or a gallery measures itself as it opens; a card still does not
   react to hover. With it, three static touches: a task's steps done as a slim bar
   in the account's colour (the browser's gauge was green whatever the theme), a
   balanced title, one solid hairline under a header (a dashed rule stays a receipt's).

Historical markup (no `data-card-version`) keeps the historical sheet. Guards:
[card-shell.guard.test.ts](../../apps/web/src/styles/__tests__/card-shell.guard.test.ts)
reads the family sheets with a CSS parser, takes the families from the reference
corpus and is proven on failing fixtures;
[chat-card-alignment.spec.ts](../../apps/web/e2e/smoke/chat-card-alignment.spec.ts)
measures ONE shell signature, one inset and no ruled description on the painted
cards of every family, in its eight language, width and theme samples;
[chat-card-motion.spec.ts](../../apps/web/e2e/smoke/chat-card-motion.spec.ts) holds
the motion: its three keyframes and their properties, one arrival per card, no
replay when a fold opens, no animation alive once the cards have landed.

## Amendment — a card and an answer read in the person's font (2026-11-24, owner)

The owner saw « special fonts » in HTML answers, then confirmed the same rule for
the data cards: the font is the one the person set in their settings; a sheet may
shape text, never choose its face. This withdraws the « editorial headings » of
the Enveloppes amendment above (item 1 of 2026-11-07): the display face
(`--lia-craft-display-font`, a serif) is gone from card titles, the article's
headline and lede, the date sheet, the reminder's label, route endpoints and
summaries, the weather's city and temperature, and from the headings, lead,
figures and timeline of a composed answer (ADR-177).

1. **No sheet of a card or of an answer declares a typeface.** Hierarchy is size,
   weight, case, letter-spacing and space. `font-family: inherit` hands the font
   down where an element would bring its own (a `pre` holding a text document);
   code keeps its monospace.
2. **Two exceptions, each named with its reason** in the guard: the place details
   drawn inside Google's map window put the person's font BACK over the vendor's,
   and Google's attribution is written in the face its terms name.
3. Guards: `card-shell.guard.test.ts` (every card sheet, the shell's door and the
   map toolbar) and `response-craft.guard.test.ts` (the answer's sheet), each
   proven on a sheet that chooses a face again.

What is lost is the serif that told a title from its text at a glance; the sizes
and weights already set are what carry that now.

## Amendment — one title size, and a phone reads every card from its edge (2026-11-24, owner)

The owner saw an oversized task title, a weather card that spread its readings on a
phone, an event whose date read « novembre 25 2026 » across a phone's card, action
buttons that broke onto a second line, and named the mail card as the balance to
keep, its sender and every line after it to start under the envelope, on the
card's edge. Measured in a browser on the reference corpus, at 1280, 390 and 320px:

- **Titles stood at 14, 18, 20.8, 22.4, 24, 25.6, 28 and 40px**, each family sizing
  its own: sizes chosen for the display serif withdrawn the same morning, which read
  heavy in the person's font. A card's title now has ONE size, declared once by
  [lia-cards-craft.css](../../apps/web/src/styles/lia-cards-craft.css)
  (`--lia-craft-title-size`: 20px, 18px on a card of 27.5rem or less, both following
  the text size of the settings, weight 600) for the card's own title, a reminder's
  words and a weather card's place. A sender's name (mail, SMS) is not a headline:
  the message is. A reminder's words, often a sentence, read at a medium weight.
  The figures a route is asked for (24px, 20px on a phone) stay the card's largest
  characters; its departure and arrival are lines, no longer second titles.
- **The event's date leaf went into a row under 22.5rem**, so every phone saw it
  spread. It stays a leaf at every width: month, day and year one above the other,
  only narrower; its column widens to its month rather than break the word
  (measured at 125% text: « septembre », « novembre » and « décembre » broke
  between two letters).
- **The mail card hung its envelope in a 4rem gutter**, pushing the whole mail to the
  right. The envelope now opens the card with when the mail came beside it; the
  sender, its address, the subject, the chips and the excerpt start on the card's
  edge below it. On a phone the place card does the same (illustration above the
  title, no gutter); a wide place card keeps the gutter of 2026-11-18.
- **A phone's weather card spent 48px on each reading** and read its place and date
  before the temperature but the air before the readings. It now reads in the order
  it is asked: when, where, the sky now, the readings in tight lines (a label and
  its value on one line: three columns cannot hold « Luftfeuchtigkeit »), then the
  air. An open hourly slot no longer draws a coloured side (item 3 above).
- **The phone rule of the action buttons never applied**: written before the rules
  it meant to override, it lost to them (it is deleted with three other dead phone
  rules of the same block). A phone's actions now stand on the card's edge, their
  words one step smaller, each keeping its 44px target: an e-mail's row stands on
  one line from 390px; a row whose buttons cannot stand together (« Ouvrir dans
  Outils » beside two others) wraps, never cut.
- **The chat's Markdown replaced a card heading's class** with its prose style: the
  address card's title (an `h3`) read as a chat heading of another size. A heading
  of a LIA component now keeps its class, as its paragraphs already did; a section
  title then draws one line under it, the separator's, not two.

Guards: `card-shell.guard.test.ts` refuses a title size declared by a family sheet
(one exception, the SMS sender, with its reason) and requires the two steps of the
shell's door; `chat-card-alignment.spec.ts` measures, on every family in its nine
samples, one title size, a stacked date leaf holding the longest month of the six
languages on one line, a mail and a phone's place card on the content edge, the
weather's reading order and the action rows;
`chat-place-weather-cards.spec.ts` holds the phone's weather reading; each oracle was
proven on a mutant restoring the defect. What is lost: the larger titles a contact,
a place, an article and an event set themselves apart with.

### Follow-up the same day: order and lines (owner)

A second look at every family, the confirmation and SMS cards included, measured in
the browser, and what the owner kept of it:

- **Folds that follow one another read as ONE list.** A place's six sections drew
  six grey bars and some 27 lines; a route's steps and alternatives two more. Folds
  that are siblings now join into one frame, a hairline between two, rows on the
  card's paper, each opening as before (`lia-cards.css`).
- **An event names its folds for what they hold**: « More participants (9) » and
  « Details », where both read « See more » (`card_label`, six languages). Its date
  leaf already says it is a date: the calendar vignette beside the title goes when
  the leaf is shown. A list of search results still repeats one « See more » per
  result, said to the owner and left as it is.
- **A list is parted by space, not by rules**: a task's steps and an event's
  participants on a phone lose their per-row line.
- **An open forecast slot says its day once**: the reading under it no longer
  repeats the date its header gives.
- **A confirmation card speaks the cards' language**: its type's icon instead of an
  emoji, the one title size (it is a container of its own, `lia-draft`, so its title
  steps down on a phone), an outcome icon in its colour on a result (ADR-289,
  amendment of 2026-11-24).
- **An SMS's sender reads as an e-mail's**: the body's size, the text's ink,
  underlined only under the hand.

Left to the owner's decision: the action buttons' icons follow the person's icon
style (a colour style draws each symbol in colour, the line style draws them all in
line); forcing one style there would override that setting. Guards:
`chat-card-alignment.spec.ts` (joined folds, an event's distinct fold names, no
ruled list rows, no second calendar, no repeated slot date) and
`sms-chat-cards.spec.ts` (the sender), each proven on a mutant restoring the defect;
`card-shell.guard.test.ts` holds the confirmation cards' title to the one size.

### Follow-up the same day: one fact in one place (owner)

The owner saw an event's date chip repeat its tear-off leaf, and asked for every
other repetition a card made. Found on the reference corpus and kept:

- **An event's leaf IS its date**: weekday, day, month and year, read top to bottom
  as a date is said, no longer `aria-hidden`, so a screen reader hears it too; the
  date chip goes wherever a leaf is drawn (it stays for a start no leaf can read).
  The hours and the duration stay chips: the leaf does not say them.
- **A route says its destination once**: its title. Each end says its clock beside
  its label (« Départ  Demain 09:30 », the place under it); the arrival line keeps
  its clock alone, and goes when the route carried none. The two clock chips are
  gone.
- **A confirmation card's title is not repeated by a row** (« Réunion de lundi »,
  then « Objet : Réunion de lundi »): the first row whose value IS the title goes,
  on both forms (ADR-289, amendment of 2026-11-24); a ticket's comment, with no
  title above its preview, keeps every row.
- **An e-mail's excerpt is read whole once**: the card shows it whole up to
  `HTML_EMAIL_SNIPPET_MAX_CHARS` and no longer clamps its lines, so its fold repeats
  it only when the card had to cut it (a received fact is never hidden for good,
  item 2 of this ADR).
- **An address card's chips say what its address line does not**: a postal code or
  a country the line holds as a whole word is not a chip (« France » in
  « Île-de-France » is a region, its chip stays).
- **An open forecast slot's header keeps its time**: the reading under it draws the
  sky, the temperature and the words the header gave in small.

Kept on purpose: a duration beside its hours, a task's count beside its bar, the
twice-written Google attribution a gallery's terms require. Guards:
`test_card_redundancy.py` and the confirmation, e-mail and route contracts (each
proven on a mutant restoring the repetition), `chat-card-alignment.spec.ts` (no
open slot repeating its reading, no e-mail excerpt clamped), the regenerated
reference corpora differing only where a repetition went.

### Follow-up the same day: what a card says first (owner)

The owner asked for the mail's subject beside a larger envelope, room for two
lines, the date under it; for an event's category and status above its title,
where its leaf leaves room; and for every card's actions centred. Measured in the
browser at 1280, 390 and 320px, light, dark and OLED:

- **A mail opens on its subject.** Beside the envelope, as an event beside its
  leaf: what the mail is and where it stands (its category, its labels, a draft, a
  mailbox state, the answer its conversation received; `_render_marks`), the
  subject, now the card's title at the one title size, then when the mail came;
  the sender, its address, what the mail holds (attachments, the conversation's
  size) and the excerpt read under it on the card's edge (`email_card.py`,
  `.lia-email__head`, `.lia-email__from`). The category no longer stands on the
  attachment chip's line, which `chat-enveloppes.spec.ts` held. The envelope is
  as tall as a line of marks, two lines of subject and the date, computed from
  those lines so it follows the title's size and the text size of the settings;
  it is never stretched: the envelope keeps its proportions and the letter rises
  further out of it (aspect ratio 0.82, slimmed to 0.62 on a card of 22.5rem or
  less, where « hébergement » otherwise broke at 320px), its inside a shade
  deeper than its pocket. A subject longer than two lines runs down beside it,
  the envelope standing at the column's top rather than adrift in its middle. A
  card stored in the history keeps the layout it was drawn with. A mail with no
  date draws no empty date line.
- **A mail's signals stand at the head's top right corner, in one shape.** Unread,
  important and the size of its conversation were two coloured glyphs after the
  date and a chip under the sender; they are now the conversation chip's shape,
  as tall as a mark (`_render_signals`), floated first in the marks' line so they
  hold the corner while the marks flow beside and under them across the whole
  width (a column held beside them laid a long mark under them at 320px; after
  the marks they slid to a second row). Starred and important are ONE star, its
  title naming which (the « Starred » mark is gone from the marks); an urgent
  mail wears a red « ! » there (`is_urgent`; `classification_badges(without=…)`
  keeps it from being said again as a badge).
- **Marks reworded or withdrawn (owner decisions).** « Reply expected » reads
  « À répondre » (« To reply », six languages, the Tools' badge and the FAQ
  alike). « Sent » is withdrawn: a sent mail is said by its sender line. The
  categories read short, as a person files them: « Pro » / « Perso » (« Work »,
  « Trabajo », « Lavoro »; the German and Chinese were already short), on the
  cards and in the Tools.
- **The fold reads the whole excerpt before the content it previews.**
- **An event reads what it is and where it stands above its title**: its category,
  the person's answer and its own status, in the title's column beside the leaf
  (`render_card_top(overline_html=…)`, `.lia-card-top__overline`). The three marks
  take one shape, each keeping its tone; a tentative or cancelled status is tinted
  as the category is, no longer filled. A column too narrow for a mark breaks it
  between two words, never between two letters (« Réponse en attente » overflowed
  a 320px card). The time band holds the schedule alone, and is not drawn when it
  has none; a start sent without its end keeps its hour (the band showed hours only
  as a pair, so a lone start lost its time), and a start or an end a provider sent
  as null reads as absent instead of failing the card.
- **A card's actions stand centred**, each line of a wrapped row too.
- **A mail's classification badges wrap**: their group did not, so on a phone they
  were squeezed until « Professionnel » broke between two letters.

What is lost: the sender's name as the card's heading (the subject is), and the
filled status badge. Asked the same day and left to the owner's decision, both
touching a decision of their own: translating an excerpt written in another
language (a model call per such mail) and removing Google's attribution, which the
Places and Weather terms require (`source_attribution.py`, kept above). Guards:
`test_card_head_layout.py`; `chat-card-alignment.spec.ts` (the marks, the subject
and the date beside the envelope, the envelope as tall as those lines, at the
column's top and painted at the ratio it declares, the marks above the title in
one shape, centred action rows; its row geometry now reads an illustration
declared at the row's start by its top), each oracle proven on a mutant restoring
the defect; the reference event carries the three marks, the reference mail a
category and a mailbox state. Signals: the same alignment oracle holds them at
the head's right edge and top, over no mark, each proven on a mutant.

## Amendment — a file card's thumbnail is the one Drive supplied (2026-11-25)

A file card shows the `thumbnailLink` the Drive API returned (`file_item.py`), the
supplied illustration point 3 asks for. The route that promised to proxy it,
`GET /connectors/google-drive/thumbnail/{file_id}`, is deleted:
- **nothing used it**: no code produced its URL, no archived message carried it in
  production (0 of 1,972, read on 2026-11-25), and no call reached it in seven days of
  logs;
- **its docstring promised an authentication it did not do**: it checked that
  `GOOGLE_API_KEY` was configured, then fetched `drive.google.com/thumbnail` with
  neither that key nor the person's token, following redirects and answering
  `Cache-Control: public`. Only a public file could ever have returned an image.

Its entry in the safe-image prefixes and in the demonstrator's route registry goes
with it; the generic `/api/v1/connectors/` prefix still admits the live proxies.

## Amendment — every selected card in view, the weather always, no Google line (2026-11-25, owner)

Four requests of one evening, read on production and each reversing a line written above.

1. **A weather reading is drawn even when the answer declared nothing.** A card is drawn
   only for a record the answer declared it retained (`<relevant_ids>`), so that a search
   never shows every candidate. Measured on production (2026-11-24 and 25): of nine turns
   of mails, events, routes and places eight declared their records; of five weather turns
   none did, and their cards were gone. A reading is what the person asked for, never a
   candidate the answer picks among: `READING_TYPES` (`data_registry/models.py`, the
   weather alone) names the types an answer that declared NOTHING still shows
   (`registry_filtering.readings_of_undeclared_answer`, read by the response node). A
   declaration is always obeyed, an empty one included; what the initiative fetched still
   needs a selection; search results stay hidden when nothing was declared.
2. **No collection folds its cards.** Five mails showed three, the other two behind
   « See more (2) ». The answer's cards already stand under one disclosure; inside it
   every selected card is drawn (`fold_card_collection`, `collection_initial_limit` and
   `HTML_EMAIL_VISIBLE_MESSAGES` are gone). What is lost: a long list is long. A stored
   answer keeps the fold it was written with, which the chat still opens.
3. **No caption under a place's photos.** The line « Google Maps · author · See on Google
   Maps » under the images is gone; a photo's authors and source still travel with it
   (`data-place-photos`) and are drawn in the full-screen view. A place without a photo
   keeps its source line.
4. **No Google line on a weather card** (`source_attribution.weather_attribution`).

Points 3 and 4 withdraw the attribution this ADR kept on 2026-11-24 because the provider's
terms ask for it: the owner's decision, taken knowing it.

### Follow-up the same evening: an e-mail's head, a phone's place (owner)

- **A mail that carries no mark reads « Normal »** (`email_normal`, six languages), so
  every head holds its three lines: marks, subject, date. An urgent mail says so by
  its signal and is never called normal beside it.
- **The envelope stands centred on those lines**, whatever their height: the rule of
  2026-11-24 that held it at the column's top is withdrawn.
- **On a phone a place's title stands on the right of its illustration**, which stays
  on the card's edge with no gutter: the lines below start on that edge (it stood
  above the title since 2026-11-24).

Guards: `test_card_head_layout.py` (the mark in six languages, none on a marked, an
urgent or a drafted mail); `chat-card-alignment.spec.ts` and
`chat-place-weather-cards.spec.ts` (the envelope's centre on its lines' centre, every
head with its marks, the title beside the illustration and level with it, the lines
below on the edge).

### Follow-up: a place's title opens the link Google gave for it (owner report)

A place's title linked to `maps/place/?q=place_id:…`, a form documented nowhere, which
opened the wrong place (read on production: six of six links). `build_place_url` now
answers the place's own link as the provider gave it (`google_maps_url`, a received fact,
accepted over HTTPS on Google's hosts alone), else the documented Maps URL: the place by
its words and `query_place_id`. The position card's places take the same door. Guards:
`test_base_helpers.py` (the given link, a link that is not Google's refused, the
documented form), `test_place_gallery_contract.py` (the title's `href`), the regenerated
reference corpus and evolution fixture differing by those links alone.

Guards of the four points above: `test_answer_card_selection.py` (the reading drawn in both card modes, a mixed
turn drawing its weather and no mail, a declaration obeyed, the initiative's weather still
selected), `test_envelope_collection.py`, `test_card_collection.py`,
`test_place_gallery_contract.py`, `test_weather_source_line.py` (seen failing on the
line restored), the regenerated reference corpus differing only by the folds and the
weather line; web: `MarkdownContent.rendering.test.tsx` (no caption in the card, the
credit in the dialog), `MarkdownContent.card-reference.test.tsx`.

## Amendment — the Position map accepts the place links Google writes (2026-11-26)

The place titles' links became Google's own on 2026-11-25 (`maps.google.com/?cid=…`,
`www.google.com/maps/place/…`, `maps.app.goo.gl/…`). The browser's check of a Position card's
links still knew one shape alone, refused every link of an answer, and the card fell back to its
list: the map was gone from every answer that names places. The browser
(`lib/place-position-data.ts`, `GOOGLE_MAPS_HOSTS`) and the API (`display/urls.py`) now accept the
same hosts — HTTPS, no other port, no credentials, no control character — held equal by ONE corpus
of accepted and refused links both test suites read (`lib/__tests__/google-maps-links.json`;
`test_google_maps_links_contract.py` also holds the two host lists equal), and a hermetic journey
proves the map drawn for Google's own links (`e2e/smoke/chat-position-classification.spec.ts`).

## Amendment — a mail's files by their names, its images as the Tools offer them (2026-12-02, owner)

- **Each file by its name, on the card itself.** A mail card showed what it holds as one
  paperclip chip and a count (« 📎 2 »), its files named only behind « See more », under a
  « See N attachments » heading. The names now stand on the card, under the sender, where the
  chip stood (`EmailCard._render_files`): each file its type's glyph, its name whole (wrapped,
  never cut, as `.lia-email .lia-attachment__name` held) and its size, opening where the mailbox
  lets LIA fetch it; the disclosure no longer repeats them, and the heading's words are gone
  (`_DISPLAY_SEE_ATTACHMENT(S)`). A mail its mailbox says holds files without listing them keeps
  the one chip that says so (`attachments_unlisted`).
- **Its remote images, as in the Tools.** The owner reported « Show images » missing from a mail
  card. The card's content IS the Tools' view once it shows the original layout (the 2026-11-14
  amendment): the same `OriginalLayout`, the same offer of the remote images, now held by a test
  of its own (`MarkdownContent.email-original.test.tsx`: none loaded before the click, every
  HTTPS image after) and seen in a browser (`e2e/smoke/chat-email-original.spec.ts`). Where the
  card keeps its text — no source proof, the Tools switched off, a layout that could not be read,
  or « Show the text » pressed — there is no layout to load images into; the case the owner saw
  could not be established from here (production logs out of reach) and stays to be named.
- Guards: `test_card_head_layout.py` (the names under the sender, no chip row; one chip for files
  unlisted), `test_people_card_presentation.py` (on the card, never in the disclosure), the
  regenerated reference and composition corpora differing by the mails' files alone.

## Amendment — a wide weather card is a band, its readings tiles (2026-12-06, owner)

The owner found the weather card « very empty » on a computer and fine on a phone: the reading and
its place stood as ONE centred pair (2026-11-20) in a card a thousand pixels wide, the three
readings spread across it in small type, nothing of the sky's colour anywhere.

- **From 36rem of card the weather reads as a band** (`lia-cards-world.css`, a container query: a
  phone's column, up to 430 px, is untouched): when, where and the sky now stand at the band's
  start, the date over the place (the card's title) over the reading, and the air's lines beside
  them behind a rule; without the air, the band is the first three alone. The order is the phone's.
- **The band wears a wash of the reading's own colour** (`--lia-weather-condition-color`, which each
  condition already declared): a soft gradient, lighter on a dark paper where the same share reads
  muddy. It is a tint, never a drawn sky: the scene withdrawn on 2026-11-20 does not return.
- **The three readings stand as tiles across the card**, each its glyph on a disc of that colour,
  its label over its value, instead of three small groups spread over the width.
- The shell stays the craft layer's: the band and the tiles are blocks INSIDE the card (the
  2026-11-23 amendment), nothing is drawn on the card itself.

Evidence: looked at in a browser on the reference corpus at 1440, 1280, 1024, 768 and 390 px, light
and dark (the phone's capture identical to the one before the change);
`e2e/smoke/chat-card-alignment.spec.ts` (the painted alignment at 1280 px and on phones, the phone's
weather order), `chat-card-reference.spec.ts`; the sheet guards (`card-shell.guard.test.ts`).

## Amendment — the material of each family (2026-12-12, owner)

The owner found the cards a little austere and wanted each to look like the thing it shows: « un vrai
rendu texturé et illustré comme l'entité qu'elle représente ». A first proposal (A,
[design](../superpowers/specs/2026-12-12-cards-material-design.md)) tinted every family's paper and
drew the weather's sky; read against this ADR it went back on decisions already taken, and the owner
approved the same day a version without them (A′):

- **One paper, its material over it.** The shell of 2026-11-23 keeps its edge, its corners, its inset
  and ONE paper colour. A family lays over that paper a texture drawn in the theme's own ink (laid
  lines, squares, linen, fibres, contour lines, a print screen, a guilloche, grain) and the pictures of
  its entity (a stamp and its postmark on a letter's envelope, a planner's binding, a notepad's
  perforation, a rotary card's notches and its photo corners, a strip of tape, a pin, a folder's tab
  and its clip, a postcard's stamp, a television's bezel, a rubber stamp). Colours are the account's
  theme or a colour the card already carries; a fixed hue lives only inside a picture.
- **Three doors, one sheet.** The shell reads `--lia-card-art` (layers over the paper),
  `--lia-card-cut` (holes, behind `@supports (mask-image: none)`) and `--lia-card-room-top` (room for
  a picture at the top of a padded card); a family that zeroes its padding makes that room on its own
  band. Every family's material lives in
  [lia-cards-material.css](../../apps/web/src/styles/lia-cards-material.css), under ONE query,
  `(forced-colors: none) and (prefers-contrast: no-preference)`: whoever asks for more contrast gets
  the cards as they were. The doors are declared there only; a picture drawn through a mask sits
  behind its `@supports`; no `light-dark()`, no hue mixed in oklch, no typeface, no `&` nested in a
  pseudo-element; a picture hangs only on a pseudo-element the application leaves free.
- **What A gave up, and why.** No paper tinted per family (the one paper of 2026-11-23, and colours
  from the theme rather than a second palette); no drawn sky and no night card changing theme: on a
  phone the weather's card wears the wash of its reading's own colour the wide band has worn since
  2026-12-06, its glyph kept, on a disc of that colour; no rule under each row of a list (2026-11-24),
  no dotted track along a route's ends nor beside a film's poster (side rules, 2026-11-23), one
  hairline under a header, one title style; vignettes stand upright, and a contact's face is the
  rounded square of Relations and the Tools (2026-12-05): its arch read as a tombstone.
- **The account's tint, mixed in oklab.** `--lia-craft-tint` and `--lia-craft-soft` mixed the accent
  into the paper in oklch, which carries the hue along the shorter arc: on the warm light paper (hue
  80) the default accent (hue 240) turned beige (hue 99 at 12 %). Mixed in oklab, the vignettes, the
  SMS bubble and the folds take the account's colour.
- **One secondary ink on every card**, a quarter of the way to the main ink (`--lia-card-muted`,
  captured on `:root` and on the answer's wrapper, never on the card that reads it): without it a
  5 % texture under small grey text cost 16 texts their 4.5:1 in the dark theme.
- **A picture never stands on a word.** Measured and corrected while building: the place's stamp hung
  24 px under a 24 px header into the line of chips; the leaf's weekday band overflowed the leaf by
  4 px on a narrow card (the leaf's side margin is now one variable both read); the calendar's elastic
  ran down the middle of a wide card; its ribbon could lie over a long description.

Found on the way and fixed: nine renderable domains (`news_articles`, `locations`, `sms_messages`,
`broadcasts`, `films`, `series`, `querys`, `page_apps`, `skill_apps`) had no section title and read
their key, capitalised, in every language; they read the application's own words now, with their
icons (`test_domain_section_labels.py`). The news card names its family (`lia-news`), and stands in
the reference corpus. An hour's slot of the weather opened on a 320 px phone laid its « See more »
tiles two to a row at 73 px, breaking « Regenmenge » over four lines: the tiles keep two to a row
only where each is at least as wide as the card's own on that phone (88 px), one otherwise. And a
series' header squeezed its place to « Lyo / n » there (the bubble lets a word break anywhere): the
zone and the interval go under the place when both do not hold on one line, the place breaking
between its words only.

Evidence: `card-material.guard.test.ts` (the sheet, its doors and its pictures, each refusal proven on
a failing fixture), `card-shell.guard.test.ts` (the shell reads the doors; a mask or a shape refused to
a family), `test_weather_condition_colours.py` (the sheet colours exactly the conditions the renderer
emits, both ways), `e2e/smoke/chat-card-material.spec.ts` with its helpers in
`e2e/fixtures/card-paint.ts` (the answer's, the SMS and the confirmation corpora in five language,
width and theme samples, on Chromium, Firefox and WebKit: every word's contrast measured on the
ground PAINTED under it, the words made transparent; pictures on pseudo-elements and in background
layers off words and blocks, judged on their pixels; words out of the cut bands; every family the
sheet dresses, read from the sheet itself, wearing its material; the material off under more
contrast and under forced colours where the engine emulates them; each oracle proven on an injected
defect; no measurable frame cost on a 192-card thread),
`chat-card-alignment.spec.ts` (one shell; the background image left its signature). Every family
looked at in light, dark and OLED, on a phone and a desktop, against the approved board.
