# Deterministic HTML cards in assistant answers

## Account icon styles

Known `material-symbols-outlined` markers are rendered by the frontend's
`MarkdownIconSpan` / `MaterialSymbol` through the shared account icon facade.
This applies to archived cards as well as newly received ones, without rewriting
stored messages. Unknown historical names retain their existing font glyph,
with a multicolour palette in both colour styles and system colours in
forced-colours mode.
The HTML sanitizer is unchanged: message content never supplies SVG artwork,
and plain-text export still strips icon markers. See [icon styles](ICON_STYLES.md)
for preference persistence, artwork attribution and historical glyph handling.

## Native record navigation

Decision record: [ADR-376](../architecture/ADR-376-A-Card-Opens-Its-Record-In-The-Tools-On-A-Signed-Proof-Of-Its-Source.md).

Cards representing a record available in LIA's Tools open that record there:
email, event/calendar, contact, task, file/folder and Hue light. Their source titles,
file previews and source-detail actions share the typed, signed navigation contract
described in [WORKBENCH.md](WORKBENCH.md#opening-a-record-from-an-assistant-card).
The envelope is display-only metadata, preserved by registry serialization and
archived HTML, and revalidated against the current connected source on explicit
click. The resulting Tools page carries the same proof to its own family's requests;
the acquired provider client is checked again before each read or mutation. Fetch
and XHR use `X-LIA-Card-Source`; direct downloads, attachment downloads and contact
exports carry `card_source` in their URL. Contradictory header/query proofs are
refused. Rendering the navigation control fetches no provider record.

Historical cards without source proof, changed accounts, inactive/disconnected
connectors and failed requests never silently open a third-party site or guess a
current record with the same identifier. Their content stays readable, and an
attempted opening explains its limitation. When Tools is disabled or its availability
is unknown, source actions are removed and titles/previews remain noninteractive;
the API also enforces the capability. The proof constrains a source, grants no
permission and triggers no provider mutation. Contextual links, map activation,
meeting links, attachment previews and generated-file lifetime controls retain
their own contracts.

## Selected Google Places and advisory qualifications

Answers with selected native Google Places start with one Position card in every
display mode, including HTML and Markdown. It precedes native place cards and
model-authored place descriptions. It uses only received finite coordinates, retains coincident distinct
places, fits antimeridian bounds and keeps links for unlocated places. The wire
is bounded and the complete fallback list remains reachable when it overflows.
A place's link is Google's own (`maps.google.com/?cid=…`, `www.google.com/maps/…`,
`maps.app.goo.gl/…`, since the 2026-11-25 amendment of ADR-332): the browser and the API
accept the same Maps hosts, held equal by one corpus both read
(`apps/web/src/lib/__tests__/google-maps-links.json`), so a link a card shows never sends the
Position map back to its list (2026-11-26).
No geocoding, GPS or extra Places request fills missing coordinates. No new
registry entity or model prompt block is created. The browser shares the route
SDK/admission/report lifecycle and makes no Maps request before the card has
been looked at: its map comes by itself once the card stays on screen, the cost
written beside it (ADR-352, amendment of 2026-11-23). Advanced markers require `GOOGLE_MAPS_MAP_ID`, with a
production map ID rather than the demonstration ID. Local development can use
Google's documented `DEMO_MAP_ID`; it remains rejected in production. An unavailable
map shows a compact explanation and source links, without reserving a blank canvas.
Initial map color scheme
follows the app theme; changing theme does not reconstruct a paid map. Missing
configuration or SDK/network failure preserves the source list. Configuration
does not itself establish that a real Cloud key/restriction/map ID is valid.
Markers use the [quarterly SDK's DOM `gmp-click` contract](https://developers.google.com/maps/documentation/javascript/reference/3.65/advanced-markers)
and abort their listeners on cleanup. Compact coloured list badges and native
`PinElement.glyphText` pins share each place's original one-based number. Unlocated
places keep their number and link, leaving gaps in the map's numbering rather than
shifting the correspondence. Pin colours follow the application's theme without
replacing the markers. The [map color scheme is initialization-only](https://developers.google.com/maps/documentation/javascript/reference/map#MapOptions.colorScheme),
so theme changes never silently construct another paid map.

The map stage holds its place while the map is coming, so the card does not
grow under the reader. Where the card's own load was refused the stage stays
collapsed, leaving the source list and the cost-disclosed activation control
visible. Selecting a located place then opens
one React-rendered place presentation for the existing map. The bounded versioned
projection carries only already acquired address, rating, review count, phone,
website and weekday opening hours; old projections without these facts still work.
Missing facts stay absent and opening the window makes no extra Places request.
Phone formatting runs on sanitized text nodes, preserving the original dialable
number and every URL or opaque widget attribute.

An explicit selection computes its route through the authenticated
`POST /connectors/google-maps/place-route` endpoint. The browser reads a position
only when the application opt-in and an already granted browser permission both
allow it, without prompting. The server reuses the implicit-location cascade:
browser position, fresh opted-in last-known position, then home. A last-known
origin is identified with its capture time in the account timezone. The existing
Routes client supplies the geometry, and the window shows distance and duration
while one removable polyline displays the route. The selected-place policy in
[place_route_service.py](../../apps/api/src/domains/connectors/place_route_service.py)
chooses walking or driving and corrects a walking result beyond its distance
boundary once. The first paid result is durably recorded before the correction's
spend and pricing checks; both requests keep their actual SKU. Other route tools
retain their existing defaults. The endpoint applies platform and user spend
gates and persists its own Google API usage through cancellation.
No origin or a calculation failure leaves the place information available with
an explicit retry control. Superseded selections are cancelled and late replies
ignored; a bounded account-local cache avoids repeating a recently computed
origin/destination pair. Refresh deliberately bypasses that cache. Neither the
home address nor route results are added to archived place HTML.
The place presentation puts identity and route metrics before contact actions and
opening hours. On desktop, the wider anchored window uses the SDK's
[native header content](https://developers.google.com/maps/documentation/javascript/reference/info-window#InfoWindowOptions.headerContent)
for its React-rendered title alongside the native close control; only its body
scrolls. On a phone, the shared application dialog presents the same facts in a
wide panel at the bottom of the viewport, with a fixed close control and one
scrollable body, including the title so long names and enlarged text cannot
consume all available reading space. It respects the safe area, focuses the title on arrival
and returns focus on dismissal. Moving between the two layouts changes the
presentation without constructing another paid map or requesting another route.
The details themselves keep their natural height, with no nested scroll region.

Email/appointment cards display the same accepted native advisory labels used
by the assistant. Unknown labels stay absent; phishing has stable red ground
contrast and a finite outside halo respecting reduced motion and archive replay.
See [the qualification contract and configuration status](EMAIL_EVENT_CLASSIFICATION.md).

The assistant renders received data as domain cards in the HTML-card and rich-HTML-with-cards display modes. The shared presentation makes the first useful facts easy to scan and keeps complete supplied detail reachable through native disclosures. Existing action approvals, source ownership and provider capabilities remain authoritative.

This guide describes the current chat contract; the decisions behind it are recorded in [ADR-332](../architecture/ADR-332-Deterministic-Cards-Received-Facts-And-Message-Owned-Actions.md). [CARD_SYSTEM.md](CARD_SYSTEM.md) also documents the general React cards and historical CSS vocabulary.

## Architecture and extension points

The response path is tool output → typed registry → selected card payload → deterministic renderer → persisted assistant answer → SSE → Markdown sanitizer → small React enhancements. The same archived answer uses the same sanitizer and enhancement layer when opened again.

| Responsibility | Authority |
|---|---|
| Registry types, metadata and JSON persistence | [data_registry/models.py](../../apps/api/src/domains/agents/data_registry/models.py) |
| Restoring display-only fields for a card | [card_payload.py](../../apps/api/src/domains/agents/data_registry/card_payload.py) |
| Domain aliases and renderer coverage | [component_registry.py](../../apps/api/src/domains/agents/display/component_registry.py) |
| Shared collection disclosures | [card_collection.py](../../apps/api/src/domains/agents/display/card_collection.py) |
| Safe titles, full text and known Yes/No facts | [card_content.py](../../apps/api/src/domains/agents/display/components/card_content.py) |
| Presence-aware measurements | [values.py](../../apps/api/src/domains/agents/display/values.py) |
| HTML and URL escaping | [escaping.py](../../apps/api/src/domains/agents/display/escaping.py), [urls.py](../../apps/api/src/domains/agents/display/urls.py) |
| Shared appearance, motion and touch targets | [lia-cards.css](../../apps/web/src/styles/lia-cards.css) |
| Chat markup allowlist | [markdown-sanitize-schema.ts](../../apps/web/src/lib/markdown-sanitize-schema.ts) |
| Frontend enhancement entry point | [MarkdownContent.tsx](../../apps/web/src/components/chat/MarkdownContent.tsx) |

Cards inherit the account's palette and the application's light, dark or OLED appearance. The shared craft layer derives paper, ink, border and accent tokens from the existing theme; it declares the one size of a card's title, and every text keeps the font and the text size of the person's settings. Domain states keep their semantic meaning. Native details retain keyboard operation and readable fallback content without JavaScript. Labels use the shared locale separator, including French no-break spacing and Chinese full-width punctuation. The theme authorities remain [color-themes.ts](../../apps/web/src/lib/color-themes.ts), [theme-mode.ts](../../apps/web/src/lib/theme-mode.ts) and [globals.css](../../apps/web/src/styles/globals.css), not a second palette catalogue in the cards.

**The answer's cards fold under one « Show details » disclosure** (closed by default). The response node appends the card block after the model's words, and the message is stored that way, so the fold is decided in the chat bubble and applies to a reloaded history too: [trailing-cards.ts](../../apps/web/src/lib/trailing-cards.ts) recognises a tail made only of the renderer's top-level roots (`lia-card-binding`, `lia-multi-domain`, `lia-correlated`, `lia-nested-list`, `lia-empty`, `lia-response-wrapper` and its separator, `lia-card-collection`), and [AssistantMessageBody.tsx](../../apps/web/src/components/chat/AssistantMessageBody.tsx) renders the words, then the cards inside the shared `Disclosure`. The split is conservative: an answer of cards alone, a HITL draft card (`lia-draft`, `lia-draft-result`), an interactive widget after the cards or any tail it cannot balance renders unchanged; widgets placed before the cards stay outside the fold, and a history-search match inside the cards opens it.

The entire outer disclosure uses the application's standard `muted` background, including its header and the area behind the cards. Inner detail triggers use `muted` and the standard `accent` hover background. On a wide weather card (36rem and more) the reading is a band: the date, the place and the sky now at its start, the air beside them behind a rule, on a soft wash of the condition's own colour (`--lia-weather-condition-color`, lighter on a dark paper), the three readings as tiles across the card under it (2026-12-06). On narrow weather cards, the date comes first with the location centered below it, then the temperature and condition, the readings, then the air. Since 2026-12-12 a narrow card wears the same wash at its top, and the condition's glyph stands on a disc of its colour (the material of each family, below). Weather readings use borderless icon/text groups with sentence-case labels; narrow cards lay them as tight label/value lines. These surfaces follow the selected palette and light, dark or OLED mode; the weather band's wash is the one colour mixed in, the condition's own.

When adding a domain, register its aliases once, use the shared title/text/detail primitives and test the actual producer through registry JSON serialization. Do not add a generic dump of provider transport objects to a domain card. Rich optional fields belong in a cohesive details helper; the recurring canonical context remains intentional.

### Enveloppes compositions and collection density

Enveloppes changes the reading composition by family while retaining the deterministic renderers, sanitizer, archived message and existing React enhancements. The styles are imported after the shared card rules in [globals.css](../../apps/web/src/styles/globals.css):

| Stylesheet | Responsibility |
|---|---|
| [lia-cards-craft.css](../../apps/web/src/styles/lia-cards-craft.css) | Shared material, the ONE shell every card wears (below), application-derived colors and native disclosure treatment |
| [lia-cards-people.css](../../apps/web/src/styles/lia-cards-people.css) | Email envelopes, contact directories, event invitations, calendar resources, task/checklist, reminder, SMS and ticket compositions |
| [lia-cards-world.css](../../apps/web/src/styles/lia-cards-world.css) | Place sheets, journey presentation and condition-led weather, preserving their specialized media and controls |
| [lia-cards-knowledge.css](../../apps/web/src/styles/lia-cards-knowledge.css) | File records beside their thumbnail, article reading spreads, searches under their provenance, web research with a source margin, MCP receipts, known-state lamp illustration, generated-document previews and the distinct proposal/result compositions |
| [lia-cards-location.css](../../apps/web/src/styles/lia-cards-location.css) | Postal-style location identity, supplied map/Street View media and the optional interactive address map |
| [lia-cards-media.css](../../apps/web/src/styles/lia-cards-media.css) | A broadcast of the TV guide beside the guide's still, and a film beside its TMDB poster, each naming its publisher (the Media section, 2026-11-27) |
| [lia-cards-material.css](../../apps/web/src/styles/lia-cards-material.css) | The material of each family: the texture and the pictures it lays over the one paper, through the shell's doors, taken off whole for forced colours and more contrast (below) |
| [lia-cards-motion.css](../../apps/web/src/styles/lia-cards-motion.css) | The cards' motion, declared once: an arrival, a vignette that settles, a fold that fades in (below) |

The phone uses the same HTML and React components. Container queries recompose the content at the card's available width; there is no separate native presentation or mobile data model. Useful facts and actual supplied media stay available as the layout changes. Full received text and secondary fields may remain inside named native disclosures; a folder or illustration never substitutes for an available image, map module or format-specific document preview. The generated-document surface keeps its owner/expiry checks and existing open, download, share, retry and lightbox controls.

Qualifiers follow the fact they describe. Contact type badges share the value's
wrapping text flow, including older archived markup at enlarged text sizes;
they are not aligned to the opposite edge of the card. Email tags and attachment
indicators share one compact metadata row when space permits.

Email subjects and attachment names wrap completely on narrow screens. Only the
overview excerpt stays visually compact: its full text is available in the message
disclosure whenever the complete formatted body does not already contain it.

A collection draws every selected card in view: no « See more (n) » fold stands inside the answer-level fold described above (owner request 2026-11-25, ADR-332). The [collection renderer](../../apps/api/src/domains/agents/display/card_collection.py) joins the cards; an answer stored before that date keeps the `lia-card-collection` fold it was written with, which the chat still opens without another provider or model request.

The invitation's initial participant list is governed by `HTML_EVENT_VISIBLE_PARTICIPANTS` in the same [constants module](../../apps/api/src/core/constants.py). [event_presentation.py](../../apps/api/src/domains/agents/display/components/event_presentation.py) keeps each supplied identity/email and known response, with an exact local remainder disclosure. A missing or pending RSVP is not acceptance. Calendar event status and the reader's own response remain separate facts. A lamp's decorative scene likewise distinguishes explicit on/off from unknown; the existing brightness meter remains read-only, including a zero reading.

HITL proposals and execution results receive distinct visual treatment from the same [CardSpec and ResultSpec descriptions](../../apps/api/src/domains/agents/drafts/card_spec.py), drawn by [card_html.py](../../apps/api/src/domains/agents/drafts/card_html.py). Their confirmation sequence, targets, actions and plain-channel form are unchanged. MCP retains its initially closed result disclosure and application-authored identity above it; an explicit display-limit notice stays visible outside the fold. A receipt is a presentation of received data, not evidence that an action succeeded.

### One shell for every card (2026-11-23)

Every card wears the same shell: one line on its four sides, the same corners
(`--lia-craft-radius`), the same paper, no shadow, and the same inset
(`--lia-craft-pad`): in every family the content starts and ends at the same
distance from the card's edge. It is declared once, in
[lia-cards-craft.css](../../apps/web/src/styles/lia-cards-craft.css), for the cards of
the current markup and for the two confirmation cards; the collection frame and the
generated-file tiles read the same corner token. Before this, measured on the
reference corpus, 21 families carried 12 sets of corners and 11 of them a thick side
(ADR-332, amendment of 2026-11-23).

A family sheet composes what is INSIDE the card and stops at its edge:

- it declares no border, corner, ground, shadow or padding on a card, and hangs no
  pseudo-element on the card itself; a family that lays bands against the edge may
  only zero the padding, and gives each band the shell's inset;
- what it lays against the edge (a photo, a cover, a tinted band) needs no corners of
  its own: the shell clips its content, so a focusable element standing flush with the
  edge draws its ring inside (the address card's map link);
- a state is a chip, never a coloured side; a status NOTICE inside a card (a weather
  alert, a limit notice) keeps its coloured edge;
- a block of content carries no decorative side rule, a description block included:
  `render_desc_block` writes one class and its former `with_border` option is gone.
  Stored cards that carry the retired `lia-desc-block--no-border` class read the same.

[card-shell.guard.test.ts](../../apps/web/src/styles/__tests__/card-shell.guard.test.ts)
refuses a family sheet that declares the shell; it knows the families from the
reference corpus, so a new family is held to the rule as soon as its reference case
exists. [chat-card-alignment.spec.ts](../../apps/web/e2e/smoke/chat-card-alignment.spec.ts)
measures, on the painted cards of every family, one shell signature, one inset and no
side rule on a description.

Three light touches come with the shell. A task's steps done are a slim bar in the
account's colour (the browser's own gauge was green whatever the theme), keeping the
`progress` element, its role and its values. A title that wraps is balanced. A header's
rule is one solid hairline; the dashed rule stays the mark of a receipt (an MCP result,
a confirmation).

A card reads in the font of the person's settings (owner rule 2026-11-24, ADR-332
amendment): no card sheet declares a typeface, the display serif of the first
Enveloppes sheets is gone, and hierarchy is size, weight, case and space. The two
exceptions are named in `card-shell.guard.test.ts` (the person's font put back inside
Google's map window; Google's attribution). The same rule holds a composed answer
(`response-craft.guard.test.ts`).

### The material of each family (2026-12-12)

Every card keeps the one shell and its ONE paper, and lays over that paper the material of the thing
it shows: a texture drawn in the theme's own ink and the pictures of its entity (owner request,
ADR-332 amendment of 2026-12-12). Colours are the account's theme or a colour the card already
carries; a fixed hue lives only inside a picture.

| Family | It looks like | Texture | Pictures |
|---|---|---|---|
| Mail | a letter that came by post | laid lines, grain | a perforated stamp and its postmark on the envelope |
| SMS | a message on a phone's screen | the screen's glow in the accent's tint | the bubble and its tail, in the account's colour |
| Appointment | a planner's page | grain | a spiral binding through holes cut in the page; the leaf's weekday on the accent |
| Calendar | a notebook's cloth cover | woven cloth over the cover's colour | an elastic down the right-hand block, a ribbon under it |
| Contact | a rotary file's card | linen, grain | two notches cut at its foot; the face an identity photo (white edge, four photo corners) |
| Task | a page of a squared notepad | squares in the accent | a micro-perforation cut along the top |
| Reminder | a note on the paper | grain, its foot curling | a strip of amber tape |
| Ticket | an index card | grain | a pin |
| Weather | the reading's own colour | on a phone, a wash of the condition's colour at the top (the wide band keeps its own) | the condition's glyph on a disc of that colour |
| Route | an unfolded road map | contour lines, two folds | — |
| Place | a postcard | grain | a stamp holding a small landscape, a round postmark |
| Address | an envelope | fibres, grain | the place's name in an envelope's window |
| Lights | a corner of a room | a wall in the half-light | a cone of warm light, only for a lamp declared on |
| File | a folder | fibres | the labels on the folder's tab, a paper clip |
| Article, search | an encyclopedia's page, a research notebook | grain; dots | a drop cap on the reading's first paragraph |
| News | a newspaper clipping | a print screen, coarse grain | the dateline in spaced capitals |
| MCP receipt | a till receipt | — | a barcode at its foot |
| Programme | a glossy guide's page | a soft sheen, grain | the still, whole, in a television's bezel on its stand |
| Film | a cinema ticket | a guilloche, grain | — |
| Confirmation | a form before its stamp | the sheet squared in the accent | a rubber stamp in the account's colour |

How it is built, in [lia-cards-material.css](../../apps/web/src/styles/lia-cards-material.css) alone:

- the shell reads three doors: `--lia-card-art` (layers over the paper), `--lia-card-cut` (holes,
  behind `@supports (mask-image: none)`) and `--lia-card-room-top` (room for a picture at the top of
  a padded card; a family that zeroes its padding makes room on its own band);
- the whole sheet sits under `(forced-colors: none) and (prefers-contrast: no-preference)`: forced
  colours and a request for more contrast give back the cards as they were;
- a picture hangs on a pseudo-element the application leaves free (never on the card itself), stays
  off every word and every other block, and a hole falls in the band a card keeps free of text;
- every card reads one secondary ink, a quarter of the way to the main ink (`--lia-card-muted`),
  so a texture never costs a small text its contrast; the accent's tints are mixed in oklab;
- pictures are files under `apps/web/public/cards/v1/`, still and self-contained;
- no `light-dark()`, no hue mixed in oklch, no typeface, no `&` nested in a pseudo-element.

[card-material.guard.test.ts](../../apps/web/src/styles/__tests__/card-material.guard.test.ts) holds
the sheet and its pictures, [card-shell.guard.test.ts](../../apps/web/src/styles/__tests__/card-shell.guard.test.ts)
the doors, and [chat-card-material.spec.ts](../../apps/web/e2e/smoke/chat-card-material.spec.ts) the
painted result: contrast, pictures off the words, cuts, the material taken off, every family the
sheet dresses wearing it (read from the sheet, no list). Its measuring helpers live in
[card-paint.ts](../../apps/web/e2e/fixtures/card-paint.ts), as `organ-paint.ts` holds the
companion's.

### One title size, and a phone reads every card from its edge (2026-11-24)

A card's title has ONE size, declared once in
[lia-cards-craft.css](../../apps/web/src/styles/lia-cards-craft.css)
(`--lia-craft-title-size`, weight 600): 20px, one step smaller (18px) on a card of
27.5rem or less, both following the text size of the settings. It sizes a card's own
title, a reminder's words (read at a medium weight: they are often a sentence) and a
weather card's place. A sender's name, on a mail or an SMS, is not a headline: the
message is. Before the rule the families wrote 14 to 40px titles
(ADR-332, amendment of 2026-11-24).

On a phone every card reads from its content edge:

- a mail opens on its envelope with, beside it, its marks (category, labels,
  states), its subject (the card's title, room for two lines) and when it came,
  the envelope as tall as those lines and never stretched; the sender, its
  address, what the mail holds and the excerpt start on the card's edge below it,
  on a desktop too;
- a place card's illustration stands on the card's edge, its title on its right (2026-11-25; above it since 2026-11-24), the lines below back on that edge (a wide card keeps its gutter);
- an event's date stays a leaf, its month, day and year one above the other, its
  column as wide as its month at any text size;
- a weather card reads when, where, the sky now, its readings in tight lines, then
  the air;
- the action buttons stand centred under the card (at every width), their words
  one step smaller, each keeping its 44px target: an e-mail's row stands on one
  line from 390px, and a row too long for the line wraps rather than cut a label.

A heading of a LIA component keeps its class in the chat's Markdown, as its paragraphs
do ([MarkdownContent.tsx](../../apps/web/src/components/chat/MarkdownContent.tsx));
the address card's title had been read as a chat heading.
[card-shell.guard.test.ts](../../apps/web/src/styles/__tests__/card-shell.guard.test.ts)
refuses a title size declared by a family sheet;
[chat-card-alignment.spec.ts](../../apps/web/e2e/smoke/chat-card-alignment.spec.ts)
measures the painted result in every family and language sample.

Order and lines, the same day: folds that follow one another join into ONE list
(one frame, a hairline between two, rows on the card's paper); an event names its
folds for what they hold (« More participants », « Details ») and drops the calendar
vignette its date leaf repeats; a task's steps and a phone's participants are parted
by space, not by rules; an open forecast slot no longer repeats its date. A
confirmation card wears its draft type's icon (declared in `drafts/display.py`,
ADR-289 amendment) and the one title size, and an SMS's sender reads as an
e-mail's. The action buttons' icons follow the person's icon style.

One fact in one place, the same day: an event's tear-off leaf is its whole date
(weekday, day, month, year, read by a screen reader too) and no chip repeats it; a
route names its destination in its title alone, each end saying its clock beside its
label; a confirmation card lists no row repeating its title; an e-mail's excerpt is
read whole once, on the card or, when cut there, in its fold; an address card shows
no postal-code or country chip its address line already holds; an open forecast
slot's header keeps its time. Measured cases and guards: ADR-332, amendment of
2026-11-24.

What a card says first, the same day: an e-mail reads, beside its envelope, what
it is and where it stands (category, labels, a draft, a mailbox state, the answer
received), then its subject, its title, then its date; the envelope is as tall as
those lines, computed from them, and keeps its proportions, the letter rising
further out of it (the envelope stands centred on those lines whatever their
height, and a mail that carries no mark reads « Normal », 2026-11-25; a
card stored before keeps its layout); its signals (unread, one star for starred
or important, a red « ! » when urgent, the conversation's size) stand at the
head's top right corner in the conversation chip's shape; « Reply expected »
reads « To reply », the categories « Pro » / « Perso », a « Sent » mark is no
longer drawn; its fold reads the whole excerpt before the content. An event reads its category, the person's answer and
its status above its title, beside its leaf, in one mark shape
(`render_card_top(overline_html=…)`); its time band holds the schedule alone. A
card's actions stand centred; a mail's classification badges wrap rather than
break a word.

### Card motion (2026-11-23)

A card arrives once, its folds answer the hand, and at rest nothing runs.
[lia-cards-motion.css](../../apps/web/src/styles/lia-cards-motion.css) is the only
sheet that animates a card:

| Gesture | When | What moves |
|---|---|---|
| A card rises into place, the next a beat later: at most the first six of a list, none of a collection's folded rest | When the card is mounted: a live answer, an opened « Show details », a loaded page | Opacity and translate, the slow duration |
| Its vignette settles (the envelope, the date sheet, the bookmark, the sky) | A moment after its card | Opacity and scale, the slow duration |
| What a fold reveals fades in (« See more », a route step, a forecast slot, the rest of a collection) | When the person opens it | Opacity alone, the normal duration |

The rules that keep it cheap are the sheet's own: opacity, translate and scale only (no
layout and no paint per frame), the product's one easing curve at its three durations
(`--lia-transition-*`), every animation ends, and a keyframe names a start only, so the
end is the element as it stands. A reader who asks for less motion gets the finished
cards at once. A fold fades with opacity alone because a map, a mail's frame or a
gallery measures itself as it opens. Cards still do not react to hover. An animated
card is a layer the browser draws, which is why a list animates its first six and no
more: the measured cost of an arrival is in ADR-332 (amendment of 2026-11-23).
[chat-card-motion.spec.ts](../../apps/web/e2e/smoke/chat-card-motion.spec.ts) holds
it: three keyframes and their properties, one arrival per card, no replay when a fold
opens, no animation alive once the cards have landed, none at all under reduced motion.

### A card uses the width it is given (2026-11-18)

A place photo keeps its frame's ratio at every width. A height ceiling under a full
width had turned a wide card's 16:9 into a 4.5:1 strip that kept a third of a 4:3
photo. From a 42rem card the photo stands BESIDE the sheet, in the 4:3 frame most
place photos are taken in, and first in reading order. Its column (19.5rem to 24rem)
always holds five carousel dots between their arrows. A narrower card keeps the
photo above, in 16:9 ([lia-cards-world.css](../../apps/web/src/styles/lia-cards-world.css)).
The sheet's title illustration hangs in a gutter of its own, so the title and every
line below it start on one edge; on a phone's card it stands on the card's content
edge with the title on its right, and every line below starts on that edge (2026-11-25).

A current weather reading and its place stand side by side as one centered pair,
each as wide as its words, on a card of middle width; from 36rem they open into the
band described above (2026-12-06), the icon beside the temperature and condition,
the readings as tiles under it. No drawn sky repeats the condition the card writes:
the band's wash is a tint of the condition's colour, never a scene. On phones, the card
reads from top to bottom: the date, the centered place, the reading, its readings in
tight lines, then the air (2026-11-24).
For an implicit GPS location with no address, the weather tools reuse the shared
cached city resolver already used by the dashboard. A known address is preserved;
an unavailable city remains absent rather than invented. Existing archived cards
retain the data they received when generated.
[chat-place-weather-cards.spec.ts](../../apps/web/e2e/smoke/chat-place-weather-cards.spec.ts)
measures both on the renderer's own HTML (`place_weather_corpus.json`, pinned by
`test_place_weather_corpus.py`).

A weather card's « See more » readings are a grid of TILES, a description list
(`dl`, each tile a name and its value) laid out two per row on a phone where two
tiles keep the width the card already draws on the narrowest phone (one per row
in an hour's slot opened on it, or with a large text: 2026-12-12), and as many
as the card holds from 30rem
([weather_details.py](../../apps/api/src/domains/agents/display/components/weather_details.py)).
A tile exists only for a value the provider supplied; the UV index states its band
(`weather_bands.py`, card labels in the six languages). The authorities' official
alerts open the card, or a series once at its head
([weather_alerts_banner.py](../../apps/api/src/domains/agents/display/components/weather_alerts_banner.py)):
the level named in words and drawn in its ink (`--lia-alert-*`), the period on the
reader's clock from the display's one clock (`base.display_now`), the source a link
only when it is a web address. An alert whose end has passed is not shown; a read
that failed is said; « no alert » is silence. The level reaches the stylesheet as a
class modifier, because the chat's sanitizer strips a list item's `data-*`.
[chat-weather-details.spec.ts](../../apps/web/e2e/smoke/chat-weather-details.spec.ts)
measures it on `weather_details_corpus.json` (pinned by
`test_weather_details_corpus.py`).

## Data fidelity and interaction policy

A missing measurement, zero and false are different states. A renderer does not infer an unavailable fact from absence, fabricate a default time, collapse zero costs, or use a technical provider identifier as a human name. External text is escaped; third-party HTML is read as text. Complete received prose remains accessible behind the same disclosure affordance rather than silently truncated.

| Domain | Presentation and useful detail |
|---|---|
| Email | Complete body, parties, attachments, known mailbox states and native source navigation; authorized reply/forward/deletion composition where the source account can be verified; in the web chat, the body opens in its original layout as the Tools show it (below) |
| Contacts | Received names and pronunciation, every organization with supplied civil employment dates/current state, phones, addresses, birthdays, notes and source links |
| Calendars/events | Visible calendar alias and original name, access including restricted private details, received owner/location/notification preferences, known selection/hidden states, reminder methods, source-aware clocks, civil all-day dates, attendees, every supported conference join point and recurrence facts |
| Tasks/reminders | Full notes, received subtasks and completion, explicit provider state, stored reminder recurrence and owner's source timezone |
| Files | Full description, owners, permission roles/identities, supplied availability/sharing/version/download facts and supplied thumbnail previews |
| Places | Received photos (their authors and source credited in the full-screen view, no caption under the images), keyboard/touch gallery and fullscreen, full reviews, service flags, opening periods and source timezone |
| Routes | Departure and arrival clocks, whole journey, legs, steps, transit stop clocks and supplied alternatives, tolls/waypoints and complete Maps destinations; rejected malformed steps do not inflate displayed counts |
| Weather | Received forecast slots, comparison controls, finite measurements, source condition icons and source time; no provider line (owner request 2026-11-25) |
| Research | Complete received extracts, article sections/categories, sources and citation ordinals tied to their original valid destinations |
| Hue | Read-only state and brightness meter, valid supplied color temperature/device range and exact CIE coordinates |
| Tickets | Shared status/priority/assignment/category summary (the category by its name, never a colour of its own); full reads retain description, steps, comments and known run outcome/cost/token usage |
| MCP | Bounded public JSON snapshots, application-authored server identity/public origin and invoked method, binary metadata and explicit redaction/limit indicators |

This is a policy for **received** information, not a promise that every list endpoint requests every provider field. Provider masks and detail operations keep their established scope. Internal credentials, raw binary bodies, private orchestration fields and unsupported technical records are deliberately excluded. No new light command, ticket action, provider fetch or model call is caused by opening a disclosure, with one exception: a mail's original layout (below). Google conference identifiers and signatures do not serve as join information; only the supplied public entry points and their access codes do.

Microsoft native recurrence patterns remain native facts instead of a lossy invented RRULE. The [source recurrence renderer](../../apps/api/src/domains/agents/display/components/source_recurrence.py) uses the shared recurrence vocabulary when a faithful description is supported and a bounded source view otherwise. Source clocks pass through [time_parsing.py](../../apps/api/src/core/time_parsing.py); explicit offsets are authoritative and ambiguous/unknown zones are not silently interpreted as UTC. An all-day provider date remains a civil date even when the registry adds a clock alias for cross-domain binding.

### A mail in its original layout (2026-11-14)

The mail card carries the message's text inside a marker naming it
(`<div class="lia-email-original" data-message-id="…">`, written by
[EmailCard._original_layout](../../apps/api/src/domains/agents/display/components/email_card.py)).
Every surface that cannot open the layout reads that text. In the web chat,
[markdown-email-original.tsx](../../apps/web/src/components/chat/markdown-email-original.tsx)
watches the marker; once the card's details are seen, and only when the Tools are
offered (`workbenchAvailable`, read where the reader is mounted) and the card carries a
signed source of the email family (`useCardReadSource('email')`), it reads
`GET /workbench/mail/message/html` and the images the layout names under that source
(`X-LIA-Card-Source`), and draws the Tools' own view,
[OriginalLayout](../../apps/web/src/components/workbench/mail/OriginalLayout.tsx), in a
frame sized for a card: sandboxed, remote images on a click, dark theme turned down, the
text a click away. The text stays while the layout is on its way, where there is none,
and where it could not be read (`workbench.mail.html_failed` says so). A card with no
source proof, or with the Tools switched off, stays text and asks nothing. Nothing of the
sender's markup enters the page or the message's record (ADR-332 amendment 2026-11-14).

### Document previews

Drive cards display an actually supplied thumbnail for every supported file family, with the existing image proxy/authentication path and a link to the source. A missing thumbnail does not cause another provider query.

Weather visuals follow the provider's stable condition and day/night code through
[weather_card.py](../../apps/api/src/domains/agents/display/components/weather_card.py).
Canonical wind/squall and tornado conditions take precedence where an upstream
code shares the fog family. Localized descriptions are a legacy fallback; unknown
conditions keep a neutral default rather than inventing a sunny reading. This
applies to current and individual forecast readings without changing their facts.

Supplied air quality and pollen appear in the main weather reading below its place
and date, without opening **See more**. The same block keeps provider categories,
index names and every supplied pollen type intact; missing enrichment adds no empty
row. Slot-specific readings stay attached to their own slot. Other extended weather
measurements remain available in the disclosure.

Generated documents use a small read-only preview through the attachment owner/status/expiry checks. PDF previews contain the first page and can expand in the shared keyboard-accessible lightbox. CSV shows a bounded table excerpt and Excel the opening rows of its first sheet; text and Markdown show literal source text; Word shows opening paragraphs and PowerPoint its cover slide. Excerpts are explicitly named as such, and the original opening/download actions remain available. Preview errors never remove those actions.

The preview service reads only known generated formats, confines disk paths to the storage root, limits source/output/XML/archive sizes, caps parser concurrency and applies the existing per-user HTTP limiter. Text reads begin near the viewport and abort on unmount or timeout. Office XML uses the existing protected parser without evaluating formulas or external entities. MuPDF runs in a separate process with a hard timeout and resource bounds because [PyMuPDF does not support threaded use](https://pymupdf.readthedocs.io/en/latest/recipes-multiprocessing.html). Preview responses are private and not cached; preview bytes never enter model history, registries or prompts. No model or paid provider call is introduced.

Preview reads follow the original document's access even when uploads are disabled, including the demonstrator. They do not enable uploads or document generation. Credentialed text reads use the shared API client and its error/cancellation rules; only the truncation boolean is exposed across origins. A late thumbnail failure keeps an open PDF lightbox and preserves focus on its retry control when the reader closes it.

### Interactive address map on a LOCATION card

A LOCATION card can enhance its existing static map with one interactive marker for its received address. It remains distinct from the aggregate Position card for selected Places: it creates no PLACE registry record and offers no route computation. [location_map.py](../../apps/api/src/domains/agents/display/components/location_map.py) writes a bounded typed display projection only for finite, in-range coordinates, including valid zero coordinates. Missing or malformed coordinates retain the existing static/text fallback; neither geocoding nor a new location read fills them.

The browser validates that projection again in [location-map-data.ts](../../apps/web/src/lib/location-map-data.ts). [markdown-location-map.tsx](../../apps/web/src/components/chat/markdown-location-map.tsx) preserves the static fallback, shows the estimated cost, and loads the interactive map once the card is looked at; an explicit control stands only where that load was refused. It uses [usePaidMap](../../apps/web/src/hooks/usePaidMap.ts) and the existing [Google place-map controller](../../apps/web/src/lib/google-place-map.ts) for authenticated admission, map ownership, reporting and cleanup; it does not create a parallel billing or SDK path.

Selecting the address marker opens only the supplied address, coordinates and source Maps link through the shared [MapDetailsPopup](../../apps/web/src/components/chat/map-details-popup.tsx). Its desktop anchored presentation and phone dialog share the same content and controller. No geocoding, Places lookup, GPS request or route call occurs when opening this address detail. Invalid archived projections and unavailable SDK/network paths keep the ordinary card readable; a report retry reuses its existing admission instead of constructing another map.

### Interactive route maps

Static map and Street View previews reserve their initial image proportions
while lazy-loading, including archived markup without dimension attributes.
Decoded images retain their own intrinsic proportions. A refused image becomes
a compact named notice without retrying or leaving an empty map-sized frame.

The provider's exact polylines and original route identities travel only in the
bounded `meta.display.route_map` projection, never in planner bindings or model
history. The versioned HTML marker is decoded and validated again in the browser.
Malformed, excessive or incomplete geometries retain the ordinary source facts
and static preview; omitted siblings are stated explicitly. The computed primary
may occupy any provider slot. Alternatives use the existing computed geometry:
selection never calls Directions, Places or geocoding.

A paid map comes by itself once its card is looked at, the configured unit
estimate written beside it (ADR-352, amendment of 2026-11-23). The rule has one
owner, [usePaidMap.ts](../../apps/web/src/hooks/usePaidMap.ts), for the three
maps (routes, Position, a LOCATION card's address):

- **Looked at** means a quarter of the card on screen for 300 ms
  (`PAID_MAP_VISIBLE_SHARE`, `PAID_MAP_DWELL_MS`). A card under a fold nobody
  opened is not mounted, and a card nobody scrolled to is never asked for: a
  thread flung through spends neither a bill nor one of the minute's admissions.
- **One mounted card attempts one admission by itself.** Refused (the rate
  limit, a ceiling, the network, the SDK), it says nothing, keeps its preview or
  source list and ASKS: the explicit control
  ([paid-map-offer.tsx](../../apps/web/src/components/chat/paid-map-offer.tsx))
  comes back and stays, `aria-disabled` while busy or done, never removed under
  the focus of whoever pressed it. A load the person asked for tells its failure.
- **A map that is there watches the screen no more**: scrolled away and back,
  re-rendered, or re-themed, it costs nothing further. A map that fails after it
  was built asks the person; nothing reloads by itself.

A test that needs a card « on screen » installs
[screen-observer.ts](../../apps/web/src/__tests__/screen-observer.ts): the global
double never fires, so a map card under it simply waits.

One shared Maps JavaScript SDK serves the page. Each map draws all valid
alternatives, highlights the selected path and names its own distance/duration;
the existing detailed primary summary remains identified as such. Controls use
native buttons, preserve focus while pending and dispose overlays/listeners on
unmount. A late admission or SDK reply cannot attach to a replaced message.
The official compact map-type menu offers roadmap, satellite, hybrid and terrain
backgrounds. It retains the existing route overlays and selection; changing the
background does not reconstruct the map or recalculate an itinerary. This follows
the [Maps JavaScript controls contract](https://developers.google.com/maps/documentation/javascript/controls).

Maps JavaScript requires the explicit `GOOGLE_MAPS_BROWSER_API_KEY`; the server's
`GOOGLE_API_KEY` is no longer a browser fallback. This separation was adopted
with the Position card. The browser key is necessarily visible in the browser's
SDK request; it is released only through authenticated, budget-gated admission,
never in public configuration or a `NEXT_PUBLIC_*` variable. Enable Maps JavaScript
API on its Google project and use restrictions compatible with the selected key.
The pricing catalogue must also contain the active `maps_javascript` / `/dynamicmap`
entry. The pricing seed declares it for a fresh install; migration `ef46f93d7745`
adds it to an existing installation where the endpoint has no active price, and
never over one an administrator set. An administrator edits it in the Google API
pricing manager, whose Reload Cache action invalidates all worker caches; saving a
price alone does not reload them. Until the key and the price are both present, the
public configuration offers no map.

Admission uses the authenticated account, existing instance/account budget checks
and a per-user rate limit. A short-lived signed grant binds the report to that
account. Retried or simultaneous reports share a PostgreSQL transaction lock and
one durable tracking run. Strict persistence withholds acknowledgement on failure;
the browser retries the same grant with keepalive and offers recovery without
constructing another map. This uses the existing cost ledgers and adds no schema.

These records measure **browser-observed Map construction**, not a Google invoice.
A killed/offline browser can lose its report, and a public SDK key cannot impose
the application's per-account limits at Google. Restrict the key and configure
Cloud quotas; reconcile Cloud consumption when enabling the feature. The estimate
uses the configured unit price, not Google's account-specific free tiers or volume
discounts. SDK authentication, real Cloud restrictions and invoicing still require
deployment acceptance; hermetic tests do not claim to verify those external facts.
The CSP adds only the exact Maps SDK script/connect hosts to the app policy.
Deployment acceptance must run the real SDK under the production CSP too;
mocked SDK journeys do not validate Google's entire resource graph.

### Glass overlays and notifications

Dialogs, confirmations, menus, selects, tooltips and viewer controls use the
shared material in [lia-overlays.css](../../apps/web/src/styles/lia-overlays.css).
The surface uses existing theme tokens, a static reflection, a tinted border and
a bounded backdrop filter. The screen dimmer has no filter. Opaque paint is the
default; supported browsers add transparency. Reduced transparency and forced
colors restore an opaque surface, and reduced motion removes decorative
transitions. OLED follows the application's dark tokens.

Notifications use Sonner's supported `unstyled` boundary so its unlayered native
paint cannot override this material. Sonner still owns lifetime, stacking,
announcements, swipe and actions. Semantic accents tint the icon, border and
surface; titles and descriptions retain readable theme foregrounds. The previous
fixed minimum width is removed, and close/actions have touch-sized targets.

Manual modal openers return focus to the previously focused control when it
still exists. Explicit caller focus callbacks take precedence. Non-modal
outside-click focus retains Radix's existing contract. Select viewports are
keyboard-focusable option groups, and menus use Radix's available-height bound.
The image viewer keeps download controls focusable while unavailable and guards
duplicate activation synchronously; neither preview retries nor download retries
regenerate an assistant response.

No provider call, prompt, state schema or persistence change belongs to this
presentation layer. Browser qualification checks actual loaded paint, contrast,
geometry, keyboard return, narrow viewports and supported system preferences;
CSS class assertions alone do not establish a working visual result.

## Model context, persistence and budgets

Display-only fields live in registry metadata. [model_history.py](../../apps/api/src/domains/agents/display/model_history.py) attaches a versioned semantic view to the assistant message; subsequent provider/history/compaction paths use [message_view.py](../../apps/api/src/infrastructure/llm/message_view.py). They preserve selected canonical facts without replaying card HTML, images, private action context or display-only trees as recurring prompt content. External facts retain their trust wrapper. The HTML answer remains available to the person and to existing copy/export flows.

Consequently presentation changes do not buy another synthesis call or expand the prompt with decorative markup. Existing token counting, slot context windows, tool-result budgets, quota accounting and provider rate limits stay in their owning services. Actual compact facts that enter canonical context, such as the supported native recurrence pattern or a calendar's visible name, continue through those budgets.

Media enrichment remains on the authorized proxy path. Shared admission is checked before provider work; owner/turn/source binding and private caching are retained. Gallery opening does not preload an entire collection. Its received-photo cap and loading behavior are defined in [place-photos.ts](../../apps/web/src/lib/place-photos.ts) and [use-place-gallery.ts](../../apps/web/src/components/ui/use-place-gallery.ts). Image-load hints are bounded metadata in [image-cache.ts](../../apps/web/src/lib/image-cache.ts), not a new store of image bytes.

MCP snapshot budgets and credential exclusions are defined in [mcp_details.py](../../apps/api/src/domains/agents/display/components/mcp_details.py) and [credential_fields.py](../../apps/api/src/core/credential_fields.py). They bound tree depth, node/character work and parse size. Named-field redaction does not claim to detect every secret embedded in arbitrary prose. MCP App frames continue through their existing sandboxed widget path rather than the Markdown allowlist.

## Message-owned composition

A composition affordance is server-selected and tied to the assistant answer that displayed the source. [card_actions.py](../../apps/api/src/domains/agents/display/card_actions.py) creates the action contract; [card_composition_service.py](../../apps/api/src/domains/agents/services/card_composition_service.py) verifies answer ownership, current conversation/run, canonical source and account grant. The request uses the typed chat context envelope; transient composition state is cleared after the request.

The frontend stores draft text and its composition context together for the current account. A pending retry retains its original immutable target. Replacing an existing composition requires the established explicit confirmation. Reply/forward/deletion or reminder adjustment prepares a request/draft; it does not send or execute automatically. Email deletion prepares the existing confirmation draft and moves the selected message to trash only after approval. Previously archived reply/forward grants retain those actions without gaining deletion. HITL, modification, resume and provider refresh/retry paths recheck the same binding. Disconnected or changed accounts cannot silently act through another connection. Gmail cache namespaces follow the verified account identity. Sources without a sufficient structural account/mailbox binding do not offer the action.

Grouped OAuth connections use their verified grant. Existing connections with per-service credentials — every OAuth type, mailboxes, calendars, address books and task lists alike — use [legacy_oauth_binding.py](../../apps/api/src/domains/connectors/legacy_oauth_binding.py): an opaque HMAC-derived UUID scoped to the user, provider, connector row and authenticated connection generation. The generation remains inside encrypted credentials across access/refresh token rotation. Every successful new consent creates a fresh generation, even when the provider reuses its refresh token. Reads of existing credentials require no reconnect or database migration, and card projections carry no token or generation seed. Sources without a refresh credential remain unavailable. Previously archived answers without action metadata cannot acquire a target from their HTML.

The model sees the versioned [composition directive](../../apps/api/src/domains/agents/prompts/v1/card_composition_context.txt) with the verified target and provider, not an arbitrary instruction extracted from card HTML. Private transport metadata does not become user prose or persist as a future instruction.

### A reply to any answer

The same envelope carries a reply to one of LIA's archived messages (ADR-381 amendment 2026-12-11): the chat's **Reply**, the first icon of every archived answer's action row, sets `context.reply_to = {version: 1, message_id}` and shows the message in the composition's band above the composer. The composer holds one context at a time — choosing a reply drops a composition and a card action drops a reply — under the composition's own lock. [reply_context_service.py](../../apps/api/src/domains/agents/services/reply_context_service.py) reads that row (owner, discussion, visible answer) before the request is archived; the [person-message funnel](../../apps/api/src/domains/agents/services/orchestration/person_message.py) writes the quoted message after the person's words — a card's words, never its markup, wrapped as external content, since a card may show what a tool fetched (an HTML document, or Markdown carrying cards: `markup_detection.carries_lia_markup`); the person's archived row keeps their words and names what it answers in `reply_to`, which the sent bubble shows and links back to.

## Regression strategy and operational limits

| Risk | Evidence required |
|---|---|
| A fixture bypasses a real producer omission | Real tool/mixin → registry → JSON round-trip → renderer fixtures |
| Facts disappear, zeros become absent or malformed siblings hide valid data | Fidelity tests with explicit false/zero, empty/missing, nonfinite/huge values and hostile nested fields |
| XSS, unsafe URLs or private context escape | Backend escaping/projection witnesses plus the real frontend sanitizer; source ownership and grant refresh/retry tests |
| Wrong date, recurrence, source ordinal or user target | Source-clock/all-day/DST tests, recurrence contracts, citation ordinal tests and immutable composition retry/HITL tests |
| Unbounded rendering, cache growth or provider costs | Existing linear-growth tests, bounded MCP snapshots/cache tests and pre-provider quota/media tests |
| Visual or keyboard/touch regression | Docker-served hermetic browser journeys, all themes, narrow viewports, enlarged text, reduced motion, disclosure/gallery controls and scoped axe checks |
| State or prompt contamination | JSON/msgpack round-trip, SSE/archive, semantic-history, compaction, ReAct, source trust and draft-context tests |

The shared [reference fixtures](../../apps/api/tests/helpers/card_reference_cases.py) generate the checked-in corpus used by frontend and browser tests. [test_card_reference_corpus.py](../../apps/api/tests/unit/domains/agents/display/test_card_reference_corpus.py) refuses drift between that corpus and real backend output. Additional composition fixtures exercise the separate authorized-action contract. The directory [display tests](../../apps/api/tests/unit/domains/agents/display) contains domain-specific fidelity and degraded-input witnesses; [chat-native-details.spec.ts](../../apps/web/e2e/smoke/chat-native-details.spec.ts) exemplifies stored-answer validation through the actual UI.

Run the repository's Taskfile gates, including lint, i18n, shrink-only complexity/file-size checks, marker coverage, backend/frontend coverage and documentation preview for unindexed files. Do not raise a threshold to clear a regression. Preserve independent working-tree changes when qualifying the branch. Browser suites use mocked API/SSE/media boundaries and do not authorize paid calls or writes to the owner's data. Database integration requires an explicitly disposable test database.

Automated checks support the delivery; they do not replace the owner's visual acceptance on Docker dev.

## Provider references

- [Microsoft Graph recurrence pattern](https://learn.microsoft.com/en-us/graph/api/resources/recurrencepattern?view=graph-rest-1.0)
- [Google Calendar event reminder and conference fields](https://developers.google.com/workspace/calendar/api/v3/reference/events)
- [Google Calendar reminder behavior](https://developers.google.com/workspace/calendar/api/concepts/reminders)
- [Google Calendar list fields](https://developers.google.com/workspace/calendar/api/v3/reference/calendarList)
- [Google People organizations](https://developers.google.com/people/api/rest/v1/people#Organization)
- [Hue API](https://developers.meethue.com/)

The Position ordering decision, and when a paid map loads (its amendment of 2026-11-23), are recorded in [ADR-352](../architecture/ADR-352-Position-Before-Places-In-Every-Display-Mode.md).
[ADR-355](../architecture/ADR-355-Acquired-Place-Details-And-Accounted-Selected-Routes.md)
records acquired facts, origin selection and accounted routes;
[ADR-356](../architecture/ADR-356-Responsive-Position-Details-And-Shared-Place-Numbers.md)
records responsive presentation and shared place numbers. Initial guided
installations may supply the paired browser key and production Cloud map ID
privately; later environment edits preserve the same configuration contract.
