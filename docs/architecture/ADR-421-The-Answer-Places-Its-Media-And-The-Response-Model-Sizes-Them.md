# ADR-421: The answer places its media, and the response model sizes them

**Status:** Accepted, 2026-12-11. Owner requests of 2026-12-11, in order:
« les serveurs MCP qui renvoient des images ou des vidéos ou des cartes : elles ne sont pas affichées
dans la réponse, quel que soit le mode d'affichage » (YouTube, AllTrails); « intégrés et mis en forme
directement dans la réponse et pas dans une section "voir plus" ou décorrélé du contenu »; « ils ne
sont pas bien affectés aux éléments qu'ils illustrent »; « une mise en forme maîtrisée et parfaite avec
un traitement professionnel et générique »; « ne fais surtout pas de spécifique, c'est au LLM de
réponse d'avoir les éléments pour piloter sa mise en page intelligemment »; « le LLM de réponse doit
avoir la main sur le dimensionnement de l'affichage des media et être responsive ».

Amends [ADR-136](ADR-136-COEP-Posture-And-Widget-Failure-States.md) (the widget shell's COEP follows
the application's posture) and [ADR-137](ADR-137-Host-Owned-Widget-Sentinels-And-Message-Persistence.md)
(a widget page too large to keep is read again). Relates to
[ADR-098](ADR-098-CSP-Widget-Airlock.md) (the airlock shell),
[ADR-177](ADR-177-Rich-HTML-Response-Components.md) (the HTML answer's vocabulary),
[ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md) (a prompt states what the code
enforces), [ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (no session across a wait),
[ADR-332](ADR-332-Deterministic-Cards-Received-Facts-And-Message-Owned-Actions.md) (the cards and their fold) and
[ADR-411](ADR-411-What-A-Page-Refuses-Is-Held-Said-And-Survivable.md) (the answer door).

Technical documents: [RESPONSE.md](../technical/RESPONSE.md) (« Media in the answer »),
[MCP_INTEGRATION.md](../technical/MCP_INTEGRATION.md) (« What a widget receives »).

## Context

Measured on 2026-12-11, on the dev stack and on the real AllTrails and YouTube servers:

- an MCP result's picture was written `[Binary data]` (`client_manager.call_tool`), and every
  non-text block and the result's `_meta` were dropped: a widget received the text alone, so
  AllTrails' map, which reads its pins from `_meta`, was an empty grey area;
- the widget shell answered a fixed `Cross-Origin-Embedder-Policy: require-corp`, which blocks a
  no-cors script served without CORP: AllTrails' `mapbox-gl.js` failed with
  `ERR_BLOCKED_BY_RESPONSE.NotSameOriginAfterDefaultedToSameOriginByCoep`;
- beside a one-line answer an iframe's intrinsic 300 px squeezed the widget, and a widget page of
  several megabytes was dropped from the message's persistence, so the widget vanished on reload;
- the widget proxies held a database session across the MCP server's call;
- a first design drew the media as a gallery card after the answer: the card fold put it under
  « Voir le détail »; a second anchored each medium to its item by position, and ten trails of one
  result put every photo under the first entry.

What a result shows, where it belongs and how large it should be depends on the answer being
written: only the response model knows which item a passage presents and what the reader needs to
see. A host heuristic cannot know it, and a rule per provider is what the owner refused.

## Decision

**1. A result keeps what it carries.** An MCP result is a `str` that also holds its blocks and its
`_meta` (`MCPResultText`, `infrastructure/mcp/utils.py`): the model reads its text, never a picture.
A widget receives the whole result, content blocks, `structuredContent` and `_meta`, bounded by
`MCP_APP_RESULT_CONTENT_MAX_BYTES`, and the proxies answer the same shape (`proxied_call_response`).
The proxies check ownership on a short session closed before the server is called
(`get_current_active_session_for_stream`, `get_db_context`).

**2. Media are found generically, in any result.** `data_registry/media.find_media` walks a result
for pictures, videos and links (picture, video and link words, YouTube identifiers, Markdown and JSON
text), bounded in nodes, depth, text and address length (`MEDIA_*` in `core/constants.py`). A picture
the tool SENT (an `image` block, a `resource` blob) is decoded off the event loop and re-encoded as a
bounded WebP (`infrastructure/mcp/result_media.sent_pictures`); a `resource_link` is named by its
https address. The web producers keep what they already received, at no extra call: a Brave result's
thumbnail, a fetched page's own picture (`og:image`, `twitter:image`). Media live in the item's
display fields (`_media`, `FIELD_DISPLAY_ONLY`): no model ever reads an address.

**3. The response model places them.** `display/answer_media.turn_media` catalogues the turn's media
by short ID (`m1`, `m2`…, up to `ANSWER_MEDIA_CATALOGUE_MAX`), each with its kind, its caption and
the item it belongs to. The `<AnswerMedia>` section of the response prompt, emitted only when the
turn carries media, lists that catalogue and teaches the marker of the person's display mode
(`answer_media_lines.txt`): `<div class="lia-media" data-media="m1 m2" data-size="large"></div>` in
an HTML answer, `![](media:m1 "large")` in Markdown. The model shows only what serves its words,
next to the item it shows, each medium at most once; a medium it does not place is not shown, and at
most `ANSWER_MEDIA_MAX` appear in one answer, the rest said.

**4. The response model sizes them, and the page keeps every size responsive.** A marker gives one
of `ANSWER_MEDIA_SIZES` (`small` thumbnails beside a list's entries, `medium` to illustrate a
passage, `large` for the picture the answer is about, `full` at the answer's whole width); an unknown
or missing size is `ANSWER_MEDIA_DEFAULT_SIZE`. Several IDs in one marker show together. The page
measures every size on the block's own width (a size container): media side by side share one frame,
cropped so their row aligns, and stay several abreast on a phone; a picture alone on its row shows
whole at its own proportions, learnt when it loads, never wider than its pixels nor taller than its
size allows; a video alone is framed as a player. The prompt says which media show whole, so the
model places alone a picture whose every part matters.

**5. The host draws what the model placed.** `with_placed_media` replaces each marker with its block
(`display/components/media_block.render_media_block`: the set as `data-media-set` for the page, and a
static fallback of https pictures and links), after the answer's structure is settled and before
any widget or card is appended; a Markdown block is written at the indentation of the entry it sits
in, so a list stays one list. The page reads the set through the answer door (`useAnswerPart`, a
strict schema held to `Medium` and `MediaSet` by `test_web_strict_objects_guard.py` and
`test_web_closed_lists_guard.py`), draws a picture as a tile opening the lightbox and a video as its
thumbnail opening its own site in a new tab, never embedded. A picture that does not load leaves its
tile, and a block left with none says so. A marker still being written draws nothing.

**6. Never folded.** In the modes with cards, the media stay in the words while the cards fold. A
bubble holding media spans its column: a size container gives a shrink-to-fit bubble no width.

**7. The widget shell follows the application's COEP** (`widgetFrameCoep`, `lib/csp.ts`), amending
ADR-136: `credentialless` by default, so a widget's CDN scripts load; ADR-136's finding that WebKit
implements no `credentialless` stands.

**8. A widget page too large to keep is read again**, amending ADR-137: the item is kept without its
HTML (`html_deferred`) when its `resource_uri` is known and it then fits, and the page reads the
resource again when the message is reopened (`useMcpAppHtml`); otherwise it is dropped as before.

## Consequences

- **Provider calls** (rule 25): showing media costs none. A picture is loaded by the reader's browser
  from its own host, without a referrer; a picture the tool sent comes from the result itself; the
  web producers read what their call already returned. Reopening a message with a deferred widget
  page costs one `read_resource` on that server.
- **Tokens:** the `<AnswerMedia>` section exists only on a turn whose results carry media: a few
  lines of instruction and one line per catalogued medium, bounded by the catalogue.
- **The model decides**: a medium the model leaves out is not shown. That is the owner's choice of a
  layout the answer drives; no host rule second-guesses it.
- A third-party picture host sees the reader's address when the picture loads, as for any picture on
  a web page; no referrer is sent.
- The proportions of a picture alone are learnt on load: its frame takes the size's ratio until then,
  and settles once.

## Measurements

- `apps/web/e2e/smoke/chat-answer-media.spec.ts`, the server's own answers placed and sized by
  markers, at 1280, 390 and 320 px, light, dark and OLED: thumbnails share a row even at 320 px, a
  picture alone shows whole at its proportions and at the width its size, its pixels and the block
  allow (to the pixel), a video alone is 16:9, nothing overflows, the cards fold without the media.
  Removing the « alone, whole » rule turns it red (a wide chart cropped to 3:2: a 0.375 ratio error).
- `apps/web/e2e/smoke/chat-mcp-app-result.spec.ts`: a widget reads its result's `_meta`.
- The real AllTrails widget, 2026-12-11: without `_meta`, an empty grey area; with it, the map with
  its trails' pins and a trail's card.

## Amendment 2026-12-12 — the model lays the media out, the page honours its words

The owner, on two real answers on a computer: « les média ne sont pas liés aux données et
n'exploitent pas l'espace disponible, et la mise en page pourrait être plus pertinente », then « je
ne veux pas de solution trop déterministe […] l'agent de réponse doit être en mesure de gérer une
mise en page correcte avec le maximum d'autonomie ». Measured on those answers: a thumbnail of a
fixed 9rem above each paragraph, captioned with its item's own name; two videos stacked after the
list they belonged to; and the prompt promised « thumbnails beside the entries of a list » that
the page drew under them.

- **A marker carries the words that lay its block out**, in any order: `data-layout` in HTML
  (`data-size` and the like still read), the image's title in Markdown. A size
  (`ANSWER_MEDIA_SIZES`) is the block's share of the width it stands in, between a floor and a
  cap; a side (`ANSWER_MEDIA_SIDES`) stands it beside the words that follow it, a float in a
  flowing entry, a track of its own in a `lia-rows` list; `ANSWER_MEDIA_FITS` shows pictures whole
  or cropped to one frame; `ANSWER_MEDIA_BARE` drops the captions. An unknown word is ignored, the
  first of each kind wins (`components/media_block.MediaLayout`).
- **The page decides nothing**: each word is a class it draws, in whatever container the model
  chose. That a block holds one medium, or a video, is a fact the page reads for its defaults
  (one medium whole, a group cropped; a video framed as a player), never a layout of its own.
- In Markdown a block set beside words comes before them in their entry (`_markdown_placed`): a
  float stands beside what follows it. A lone picture's proportions belong to its block
  (`MarkdownAnswerMedia`), so a block beside words is as wide as its picture.
- **Responsive by construction**: on a narrow answer (under 30rem) a block on its own row takes a
  larger share of the narrower width, and a block beside words stays beside them as a thumbnail,
  so the words keep their width and the entry its number.
- The prompt states exactly that, with one piece of advice and no rule (`answer_media_lines.txt`).

Measured: `chat-answer-media.spec.ts` holds every placement to the pixel at 1280, 390 and 320 px
— a figure, a gallery, a block beside words in a flowing entry and in a rows list, a thumbnail on
a narrow answer, a picture whole at its proportions, a video as a player.

### Same amendment, second pass — a side holds wherever the marker stands in its entry

The owner asked for a design that is generic, lasting, reliable and robust. Three weak points
were closed:

- **A side no longer depends on where the model wrote the marker in its entry.** A block set to a
  side stands first in the list entry that holds it, in HTML (the innermost entry still open,
  found by a bounded scan: `_entry_start`) and in Markdown (the entry followed by its
  indentation: `_to_entry_start`); outside any entry it stays where it was written. A medium left
  out past the answer's bound is said once, so no marker multiplies blocks.
- **The rows list names its tracks** (`time`, `text`, `qualifier`) and declares two edge tracks
  (`edge-before`, `edge-after`) that take no room until a row's media stand there: the media rules
  place a block by name and never restate the component's template.
- **The widget shell carries `Cross-Origin-Resource-Policy: cross-origin`** (`WIDGET_FRAME_CORP`):
  framed sandboxed, its document is another origin to Firefox, which refused it under either COEP
  posture (measured with a standalone probe on the three engines): no MCP App had ever drawn in
  Firefox. Framing stays `frame-ancestors 'self'`.

- **The HTML directive teaches the marker as a component of its vocabulary**
  (`response_vocabulary.RESPONSE_COMPONENTS`, `lia-media`, an empty `div`), and the section asks
  that each item the answer presents show its media. Measured on dev with the owner's account
  (`scripts/agents/measure_answer_media.py`, a kept annex discussion): a real model shown three
  pictures placed none while the directive's closed vocabulary did not name the marker; once it
  did, it placed each trail's picture in that trail's section.
- **A picture shown whole may grow to twice its pixels** (`--lia-media-upscale`): decision 4's
  « never wider than its pixels » left a real AllTrails photo, a small source, at 200 px on a
  wide screen, far below the share the model gave it.

The fixture is generated by `apps/api/scripts/e2e/answer_media_fixture.py` from the server's own
code. Measured: both journeys (`chat-answer-media`, `chat-mcp-app-result`), 42 of 42 on Chromium,
Firefox and WebKit, markers written before and after their words, a group beside words, a group
shown whole and a block beside a paragraph a list follows included.
