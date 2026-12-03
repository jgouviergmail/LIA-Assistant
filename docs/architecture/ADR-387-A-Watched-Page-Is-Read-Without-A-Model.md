# ADR-387 — A watched page is read without a model

**Status**: Accepted, 2026-11-13.
**Date**: 2026-11-13

**Relates to**:
[ADR-322](ADR-322-One-Clock-Per-Routine.md) — a condition routine is checked by the system, and
fires on a NEW fact;
[ADR-326](ADR-326-Linear-Flatteners-And-Pinned-Fetches.md) — a validated URL is fetched on the
address the check saw, one validated hop at a time;
[ADR-324](ADR-324-A-Personal-Radio-A-Grid-Decides-Models-Only-Write.md) — the newsroom's public
fetcher, reused here;
[ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) — a bound the system enforces
is published to whoever writes the value;
[ADR-386](ADR-386-A-Signed-Call-Starts-A-Routine.md) — what comes from another system is data,
wrapped as such.

## Context

A person wants to hear when a price drops, when a product is back in stock, when a notice is
posted. Lot 23 of the programme drawn from hermes-agent (a price monitor: the model chooses once
what to read, a script reads it again with no model), approved by the owner with wave 5. LIA's
routines already wait for conditions the system checks (ADR-322) — the person's mail, tasks,
calendar, documents and the weather — but none reads a public web page.

## Decision

1. **A sixth condition: a page changes.** `page_change` takes the page's `url` (required) and an
   optional `contains`: only the page's lines holding that text are watched, case-insensitive (one
   character is a filter: `€`). A parameter another type reads stays refused (ADR-322's rule). The
   address is refused at the API boundary when its own spelling rules a public page out — scheme,
   host, a blocked name, a blocked literal address (`url_validation.literal_refusal`, the checks
   `validate_url` makes before any DNS, now its one implementation) — and when it carries
   credentials; no network call runs there. Its bound is the field's own (`maxLength`), so the
   assistant reads it in the schema.

2. **The system reads the page, with no model.** At the condition's own cadence
   (`SCHEDULED_ACTIONS_PAGE_CHECK_MINUTES`, phase-shifted per routine like every condition), one
   GET through the public fetcher every page in LIA gets (`radio.newsroom.fetch.fetch_public`):
   every hop validated and requested on the address the check saw (ADR-326), the decoded body
   bounded (`PAGE_WATCH_MAX_BYTES`), the whole read bounded in time, the reader named
   (`PAGE_WATCH_USER_AGENT`). The fetcher learns to carry a caller's name and the body's media type,
   nothing else. A person's watch of one page is not a crawler: `robots.txt` is not consulted, and
   the site sees one named request per check (two, one after the other, since the amendment of
   2026-11-30).

3. **A page is the lines a person reads.** The visible text, one line per block — the head,
   scripts, styles, templates and hidden blocks dropped, blanks folded, a repeated line kept once,
   the filter applied, `PAGE_WATCH_MAX_LINES` lines of at most `PAGE_WATCH_LINE_MAX_CHARS`, the
   total stated. Plain text reads line by line, JSON one value per line; a body that is no text is
   no page. The page is decoded the way a browser decodes it (the newsroom's `decode_page`), parsed
   in a thread, walked iteratively. Each line is a FACT keyed by what it says, hashed: the ledger
   stores no page text.

4. **A page's ledger is a snapshot.** A mail seen once stays seen; a page is ONE thing read whole
   at every check, and a line that comes back is news again (« in stock », sold out, « in stock »
   once more). So for `SNAPSHOT_CONDITION_TYPES` the ledger keeps exactly the lines on the page at
   the last served reading, forgets what left it, keeps an unserved new line new, and a reading
   that failed forgets nothing. Until a reading has been served (`last_fired_at`), the run is told
   that nothing from the page was reported yet — a first run whose turn failed is retried as a
   first report, never as news; and a usage ceiling standing a check aside before it read
   anything moves nothing but the reason.

5. **The run is shown the new lines, as another site's words.** The note follows the routine's
   instruction: a header (« N line(s) appeared … since it was last reported », or « nothing from it
   reported yet: what it shows now »), the lines wrapped by `wrap_external_content`
   (`watched_page`), bounded at `PAGE_WATCH_NOTE_MAX_CHARS` with the rest counted; a page holding
   more lines than a check keeps says so there, since a change past them is not seen. The words are a
   versioned lines file
   (`page_watch_lines`). What a page says can be what the routine reads, never what it obeys. A
   price threshold is the instruction's, judged by the run (« tell me if it drops below 300 € »),
   with « only when there is something new » keeping a run that found nothing quiet: no
   locale-dependent price parser in code.

6. **A failure is said, never read as « nothing changed ».** An address that leads to no public
   page at a check (a name resolving to a private address, a redirect to one) is `not_configured`
   — something the person can fix, nothing opened, no consultation filed. A page that did not
   answer, answered an error, was too large, too slow or not text — or, since the amendment of
   2026-11-30, whose two readings share no line — is `unavailable`, filed as a failed
   consultation of the `routine_condition` surface's `page` section (`web_fetch`).

## Consequences

- The form offers « A web page changes » with the page's address and the line filter; the address
  is checked before saving, the read itself states its limits in the hint. The assistant creates
  one through the same schema, which publishes both fields and their bounds.
- A first reading runs the routine once, with what the page shows: the person sees what is watched.
- A page drawn by scripts, or reserved to signed-in accounts, shows the read its static HTML: the
  watch reads what that HTML says — a challenge page included — and the run, which reads it as
  data, can say so.
- The daily cap of runs of a condition routine bounds a page that changes at every check.

## What this decision leaves, and says so

- No browser rendering: a page whose content only scripts draw is not read.
- No selector: a person narrows a page by the text of its lines, not by its structure. A CSS
  selector would be precise, and nobody — person or model reading the page as text — could write
  one that survives the page's next deploy.
- No before/after in the note: the ledger keeps hashes, not the page's text; the run reads what
  appeared, and the conversation holds what earlier runs said.
- No conditional request (ETag): most pages that change send none, and an unchanged page costs one
  bounded read an hour by default.

## Amendment 2026-11-30 — a page is read twice, through the client that pins it

Found on production: a person's watch of a shop's product page reported « last check failed: the
source did not answer » at every check, and nothing had reached the shop. The four checks (three by
hand, one scheduled) raised a `TypeError` within 90 ms, logged like a refusal
(`routine_condition_evaluation_failed`, `error_type=TypeError`, no code); reproducing the read in
the API container named the place.

1. **The read opens the client a pinned request requires.** v6.0.0 moved the pinning into the
   transport of `PinnedAsyncClient` and made `pinned_stream` refuse any other client (ADR-326
   amendment 2026-11-21). The page read still opened a plain `httpx.AsyncClient`, and its tests
   replaced `fetch_public`, so nothing asked: from v6.0.0 every watched page failed. `read_page`
   opens a `PinnedAsyncClient`; a test reads a page through the real `fetch_public` and
   `pinned_stream`, only the DNS answer and the wire replaced; and `pinned_stream` takes that
   client BY TYPE (ADR-326 amendment 2026-11-30), so MyPy refuses a plain one at every caller.

2. **A check reads the page twice and watches the lines both readings show.** Measured once the
   read worked, on the same page, readings 15 s then 30 s apart, the price unchanged: 2 of the 32
   lines holding the person's filter (`€`) differed every time. They were data blocks the page
   hides by a stylesheet class, which no reader of markup can know hidden, each carrying an offer
   id drawn per request. Read once, each was « new » at every check, and the routine would have run
   every hour up to its daily cap. The owner chose a second reading over remembering a line across
   checks: no delay for a real change, at the cost of a second request.
   - The readings run one after the other, never together, each a first visit on a client of its
     own (a cookie the first is given never shapes the second), each bounded by
     `PAGE_WATCH_TIMEOUT_SECONDS`. A reading that fails fails the check: watched alone, the other
     reading's volatile lines would be news again. The first that fails asks nothing more.
   - The lines kept are those both readings show, in the first one's page order, and
     `PAGE_WATCH_MAX_LINES` bounds them AFTER the comparison, the total counting them: a volatile
     line never takes the place of a watched one.
   - Two readings that share no line while one shows some are `unstable`: every watched line
     changed between two requests, or one request was served another page (a challenge, an error
     page). The check says it could not read the page (`unavailable`), and its ledger forgets
     nothing.

3. **A failure is said for what it is.** A source that failed says how in a bounded code: the
   briefing readers' `ConnectorAccessError` (`network`, `oauth_expired`, `rate_limit`…) and the
   page's `PageUnreadableError` (a fetch outcome, `timeout`, `not_text`, `unstable`), declared
   together as `SOURCE_FAILURES` and logged by that code at WARNING. Any other exception is a
   defect of the check itself: logged at ERROR with its traceback
   (`routine_condition_evaluation_unexpected_error`), the person still reading `unavailable`. That
   reason now reads « the source could not be read » in the six languages: « did not answer » was
   false for an `unstable` page, which answered twice, and for a defect, where nothing was asked.

Measured once deployed, on the owner's first report (« look at the price on Amazon and tell me
when it changes », told to notify only of something new): the chat showed the whole note under
the instruction as if its owner had typed it, the run took the instruction as a new request —
two web reads refused as too large, then a browser, 0.09 € of the run's 0.14 € — and a run with
failures to admit (ADR-303) is never « nothing new », whatever its model declares: a long answer,
pushed. Two more decisions follow.

4. **The thread shows the instruction; the model reads what started the run.** The facts that
   start an unattended run — a condition's note, the calls a webhook routine received (ADR-386) —
   are the run's context, never its owner's words. The engine composes what the model reads
   (`agents/api/trigger_note.with_trigger_note`: the instruction, then `[Trigger context]` and the
   note) and publishes the words the conversation shows; the archive door stores those
   (`archived_request`), on every attempt of a retried run. The graph and its checkpoint keep the
   note: a later turn can still be asked what started the run.

5. **Every trigger says the run is the routine's own; the page note says it was just read.** A
   routine's instruction is a standing order, and read as a new request it was set up again:
   measured the same day on the pipeline engine (0.012 € instead of 0.14 €), the planner took « tell
   me when it changes » for a request to create the watch and planned `create_scheduled_action_tool`,
   refused unattended — a failure to admit, so again no « nothing new » and a push. Every trigger's
   context now opens with ONE shared line (`routine_trigger_lines`, composed by
   `with_trigger_note`): the run is one of the routine's own runs, what it watches for is already
   watched, nothing needs setting up again — for every condition and for a webhook's calls, never
   a claim that a source needs no reading (a mail watch's note names the mails, it does not hold
   them). The page note adds what holds for a page alone (`page_watch_lines`): LIA has just read
   it, its lines are what it shows, it needs no second reading; a first reading says there is no
   earlier reading to compare with, so « tell me when it changes » finds nothing new on it.
   Guidance, not a lock: the act still refuses what nobody can confirm, and a run may read a
   source for what its note does not hold.

What this amendment leaves, and says so: a line that changes at the minute (a countdown,
« updated 3 minutes ago ») is shown by both readings and is still news at the next check; a
challenge page served to both readings is read as the page (see Consequences); a challenge page
sharing one line with the real page is not `unstable`, and its lines replace the page's in the
ledger until the next reading.

## References

- `apps/api/src/domains/scheduled_actions/page_watch.py` — the address a watch may keep
- `apps/api/src/infrastructure/scheduler/page_reading.py` — the read, the lines, the note
- `apps/api/src/infrastructure/scheduler/condition_evaluators.py` — `_eval_page_change`
- `apps/api/src/domains/scheduled_actions/condition_ledger.py` — the snapshot ledger, `last_read_at`
- `apps/api/src/infrastructure/utils/url_validation.py` — `literal_refusal`
- `apps/web/src/components/settings/ScheduledActionsSettings.tsx` — the form's page fields
- [SCHEDULED_ACTIONS.md](../technical/SCHEDULED_ACTIONS.md) — the routines and their conditions
