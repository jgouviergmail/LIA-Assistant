# ADR-401: Media — a country's TV guide and cinema read from declared sources, a kept film told once a TV day

**Date:** 2026-11-27  
**Status:** Accepted, amended 2026-11-28 (the page drawn phone first, a person's own alert, a
film's origin: see the amendment). Implemented in lots 0 to K of the Media programme, then N, L, M
and O
([design](../superpowers/specs/2026-11-26-media-section-design.md),
[plan and evidence](../superpowers/plans/2026-11-26-media-section-plan.md)); proven by unit tests,
PostgreSQL integration tests (the guide's generations, the airings door, the preferences, the list,
the alert's claims), the browser reference corpus of the chat cards and hermetic browser journeys
of the page, the settings and the home card. Technical reference: [MEDIA.md](../technical/MEDIA.md).

## Context

A person decides what to watch at two moments: tonight on television, and which film to see at the
cinema. The owner asked on 2026-11-26 for one place for both, in the person's language and country,
that never shows a wrong hour or an invented fact, that acts (remind me, add it to my calendar,
keep it for later), and that the assistant reads with the same facts as the page. It replaces the
« Video » study of 2026-11-20 (owner, Q2).

What was measured before any code (lot 0, 2026-11-26) decided most of what follows:

- **A guide's hours can be wrong by hours.** epg.pw labels China time as `+0000`: TF1's 20:00 news
  read at 03:00 UTC, France 2 and Arte seven hours off; no correction is global. xmltvfr.fr and
  epgshare01 give correct offsets for the countries they serve.
- **TMDB is not a cinema programme.** `now_playing` carries films not yet released, `top_rated` is
  all time, a detail weighs about 96 KB, trailers must be chosen, use is non-commercial with its
  logo and notice. There is no showtime source.
- **A title is not a film.** Of 40 TV films matched to TMDB, 62.5 % were unique and exact, 25 %
  homonyms, 7.5 % inexact, 5 % absent.

## Decision

### 1. A guide is a DECLARED source per country, qualified on fixed-time anchors

`domains/media/tv_sources.py` declares each country's XMLTV source with its timestamp policy
(`declared`, or `naive_local:<zone>`), zone, attribution, decompressed byte ceiling and image hosts;
a source is declared only after its raw times were read on fixed-time anchors (a national news at a
known hour). epg.pw is used only where nothing better exists, its defect declared. The operator may
override an address (`MEDIA_TV_SOURCE_URLS`), never the policy; an override for an undeclared
country refuses the boot.

The guide is parsed off the loop with `defusedxml`, bounded, normalized by pure functions, and
stored by GENERATION: a refresh claims its source with an owner token, writes a new generation and
switches atomically; a failed refresh keeps the last good one. A guide is refreshed only while
someone reads it (`MEDIA_TV_REQUESTED_WINDOW_DAYS`), by the scheduler leader.

### 2. The guide's days and evenings are computed on absolute instants, in the source's zone

A TV day runs 06:00 to 06:00 on the guide's clock; prime time is each channel's first programme in
the country's declared window; « tonight » is the evening under way or ahead
(`tv_windows.tonight_of`: past 01:00, the next one). Every view is computed on absolute instants
(ADR-318), so a clock change never moves a programme.

### 3. One door per read; the page, the tools and the cards read the same doors

The guide is read paged by CHANNEL with its exact total (ADR-185) on one database snapshot
(`tv_guide.read_guide`); where a film airs is read through ONE door (`tv_airings.airings_of`) that
says how far the guide reaches and where its identification of films stops (`undecided_from`), so
a film not found is « not known », never « nowhere » (ADR-292); the cinema is read through one
cache door over the instance's TMDB connector. The page, the assistant's tools and the chat cards
read these doors and nothing else.

### 4. TMDB is a keyless instance connector; matching never guesses

TMDB is a keyless connector of the instance (ADR-307) on its own key (`TMDB_API_KEY`), switchable by
the administrator, behind the instance's burst shaper (ADR-254) and one cache family. The cinema's
six views are defined from TMDB's lists by their regional release date (never `top_rated`). A TV
title is matched to a film by one deterministic rule shared per language (`media_title_matches`):
an ambiguous title is recorded as « none », never guessed. Images reach the browser only through a
same-origin proxy over opaque, signed references on declared hosts.

### 5. Two switches, and the person's records survive them

`PlatformCapability.MEDIA` (the section, its tools, its ingestion) and `MEDIA_AI` (every model call)
are opt-in by the deployment (`MEDIA_ENABLED`, `MEDIA_AI_ENABLED`) and switched by the operator
(ADR-280). The person's choices and kept films are records: readable under the switch, their
changes closed. Every surface reads one verdict (`mediaAvailable`): the header, the page, the
settings and the home card.

### 6. The AI writes reasons, never picks; one door bills every call

Tonight's picks are deterministic (`domains/media/tonight.py`, one implementation for the AI and
the home card). The model only writes a reason per pick, a plain-words search's filters (shown and
editable), a « why watch it » brief from sourced facts, or a translation into the person's
language; through one door (`domains/media/ai/door.py`) that asks both ceilings first (ADR-272),
bills the account, serves a kept answer for nothing, never retries, and shows the cost. Two slots,
`media_curator` and `media_translation`.

### 7. A kept film is told at most once a TV day, claimed before it is sent

The airing alert is the person's opt-in. The scheduler leader's sweep
(`infrastructure/scheduler/media_airing_alerts_runs.py`) reads, on the person's own hours and
clock, the guide's airings of their kept films; the earliest airing within the lead, not begun,
starting before the guide's identification stops, on a TV day of the guide no airing of the film
was told on, is CLAIMED by one conditional `UPDATE` (opt-in still on), committed, then sent through
the proactive seam, which claims and settles its action from the delivery's explicit result
(ADR-263). A broadcast the guide re-timed, a timeshift channel's copy or a second showing that day
is the evening the person already knows of. The tick's read of the guide is a `scheduled`
consultation in the person's register, beside its act. The four settings are checked together at
boot: an empty window or a lead shorter than the sweep's interval refuses it.

### 8. A link names what it opens

The Media page's address names its tab, view and day, and may name a broadcast (`channel`, `at`)
or a cinema film (`film`, a positive integer identity). The page opens it in its dialog once,
read whole, wherever the view's pages would put it, then the address names the view alone. An
identity-only film has no invented preview and cannot be kept before its title is read. The
home card and the airing alert open what they show.

## Consequences

- **What the section does not do, said in the product:** cinema showtimes (no source), streaming
  offers, group choice, a comparator, embedded trailers (an external link), implicit taste
  learning.
- **Costs:** the guide and TMDB are free for the instance within their terms; every model call is
  shown and billed to the account; the alert asks no model.
- **Privacy:** titles, queries and tastes stay below INFO (ADR-317); third-party prose is
  external content; TMDB's logo and notice, and each guide's attribution, are shown.
- **Operations:** refreshes, TMDB requests, matches, images, AI clicks and alerts are counted with
  their panels (dashboard 10); `task media:sources:measure` re-qualifies a source.

## Alternatives rejected

- **epg.pw for every country:** its hours are wrong by up to eight hours with no global correction.
- **Matching by best guess:** a homonym shown as « this film airs » is an invented fact.
- **The model choosing tonight's picks:** ranking is deterministic and free; the model adds reasons.
- **An alert per airing:** re-times and timeshift copies made the same evening ring twice.

## Amendment 2026-11-28 — the page is drawn phone first; a person sets their own alert; a film says where it comes from

The owner refused the page as delivered: on a phone it left empty areas beside small pictures,
cropped them, and scrolled its filters sideways over a scrollbar. Four decisions follow, each with
what was measured.

### 9. A picture is composed for its frame, and every still frame is 16:9

Measured on the 231 pictures of one evening of the French guide: 57 % are 16:9 stills, 43 % are 3:4
portraits, and a source weighs 106 KB at the median. The proxy now draws a picture for a NAMED frame
(`?variant=row|hero|logo`, `image_variants.py`, off the event loop, WebP): a still fills a 16:9
frame, a portrait is shown whole over its own blurred and dimmed fill, a logo is fitted with its
transparency. A card's frame weighs 9.7 KB at the median (23 ms to draw), a page's 23.5 KB, a logo
1.5 KB. A portrait frame was tried for a card's side and removed: it showed 38 % of a still's width
and cut the titles drawn on them (« a TéLé SANS FILTR… »). The page and the API share the frames'
names, held equal by a test.

### 10. The page is drawn phone first

- **Modes over views.** The API keeps its six TV views and seven cinema views (settings, links and
  the assistant name them); the page groups them into modes held on ONE row (`lib/media/modes.ts`):
  now, evening (its two parts), day (today or any covered day), grid; in cinemas (a selection in a
  native list), soon, my list. Nothing scrolls sideways; the first card begins in the first screen.
- **Filters fold behind one button**, their choices wrap, and what is applied is shown under the
  bar, each filter taken away by a press: nobody opens a panel to learn why a list is short.
- **One card per broadcast, the same whatever its moment.** On a phone the picture comes first, as
  wide as the card, the channel and the star laid on it; from `sm` it is as tall as the card, the
  text beside it. « On air » is said on the picture (what is left, how far it has aired), never in
  the words, so a broadcast over, on air or to come reads alike.
- **A detail is a sheet on a phone**, a dialog from `sm`.

Browser oracles hold it (`dashboard-media.spec.ts`): no page overflow at 390 and 320 px, no row of
controls scrolling on the X axis (the oracle is proven on a row drawn to scroll), the modes on one
row, the first card in the first screen, its picture 16:9 and as wide as the card.

### 11. The alert's lead and hours, and the reminder's lead, are the person's own

Four nullable columns on `media_preferences` (`NULL` follows the instance again); ONE door reads
them for the settings, the sweep and the page (`preferences.effective_alert`,
`effective_reminder_lead`), and the settings answer publishes each bound (ADR-184). The shortest
lead is the sweep's step in whole hours, enforced at the write and re-applied at the read, so an
operator widening the step never leaves a lead no look can honour. The hours are a window: two
different hours, sent together.

A short lead met closed hours: a film at half past midnight, a lead of two hours, hours ending at
ten — its two hours fall where nothing is told, and it was missed. At a person's LAST look before
their hours close, the horizon also reaches whatever starts before the first look that can follow
their reopening (`airing_alerts.told_until`): that film is told that evening. Nothing further is
brought forward. A first rule ran the horizon to the lead past the reopening; with the instance's
lead of twelve hours it told a film of three in the afternoon the evening BEFORE, earlier than the
person chose, and was withdrawn before it shipped. The once-a-TV-day claim (decision 7) is
unchanged. Proven on Paris and New York clocks, the step read from the settings.

### 12. A film's origin is its own record, read when asked, and what could not be read is counted

A TMDB list gives a film's original LANGUAGE only, which cannot tell the United Kingdom from the
United States nor Québec from France; the country is each film's own record (`origin_country`).
The cinema is narrowed by ONE origin of a closed vocabulary (`CinemaOrigin`: thirteen countries,
six parts of the world, each country in one part, checked at boot; Québec is a Canadian film whose
original language is French, the closest fact the catalogue holds). The origin is read only when a
view is narrowed to one, a few films at a time behind the instance's shaper, and kept a month.
Measured on France's 160 films showing: 9.3 s for the very first cut of an instance, 3 ms after;
18 American films, 91 French, 8 British, 6 Korean, 2 from Québec. A film whose origin could not be
read is left out and COUNTED (`origin_unread`, said on the page and to the model), never read as
« not from there » (ADR-303, ADR-185). The filter reaches the page, the assistant's tool and the
search in plain words, whose prompt lists the vocabulary from the enum.

Alternatives rejected: reading the origin when a list is built (the first visitor of the cinema
would wait ten seconds for a filter nobody asked for yet); the original language as a proxy
(wrong for every English- or French-speaking country); a scheduler job to warm the cache (a
subsystem for a cost paid once per instance).

### Also

A person keeps preferred genres for each tab (« My genres » applies them in one press); a
broadcast names its guests and its producers, a film its producers (measured on the guides: 2 883
guests for 525 directors in France, 15 148 producers in Germany).

A control's label never wraps and is never cut: the row gives way, decided by the browser from the
labels as drawn in the person's font and text size, never from a calibrated width (measured: equal
cells broke « En direct » at 320 px, a serif font broke two-word labels, the largest text cut a
mode at the screen's edge, the cinema's selection list cut its long labels on most phones). A
cinema this instance has not set up is a coded refusal (`service_not_set_up`), so that no page
offers a Retry the operator alone can answer.

## Amendment 2026-12-01 — Stream names a work, dates an offer and retains every paid gesture

Stream is Media's third tab beside TV and Cinema. It reuses the instance's TMDB client,
image proxy, personal preferences, watchlist, assistant catalogue and accounting doors.
It is a bounded selection, never an assertion that the whole streaming catalogue was read.

### 13. Identity includes the work kind; availability includes the country and access mode

`WorkRef(kind, tmdb_id)` separates films and series even when their numeric ids coincide.
The initial shared-list decision is superseded by section 17 below. Existing movie rows
retain their identity. Film-airing matching and notifications read Cinema movies only.
`WORK_VOCABULARY` declares the assistant's `film` and `series` projections; the new series
tools use the existing Pipeline/ReAct paths and context round trips, without a new graph node.

The declared platform registry admits exact provider ids and modes per country. Subscription,
free/ad-supported, rental and purchase offers remain distinct. A channel add-on cannot stand
for its parent platform. Offers are observations, not proof of the person's entitlement.
Typed genre filters and actual origin facts have one interpretation on the page and in tools.

### 14. A published generation cannot make its sources younger

The builder verifies bounded recent and best-rated cohorts. It uses a fallback only after
both source cohorts succeeded empty, never after failure. Immutable observations are dated
at the successful attempt's start. The minimum expiry across positive and negative dependencies
decides freshness; publication and pagination never renew it. Refresh rereads expired facts.
The last complete generation can keep serving while a replacement is prepared; a partial
generation states its missing sources. Origin revisions and pages retain their generation.

An instance-wide Redis authority owns admission, queue age, pacing and every HTTP attempt.
Owner token, epoch and monotonic fence condition heartbeat, completion and publication. A lost
owner stops effects; Redis failure refuses new admission, and restart requires quarantine before
new attempts. Builder and HTTP budgets compose instead of multiplying across workers. The
browser spends a bounded visible-time polling budget, with explicit gestures for new work.

### 15. A paid gesture is a durable PostgreSQL receipt, never a cache key

All Media AI POSTs require an account-scoped gesture UUID. The unique receipt is committed
before model work; the owner freezes resolved inputs and configuration, and uses the receipt's
run id through the existing quota/accounting door. Repeated inputs read the issue; conflicting
inputs refuse it. Even an answer served from cache closes the receipt, so later eviction cannot
make that gesture paid. Only the protected request digest and outcome metadata are retained.

Unknown outcomes cannot acquire another owner or relaunch a generation. The original owner may
settle its late result conditionally. Reloads and concurrent readers use the authenticated GET
door, including after AI is switched off. Redis holds the bounded-lived personal result, while
PostgreSQL retains the receipt through resets and cache loss until account deletion. Known
original cost, free rereading and uncertain cost have distinct UI states.

The typed-list and receipt migrations refuse a downgrade that would discard incompatible data
or replay protection. A future rollout suspends new AI work, drains old calls, migrates and
replaces all workers/clients before enabling AI again. Mixed old/new paid doors cannot claim
idempotency. The deployment sequence is documented in [Media](../technical/MEDIA.md).

### 16. Home and tonight read the same selection

Stored Stream preferences feed one deterministic selection, with a kept work preferred and at
most one film and one series. The home reads prepared cache only; a cold, stale, unavailable or
partial source is named. Expiry is checked again on server cache reads and in the visible UI.
The existing curator explains these picks in its one call. Favourite platforms are preferences,
never inferred subscriptions. Exact typed links open the observed country independently of
the background list's filters, and the same writer implementation serves each list separately.

Alternatives rejected: untyped ids; subscription inference from favourites; an unbounded
catalogue crawl; refreshing timestamps on publication; per-worker-only rate limits; Redis as
the paid-gesture authority; automatic retry after an unknown model result; a separate series
agent slot; warming the catalogue from the home card.

Evidence and limits: the [implementation journal](../superpowers/plans/2026-12-01-media-stream-implementation.md)
records behavioral TDD, disposable PostgreSQL/Redis failure and restart proofs, native tool
rendering and three-engine browser qualification. Mocked provider responses do not prove live
availability or entitlement; emulated browsers do not qualify physical devices or production.

### 17. Cinema and Stream keep independent lists (owner correction, 2026-12-01)

Membership includes `scope=cinema|stream` in addition to account, work kind and TMDB id.
One repository and account advisory lock enforce a separate published ceiling per list.
The same film can be kept and removed independently; a series belongs to Stream only.
Legacy film routes target Cinema, typed write routes target Stream, and typed reads accept
the scope explicitly. Film assistant tools publish this choice; series tools target Stream.
The browser owns one generic writer per list, including its pending intentions and recovery.

Cinema's saved list reads snapshots and displays no TV commentary. Film-detail airings and
the separate opt-in alert retain their existing purpose and consume Cinema film membership.
Media withdrawal keeps both lists readable without provider calls or mutations.

The old schema did not record a movie's originating tab. Migration preserves all historical
movies in Cinema and series in Stream, including saved dates and notification claims; it
cannot reconstruct missing origin evidence. Downgrade refuses any independently retained
Stream movie rather than merging or deleting its membership. Old workers must be drained
before migration and replaced together: they have no scope predicate and cannot safely
coexist with the new membership contract. No production rollout is included in this work.

### 18. A platform is named with its mark, a kept work says where it can be watched (owner review, 2026-12-01)

A platform is drawn with its logo wherever it is named: the filters' list, an applied filter,
a work's card, its offers, the settings' favourites. The logos are TMDB's provider pictures,
read through the signed image proxy (section 9) and published per region by the platforms
reference and per work beside its offers; a missing one is a lettered disc, never a hole.

« My list » says where each kept work can be watched. One bounded read lays the observed
platforms over the list (`worklist_offers.py`): the availability cache first, then at most
`MEDIA_WATCHLIST_OFFER_READS_MAX` missing observations per call, a few at a time, no session
held across a provider read. A long list therefore fills over a few calls (`pending`), and a
work whose offers could not be read is said « not verified », never « on no platform »
(section 14's distinction between an empty answer and a failed one).

The catalogue and the list are drawn mixed, or grouped by platform: platforms in ascending
alphanumeric order of their names, a work several offer standing under each, then the works
no followed platform offers, then the unverified ones. The choice is the device's, shared by
both lists; it changes no request.

TMDB's notice and logo, and JustWatch's credit, close **Settings › Media** instead of every
panel of the page. TMDB's terms ask for the attribution in an « About » or « Credits »
section of the application, which this is: the attribution is moved, not removed, and a
work's offers still name JustWatch where they are shown. Removing it altogether would breach
the terms the instance's key was issued under.

## Amendment 2026-12-02 — the catalogue is one list that says what it holds

Owner report: under « All », grouped by platform, Apple TV+ showed two works, and other works
of the same platform under the other selections. Read in the code, not guessed: a published
generation holds, per platform, four readings of ONE source page (recent and best rated,
films and series), `MEDIA_STREAM_CANDIDATES` works each; the four selections filter that one
generation; and the layout by platform grouped the PAGE on screen, so a platform showed the
few works that page happened to hold, the rest standing on the pages after it.

### 19. The catalogue has no layout by platform; « My list » keeps it

Section 18's third paragraph is withdrawn for the catalogue: its works are one list in the
selection's own order, and who wants one platform chooses it in the filters. « My list »
keeps the layout, because there it is read whole before it is grouped (`useWholeWorklist`):
each platform shows every kept work it offers.

### 20. A selection says what it holds, in the figures the server applies

`StreamPage.rules` publishes the thresholds the selections apply (the months « recent »
covers, the votes « best rated » needs, a gem's rating and votes); the note under the bar
states them, then that this is a selection and how fresh it is. A screen never restates a
threshold of its own (ADR-184).

### 21. A page is as long as its reader wants, and a work says when it was released

The page's length is the device's choice (twenty to a hundred works; the request already
accepted it), drawn beside the pager by the control the News feed uses
(`components/ui/page-size-choice.tsx`). A card and a sheet show the work's release date.
The date a work ARRIVED on a platform is not shown: the source's offers carry a provider, an
access mode and a logo, no date. Recording when LIA first observed an offer would be a fact
of its own (« seen on … since »), not this one, and is not built.

### 22. The page says what its AI cost today

Section 6's one door bills every call and section 15 keeps a receipt of every paid gesture:
the day is read back from them by function (`usage_today.py`, `GET /media/usage/today`) and
drawn at the foot of the page by the block News uses (ADR-402 amendment (h)). Media calls a
model only on a gesture, so the block holds no switch and says so.

### 23. A platform chosen under « All » is that platform's own catalogue

Owner rule (2026-12-02): « All should show the whole catalogue ». A generation cannot: it is
a bounded reading of every platform, and widening it would multiply every build by the size
of every catalogue for the few readers who page one of them. So the two questions are told
apart by what the reader chose (`stream_catalogue.window_of`): with ONE platform under
« All », and no origin filter, the page is a WINDOW of the source's own listing of that
platform for the region, most popular first, films and series alternated; anything else is
still a selection of the generation.

- **Read by a job, never in the request** (section 12 holds): the request keeps the window it
  wants and queues a `platform` job named by the window's digest; the job reads the source
  pages the window stands on, then each listed work's regional offers, and keeps the result
  as an observation with the source's own deadline. The page polls, as for a generation.
- **Exact pagination over two lists**: the first page of each type says its total; where a
  window falls in the films and in the series follows the alternation
  (`split_window`, proven against the merged order for every offset). The total is the
  source's, capped at what it serves (`MEDIA_STREAM_CATALOGUE_PAGES_MAX` pages of
  `MEDIA_STREAM_CATALOGUE_PAGE_SIZE` a type).
- **A listed work is shown only when its offers confirm the platform**, by the same
  admission as everywhere (`admitted_platforms`). What a page set aside is counted and said
  (`StreamPage.set_aside`); offers that could not be read are named, never read as absent.
- **A listing's pages are not frozen together** (`CATALOGUE_GENERATION`): each page is an
  observation with its own deadline, so nothing expires a reader's place in the listing. A
  day pin was written then withdrawn the same day: the source's order moves within a day
  anyway, and the pin only forced a restart at midnight. Only a place kept in a SELECTION is
  refused there (`generation_expired`).
- **« Check again » reads THIS window again**: a read names its window
  (`StreamRead.platform_window`), the gesture sends it back, and only a window still kept for
  that region and language is admitted.
- **The page after the one being read is prepared** (`_read_ahead`): one window ahead of a
  reader, never a chain, and a refusal of it never fails the page on screen. Measured on the
  development instance (France, forty works a page, 2026-12-02): a first reading waits 4 to
  8 s (the source's pages, then each work's offers at the instance's eight requests a
  second); with the read-ahead and twelve seconds spent on a page, the three following pages
  answered at once, as does any page already read within its three hours.
- **A cut is stated** (`catalogue_cut`): the source serves no further than its page bound
  and a page reaches no further than `MEDIA_CINEMA_OFFSET_MAX`, so the total is what can be
  paged and the page says when the source lists more (measured: one platform does).

- **A tool keeps the selection** (`read_stream(…, bounded=True)`): an assistant tool answers
  within its turn and cannot poll a page's job, so it reads the published selection, as
  before, and its answer says so (`catalogue_exhaustive: false`). Giving the assistant the
  listing would mean a tool that waits for a job: a decision of its own, not taken here.

Measured the same day: the platform whose two works under « All » started this amendment
lists 335; another 3 729.

What is given up, and said on the page or here: the source orders by a popularity that moves,
so two pages read hours apart may repeat or skip a work at their seam; an origin filter keeps
the selection, because the source cannot filter a listing by origin; and a page viewed costs
the reading of the next one, whether or not the reader turns to it.

### 24. « My genres » stands on the page

Owner request (2026-12-02): « My genres » leaves the folded filters. In the three tabs it is
the first chip of the line under the search bar, ahead of what is applied (since 2026-12-05,
a square on the search's line: see the amendment of that day); the panel keeps the genres one by one. It is drawn where the list on screen takes
a genre (not on Stream's « My list », nor during a title search), and a person who chose none
is shown where to choose them. On a phone the first card still begins in the first screen
(`dashboard-media.spec.ts`).

## Amendment 2026-12-03 — the section's AI files what it read, and an airing alert's notification is the person's

Owner request (2026-12-03): every News and Media act traced in the registers, in the right
category. Two defects of this section, measured on the development instance (seven AI clicks,
forty-four alert ticks, read only):

- **The section's AI read without a trace.** A click filed its decision (`media_ai`, `user`)
  and no consultation: the surface was declared a non-reader on the argument that the guide
  and TMDB are public, the very argument ADR-263 already refused for the interest sweeps (the
  register answers « which capability », not « whose data »), and the News AI files the
  article its model reads. A click now names what it reads through its own door
  (`MediaAIClick.read`, the bounded source phase as before): tonight's evening (`tonight`,
  read as the home card files `briefing:media`), a broadcast or the guide's channels
  (`guide`), a film (`film`), a series (`series`) — a search reads its tab's catalogue (both
  of Stream's). It is filed (surface `media_ai`, the person's authorship) once a model was
  paid, answer usable or not, under the run its decision is filed under; a kept answer asked
  no model and files nothing.
- **An airing alert's notification read as LIA's initiative.** The tick's reading of the guide
  and its decision are `scheduled` (decision 7); its notification was claimed `proactive` by
  the shared seam, which now takes the caller's authorship (ADR-263 amendment 2026-12-03): the
  alert says `scheduled`, and its line names the notification by its title (« À la télé » in
  French) instead of the task type.

Unchanged: the person's own clicks on the page (keeping a film, a filter, a setting) write
nothing in the registers (owner decision 2026-10-30), and the catalogue's own reads (Stream's
jobs, the guide's ingestion, the title matching) call no model and file nothing.

Evidence: `test_door.py` (what a paid click read is filed under its decision's run, a failed
paid call too, a kept answer and a call that spent nothing file nothing), `test_why.py`,
`test_tonight.py`, `test_search.py` (each feature names its catalogue), `test_airing_alerts.py`
(the alert's authorship).

## Amendment 2026-12-05 — « My genres » is a square on the search's line, a title is searched by Enter

Owner requests: « My genres as a simple icon button between search and filters » (TV, Cinema,
Stream), « no need for a search icon button » (Cinema and Stream, « as for TV »), and « no need
to show "Week of 2 to 8 Dec." » (Cinema).

1. **« My genres » is `MediaFilters.MyGenresButton`**: a 40 px square holding a heart, on the
   query bar between the search (and the section's AI) and « Filters », a toggle filled while
   exactly the person's genres are applied (`PRESSED_FILL_CLASS`, shared with the mailbox's
   toggles), a link to Settings › Media for a person who chose none. The line under the bar keeps
   what is applied alone (`AppliedFilters`); `QuickFilters` and `MyGenresChip` are gone.
2. **A title search has no button**: `MediaTitleField` is one field in a `role="search"` form,
   submitted by Enter (`enterKeyHint="search"`, a phone's keyboard shows its search key); a read
   still starts only from that explicit gesture, never while typing. The field shows « Search »
   alone; its name keeps what it searches. Where the keyboard was on a control that left, it goes
   to « Filters », else the pressed view (`panelFocusFallbacks`): never a field where typing
   would begin.
3. **The cinema's week is not said**: « Releases of the week » names it already; `WeekLine` and
   `media.cinema.week` are removed.
4. The mode switcher left the section: `components/ui/segmented.tsx`, shared with the News views.

Evidence: `MediaQueryBar.test.tsx` (Enter only, no button, the field's words),
`CinemaPanel.test.tsx` (the keyboard back on « Filters », no week line), `TvPanel.test.tsx`,
`StreamPanel.test.tsx`; in the browser `dashboard-media.spec.ts` (the square between the search
and « Filters », on their line), `dashboard-media-stream.spec.ts`, `media-unification.spec.ts`.

## Amendment 2026-12-05 (b) — « Why watch it » compiles what is said of a work, never its synopsis

Owner request: « Pourquoi le voir must stop paraphrasing the synopsis: a web search compiling
reviews, critics and anecdotes from specialised sites, the director's career written, references
to TMDB's pages of the works of the same director; be proactive ». It reverses lot H's rule
« say only what the facts say » for this one act: the facts are now also the specialised
sites' words and TMDB's pages of the makers, each held by the code.

1. **A kept answer first.** The answer stays the instance's, one per work and language
   (``media:ai:why``, its key now carrying ``MEDIA_AI_WHY_FORM``): what is kept is served before
   anything is researched, and costs nothing.
2. **Three searches, specialised sites only** (``media/ai/why_research.py``): the work's
   reception, the anecdotes of its making, its director's career (``core/i18n_media_research``),
   one after the other through the shared door ``connectors/public_search`` — the one News's
   explanation now uses too: the person's own Brave key, else the instance's search, else none.
   A result is kept only on a site declared in ``prompts/v1/media_why_sites.txt``
   (``media/ai/why_sites.py``: critics, aggregators of ratings and reviews, reference works; a
   site added is a line), a page belonging to its site through the one reading News's reference
   sources share (``web_content/urls.declared_site_holds``: a path prefix as whole segments), a
   few per angle; the kept pages are READ through the public fetcher
   under LIA's Media identity (robots.txt honoured, ``loop_robots``), each within its own wait,
   the whole within ``MEDIA_AI_WHY_RESEARCH_SECONDS`` inside the click's read phase; a page that
   cannot be read keeps what the search showed of it. The research never raises: « unavailable »,
   « empty » and « disabled » are said under the brief (ADR-292).
3. **The makers on TMDB** (``media/ai/why_people.py``): a film's directors, a series' creators —
   TMDB now names each ``Person`` by id — read through the cached TMDB door: their biography (in
   the reader's language, else English), and every work they directed or created; the model is
   handed the most noted, the latest first, the work itself left out, with their exact total.
   A broadcast matched to a TMDB film reads that film's directors, for this brief alone
   (``works.matched_film_people``): a translation of the broadcast reads no TMDB film.
4. **What is admitted** (``media/ai/why_answer.py``): a pitch (never the plot again), points of
   reception and anecdotes each citing a page handed to the model and quoting its own words — a
   point whose page or quotation is not found is set aside and counted (``core/quote_location``,
   typography alone forgiven, the locator moved out of News to serve both) —, a career written
   only when facts on the makers were given, and tips. Every bound is a constant stated in the
   prompt and held by the code (cut, never a refusal of the whole answer). The makers' other works
   shown are TMDB's facts, each opening TMDB's page; the sources shown are the cited pages,
   numbered again from 1.
5. **The register** files what the click consulted beside its decision, on surface
   ``media_ai``: the search that served (``brave`` or ``searxng``) and the pages read (``page``),
   a search that could not run or pages none of which opened filed as FAILED, never as nothing.
   A broadcast's matched film read on TMDB is filed as TMDB's films (``film``), FAILED only when
   TMDB did not answer, nothing at all when the instance switched TMDB off (it was never opened,
   ADR-280): the register holds one row per section, so a career that could not be read beside a
   film that was is partial, not a failure. A research whose wait ends counts the
   searches it made, never the ones it planned.

Cost: three searches (free on the instance's search; the person's own Brave key otherwise) and
a longer answer of the curator slot, billed to the click like every Media AI click; a held answer
costs nothing.

Evidence: ``tests/unit/domains/media/ai/test_why.py`` (held first and no research, pages and
makers handed, points held to their pages, a career without facts dropped, what was read and
what failed filed, a broadcast's film read for the brief alone and filed as TMDB's),
``test_why_research.py`` (declared sites and path prefixes, queries, kept results, page text, a
career's works and exact total, the research never raising, a wait that ends keeping what
answered);
``MediaAi.test.tsx`` (the parts, their sources and TMDB links, a research note).

## Amendment 2026-12-05 (c) — the query bar stays on one line

Owner request: « quand je clique sur mes genres cela passe sur 2 lignes → non, doit rester sur une
ligne, réduire la textbox de recherche si besoin ». Pressing « My genres » counted a filter on
« Filters », whose wider label wrapped the bar (`flex-wrap`, the search asking 12rem). The bar is
now one line at every width (`MediaQueryBar`): the acts keep their size, the search takes what
they leave and narrows, never wrapping.

Evidence: a layout only a browser measures, `dashboard-media.spec.ts` (TV then Cinema at 390 and
320 px, « My genres » pressed: every control's middle on one line, the search still wider than
40 px).

## Amendment 2026-12-05 (d) — a detail is centred on a phone too

Owner request: « Média - détail sur téléphone : fenêtre centrée verticalement ». The sheet rising
from the bottom of a phone (2026-11-27) is gone: a Media detail is the application's centred
dialog at every width (`media-sheet.ts`), and the sheet's rise (`.lia-sheet`) left the styles.

Evidence: `dashboard-media.spec.ts` (at 320 px the detail's middle is the screen's).

## Amendment 2026-12-13 — « today », « tomorrow » and « tonight » are the person's calendar

Production, 13 December at 02:09: « 2 films on TV tomorrow evening ». The plan was right
(`view='tomorrow'`), the answer was not: `query_window` and `tv_guide._view_day` counted
« tomorrow » from the TV day, still the 12th before 06:00, and read the 13th — the person's own
today, the date the model reads in its prompt. Two references for one word. Simulated on the
pure functions at 02:09: `TOMORROW` read the TV day of the 13th, and `PRIME` with no day the
evening of the 12th, already over, while `tonight_of` named the 13th. The plain-words search
read the same TV day as its « today ».

Decision: ONE reading, `tv_windows.view_day`, for the guide, its window and the search.

- `tomorrow` is the person's calendar tomorrow, and a day omitted by `day` or `grid` is their
  calendar today (`core/local_day.local_today`), the same date their prompt states.
- `prime` and `late` with no day read `tonight_of`: the evening still running until 01:00, then
  the one ahead.
- `live` still reads what airs now, in the TV day under way; a day the model names wins for every
  other view but `tomorrow`.
- The covered days (`covered_days`) start at the person's calendar today too: the page names its
  first day « today » and its second « tomorrow » (`lib/media/modes.ts`), and must name the days
  the guide and the model read. Before 06:00, the night still airing is the live view's.
- The TV day (06:00 to 06:00) only bounds what a day holds. The search's prompt states
  `Today` (the calendar) and `Tonight` in its dynamic part, never in its stable prefix; an answer
  with no guide names its day in the country's zone, no longer in UTC; `TvVocabulary.today`,
  read by nothing, is gone.

Tests: `tests/unit/domains/media/test_tv_windows.py` (00:30, 02:09, 05:59, 06:00 and 23:00 in
Paris, 02:09 in Auckland, the night the clocks go back) and
`tests/unit/domains/media/ai/test_search.py`. Replayed on the shipped code (the real router and
planner nodes, production's slots, the clock frozen at 02:09 on the 13th, 20 plans): 20
`view='tomorrow'`, each read by `view_day` as the 14th.

## Amendment 2026-12-17 — « Films of the director »: a work's makers, read through one door

Owner request: « beside "Why watch it", add "Films of the director", which reads and shows the
director's filmography, the latest first: the poster (opening the film's detail), the title, the
year, the genre ». A series' creators stand where a film's directors stand (« Works of the
creator »), and the assistant reads what the page shows.

1. **ONE door for a work's makers and their pages** (`domains/media/people.py`): who made a work
   (a film's directors, a series' creators, those TMDB names by id, within the sheet's own
   bound `MEDIA_CINEMA_DIRECTORS_MAX`), and each one's TMDB page — the works they directed or created, an adult work never —
   cached per person and language. « Why watch it » reads it too (`ai/why_people.py` keeps only
   what its brief makes of a career): no second reading of a person. A page cached before this
   form is a miss, never a misread.
2. **The works are read once asked** (ADR-414: a sheet opened reads nothing of them):
   `GET /media/works/{kind}/{tmdb_id}/makers` (`domains/media/makers.py`), behind the section's
   switch. The makers are read together, each one's works the latest first through ONE order
   (`makers.release_order`: a work with no date last, the identity breaking ties), cut at
   `MEDIA_MAKER_WORKS_MAX` with the exact total; genres are named in the reader's language for
   the kinds shown alone. A page TMDB could not read is `unavailable`, never « no work »; a
   work none of whose makers TMDB names by id says so. No model, nothing billed: TMDB is the
   instance's keyless connector, and the page's read is the person's own
   (`effects/direct_client_callers.py`).
3. **The shelf is the section's own** (`components/media/WorkMakers.tsx`): the film sheet, the
   Stream sheet (a series' creators, a film's directors) and the sheet of a broadcast matched to a
   TMDB film offer it, with or without the section's AI, as a fold (`Disclosure`) closed on
   arrival: its first opening reads, and it folds again and reopens on what was read (owner
   request: « the directors' films must fold »); another work drawn in the sheet starts folded. Each maker's works stand on the lists'
   grid and poster card (`POSTER_GRID`, `PosterCard`): the first `FIRST_WORKS_SHOWN`, the others
   on a press;
   the year and the genres under the title, a « Series » badge; the work shown is marked and
   opens nothing. The TV guide matches no series to TMDB (none of the 1,124 measured on the dev
   stack), so a broadcast offers it for a matched film alone.
4. **A poster opens its work in place of the sheet** (`media-opener.ts`, owned by the page): a
   film in the current tab's sheet when that tab shows films, else Cinema's; a series in Stream's.
   The sheet starts again at its top, its title holding the keyboard the pressed poster held
   (`MediaWorkHeading`). A newer request makes whatever dialog a panel had open give way, one
   door for the three panels (`use-requested-dialog.ts`); a sheet the feed opened still leads
   back to the feed when it closes (ADR-422 amendment 2026-12-17).
5. **The assistant reads the same door**: `get_film_directors_works_tool` (film agent) and
   `get_series_creators_works_tool` (series agent), from a work's TMDB id — a person's name alone
   is not searched. They answer `films` and `series` apart, each id in its own namespace and each
   a card of its kind, a work two makers made once (`made_by` naming both), and the makers with
   their status, exact total and cut; `limit` is bounded by `MEDIA_TOOL_MAKER_WORKS_MAX`,
   published (ADR-184). The voice does not hold them: a TMDB id is a handle it cannot name, as
   for the sheets' own tools.

Tests: `tests/unit/domains/media/test_people.py`, `test_makers.py`, `test_makers_router.py`,
`tests/unit/domains/agents/tools/test_media_makers_tools.py`; the web's `WorkMakers`,
`media-opener`, `use-requested-dialog` and `MediaWorkHeading` suites; the hermetic journey
« Films by the director » of `e2e/smoke/dashboard-media.spec.ts` at 320, 390 and 1280 px.
