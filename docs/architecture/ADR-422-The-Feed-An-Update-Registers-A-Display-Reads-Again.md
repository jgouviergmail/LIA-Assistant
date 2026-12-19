# ADR-422: The feed — an update registers, a display reads again

**Status:** Accepted, 2026-12-14. Owner requests of 2026-12-14: a « fil » reached by an icon between
Home and Chat, ONE list of cards of the person's context (their mail, appointments, tasks, messages,
reminders, weather, evening TV, films, streaming releases, news, meeting minutes, workboard tickets,
health, LIA's notifications, routines, birthdays and what their peers send), the most recently added
first; « tu mets juste l'heure et la date à laquelle tu as ajouté la carte »; « éviter d'avoir
plusieurs cartes de même catégorie à la suite »; a refresh every 15 min to 24 h (1 h by default), a
history of one day to one month (two weeks by default), a filter by kind, a card removed by a button
or a swipe, and the removed ones found again.

Applies [ADR-077](ADR-077-Today-Briefing-Domain.md) and
[ADR-234](ADR-234-activity-timeline.md) (a read-only domain without LangGraph),
[ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md) (exact totals, a cut said),
[ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (the consultation register),
[ADR-280](ADR-280-Complete-Capability-Control.md) (one switch per capability),
[ADR-292](ADR-292-Portrait-Reads-Four-Sources.md) (a source says why it has nothing),
[ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (no session across a wait),
[ADR-317](ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md) (facts in the logs),
[ADR-323](ADR-323-Declared-Language-Complete-Tables-English-For-The-Model.md) (structured facts, words in the page),
[ADR-399](ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md) (the inbox analysis judges a mail),
[ADR-411](ADR-411-What-A-Page-Refuses-Is-Held-Said-And-Survivable.md) (the answer door) and
[ADR-414](ADR-414-A-Provider-Call-Is-Spent-On-What-Changed.md) (a provider call is spent on what changed).

Technical document: [FEED.md](../technical/FEED.md).

## Context

Every item the feed shows already has its page and its door: the agenda, the Tools' tasks, the SMS
archive, the reminders, the weather page, Media's guide and catalogues, News, Meetings, the workboard,
Health, the notification centre, the routines' history, the birthdays, the peers' messages and shares.
None of them answers « what is new for me, across all of it, since I last looked »:

- a snapshot of the cards kept in Redis would write, in clear, on disk (Redis runs `--appendonly yes`
  in development and production), the words of the analysed mail and of the SMS their domains encrypt
  at rest, and would show an erased SMS until the next snapshot;
- an item's own date cannot order the list: an appointment tomorrow, a mail of last week analysed
  today and a film released next Friday have no common clock, and a reader asked for « the most
  recently added first » (owner, 2026-12-14);
- an item read from a provider on every display would spend a provider call on every page view
  (ADR-414);
- a key naming the OBJECT would never bring an item back: a workboard ticket updated again, a
  reminder re-armed on the same row, a routine's next run, a new day of health are new to the person
  while their object is not.

## Decision

1. **A read-only domain** (`domains/feed/`), no model, no scheduler: zero tokens, no job. Each kind
   is ONE source module (`sources/*.py`, a `FeedSource`: `available`, `read`, and `prepare` for a
   remote one) in a registry the boot holds complete (`assert_feed_registry_completeness`,
   `init_feed_sources`): a `FeedKind` without its source refuses to start.
2. **An update registers, a display reads again.** An UPDATE runs when nothing is kept, when the kept
   one is older than the person's interval, or when they press refresh: the remote sources read their
   providers in parallel, each bounded (`FEED_SOURCE_TIMEOUT_SECONDS`); their answers are kept in
   Redis (`feed:v1:{user}:kept`, family `USER_CACHE`) until the next update; every source is read; the
   NEW occurrence keys are inserted into `feed_entries` with the update's instant
   (`ON CONFLICT DO NOTHING`, then the dates read back). A DISPLAY reads LIA's own records again — one
   source after the other, each on its own short session — takes the kept provider answers, and shows
   only the registered keys the person did not remove. No content is ever copied: what is erased,
   done or switched off leaves at the next display, by construction; what is new waits for the next
   update.
3. **A card is dated by its addition to the feed** (owner decision): the item's own time is in its
   text. The first opening, a deeper history or a newly offered source date their cards at that
   update; this is accepted.
4. **An occurrence key names a NEWS, never an object**: ticket + event, reminder + its instant,
   routine + its next instant, health + the closed day, weather + day + role, a birthday + its day,
   a calendar event + its start, a peer access + its level; the others, their row's or provider's id.
   No key carries content: a provider identifier and an instant at most (`FEED_ITEM_KEY_MAX_LENGTH`).
5. **Mixing**: by `added_at` descending; the cards of one update (one instant) are interleaved by
   kind, greedily (the most numerous remaining kind that differs from the previous one), and the
   boundary between two updates is chosen so that neighbours differ when they can (`mixing.py`, pure).
6. **Offered at call time**: a source is read only when its capability is on (ADR-280) and the
   person's own switch allows it; a hidden kind is never read (no provider call); a kind whose offer
   cannot be read is `unavailable`, never silently absent. Mail is offered only while the inbox
   analysis runs and judges it (ADR-399: urgent or important, the panel's own reading). The person
   chooses the set of sources — the TV's favourite channels (owner: « chaînes favorites + genres
   favoris »; the guide's main channels made 27 of 43 cards on the dev stack), the News sources
   followed —, and their favourite genres or categories filter it when they chose some.
7. **What a source answers is said** (ADR-292, ADR-185): `used | empty | unavailable`, its exact total
   or none, `truncated` past `FEED_SOURCE_CAP`, and `note: not_prepared` when a catalogue or a guide
   is not built yet. The answer carries at most `FEED_RESPONSE_CARDS_MAX` cards, a cut said (`cut`).
8. **Facts, not words** (ADR-323): a card carries `label_key`s and values, its title and excerpt are
   the item's own words cut on a word; the page writes every sentence in the app's language. A
   workboard event carries a closed vocabulary of facts and the presence of a person, never an
   identifier.
9. **The person's hands**: an interval among 15, 30, 60, 240, 720 or 1440 minutes, a depth among 1, 7,
   14 or 30 days, hidden kinds, the last card seen (`users.feed_preferences`, strict on write,
   tolerant on read, moved forward only). A removal is a `dismissed_at` (idempotent), undone by
   « Undo » or from the settings. A forced refresh closer than
   `FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS` to the previous one is refused (429), said by the page.
10. **One reading, one register row**: an update files what it read under the surface `feed`, once
    per source read; a display files nothing; the weather's doors file and bill their own reading,
    so the feed never files them a second time.
11. **Cost** (ADR-414): an update spends what its remote sources read (see FEED.md › Provider calls);
    a display spends no provider call; nothing is read while no feed page is open. The interval is
    the person's: a change made elsewhere appears at the next update, which the page states with the
    time of the last one and a refresh button. This is the accepted reading of ADR-414 rule 5 for a
    surface whose interval the person chooses.
12. **The page**: a destination between Home and Chat (`feed_enabled`), the same set of cards for
    every width, the days in the account's zone, a « last visit » milestone between the cards added
    since and the others, a filter by kind (the kinds offered only), illustrations (weather, TV,
    cinema, streaming, news, health, a shared image), a removal through `RowActions` and a neutral
    `SwipeRow` (`look="neutral"`, the deletion look staying the default), and Settings › Feed.

## Consequences

- No domain needs a hook « tell the feed »: the feed reads each one through its own door. A new kind
  is one source module, one `FeedKind`, its wording and its icon; the boot and the closed-list guard
  hold the rest.
- A source's door changes reach the feed: the SMS display read gained `received_only`, the inbox
  repository a `since`, the panel a public `shown_at`, News `since`, the weather alerts `fired_since`,
  Media `stream_candidates` (extracted, same behaviour) and Meetings `first_point`.
- `feed_entries` holds keys and dates only, purged past `FEED_ENTRIES_RETENTION_DAYS` at each update
  (no job), deleted with the account (cascade).
- Observability: `feed_update_duration_seconds{forced}`, `feed_source_status_total{kind,status}`,
  `feed_dismissals_total{act}`, on the briefing dashboard's « Feed » row.

## Amendment 2026-12-14 — what the first screens taught

Owner requests during the first look at the page, each applied as the rule of every card:

1. **The kinds are chosen behind « Filters »** at every width (`ListFilters`, `collapse="always"`),
   as the other lists' narrowings: up to twenty chips pushed the cards down, a phone first. A
   chip only for a kind that has cards, or the one chosen.
2. **One regular presentation**: every card opens on its kind's icon and name at its top left,
   the hour it was added and its actions at the right, its picture after.
3. **The person chooses the ground of each kind's cards** in Settings › Feed: none, light blue,
   green, red, orange, violet or yellow (`FeedGround`, a closed vocabulary the web mirrors). Applied
   at the reading, so retroactive; only the choices are stored (`users.feed_preferences.grounds`),
   a default may change without overriding one. The defaults are the owner's first requests:
   proactive notifications and reminders light red, proactive discussions light blue (the chat's
   own tints). A scheduled action that FAILED wears red whatever its kind's: a state, not a
   choice. The answer carries every kind's ground (`FeedResponse.grounds`).
4. **A card that opens nothing carries the whole message** (proactive notifications, discussions,
   interests: `title_and_excerpt(..., keep_whole=True)`, the first sentence as the title, no word
   lost, paragraphs kept, bounded by `FEED_WHOLE_TEXT_MAX_CHARS`), as a film's or a work's card its
   whole synopsis beside its poster. An interest's sources are links named by their site, as the
   chat shows them: `FeedCard.links`, read back from the block `interests/sources` writes
   (`sources_block_links`, http(s) addresses alone; the page refuses any other too).
5. **A mail says when it arrived, and a badge when it was answered**, from the analysis's durable
   `answered_at` (ADR-379: no provider call for it, and no answer known is never « unanswered »);
   an answered mail no longer says a reply is expected.
6. **A film says its genres** (named by TMDB in the person's language, Media's cached reference,
   no call of its own when warm), **its original title** when it differs, **its votes**. A fact
   may carry a few words (`FactValue` gains `list[str]`), joined by the page in its language.
7. **A failed read is said the application's way** (`ReadFailure`: its words and « Retry », the
   keyboard back on the title once it recovers), the feed already shown kept.
8. **TV is the person's favourite channels** in their genres (decision 6); measured on the dev
   stack, the main channels' prime time alone was 27 of an account's 43 cards.
9. **What a billed read cost is shown on the cards it fed** (owner rule, ADR-272: every euro the
   platform pays for a person is shown). The feed calls no model; its one billed read is the
   weather's (`forecast/days:lookup`, `publicAlerts:lookup`, at most one billed request each per
   update, the per-point caches every account shares answering within their TTL). The weather
   doors read their act's bill from their own tracker, through the chat meter's consolidation, and
   hand it back with the reading (`WeatherReading.cost`, `domains/shared/run_cost.RunCost`: the
   meter's five figures); the feed keeps it with the update and shows it on the day's and the
   warning's cards (`FeedCard.cost`), in the chat meter's own line. An alert LIA sent was read
   from its records: it shows none.
10. **The list draws its next slice as its end nears** (owner request: an infinite scroll, not a
    « Show more »): a sentinel watched one screen ahead (`hooks/useScrollNearEnd`), the watch
    re-armed at every slice, since an observer that stays intersecting calls back no more; an
    engine without the observer draws the whole list. The answer is already whole (decision 5):
    nothing is read, only drawn.
11. **The feed prepares what it reads of Media, and « being prepared » is said of a
    preparation that runs** (owner decision: the first of the feed and Media's pages to be
    visited prepares them). The notice once claimed a preparation nobody had started: only
    Stream's page built its catalogue. An update now calls every offered source's `prepare`: a
    local one asks Media for what it reads, keeping nothing — the TV guide's read is recorded
    and its owed refresh starts (`tv_ingestion.note_read_and_refresh`, the one door the airings
    share), Stream's catalogue is scheduled when absent or stale (`stream_service.
    prepare_catalogue`). A display still asks no provider: a catalogue still absent says it is
    being prepared while its build is queued or running (`catalogue_preparing`), and is
    unavailable otherwise. `SourceNote` holds `preparing` alone.
12. **A colour is chosen among colours**: each kind's list in Settings › Feed shows swatches drawn
    with the cards' own classes, every name kept for assistive technologies; the kinds stand on
    two columns from `sm`.

## Amendment 2026-12-17 — the feed is searched by what it shows, and a card opened leads back to it

Owner requests of 2026-12-17: « implement a search » in the feed, and « a card opens in its
space, but coming from the feed the return must go back to the feed, at the card consulted ».

1. **A search narrows what the page holds, and reads nothing.** The answer is whole (decision 5),
   so the search is the page's: the application's search field (`ListSearch`) matched by its ONE
   matcher (`normalizeSearchText`: case, accents and punctuation folded, the words in the order
   typed, as the FAQ, the settings and the memory searches). A card is found by the words it
   SHOWS, in the page's language: its kind's name, title, badges and facts, excerpt, the names
   of the sources it cites — never an address (`lib/feed/search.ts`). The kinds' counts, the day
   headings and the drawn slices follow it; the words found are marked (`MarkedText`); a status
   region says how many cards were found, and an empty result says whether another kind holds
   some. The field stands only when the feed has a card or words to clear.
2. **Opening a card leaves a point, kept in memory alone.** The dashboard's layout holds the
   feed's VISIT (`components/feed/FeedVisit.tsx`), the account's alone, never in an address or
   on disk (the words searched are the person's): the card and its neighbours, how far from the
   window's top it stood, the kind chosen, the words searched, the slice drawn, and the person's
   last visit as the page marked it (the « seen » the page sends when it is left must not move
   its own milestone mid-trip). A click that opens a new tab leaves no point.
3. **The destination's own way back leads to the feed** while the person stays where the card
   led (`lib/feed/return.ts`, read through `lib/back-origin.ts`, the dashboard's own door): the
   News reader, a meeting, a ticket, a Tools detail or mail, a settings section on a phone, and
   the Media dialog the card opened — closing it returns. Each CLAIMS the way back while it shows;
   where nothing claims it, the frame draws « Back to the feed » above the page (on iOS neither an
   installed page nor the native shell has a back of its own).
4. **The return restores the feed where it was left**, whatever brought the person back (the
   system's back, a page's way back, the header's link): the kind, the words and the slice are
   restored, the card put back where it stood in the window, or its first neighbour still there
   (a task done since leaves its card), else the top; its link takes the keyboard only when the
   focus is lost. Going anywhere else ends the visit.

Tests: `lib/feed/__tests__/feed-search.test.ts`, `feed-return.test.ts`,
`components/feed/__tests__/FeedVisit.test.tsx` and `FeedPage.test.tsx`; the destinations' own
suites; the hermetic journey `e2e/smoke/feed-return.spec.ts` at 320, 390 and 1280 px.

## Amendment 2026-12-19 — the page opens on the feed its last read left

Owner requests of 2026-12-19: « the Feed page takes too long to load », then « an asynchronous
display does not bother me; I do not want the person to arrive on an empty page that is loading:
it must be transparent and instant », « but no regression and no functional impact ». Measured in
production over 24 hours (`http_request_duration_seconds`, 14 reads): none under 0.5 s on the
Raspberry Pi, seven between 1 and 2.5 s, four between 2.5 and 5 s, three reloads a minute apart
about 1.1 s each (a display alone) — and the page waited for that read at every visit, a reload
included. No server work makes a read on that host instant.

1. **The browser keeps the last feed the page read, for its account, and the next visit opens on
   it** (`apps/web/src/lib/feed/kept.ts`): a reload, a return from another page, the next morning.
   The read the page sends leaves as before and is then a re-read, never a skeleton; its answer
   replaces the kept feed when it lands — only the cards that changed change — and is kept in
   turn. Only an answer schedules the next read. The server is unchanged: an update runs when the
   person's interval says, a display reads LIA's records again, and what the page ends on is the
   server's answer.
2. **The page's own reads update it without a sign** (owner: « once loaded, if needed, an update
   transparent for the person on the cards possibly out of date »): at the opening and at the
   interval, the cards change where they changed and nothing on screen says a read is on its way;
   assistive technologies alone are told (`aria-busy` on the list). Only the person's own refresh
   turns its control (`useFeed`'s `forcing`). « If needed » is the server's: LIA's own records are
   read again at every display, the providers when the person's interval elapsed.
3. **What the person did since is written into it** once the server confirmed it: a card removed or
   put back, and the last visit the page told (moved forward only). The next visit shows neither a
   removed card nor an earlier milestone; a removal confirmed after a read left stays out while a
   later answer still holds its card.
4. **Bounded**: one entry per account, named after it, never shown to another; read through the
   answer's own schema (an entry an earlier build wrote in another shape is dropped, never shown);
   dropped past the feed's depth, and when a feed setting is saved (the next visit then loads as
   before). A browser refusing its storage keeps nothing and loads as before.
5. **It lives as long as a session that can show it**: removed at logout, when the server ends or
   revokes the session (`redirectToLogin`: a 401, a stream's `session_revoked`) and as soon as
   another account signs in on this browser, whichever tab (`purgeOwnedClientStorage`,
   `client-storage-purge.ts`, the registry of what the browser keeps for an account).
6. **What it reverses, knowingly**: the Rejected « snapshot of the cards » and the 2026-12-17
   « never in an address or on disk » kept the person's cards off any disk. This copy is on the
   person's own device, in clear text in the browser's profile as the chat draft and the cached
   position already are, for as long as the session lives; an erasure made elsewhere shows on the
   next visit only for the seconds the read takes. The first visit on a browser loads as before.
   Put to the owner with what it reverses, and kept (2026-12-19).

Tests: `lib/feed/__tests__/feed-kept.test.ts`, `hooks/__tests__/useFeed.test.tsx`,
`components/feed/__tests__/FeedPage.test.tsx`, `lib/__tests__/client-storage-purge.test.ts`,
`api-client.session-end.test.ts` and `auth.test.tsx`;
the hermetic journey `e2e/smoke/feed-kept.spec.ts` (a reload with the server's answer held, and
the way back from a card).

## Rejected

- A snapshot of the cards in Redis (clear text on disk, an erasure shown until the next snapshot).
- Grouping bursts, quick actions on a card, thumbs up or down (owner, 2026-12-14: not now).
- An item's own date as the order (no common clock).
