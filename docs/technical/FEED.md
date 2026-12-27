# The feed — the person's context in one list of cards (ADR-422)

The feed is ONE page listing, as cards, what is new for the person across LIA: important mail,
appointments and tasks of the coming day, received SMS, reminders, birthdays, weather, the evening's
TV, films and streaming releases, news, meeting minutes, workboard tickets, health, LIA's own
notifications, routines and what peers send. The most recently ADDED card comes first, the kinds
interleaved so that two cards of a kind rarely follow each other.

Decision record: [ADR-422](../architecture/ADR-422-The-Feed-An-Update-Registers-A-Display-Reads-Again.md).

## The two acts

| Act | When | What it does |
|---|---|---|
| **Update** | `GET /feed` finds nothing kept or a kept update older than the person's interval; `POST /feed/refresh` | Remote sources read their providers in parallel, each within `FEED_SOURCE_TIMEOUT_SECONDS`; their answers are kept in Redis (`feed:v1:{user}:kept`, `USER_CACHE`, TTL = the interval + `FEED_KEPT_GRACE_SECONDS`); every offered source is read; new occurrence keys are inserted into `feed_entries` dated by the update's instant; keys older than `FEED_ENTRIES_RETENTION_DAYS` are purged; the consultation register is filed once. One account's updates are ONE act across workers (`run_shared_flight`); a forced one never waits for another. |
| **Display** | every other `GET /feed` | LIA's own records are read again, one source after the other, each on its own short session; remote sources answer from the kept provider answers; only the registered, non-removed keys are shown, in `mixing.order_cards` order. No provider call, no register row. |

Nothing is copied: a card is rebuilt from its source at each display. An item erased, done or past
leaves at the next display; a new one waits for the next update. With Redis down, a display reads
no provider: remote kinds read `unavailable`.

## Backend — `apps/api/src/domains/feed/`

| Module | Owns |
|---|---|
| `constants.py` | `FeedKind` (20 kinds), key and text bounds, the non-clickable kinds, the register surface `feed`. |
| `models.py` | `FeedEntry`: `user_id` (`CASCADE`), `kind`, `item_key`, `added_at`, `dismissed_at`; unique `(user_id, kind, item_key)`. No content. |
| `repository.py` | `register` (`ON CONFLICT DO NOTHING`), `states` (dates read back), `dismiss` / `restore` (idempotent), `dismissed_keys`, `purge_before`. |
| `preferences.py` | `users.feed_preferences`: interval, depth, hidden kinds, last card seen (strict on write, tolerant on read; `advance_seen` moves it forward only). |
| `kept.py` | The kept provider answers and the forced-refresh floor (`forced_too_soon`). |
| `mixing.py` | `order_cards`: newest addition first, kinds interleaved inside one update and across the boundary. Pure. |
| `service.py` | `FeedService`: the offer, the update, the display, the removals. |
| `router.py` | The routes below, behind `PlatformCapability.FEED` and the per-account rate limits. |
| `sources/` | One module per kind (`FeedSource`: `available`, `read`, and `prepare` for a remote one); `registry.FEED_SOURCES`, held complete at boot (`assert_feed_registry_completeness`). |

### Routes

| Route | Answer |
|---|---|
| `GET /feed` | The feed (`FeedResponse`): cards, per-kind totals, `built_at`, `next_refresh_at`, `seen_at`, `cut`. |
| `POST /feed/refresh` | The feed after a forced update; 429 when the previous one is closer than `FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS`. |
| `GET` / `PUT /feed/preferences` | The interval (15, 30, 60, 240, 720, 1440 min), the depth (1, 7, 14, 30 days), the hidden kinds. |
| `POST /feed/entries/dismiss`, `/restore` | Remove a card, put it back (404 for a key the account's feed never met). |
| `GET /feed/dismissed` | The removed cards, rebuilt from their sources. |
| `POST /feed/seen` | The last card the page showed (never moved back, never past now). |

## The sources

| Kind | Offered when | Read through | Occurrence key |
|---|---|---|---|
| `email` | the inbox analysis runs and the person switched it on | `MailAnalysisItemRepository.shown(since=)`, judged by `panel.shown_at` (urgent or important) | `ma:{row}` |
| `event` | a calendar is connected | `read_owned_events` (now → +`FEED_UPCOMING_HOURS`) | event id + start |
| `task` | a tasks provider is connected | `fetch_tasks(whole_page=True)`, due today or tomorrow | task id + due date |
| `sms` | the SMS capability is on | `SmsDisplayReader(received_only=True)` | message id |
| `reminder` | always | `ReminderService.list_pending_for_user(fires_between=)` | reminder + instant |
| `birthday` | contacts are connected | `fetch_upcoming_birthdays(horizon_days=1)` | contact + day |
| `weather` | the instance serves weather and a place is known | the weather page's doors + LIA's alerts (`fired_since`) | day + role, warning digest, alert id |
| `tv` | Media is on and the person named channels in it | the guide snapshot, prime time, the favourite channels in the favourite genres (when chosen) | channel + start |
| `cinema` | Media is on and TMDB is usable | TMDB `THIS_WEEK` + `UPCOMING`, favourite genres, release ≤ +`FEED_CINEMA_DAYS` | film |
| `stream` | Media is on | the streaming snapshot, view `recent`, released within the depth | kind + title |
| `news` | News is on and the person follows a source | `news/window.read_window` (the window's door, shared with the heartbeat — ADR-423): readable articles, favourite categories | article |
| `meeting` | Meetings is on | ready minutes, first point of the report | meeting |
| `workboard` | the workboard is on | the latest event per visible ticket made by someone else | ticket + event |
| `health` | health metrics are on and a sample was received | the daily breakdown, closed days only | day |
| `initiative` | the heartbeat runs and the person keeps it | the activity timeline's reader | its row |
| `discussion` | proactive discussions run and the person allows them | `list_openings_since` (visible openings) | its row |
| `interest` | interests run and the person keeps them | the activity timeline's reader | its row |
| `routine` | always | the runs that fired, and the next run of time routines | run, routine + instant |
| `peer_message` | peers are on and a connection is accepted | delivered messages received | message |
| `peer_share` | peers are on and a connection is accepted | images, capabilities, opened accesses received | share (+ access level) |

A source that cannot say whether it is offered reads `unavailable`. A hidden kind is never read.
Each answer says `used | empty | unavailable`, its exact total or none, `truncated` past
`FEED_SOURCE_CAP`, and `note: not_prepared` when the TV guide or the streaming catalogue is not built
yet. The response carries at most `FEED_RESPONSE_CARDS_MAX` cards (`cut`).

## What a card shows

- Its kind's icon and name at its top left, badges for its item's state (a mail answered), the
  hour it was added, its actions; then its picture, its title, its facts, its words, its sources.
- Its words are an excerpt, or the whole text when the card is all there is to read: a message LIA
  sent (it opens nothing) and a film's or a work's synopsis (`FEED_KINDS_READ_WHOLE`, server
  `title_and_excerpt(..., keep_whole=True)` / `whole`, bounded by `FEED_WHOLE_TEXT_MAX_CHARS`).
- An interest's sources are links named by their site (`FeedCard.links`, read back from the block
  `interests/sources.build_sources_block` wrote, http(s) only).
- Its ground is the one the person chose for its kind in Settings › Feed (`FeedGround`: none, blue,
  green, red, orange, violet, yellow), the owner's first requests as defaults (proactive
  notifications and reminders red, proactive discussions blue); a failed routine run is always
  red. Only the choices are stored (`users.feed_preferences.grounds`); the answer carries every
  kind's ground (`FeedResponse.grounds`), so a change applies to the cards already shown.
- A mail's facts: sender, when it arrived, priority, deadline, a reply expected unless answered;
  `answered_at` (the analysis's durable fact) draws the « Replied » badge. A film's facts: release,
  rating, votes, genres (TMDB's names, Media's cached reference), original title. An article's
  `figures_to_check` (sent only when true) draws « Figure to check »: a figure of the title or the
  excerpt shown is in doubt (ADR-402 (t)).
- A card fed by a billed read shows what it cost (`FeedCard.cost`, `RunCost`: the chat meter's
  line, 🟠 IN · 🟢 OUT · 🔵 CACHE · 🟣 GOOGLE · €): the weather's day and warning cards, the bill
  of the update's reading, zero when the shared cache answered.
- The kinds are filtered behind « Filters » at every width (`ListFilters`), a chip per kind that
  has cards.
- The list is drawn by slices of `FEED_SLICE`, the next one as its end nears (an infinite scroll:
  `hooks/useScrollNearEnd`, a sentinel watched one screen ahead, re-armed at every slice); the
  answer is already whole, so nothing is read.
- The notices: a kind that could not be read; a kind being prepared (`note: preparing`): the TV
  guide whose first read runs, or Stream's catalogue whose build is queued or running — the
  feed's update asks Media for both, so the first of the two pages visited prepares them.

## Provider calls

| Trigger | Calls |
|---|---|
| Display (`GET /feed` within the interval) | none |
| Update — `event` | the calendar list (≤ `CALENDARS_READ_MAX`), then one window read per owned calendar, paged |
| Update — `task` | the task lists (≤ `TASK_LISTS_READ_MAX`), then each list's pages (≤ `BRIEFING_TASKS_PAGES_MAX`) |
| Update — `birthday` | the contact directory, from its shared cache (a provider read only when that cache is cold) |
| Update — `weather` | `forecast/days:lookup` and `publicAlerts:lookup`, read together (the alerts' read stopped when the days cannot be read): at most one billed request each, the per-point caches every account shares answering within their TTL (`weather_cache_forecast_ttl_seconds`, `weather_cache_alerts_ttl_seconds`); billed and filed by the weather page's doors, which hand back what the act cost (`WeatherReading.cost`), shown on the cards it fed |
| Update — `cinema` | the two TMDB lists and the genre names, from the instance cache (`media:tmdb`) |
| Update — `tv` | none by the feed: the guide's read is recorded (`note_read_and_refresh`), and the one refresh Media owes the country starts when nothing serves it (the guide's download, never twice in a row: `MEDIA_TV_ON_DEMAND_RETRY_SECONDS`), as on Media's page |
| Update — `stream` | none by the feed: an absent or stale regional catalogue is scheduled on Media's drain (`prepare_catalogue`, the build Stream's page starts — TMDB pages, shared by every account of the country and language) |
| Update — `email` | none: the mailbox client is opened to learn which mailbox the analysis reads (a token past its life is refreshed by the one refresh door) |
| Update or display — `sms` | none, except a sender never resolved in the book's revision, resolved through the cached contact book as on the SMS page |
| Update — every other kind | none (database or snapshot) |
| Settings, removal, restore, seen | none |

Nothing is read while no feed page is open: the page reads at its interval while visible, and again
on its return when an interval passed.

## Registers and cost

- An update files one consultation row per source read under the surface `feed`
  (`record_surface_consultations`); a display files nothing. Weather is filed and billed by its own
  doors, never a second time.
- No model is called: no token. The one billed read is the weather's, billed by its doors and
  shown on the cards it fed (`FeedCard.cost`, owner rule ADR-272).

## Web — `apps/web/src/`

| File | Owns |
|---|---|
| `lib/feed/schemas.ts` | The answer's zod schemas (closed lists declared in `test_web_closed_lists_guard.py`). |
| `lib/feed/view.ts` | What the page shows: removed cards left out, the chosen kind, the slice, the « last visit » milestone. |
| `lib/feed/facts.ts`, `when.ts`, `days.ts` | A card's words from its facts, in the app's language and the account's zone. |
| `lib/feed/targets.ts` | The page a card opens, gated by the destination's availability. An article opens in News through News' own address (`newsArticleHref`): the article at its revision, or the saved copy, as the server's card names it (`feed/sources/news.py`); the article alone opened News' « no longer available » page (2026-12-16). |
| `lib/feed/kinds.ts` | Each kind's icon and tone. |
| `hooks/useFeed.ts` | The read, the refresh, the next read at `next_refresh_at` (paused while hidden); the page opens on the kept feed, its read then a re-read. |
| `lib/feed/kept.ts` | The feed the last read left in the browser for its account (ADR-422 amendment 2026-12-19): read back at the next visit, the removals and the last visit written into it, dropped with the session (`client-storage-purge.ts`). |
| `hooks/useFeedSeen.ts`, `useFeedDismissal.ts`, `useFeedPreferences.ts` | The last card seen, a removal with « Undo », the settings. |
| `components/feed/` | The page, the card (`RowActions` + `SwipeRow look="neutral"`), the filters, the notices, the illustrations. |
| `hooks/useScrollNearEnd.ts` | The next slice drawn as the list's end nears (generic). |
| `lib/feed/search.ts` | The search: a card's words as the page shows them (kind, title, badges, facts, excerpt, sources' names; never an address), matched by `normalizeSearchText`. Nothing is read: the answer is whole. |
| `lib/feed/return.ts`, `components/feed/FeedVisit.tsx`, `feed-return-trip.ts`, `FeedReturnControl.tsx` | The way back to the feed (ADR-422 amendment 2026-12-17): the point a card's opening leaves (the card, its neighbours, its place in the window, the kind, the words, the slice, the visit's milestone), held in memory by the dashboard's layout per account; a destination's way back claims it, else the frame draws « Back to the feed »; the return restores the page at the card. |
| `components/settings/FeedSettings.tsx`, `FeedGroundChoices.tsx` | Settings › Feed: interval, depth, kinds shown, each kind's colour (swatches, two columns from `sm`), removed cards. |

### Search and the way back

The search narrows what the page holds — the kinds' counts, the days and the slices follow
it, the words found are marked, a status region says how many cards were found — and calls no
provider. Opening a card leaves a point; while the person stays where the card led, the
destination's own way back leads to the feed: the News reader, a meeting, a ticket, a Tools
detail or mail, a settings section on a phone, the Media dialog the card opened. Where nothing
claims the way back, the frame draws « Back to the feed » above the page. Whatever brings the
person back (the system's back, a page's way back, the header's link), the feed comes back at
the card, or at its first neighbour still listed, else at its top; going anywhere else ends the
visit. Nothing of it is written in an address or on disk.

### Opening at once

The browser keeps the last feed the page read, for its account (`lib/feed/kept.ts`, in
`localStorage` under `FEED_KEPT_STORAGE_PREFIX` + the account's id; ADR-422 amendment
2026-12-19), and the next visit opens on it — a reload, a return from another page, the next
morning — while the page's read leaves as before: its answer replaces the kept feed when it lands,
only the cards that changed changing, and is kept in turn. Only an answer schedules the next read.
The page's own reads, at the opening and at the interval, show no sign (never a skeleton, the
refresh control still; `aria-busy` tells assistive technologies): only the person's own refresh
turns its control (`useFeed`'s `forcing`). A removal the server confirmed, a card put back and the last visit the
page told are written into it, so the next visit shows neither a removed card nor an earlier
milestone; a removal confirmed after a read left stays out while a later answer still holds its
card. It is read through the answer's own schema (an entry an earlier build wrote in another
shape is dropped) and dropped past the feed's depth, when a feed setting is saved, at logout,
when the server ends or revokes the session (`redirectToLogin`) and as soon as another account
signs in on this browser (`purgeOwnedClientStorage`). The first visit on a browser, and the first
after a setting is saved, load as before. The server is unchanged: its update, its display and
their provider calls are what they were; the kept feed reads nothing.

## Settings

`FEED_ENABLED`, `FEED_SOURCE_CAP`, `FEED_RESPONSE_CARDS_MAX`, `FEED_SOURCE_TIMEOUT_SECONDS`,
`FEED_FORCED_REFRESH_MIN_INTERVAL_SECONDS`, `FEED_UPCOMING_HOURS`, `FEED_CINEMA_DAYS`,
`FEED_ENTRIES_RETENTION_DAYS`, `FEED_KEPT_GRACE_SECONDS` (`core/config/feed.py`).

## Observability

`feed_update_duration_seconds{forced}`, `feed_source_status_total{kind,status}`,
`feed_dismissals_total{act}`, on the « Feed » row of the briefing dashboard
(`25-briefing.json`).
