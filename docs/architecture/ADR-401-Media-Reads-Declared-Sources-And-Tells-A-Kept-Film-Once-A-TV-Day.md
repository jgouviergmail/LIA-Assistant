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

The Media page's address names its tab, view and day, and may name a broadcast (`channel`, `at`):
the page opens it in its dialog once, read whole, wherever the view's pages would put it, then the
address names the view alone. The home card and the airing alert open what they show.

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
