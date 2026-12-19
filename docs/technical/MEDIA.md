# Media — TV, cinema and Stream

The « Media » destination gathers a country's TV guide, films showing at its cinemas and a
bounded selection of films and series on streaming platforms, in the person's language, with
three acts (a reminder, the calendar, separate Cinema and Stream lists), an
airing alert, a home card, the assistant's tools and cards, and an optional AI layer. Decision
record: [ADR-401](../architecture/ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md).
Design and evidence: [design](../superpowers/specs/2026-11-26-media-section-design.md),
[plan and progress log](../superpowers/plans/2026-11-26-media-section-plan.md).
Stream's [implementation plan](../superpowers/plans/2026-11-30-media-stream-plan.md) and
[qualification journal](../superpowers/plans/2026-12-01-media-stream-implementation.md) distinguish
the implemented contracts, local measurements and remaining deployment/provider qualifications.

## Switches and settings

| Setting | What it decides |
|---|---|
| `MEDIA_ENABLED` | The deployment ships the section (capability `media`, family `media`); off by default. |
| `MEDIA_AI_ENABLED` | The deployment ships the section's AI (capability `media_ai`); off by default. |
| `TMDB_API_KEY` | The instance's TMDB key (v3), used by Cinema and Stream; a missing key produces an explicit configuration state. |
| `MEDIA_TV_SOURCE_URLS` | Operator overrides of declared guide addresses (`FR=https://…;GB=https://…`). |
| `MEDIA_TV_SWEEP_INTERVAL_MINUTES`, `MEDIA_TV_REFRESH_INTERVAL_MINUTES` | How often the leader looks for a guide to refresh, and how often a read guide is asked again. |
| `MEDIA_AIRING_ALERTS_SWEEP_INTERVAL_MINUTES` | How often the leader looks for a kept film airing soon. |
| `MEDIA_AIRING_ALERT_LEAD_HOURS`, `_START_HOUR`, `_END_HOUR` | The instance's values of the airing alert: how far ahead an airing is told, and the hours of the person's own day it may be told in. A person who set none of their own has these. |

The operator switches both capabilities in the administration (ADR-280). The person's choices
(`media_preferences`) and kept works (`media_watchlist`) are records: readable under the switch,
their changes closed, and the section's own reads (the channels to add from, the cinema's genres)
are not asked while it is off. The four airing-alert settings are checked together at boot
(`core/config/media.py`): an empty window, or a lead shorter than the sweep's interval, refuses it.

### What a person sets for themselves

Each value is the person's own once they choose it, the instance's until then (`null` in the
row follows the instance again); the settings answer publishes what applies and the bound each
choice is held to (ADR-184), and ONE door reads them for the settings, the sweep and the page
(`preferences.effective_alert`, `effective_reminder_lead`).

| Choice | Bound | Read by |
|---|---|---|
| The alert's lead, in hours | From the sweep's step, in whole hours (`alert_lead_hours_min`), to `MEDIA_AIRING_ALERT_LEAD_HOURS_MAX`; a lead set before an operator widened the step is held to the step. | `airing_alerts.told_until` |
| The alert's hours (a pair; the window may wrap midnight) | Two different hours, sent together: one alone names no window. | `airing_alerts.within_hours` |
| How long before a broadcast « Remind me » rings | 0 (as it starts) to `MEDIA_REMINDER_LEAD_MINUTES_MAX`. | the page's reminder |
| Preferred TV genres, preferred cinema genres | The guide's genres; TMDB's genre ids, at most `MEDIA_FAVORITE_CINEMA_GENRES_MAX`. | « My genres », one press on each tab's page, the heart between its search and « Filters » |
| Stream view, work kind, favourite platforms and typed genres | The declared view, platform and `(kind, genre_id)` vocabularies; bounds published by the settings response. An empty platform preference means all platforms. | Stream's initial view, filters and the shared tonight selection. A preference does not declare a subscription. |

A short lead and closed hours would lose a film of the night (half past midnight, two hours ahead,
hours ending at ten: its two hours fall where nothing is told). At the LAST look before a person's
hours close, the horizon also reaches whatever starts before the first look that can follow their
reopening, so that film is told that evening — and nothing further is brought forward: a film of
the next afternoon is told the next day, no earlier than the person chose (`told_until`, proven on
Paris and New York clocks).

## Backend — `apps/api/src/domains/media/`

| Module | Responsibility |
|---|---|
| `countries.py`, `tv_sources.py` | The served countries (zone, release weekday, prime window) and the declared XMLTV source of each, with its timestamp policy, attribution, byte ceiling and image hosts. |
| `xmltv_parser.py`, `tv_normalization.py`, `tv_genres.py` | A bounded streaming parse off the loop (`defusedxml`), pure normalization (UTC instants per policy, one-line text, declared https images, ratings, episodes), canonical genres from declared stems. |
| `tv_windows.py` | View arithmetic on absolute instants: the TV day (06:00→06:00 on the guide's clock), prime time, the late evening, `tonight_of` (the evening under way or ahead). |
| `tv_repository.py`, `tv_ingestion.py` | Generations: a refresh claimed with an owner token, written whole, switched atomically; the last good generation kept on failure. |
| `tv_guide.py` | The guide paged by channel with its exact total, on one snapshot (`guide_snapshot`); one broadcast named by its channel and start; the channel list. |
| `tv_airings.py` | Where a film airs: ONE door (`airings_of`), its coverage (`covered_until`) and where identification stops (`undecided_from`, `identified_before`). |
| `title_matching.py`, `title_match_repository.py`, `title_match_pass.py` | TV title → TMDB film, deterministic, shared per language; « none » recorded, never guessed; a bounded pass per sweep tick, soonest first. |
| `cinema.py`, `cinema_service.py`, `cinema_api.py` | The six cinema views from TMDB lists by regional release date; ONE cache door (`media:tmdb`) over the keyless connector; the listing paged with its total and its cut. |
| `cinema_origins.py` | Where a film comes from: a closed vocabulary (`CinemaOrigin`: the countries a person asks for, and the parts of the world), each country in ONE part (boot assert), Québec read as a Canadian film in French. A TMDB list gives the original language only, so the origin is each film's own record: read when a view is narrowed to one, a few at a time, kept a month; a film whose origin could not be read is counted (`origin_unread`), never read as « not from there ». |
| `images.py`, `image_variants.py`, `urls.py` | The same-origin image proxy: opaque references, guide images signed, declared hosts, bounded bytes, no redirect. A surface asks for a FRAME (`?variant=row|tile|hero|logo`): the server composes it off the loop (a portrait whole over its own blurred fill in a landscape frame, a logo contained with its alpha) and answers WebP, so a list never downloads a source to crop it (measured: 93 KB a source, 6-8 KB a frame). |
| `works.py`, `stream_platforms.py`, `stream_models.py` | Typed work identity, exact regional provider/mode membership, immutable observations and their freshness. |
| `stream_discovery.py`, `stream_build.py`, `stream_selection.py` | Bounded candidate cohorts, verified offers and deterministic selection; shared rating and cinema ranking rules. |
| `stream_admission.py`, `stream_admission_lua.py`, `stream_runner.py` | Cross-worker admission, FIFO queue, fenced ownership, HTTP capacity and restart quarantine. |
| `stream_cache.py`, `stream_reads.py`, `stream_service.py` | Immutable generations, source freshness, pagination and explicit preparation outcomes. |
| `stream_search.py`, `stream_details.py`, `stream_origins.py` | Explicit title searches, typed details, observed offers and actual country-of-origin facts. |
| `preferences.py`, `watchlist.py` | The person's choices (one atomic upsert) and kept works (a ceiling per list under the account's advisory lock); the Cinema film airing alert's claim (`claim_airing`). |
| `worklist_offers.py` | Where a kept Stream work can be watched: the availability cache first, then a bounded number of missing observations per call (`MEDIA_WATCHLIST_OFFER_READS_MAX`, `MEDIA_WATCHLIST_OFFER_CONCURRENCY`), each `known`, `pending` or `unknown`; no session is held across a provider read. |
| `tonight.py`, `stream_tonight.py` | Tonight's picks, ONE implementation: prime-time broadcasts, the cinema's best rated, kept films airing in the evening, and at most one Stream film and one series from a fresh cached selection. |
| `airing_alerts.py` | What one tick tells one person: hours, due airing, claim, words, push. The sweep: `infrastructure/scheduler/media_airing_alerts_runs.py`. |
| `people.py` | A work's makers (a film's directors, a series' creators, those TMDB names by id) and each one's TMDB page — biography and works, an adult work never — cached per person and language: ONE door, read by « Why watch it » and « Films of the director ». |
| `makers.py`, `makers_api.py` | « Films of the director » (ADR-401 amendment 2026-12-17): each maker's works the latest first (`release_order`, the one order), cut at `MEDIA_MAKER_WORKS_MAX` with the exact total, genres named for the kinds shown; a page TMDB could not read is `unavailable`, never « no work ». Route `GET /media/works/{kind}/{tmdb_id}/makers`, read once asked. |
| `ai/` | The AI door (`door.py`), its structured call (`llm.py`), four features (`tonight.py`, `search.py`, `why.py`, the translation in `answers.py`), refusal codes (`errors.py`), routes under `/media/ai`. |
| `router.py`, `schemas.py`, `models.py`, `views.py` | Routes under `/api/v1/media`, their schemas, the tables, the view vocabularies. |

Tables: `media_tv_sources`, `media_tv_channels`, `media_tv_broadcasts` (by generation),
`media_title_matches` (shared, no personal data), `media_preferences` and `media_watchlist` (per
account, purged with it and exported, declared in the user data map).
`media_ai_requests` holds each account's durable AI gesture receipt; it contains identity and
outcome metadata, not the person's prompt or the generated answer.

## Stream's selection and availability contract

`WorkRef(kind, tmdb_id)` names either a `movie` or a `tv` series. Equal numeric identifiers
across these namespaces are different works. Membership is unique on account, list scope,
kind and id. Cinema and Stream each have the published `MEDIA_WATCHLIST_MAX` ceiling; the same
film may be kept or removed independently. One repository and account lock enforce both lists.
Legacy routes read and write Cinema; typed writes target Stream. Typed reads accept
`scope=cinema|stream` (default Stream); the film assistant tools accept the same scope with
Cinema as their compatibility default. Series tools target Stream. Cinema's list uses saved
snapshots only, without guide queries or TV commentary. Its legacy TV fields remain null for
response compatibility. Film details and the separately enabled airing alert keep their own
TV behavior; those readers use Cinema films only. The assistant retains the `film` domain
and adds `series` with result key `series`, through `WORK_VOCABULARY`.

The provider/mode table in `stream_platforms.py` is the membership authority. Netflix, Canal+,
Prime Video, Disney+, Apple TV and HBO Max require a declared subscription offer; ARTE and
France.tv require a free or advertising-supported offer. Channel add-ons, rental and purchase
do not establish membership. The detail sheet still shows those other access modes separately.
An observation is regional and dated; it cannot promise entitlement or playback.

Discovery requests bounded recent and best-rated cohorts for each platform and work kind,
then verifies each candidate's regional offers. A fallback is eligible only after both cohorts
successfully returned empty. Provider failure is never an empty catalogue. The result is a
selection, not a census of a platform's entire catalogue; examined, rejected, missing and cut
counts travel with it. Countries of origin come from work details, never the original language.
The precise bounds live in `core/constants.py` and `core/config/media.py`.

One platform chosen under « All », with no origin filter, asks another question: what that
platform offers (ADR-401 §23, `stream_catalogue.py`). The page is then a window of the source's
own listing of the platform for the region, most popular first, films and series alternated,
read by a `platform` job named by the window's digest. The total is the source's
(`catalogue_exhaustive: true`); a listed work is shown only when its regional offers confirm
the platform, and what a page set aside is counted (`set_aside`). Its pages are observations
with their own deadlines, never frozen together; « check again » reads the window its read named
(`StreamRead.platform_window`), never the generation. The page after the one being read is
prepared one window ahead, and a listing the source cuts short says so (`catalogue_cut`).
Every other combination stays a selection of the generation.

An observation starts at the successful HTTP attempt's start. Publication, cache access and
pagination cannot extend its deadline. A snapshot expires at its earliest dependency, including
negative membership observations; equality is stale. Refresh rereads expired dependencies
only. Generations and origin revisions are immutable, and a late owner cannot replace a newer
publication. The last complete generation remains readable while another is prepared. Cache
retention is separate from freshness and is bounded by the configured retention ceiling.

An instance-wide Redis authority admits jobs and individual HTTP attempts. It bounds builders,
in-flight requests, pacing, FIFO length, queue age and operation duration. Retries must acquire
their own attempt admission. Each owner carries a token, epoch and monotonic fence; lost
ownership prevents later effects or publication. Redis loss refuses admission; a changed Redis
run id starts quarantine before new work. No SQL session spans this wait. The source client's
existing burst shaper retains its own documented fail-open policy; it is not the authority.

The browser distinguishes `ready`, `preparing`, `deferred` and `unavailable`, with freshness
separate from preparation. It polls only for a bounded amount of visible time per gesture,
pauses when hidden and offers an explicit retry. Reading a failed or expired attempt does not
re-arm it. Refresh and title search are explicit gestures. Pagination keeps the generation
and origin revision it started from.

## Durable AI gestures

Every Media AI POST (tonight, search, why, translate) requires a client-generated `request_id`.
The unique `(user_id, request_id)` PostgreSQL receipt is committed before model work. Repeating
the same gesture reads its issue; using that id with different normalized inputs is refused.
Omitted inputs remain omitted in the request identity: the admitted owner freezes its resolved
language, country, preferences, configuration and source facts once. Receipt identity protects
the request digest; it does not persist the free-form request text.

The same accounting door asks both usage ceilings and bills the receipt's run. A cache-only
answer also settles its receipt, so cache loss cannot turn an old free reading into a paid act.
What a click read is filed in the consultation register under that run, as the person's
(surface `media_ai`: `tonight`, `guide`, `film`, `series`), once a model was paid, its answer
usable or not; a kept answer asked no model and files nothing (ADR-401 amendment 2026-12-03).
`GET /media/ai/requests/{request_id}` is authenticated, owner-only and read-only, including while
Media AI is off. Browser storage retains the account-scoped gesture identity, never the private
request; remount and reload recover through GET. The slot's published deadline governs waiting.

The receipt states `admitted`, `succeeded`, `failed` or `unknown`. A lost or ambiguous outcome
never transfers ownership or authorizes another model call. Only the original owner may settle
a late result, conditionally; a new explicit gesture receives a new id. Provider-native retry
rules still apply within the original call. A known original cost is displayed once; an unknown
cost is never rendered as zero. Personal results have a bounded Redis lifetime, but receipts
survive cache eviction, Redis restart, conversation reset and capability withdrawal. Account
deletion removes them. Volume gauges expose the retained receipt table.

### Deployment and rollback

The migrations for typed lists (`b7e29c5d810a`) and AI receipts (`e35b790af612`) preserve existing
movie rows. A downgrade refuses incompatible series/preferences or retained receipts; it cannot
silently discard the authority that prevents replay. Before a future rollout, suspend new Media
AI production, drain old calls, migrate, replace every API worker and browser client, verify the
required-id protocol on each worker, then re-enable production. An old and new worker fleet
cannot claim this guarantee. A rollback must keep receipt-aware read and admission semantics;
leaving AI disabled is preferable to re-opening an unprotected paid endpoint. No deployment is
part of the local implementation journal.

The scoped-list migration (`a6c40e93b217`) preserves old films in Cinema and old series in
Stream. Earlier rows never recorded a film's originating tab; no reliable backfill can infer
it. Saved timestamps, snapshots and alert claims survive. Downgrade refuses Stream films
because the old key would merge independent membership. Drain all old Media requests before
migration and replace them together: an old reader has no scope predicate. The same constraint
applies independently of whether AI is enabled.

For development, Compose mounts the workspace manifests, lockfile, pnpm configuration and
patches read-only. The mounted web entrypoint checks every direct dependency against the
lockfile and performs a frozen repair when needed. This prevents a recreated image with older
root inputs from losing a newly declared package while retaining the mounted app source.

## Time

A guide's hours are read under its declared timestamp policy, then held as UTC instants. A TV day
runs from 06:00 to 06:00 on the guide's clock (`MEDIA_TV_DAY_START_HOUR`); prime time is each
channel's first programme of at least `MEDIA_TV_PRIME_MIN_MINUTES` in the country's declared window;
« tonight » is the evening under way until 01:00 (`MEDIA_TV_LATE_END_HOUR`), the next one past it. Hours are shown on the guide's clock, which a surface names when it is
not the reader's. A reminder is the person's native reminder (its wall time follows the person).

## Surfaces

- **The page** (`apps/web/src/components/media/`, route `/[lng]/dashboard/media`): TV, Cinema and Stream tabs, the
  address `?tab=&view=&day=` (`lib/media/url-state.ts`). A link may name a broadcast
  (`&channel=<source id>&at=<start with offset>`): the page opens it in its dialog once, read whole
  (it says a broadcast the guide no longer holds), and the address then names the view alone.
  It is drawn phone first (owner, 2026-11-27): the API's views are grouped into modes held on ONE
  row (`lib/media/modes.ts`: now, evening with its two parts, day, grid; in cinemas, soon, my
  list), nothing scrolls sideways, the filters fold behind one button with what is applied shown
  under the bar (`components/ui/filter-panel.tsx`, shared with News since 2026-12-01 and
  re-exported by `MediaFilters.tsx`), every broadcast of a list is ONE card of the same shape
  whatever its moment (« on air » is said on its picture), and a detail is the centred dialog at
  every width (a sheet rising from a phone's bottom until 2026-12-05, ADR-401 amendment (d)).
  The query bar keeps the search and its acts on ONE line (amendment (c)). The cinema is narrowed by genres and by ONE origin (a native list: countries
  named by the engine in the reader's language, then the parts of the world).
  A label never wraps and is never cut, whatever the person's font, text size or language: the
  ROW gives way (2026-11-28). A mode switcher (`components/ui/segmented.tsx`, shared with News since 2026-12-05) holds cells never narrower than
  their labels, in pairs, the second pair taking the next row when the row cannot hold them all;
  an evening's two parts leave the day's side rather than tighten; the cinema's selection list
  (`FittedSelect.tsx`) reserves its CHOSEN label, measured by the browser on an invisible twin,
  and the AI corner and « Filters » take the next row together when it does not fit beside them.
  Nothing is calibrated: four journeys of `dashboard-media.spec.ts` hold it in six languages,
  at five phone widths, in the widest fonts and at the largest text.
  Stream adds typed films/series, platform and origin filters, title search, its own watchlist
  and dated regional offer groups. `?tab=stream&kind=tv&work=<id>&country=<code>` opens a series
  directly, independently of the visible selection; `kind=movie` opens a film. Closing a detail
  restores keyboard focus. Opening a linked work does not replace the filters of the list.
  Cinema and Stream share poster geometry sized from the reader's font, complete poster
  framing, and a shared detail heading/trailer action. Catalogue filters are folded;
  Stream's saved list counts only its type filter. A return to browsing keeps the selected
  catalogue view and filters. Dated offer groups precede the longer Stream synopsis and
  credits. A title search is asked by Enter, with no button of its own (2026-12-05); closing its results returns focus to « Filters »; « Why watch it » compiles what specialised sites say of a work and its makers' careers on TMDB, each point held to its page (ADR-401 amendment 2026-12-05 (b)); « Films of the director » (« Works of the creator » for a series) is a fold, closed on arrival, whose first opening lists each maker's works on the lists' own shelf (it folds again, and reopens on what was read), a poster opening its work in place of the sheet, the sheet back at its top and its title holding the keyboard (`WorkMakers.tsx`, `media-opener.ts`, ADR-401 amendment 2026-12-17); completing a TV reminder
  returns it to the calendar action within the dialog, through the shared focus keeper.
  The three sections share `MediaQueryBar` and `MediaQueryControls`: modes, selection where
  applicable, then search, AI and filters. Cinema and Stream use the same explicit title-search
  field; typing never starts a provider read. Cinema's authenticated `/media/cinema/search`
  reuses the cached movie-search service and publishes the provider total and any cut. These
  results cover movies beyond the theatrical selection, stated above the results. A title search
  hides catalogue-only filters; closing it restores the prior selection and keyboard focus.
  An unconfigured Cinema source explains its absence without an ineffective retry; a transient
  read failure offers one. A new search never presents the previous query's results as its own.
  Stream distinguishes **format** (movie or series/programme) from **genre**. Documentary,
  animation and other provider categories remain typed by format, including when both formats
  share the same genre id. Applied genre labels name that format. Cinema and Stream saved lists
  share `SavedWorkRow`: complete poster, title, format and release date, with independently scoped
  bookmark controls. A single-page Stream list draws no pager or offer attribution.
  A filtered Stream saved list announces matching titles from the same API page and total,
  not the size of the whole collection. A format with no match offers a direct reset while
  remaining in My list; it never claims that the collection is empty. The reset hands the
  keyboard to Filters before the saved list remounts and reloads.
  A platform is drawn with its logo wherever it is named (owner, 2026-12-01): the filters' list,
  an applied chip, a work's card, its offers and the settings' favourites (`PlatformMark.tsx`;
  the logos are TMDB's provider pictures through the signed image proxy, published per region by
  `/media/stream/platforms` and per work in `provider_logos`; a missing one is a lettered disc).
  A kept work says where it can be watched: `GET /media/watchlist/works/offers` lays the
  observed platforms over the list (`worklist_offers.py`). It reads the availability cache first
  and at most `MEDIA_WATCHLIST_OFFER_READS_MAX` missing observations per call, so a long list
  fills over a few bounded calls (`pending`); a work whose offers could not be read says
  « not verified », never « on no platform ». The catalogue and My list are drawn as one list
  or grouped by platform, platforms in ascending alphanumeric order, then the works on none and
  the unverified ones (`StreamGrouping.tsx`, `lib/media/platforms.ts`); the choice is the
  device's, shared by both lists. Stream's four list filters (format over platform, country over
  origin) keep the width of what they hold on a desktop (`StreamChoices.tsx`). A clickable title
  changes colour under the pointer and is never underlined (Media and News alike).
- **The settings** (`components/media/settings/`): the country, the view each tab opens on, the
  favourite channels, the preferred genres of each tab, the airing alert (on or off, its lead, its
  hours) and the reminder's lead. An instance with no cinema set up says so where the cinema's
  genres would be, with no Retry: the cinema's routes refuse it with a CODED 503
  (`raise_service_not_set_up`, `detail.code = service_not_set_up`), which a page tells from TMDB
  not answering (a plain 503, which a Retry may cure). The section ends on the data's credits
  (`settings/MediaCredits.tsx`): TMDB's logo and notice, and JustWatch as the source of the
  offers. They left the page's lists on 2026-12-01 (owner); TMDB's terms ask for the attribution
  in an « About » or « Credits » section of the application, which this is — it is moved, not
  removed, and a work's offers still name JustWatch where they are shown.
- **The assistant**: domains `broadcast`, `film` and `series`, tools `get_tv_guide_tool`,
  `get_tv_broadcast_tool`, `list_cinema_films_tool` (by view, genres and one origin),
  `search_films_tool`, `get_film_details_tool` (directors, producers, countries of origin),
  `get_watchlist_tool`, `update_watchlist_tool` (reversible); cards `broadcast_card.py` and
  `film_card.py`, their words in `core/i18n_media_cards.py`, drawn by `lia-cards-media.css`.
  Stream adds `list_stream_films_tool`, `list_stream_series_tool`, `search_series_tool`,
  `get_series_details_tool`, `get_series_watchlist_tool` and `update_series_watchlist_tool`.
  « Films of the director » adds `get_film_directors_works_tool` (film agent) and
  `get_series_creators_works_tool` (series agent), from a work's TMDB id
  (`agents/tools/media_makers_tools.py`, manifests in `agents/media/makers_manifests.py`): the
  works apart by kind (`films`, `series`, each a card of its kind), a work two makers made once
  (`made_by`), the makers with their status, exact total and cut; the voice does not hold them
  (a TMDB id is a handle it cannot name).
  Both engines consume the same manifests, typed registry items, context serialization and
  source projection. No new graph node or model slot is introduced for the series domain.
- **Credits**: a broadcast keeps the roles the page can name, in its order
  (`xmltv_parser.CREDIT_ROLES`: director, actor, presenter, guest, writer, producer — the French
  guide names 2 883 guests for 525 directors); a film names its directors and producers.
- **The AI** (`MEDIA_AI`): tonight for me, a search in plain words, why watch it, a translation;
  slots `media_curator` and `media_translation`; both ceilings asked first, the spend billed to the
  account, a kept answer served for nothing, the cost shown.
- **The home card** (`briefing/media_card.py`, `MediaCard.tsx`): kept films airing tonight come
  first, then the section's TV picks, with identical airings shown once, then a separate cinema
  suggestion. Pictures use `MediaImage` and the existing proxy; the card exposes the sourced
  synopsis, genre, duration, start/end and rating, names the selection's channel pool and dates
  its evening. The shared media clock marks running and finished broadcasts without removing a
  focused row. The cinema poster opens its exact film (`?tab=cinema&film=<id>`), even outside the
  current listing; the dialog reads that identity before offering to keep a film with no preview.
- **Tonight for ONE person, and who reads it** (ADR-423): `person_tonight.read_person_tonight` is
  the section's door for a person — their country and zone (`person_place.py`, which the feed
  reads too), their favourite channels, their Stream choices, the titles they keep. It reads the
  operator's switch at call time, the person's choices on a session closed before any other read,
  and NOTES no read of the guide. The home card reads it, then asks the airings door for the kept
  films (which is what keeps a guide refreshed while someone looks); the heartbeat reads it and
  stops there (`heartbeat/media_context.py`): it tells the evening's picks, never that a kept film
  airs — the airing alert's to tell. The radio tells the home card's own section. A proactive
  discussion may start from the kept titles themselves (`media/discussion_source.py`, the list's
  own table, a consent off by default): an intention to watch, never a viewing. On the voice the
  guide, the cinema, the Stream and the lists are searchable; a detail read needs an identifier no
  voice can say.
  Guide, personal list and preferences links continue the journey. Cache-eligible for
  `SECTION_MEDIA_TTL_SECONDS` (TMDB is a slow source the progressive load never waits for), with
  no additional provider/model reads on the home. Source failures and partial counts stay explicit.
  Stream reads a prepared cached selection only, using the person's stored view, kind, typed
  genres and platform preferences. A kept work is preferred within that selection; otherwise
  the shared credible-rating rule applies. A cold selection is named, never warmed by opening
  the home. Both server cache reads and the visible card remove expired Stream picks. The AI
  tonight button explains the same choices in its existing single curator call.
- **The airing alert**: the person's opt-in; on their hours and clock, a kept film's earliest airing
  within the lead is told at most once a TV day of the guide, claimed before it is sent, through the
  proactive seam; the tick's read of the guide is a `scheduled` consultation of the register
  (surface `media_airing_alerts`), and its notification a `scheduled` action beside it: the
  person's instruction, deferred, never LIA's initiative.

## Observability

Counters on dashboard 10: `media_tv_refreshes_total`, `media_tmdb_requests_total`,
`media_tv_title_matches_total`, `media_image_fetches_total`, `media_ai_requests_total`,
`media_airing_alert_people_total`, `media_airing_alerts_total`. `task media:sources:measure`
re-reads a source's anchors.
Stream admission and outcomes are visible through `media_stream_jobs_total` and
`media_stream_http_admissions_total`; `media_ai_receipt_rows` and `media_ai_receipt_bytes` expose
receipt retention. All have consuming dashboard panels, without titles, queries or user labels.

## Privacy and attribution

No title, query or taste above DEBUG (ADR-317); third-party prose is external content; images only
through the proxy. TMDB's logo and notice and each guide's attribution are shown on the page
([NOTICE.md](../../NOTICE.md)).

## Proof

Unit tests under `apps/api/tests/unit/domains/media/` (and `briefing/test_media_card.py`), PostgreSQL
tests under `apps/api/tests/integration/domains/media/`, the chat cards in the browser reference
corpus (`tests/unit/domains/agents/display/card_reference_corpus.json`), web tests beside the
components, and the journeys `dashboard-media`, `settings-media`, `media-home` and
`chat-media-cards`, plus `dashboard-media-stream`, in `apps/web/e2e/smoke/`. The Stream journal
records real disposable PostgreSQL/Redis failure and restart tests, mocked provider transport
tests, strict browser network fixtures and the limits of those proofs. These do not assert
real subscription entitlement, physical-device behavior or production qualification.
The [interface unification journal](../superpowers/plans/2026-12-01-media-interface-unification.md)
supersedes the earlier [interface review](../superpowers/plans/2026-12-01-media-interface-review.md)
on UX consistency. It records the comparative journeys, shared controls and saved rows, title
search, typed genres, current build evidence and remaining qualification limits.
