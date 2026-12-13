# ADR-414: A provider call is spent on what changed

**Status:** Accepted, 2026-12-09. Owner report of 2026-12-09 (a few deletions in a row on the
Tools' mail screen, then seconds during which nothing answered), then the owner's request: « une
gestion optimisée des appels aux API, tant pour des raisons de quotas que de simple raisons de
traitements par l'application, et puis une question de principe — à condition de ne dégrader ni le
bon fonctionnement technique, ni fonctionnel, ni l'expérience utilisateur », for every tool and
every provider, written into the general good practices.

Plan and audit: [provider-call economy](../superpowers/plans/2026-12-09-provider-call-economy.md).
Applies [ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md) (a figure is exact or
does not exist) and [ADR-271](ADR-271-One-Page-Load-One-Act-Of-Reading.md) (one act, joined).
Complements [ADR-254](ADR-254-Embedding-Convergence-And-Shock-Absorbers.md) (a shock absorber sized for the burst): the
shaper bounds what is asked; this ADR decides what is worth asking. First applications:
[ADR-369 amendment 2026-12-09](ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)
and [ADR-317 amendment 2026-12-09](ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md).

## Context

Read in production, read-only, on 2026-12-09:

- **The incident.** Eleven moves and six read states of one account cost ~960 Gmail calls in five
  minutes; the acts themselves were 17 of them. Each move read every unread figure again (Gmail
  answers one label per call: 43 calls for this account) and the inbox analysis panel (one thread
  read per row). The account's own limiter (`BaseOAuthClient._rate_limit`: 600 calls per 60 s per
  account and connector type) made 55 calls wait, up to 10 s, the next deletion among them. Google
  refused nothing: the stall was ours.
- **The week.** Gmail 28,287 calls (unread figures ~10,600 of them), Calendar 14,785, Tasks 6,086,
  Contacts 559, Drive 538. More than 90 % of the Calendar and Tasks calls came from outside the
  screens: the moments detector reads the calendar every 5 minutes, one reader lists the
  calendars twice when the default calendar is named, the task lists are read again to resolve a
  name the same trigger already read. The limiter made 190 calls wait and refused 12.

The four read-only audits of the plan found the same few shapes on every provider: a whole view
read again after a local act; quasi-static data (calendar and task lists, a profile, a root id)
fetched again for each use; the same resource read several times for one trigger; per-item reads
where the provider says what changed; and nothing telling who spent a call.

## Decision

A provider call is spent on what may have changed, and every call is attributable.

1. **After an act, the screen reads again what the act may have changed, and nothing else.** The
   act knows where its items were and where they went; a read that cannot name what moved reads
   everything, as before, rather than guess (ADR-369 amendment 2026-12-09: `figuresMoved`,
   `UnreadScope`).
2. **One trigger reads a thing once.** A screen load, a job pass or a tool call that needs the same
   listing twice (a resolver, then a reader) passes the first answer down, or memoises it on the
   client instance that lives for that trigger alone: exact by construction. Where one screen asks
   the same thing through several routes at once, those readers say so and share one read across
   workers (`run_shared_flight`, ADR-271), a reader asking a fresh read never taking a copy
   answered before it began; every other reader keeps its own read, so nothing else waits on a
   claim. What the page already knows (a row's thread) travels with the request instead of being
   read again.
3. **Quasi-static data is cached where LIA can invalidate it**, never where the person would see a
   difference: a cache entry is retired by LIA's own write of that data, and what another device
   may change is either read live or validated by the provider's change signal.
4. **A change is learnt from the provider before anything is read again** where the provider
   publishes one (Gmail history, Graph delta, Drive changes, CalDAV sync tokens): a reading is
   reused while that signal says nothing touched it, and read again the moment it does.
5. **Nothing is reused by its age where the person would see the difference.** A reply sent from
   another device, a figure, a listing: an age-only cache hides them for its lifetime, which is a
   degradation, refused. A short validity is only for what the code already declares a reading of
   a moment AND no one can see stale.
6. **Every figure stays the provider's** (ADR-185): saving a call never replaces a read by an
   estimate.
7. **Every call is counted by its route and by who spent it.** The `operation` label names the
   route and never a resource (ADR-317 amendment 2026-12-09); a `caller` label (route, job, tool)
   follows in the plan's sixth lot, and each optimised journey keeps a call budget held by a test.

The review checklist of `CLAUDE.md` asks, for every plan and change touching a provider client or
a screen of the Tools, the calls each trigger costs and why each is needed.

## Consequences

- One deletion on the mail screen is expected to go from ~70 Gmail calls to ~20 (lot 1, an
  estimate from the code paths; it is measured in production, per route, once deployed); opening
  a message goes from at most five calls to two on Gmail and on Outlook, its three readers
  sharing one read and the conversation asked by the thread its row names (ADR-369 amendment
  2026-12-09); the panel's « answered » marks remain the plan's lot 3.
- The incident had a second cause on the page, not in the calls: the notices of three deletions
  stood unfolded over the fourth one's control until they left; they now fold into a stack
  (ADR-369 amendment 2026-12-09).
- The reads an act asks of a screen are serialized, one in flight: two quick acts must never
  land their answers out of order, the older figure over the newer (caught by review on the day,
  before any deployment: `useMailCounts`).
- What cannot be decided without a loss is the owner's to decide, said as such in the plan: the
  moments detector's cadence, a calendar list cached for background readers, the Drive feed's
  minimum interval.
- Rejected: Google or Graph HTTP batching to « save » calls (each sub-request is charged to the
  quota, and it would only evade our own limiter); raising the limiter (it would hide the waste);
  slowing a poll, a heartbeat or a routine (the person would see or receive later).
- Instrument: `connector_api_requests_total{connector_type, operation}`, read per route over a
  week, is how the plan was measured and how each lot is proven.
