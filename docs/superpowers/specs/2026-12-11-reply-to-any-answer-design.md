# Reply to any answer — design

- **Date:** 2026-12-11
- **Status:** approved by the owner in conversation (short form, 2026-12-11); this document
  writes that approval out for the builder. Calls the owner did not make are marked *(call)*.

## Intent

The owner wants to answer **any** message LIA wrote in a discussion, in context, the way a
messaging app answers a message: today only the opening of a proactive discussion offers a
reply button, and that button pastes « À propos de ton message « … » : » plus the whole
message into the composer. The owner finds the pasted quote tedious, and generalised to every
bubble it would be worse. The card composition (« Répondre » on an e-mail card) already shows
its context as a band above the composer with a cancel cross: the owner wants that shape.

What success looks like: one icon on every answer's action row, a band above the composer
saying what is being answered, the person's own words alone in the field, LIA answering with
the quoted message in mind, and the sent bubble saying what it answered.

## Goals

1. **A reply button on every archived assistant bubble.** An icon-only `ActionChipButton`
   (lucide `Reply`, accessible name and tooltip « Répondre ») at the **right end** of the
   bubble's action row (`AssistantActionRow`), on the same line as the other icons when there
   is room, wrapping as the last item when there is not.
   - *Owner request 2026-12-12, replacing the right end:* Reply is the row's FIRST icon,
     before Copy, on every answer (a proactive opening's reactions keep the right end), and
     an execution trace's summary ends the row alone, read on a phone as the count alone
     (« ⚙ 2 · 41,9 s »): on a phone the row wrapped the trace and Reply onto a second line.
     At 390 px the row holds on one line; at 320 px the summary wraps alone under the chips.
   - Shown when the bubble has an archived id (`metadata.message_db_id`) and words — the
     predicate `bookmarkableMessageDbId` already decides (no id while streaming, none on an
     image-only bubble).
   - On a proactive discussion's opening it **replaces** the reply chip `DiscussionActions`
     carries today; the four reactions keep their place (owner decision 2026-10-24: at the
     right end), the reply button follows them at the very end.
   - **Not** shown on a peer's relayed message (`proactive_peer_message`,
     `proactive_peer_image`): its own « Répondre » answers the *contact*, and two buttons
     with one name must never do two things *(call)*.
2. **The reply context sits above the composer**, in the card composition's band: the
   `Reply` icon in the theme colour, the title « En réponse à LIA », the start of the message
   on two lines at most, and a cross (« Ne plus répondre à ce message », 44 px target).
   Choosing it leaves what the person typed untouched and puts the caret in the field.
3. **One context at a time** *(call)*: choosing a reply removes a card composition and choosing
   a card action removes a reply. A reply sets no text, so it never asks to replace any.
4. **Same availability as the card composition** *(call)*: while LIA works (`locks.composition`),
   while a question waits for the person's answer, or while the API is unusable, the button
   stays in place, is `aria-disabled` with its reason, and its handler refuses. No row jumps
   when a turn starts or ends. A reply context is never queued as a waiting message: ADR-384
   queues plain words, and `isQueueable` refuses any send carrying a context.
5. **The browser names a message; the server resolves it.** The send carries
   `context.reply_to = { version: 1, message_id }` (beside `context.card_composition`). The
   server reads that row — same conversation as the turn, `role = 'assistant'`, not hidden,
   the account's own, conversation not deleted — before the person's message is archived.
   Anything else refuses the send with a typed `ReplyUnavailable`, said in six languages; the
   composer keeps the words and the context so the person can remove the context and send.
6. **LIA reads the quoted message before the person's words.** The person-message funnel
   (`orchestration/person_message.person_message`) writes one technical-English frame ahead of
   the words, in the HumanMessage the turn's state receives:
   `[In reply to LIA's message of Fri 11 Dec 2026, 09:02: «…»]` then a line break and the
   words. The instant is the quoted row's, written in the person's zone with the stamp door's
   label (`message_view`), so the model knows when LIA said it (ADR-381).
7. **The person's archived words stay their own.** The user row's `content` is what the person
   typed; its metadata carries `reply_to = { version: 1, message_id, written_at, excerpt }`,
   built by one stamp builder in `agents/api/archive_metadata.py`. `excerpt` is a bounded
   display excerpt of the quoted words.
8. **The sent bubble says what it answered.** Above the person's words, a quote line:
   `Reply` icon, « En réponse à », the excerpt on two lines at most. It is a button that scrolls
   to the original bubble and marks it briefly when that bubble is in the loaded thread, plain
   text otherwise. It shows at once (optimistic metadata) and after every reload (archived
   metadata).
9. **Drafts and retries keep it.** The composer draft saves the reply context like the card
   composition (the draft format gains a discriminated union, an older draft without a kind
   reading as a card composition); an error bubble's retry resends with the same reply.
10. **Documented**: a FAQ question in six languages (`faq.sections.*`, the chat section),
    `docs/knowledge/02_chat.md`, an amendment to ADR-381, `docs/technical/HTML_CARDS.md` (where
    the card composition is documented: the reply context beside it) and
    `docs/technical/WAITING_MESSAGES.md` (a reply context is not queued, like a composition).

## Non-goals

- Replying to the person's own bubbles, or quoting a part of a message (whole message only).
- A reply context in a waiting message (ADR-384) or in a joined note (ADR-385).
- Other channels (Telegram, voice, live sessions).
- Changing how a proactive discussion binds its reply (ADR-358's time-based binding stays).
- The « share with a contact » prefill of `ShareResponseActions`, and the peer reply prefill.

## Anti-goals

- The quote ever reaching the composer's text, the person's archived words, their exchange
  history (ADR-416) or the search over what they wrote (ADR-417).
- The browser ever supplying the text the model reads as the quoted message.
- A second « Répondre » with another meaning on the same bubble.
- Action rows that change length or jump when LIA starts or stops working.

## Constraints

- One funnel writes the frame (`person_message`), and every in-turn reader keeps reading
  `.content`: router (`router_node_v3` reads `last_message.content`), query analyzer, planner,
  ReAct, response, the post-turn extractions (`find_last_user_message`). The frame's bytes
  never change once written, so a prompt cache reading the turn back still holds (ADR-309).
- The frame's template is a one-line scaffold in a `key|template` lines file under
  `prompts/v1/`, read through `parse_prompt_sections` (ADR-284); technical English (ADR-323).
- The quoted text is what the model reads of that row: its archived model view
  (`MODEL_VIEW_KEY`) when it has one, else LIA's words as the exchange history's door
  (`exchange_history.words_of`, `html_to_markdown` for a card, off the event loop) gives them.
  It reaches the model whole up to a token bound read from a setting
  (`CHAT_REPLY_QUOTE_MAX_TOKENS`, in the four living `.env` templates); a cut is said inside
  the frame (ADR-185). The bound protects the router's embedding and analyzer calls, which read
  the whole question; it is sized so an ordinary answer is never cut.
- The resolving module declares how it reads the message table (`message_readers.py`,
  `VISIBLE_ONLY`); a log line carries ids and counts only, never the quote (ADR-317).
- Wire models are strict (`extra="forbid"`, `strict=True`, `Literal[1]` version, UUID pattern),
  like `CardCompositionRequest`; a strict object the web reads is declared in
  `test_web_strict_objects_guard.py` against that model.
- Frontend: controls through the primitives (`rounded-lg`, `focus-visible:ring-2`), a busy or
  unavailable control `aria-disabled` plus a guard (never `disabled` under the focus), every
  string localized in six languages, the band and quote line at the chat's one text size, no
  layout literal outside the tokens; light, dark and OLED; the phone first.

## Approaches

| | What it is | Why |
|---|---|---|
| A | Keep pasting the quote in the composer | Rejected: what the owner asked to remove. |
| B | Show a band, but paste the quote into the text at send time | Rejected: the quote lands in the archived words, the bubble and the history; the browser authors model context. |
| **C** | **A structured reference the server resolves; one funnel frames it for the model** | **Chosen**, approved by the owner. |

Within C, where the frame is written:

- **C1, chosen *(call)*:** written into the HumanMessage content by the funnel. Every reader of
  the turn already reads `.content`, so one writer reaches them all, exactly where today's
  pasted quote reached them.
- **C2, rejected:** carried in `additional_kwargs` and rendered at read time by the stamp door.
  The router and several readers read `.content` directly; each would need its own change.

## What is left to the builder

- Module names and file layout (a `reply_context` module beside `card_composition_service` is
  the natural home), and whether the band component generalizes `CardCompositionChip` or
  composes beside it — one visual vocabulary either way.
- How the composition hook (`useCardComposition`) grows a union « composer context » or gains a
  sibling, keeping `onTextChange`, `prefillText` and `saveDraft` semantics.
- The excerpt length (a display constant) and the default token bound (measured against
  ordinary answers, never cut). The optimistic bubble may compute its excerpt from the original
  bubble's text; once archived, the server's excerpt is the one shown.
- The scroll-and-mark of the original bubble: reuse the thread's scroller (`ChatMessageList`),
  instant under reduced motion.

## Review focus

1. A memory, interest, journal or open-loop extraction reading the turn must not file the
   quoted text as something the person said: the frame names LIA as its author; check it.
2. A forged `message_id` (another conversation, another account, a person's row, a hidden row,
   a deleted conversation) is refused before anything is archived.
3. A reply chosen, then the discussion reset in another tab: the send is refused, words kept.
4. A long answer or a card-only answer: the quote is LIA's words, whole or with its cut said.
5. Phone width and 320 px: the reply button stays last on its row, the band never pushes the
   field off screen, nothing overflows horizontally.
