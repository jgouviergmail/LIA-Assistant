# ADR-059: Browser Control Architecture (Playwright)

## Status

Accepted — 2026-03-19

## Context

LIA needs to interact with websites beyond simple page fetching (web_fetch).
Use cases: fill forms, search products on e-commerce sites, extract dynamic
JS-rendered content, navigate multi-page workflows.

## Decision

### Architecture: Connector pattern with autonomous ReAct agent

Browser control follows the same connector pattern as Wikipedia:
- Infrastructure in `src/infrastructure/browser/` (pool, session, security, accessibility)
- Primary tool: `browser_task_tool` — takes a natural language task, delegates to a
  ReAct agent that navigates, searches, clicks, fills autonomously
- Internal tools: `browser_navigate_tool`, `browser_snapshot_tool`, `browser_click_tool`,
  `browser_fill_tool`, `browser_press_key_tool` — used by the ReAct loop, not by the planner
- Activation via admin connector panel (no `.env` feature flag)

### Key decisions

1. **`--no-sandbox` in Docker** — Required because Docker containers don't provide
   user namespaces. Isolation is ensured by the container itself.

2. **CDP direct for accessibility tree** — `await page.context.new_cdp_session(page)`
   + `Accessibility.getFullAXTree`. Stable Chrome DevTools Protocol API (Playwright's
   `page.accessibility.snapshot()` is deprecated since v1.41). *Superseded by the
   amendment of 2026-12-06 (b): Playwright's AI snapshot and its references.*

3. **Session-per-user with Redis recovery** — Sessions are process-local (Playwright
   BrowserContext can't be serialized). Metadata (URL, title) stored in Redis with TTL.
   Cross-worker recovery: re-navigate to stored URL transparently.

4. **Autonomous ReAct agent** — The planner calls `browser_task_tool` with a natural
   language instruction. The tool runs `create_react_agent` (langgraph.prebuilt) with
   browser tools internally. This enables multi-step interaction (navigate → search →
   click → read) that a static ExecutionPlan can't achieve.

5. **Content extraction via `page.inner_text()`** — Navigate returns visible text content
   (not raw AX tree). Tries semantic HTML5 containers (`main`, `article`) first, falls back
   to `body`. The AX tree is reserved for `snapshot` (interaction with [EN] refs).
   *Superseded by the amendment of 2026-12-06 (b): navigate returns the page view; the
   text is read whole on demand.*

6. **Anti-detection** — Chrome UA, `navigator.webdriver` removed, `AutomationControlled`
   disabled, locale/timezone from user preferences. Generic cookie banner auto-dismiss.
   *Superseded by the amendment of 2026-12-06 (c): the User-Agent follows the engine, no
   init script, cookie banners refused, never accepted.*

## Consequences

- Browser is the most resource-intensive agent (Chromium ~300-600MB RAM per session)
- Sites with strong anti-bot (DataDome, Cloudflare Turnstile) may still block
- ReAct loop adds latency (~15-60s per task) and token cost (~$0.01-0.03)
- Redis coordinates logical user sessions; container resource limits and measured
  workloads remain necessary for memory planning.

## Amendment 2026-10-02 — the engine is Debian's chromium package

**Measured.** Production ran Playwright 1.60's bundled Chromium 148, out of Chrome's
support since 2026-06-02 — four months of security fixes missing, in the container that
holds the secrets, with decision 1 above removing Chromium's own sandbox. Raising
Playwright does not close the gap: Chrome now ships a stable release every two weeks
(endoflife.date: 153 supported from 2026-09-08 to 2026-09-22) and Playwright every five
to seven, so the newest Playwright, 1.63, bundled a Chromium already out of support.

**Decision.** The API images install Debian's own `chromium` package (trixie-security,
amd64 and arm64) without its recommends and declare it through
`BROWSER_CHROMIUM_EXECUTABLE=/usr/bin/chromium`; `BrowserPool.initialize` passes it to
Playwright as `executable_path`, and Playwright (1.63) stays the driver. In the
production image that layer follows the provenance ARGs, which differ at every deploy
and release, so each build re-resolves the package: the engine is the stable release
Debian ships at build time, without a Playwright bump — and it ages, like every package
of the image, until the next build. The packages are signed, where `playwright install`
fetched an unchecked archive, and the package declares its own libraries, where the
image kept a hand-written list. Unset (a host run), Playwright starts its bundled build.

**Proven before adopting.** Playwright 1.63 driving Debian's Chromium 154.0.8037.92,
with the pool's arguments, on amd64 and on the production Raspberry Pi (arm64), in
throwaway containers: launch, `Accessibility.getFullAXTree` through CDP, click, fill,
screenshot. The bundled 153 passed the same probe — it works, it is just not supported.

**Consequences.**
- Playwright is released against its bundled build; it also supports driving Chrome's
  stable channel, which is where an engine one release ahead of its own stands. That is
  why the pair was measured (above) rather than assumed, and why a launch the driver
  cannot make any more is counted (`browser_errors_total{error_type="launch_failed"}`,
  dashboard 20), the driver it started is stopped rather than left running, and the
  engine that runs is logged at launch (`browser_pool_initialized chromium=… executable=…`).
- An empty `BROWSER_CHROMIUM_EXECUTABLE` reads as unset: compose hands an empty `.env`
  key to the process as an empty string, which would otherwise name a binary "".
- The sandbox stays off; moving the browser into an isolated container of its own is the
  next step (dependency programme, decision D7).

## Amendment 2026-10-15 — atomic admission and current context ownership

The pool reserves a logical user session before allocating its Playwright
context. A single bounded Redis hash (`browser:pool:registry`) stores the owner
UUID, recovery metadata and Redis-time expiry together. Each user's hash field
expires independently through [Redis hash-field expiration](https://redis.io/docs/latest/commands/hpexpireat/),
available in the Redis 7.4 provided by the current Compose and installer. A
no-effect capability/permission probe runs before any write; unsupported expiry
refuses admission instead of leaving a partly written, non-expiring record.
Admission and expiry
pruning are atomic; renewals, updates and release compare that UUID. A previous
owner cannot overwrite or delete a newer context's URL, and a reused PID does
not prevent recovery. Expired entries are pruned on every operation so another
user's renewals do not keep obsolete private metadata indefinitely.

Each pool maintains its own idle and ownership cleanup on every worker, without
depending on the scheduler leader. A context whose allocation lost ownership
is refused before it can be lent, with an attempt to close it. Failed or cancelled admissions attempt cleanup
without replacing their primary error. Shutdown waits for an allocation already
in progress, drains it and joins the local maintenance task. Recovery URLs and
titles have explicit bounds; an oversized URL is omitted rather than truncated
into a different request. The old per-user keys are read only as a transitional
URL fallback and expire naturally.

Same-user recovery retains the existing logical-session contract. Contexts may
overlap while ownership transfers or a worker is paused. Redis failure still
permits a bounded local pool for availability, so this is not a hard global
physical-memory guarantee. Redis recovery retires unregistered or superseded
contexts instead of reviving their metadata. All workers must use the same
coordination protocol and settings; mixed-version rolling operation is not
qualified here. The current Chromium arguments still disable its own sandbox;
container isolation has not been demonstrated equivalent to that sandbox.

Real Redis tests use independent pool owners and simulated Playwright contexts
to reproduce admission races, stale writes, PID reuse, expiry, cancellation,
shutdown and metadata bounds. They do not by themselves qualify a live Chromium
process or a remote website. Startup is coalesced across concurrent requests and
shielded from cancellation of an individual waiter. In-flight session operations
are excluded from idle retirement, with their activity clock reset on exit.
Shutdown attempts all resource closures before reporting the first failure.

The unused memory-limit setting, unsampled gauge and process-RSS helper have been
removed. The dashboard reuses the existing API-worker RSS sampler and labels it
as such; it excludes Chromium children and does not enforce a Chromium memory cap.

## Amendment 2026-12-06 — the network guard sits on the context and judges every hop

**Measured.** On Chromium 156 (the image's Debian package), a public page answering
`302` towards a loopback or private address was followed and READ with
`BROWSER_SSRF_ENFORCE=true`: Playwright calls a route handler for the FIRST URL of a
redirect only, on `page.route` as on `context.route`. The first request of a popup
escaped `page.route` (Playwright documents both). A WebSocket to an internal host and
a service worker registration went through; any URL containing « download » was
refused while a real attachment under another name was not.

**Decision.** `BrowserSecurityPolicy.guard_context` installs ONE `ContextNetworkGuard`
per browser context, before any page opens (`context.route` + `route_web_socket`):

- every request is judged at its URL (blocked scheme, non-public destination);
- a document is fetched one hop at a time (`route.fetch(max_redirects=0)`), each
  `Location` judged before the browser follows it; Chromium's own limit of 20
  redirects still applies, so the guard keeps no counter of its own (true of the FIRST
  hop only, measured on 2026-12-07: amendment (j) makes it true of every hop);
- a WebSocket is judged as its HTTP twin and closed before its handshake;
- contexts are created with `service_workers="block"` and `accept_downloads=False`;
  a document the engine would SAVE rather than show is refused by its headers, never
  by its address: an attachment, or a type outside what Chromium 156 shows, measured
  type by type (the text, image and media families minus Chromium's unsupported
  text types and TIFF, `+json` syntaxes, and seven application types; `+xml` is not
  generic). `test_the_file_rule_agrees_with_the_engine` holds the rule to the engine
  on every image build. A PDF, shown in a viewer no snapshot reads, counts as a file;
- a refused MAIN-frame document is remembered for its page (a refused iframe never
  refuses the page that embeds it), and each action answers for what happened while
  it ran: it starts by forgetting older refusals and ends by raising `BLOCKED_URL` or
  `DOWNLOAD_REFUSED` instead of reading Chromium's error page (a script sending a
  loaded page to a refused address included), then by refusing a page that stands
  on a non-public address;
- a site that fails (unreachable, reset, too slow) is a network failure, never
  counted as a refusal; a failure of the guard itself refuses (fail closed);
- report-only (`BROWSER_SSRF_ENFORCE=false`) relaxes a destination verdict for
  requests, WebSockets and the page check alike; a blocked scheme (whichever hop
  names it), a file and a guard failure are refused in every mode.

Refusals are counted in `browser_requests_blocked_total{reason}` (dashboard 20).
The destination check is injected (`BrowserSecurityPolicy(destination_check=…)`):
the real-browser suites hand it a loopback table (127.0.0.1 public, 127.0.0.2
internal) and assert that the internal service never received a request.

**Remaining, stated.** A sub-resource's redirect hops (image, script, XHR) stay
invisible to Playwright: such a request is blind, its answer never read by the
agent. The browser resolves a name again after the check (DNS rebinding). Both are
closed by egress filtering outside the browser process, the isolation step D7.

## Amendment 2026-12-06 (b) — the agent reads Playwright's AI snapshot and acts by its references

**Measured** (corpus pages and 9 real sites, Chromium 156). The CDP extractor resolved a
reference by `get_by_role(role, name).first` (substring, case ignored), then by
`page.locator(tag).first`: the third « Ajouter au panier » clicked the first product,
« Sale » opened « Wholesale prices », the second unlabeled field filled the first; on real
pages 8 references in 68 reached another element (12%). Its compaction dropped the
banner, navigation and complementary landmarks and every branch past depth 10: 1 to 33
actionable elements and no input field at all on 9 real pages, where the AI snapshot
holds 89 to 1,347 and the fields of 7. Frames were invisible; `navigate` returned text
without references, so every page cost a second call before any action.

**Decision.** The agent reads `page.aria_snapshot(mode="ai")` and acts through the
`aria-ref=` locator (`infrastructure/browser/page_view.py`, `session.py`):

- a reference names ONE element (`e12`; `f1e3` in a frame or a later document); each new
  document takes a new prefix (`e` → `f1` → `f2`…), so a reference read on a page left
  behind never names an element of the next one: it finds nothing, or Playwright
  rejects its frame. Both, and a reference the page does not have, are refused BEFORE
  the action (`MISSING_ELEMENT`), never after the action timeout; text that is no
  reference is `MALFORMED_REF`; `[E12]`, `ref=e12` are read as `e12`;
- the page view is LEAN: actionable controls, headings, landmarks, named images and
  cells, text cut at `BROWSER_VIEW_TEXT_CHARS`, lists folded past
  `BROWSER_VIEW_LIST_KEEP` items behind the reference that unfolds them (measured with
  100 and 12 on 2026-12-06: median 7.5k tokens on 9 real pages, every control and field
  of the full snapshot kept). Past `BROWSER_AX_TREE_MAX_TOKENS` it is cut at a line and
  the tool result states how many lines it hid (ADR-185);
- `navigate` returns that view (and the HTTP status of a document answered with an
  error); `browser_snapshot_tool(target, depth)` unfolds one element whole, addresses
  included; `browser_find_tool` searches the whole page; `browser_read_text_tool`
  reads text by the stated windows documents use;
- every page call is bounded (`BROWSER_ACTION_TIMEOUT_SECONDS`): a page whose renderer
  loops fails the step instead of holding the turn; the view is computed off the event
  loop.

**Removed.** `accessibility.py` (the CDP extractor), `BROWSER_ACCESSIBILITY_MAX_DEPTH`
(config, templates, live files), `BROWSER_CONTENT_ROLES`, and `BrowserAction`, a model
nothing read.

**Proven.** `test_perception_real_browser.py` (third of three identical buttons, the
second unlabeled field, a frame's field and button, a reference copied as `[E12]`, a
reference from a page two navigations back refused in under 2 s, a folded list unfolded
by its reference, a folded element found and clicked, a 404 stated, a frozen page
failing within its bound) and `test_page_view.py`.

## Amendment 2026-12-06 (c) — the agent acts like a person who waits, refuses and stays

**Measured** (corpus pages, Chromium 156). After a click, the session waited for
`domcontentloaded`, already reached: an SPA's result (800 ms fetch) was read 0.05 s after
the click, before it arrived. Every navigation waited `networkidle` up to 10 s (Playwright
discourages it; real pages went quiet in 0.7–4.2 s, a long poll never). The cookie step
clicked 26 substring selectors, « accept » first: « OK » matched « Book now » on a page
with no banner. A `confirm()` was dismissed in silence; a `<select>` could not be chosen;
every new tab was closed though the prompt promised to follow it; the User-Agent said
Chrome 131 while the engine's client hints said 156, and an init script turned
`navigator.webdriver` from Chrome's `false` into `undefined`. Two browser tasks of one
pipeline wave drove the session's one page and both failed.

**Decision.**

- **Waits** (`infrastructure/browser/completion.py`, a port of Playwright MCP's
  `waitForCompletion`, Apache-2.0, attributed in the module): after an action, a pause
  (`BROWSER_ACTION_SETTLE_MS`); a main-frame navigation is awaited to `load` then a quiet
  network bounded by `BROWSER_NETWORKIDLE_WAIT_SECONDS` (also after `navigate`); otherwise
  the requests the action started, bounded by `BROWSER_ACTION_REQUESTS_WAIT_SECONDS`.
  Every page call is bounded (`bounds.py`); the context carries default timeouts.
- **Consent** (`consent.py`, owner decision Q2): a banner is recognised by its container's
  attributes (or a modal whose text mentions cookies); inside, only an EXACT refusal label
  (`BROWSER_CONSENT_REFUSAL_LABELS`, six languages) is clicked; the browser never accepts;
  a banner without one stays in the view for the agent to refuse.
- **Dialogs**: held as a pending state, shown as the view, answered by
  `browser_handle_dialog_tool`; any other action is refused meanwhile (`DIALOG_PENDING`).
  Measured: `click()` stays blocked while a `confirm` is open, so an action races the
  dialog's opening and stops waiting there. `beforeunload` is accepted.
- **Tabs**: a tab opened during an action of the agent is adopted and becomes current once
  loaded; one opened between actions (a timer, an advertisement) is closed. A popup's first
  request has no frame yet: the guard keeps its refusal for the tab (`take_unborn_refusal`),
  which is closed with `BLOCKED_URL`. `browser_tabs_tool` lists, selects, closes.
- **Forms**: `fill(slowly, submit)`, `select_option` (by label, checked before acting),
  `fill_form` (every field checked before the first is touched); a secret field (password,
  card, one-time code) is refused (`SECRET_FIELD`); a covered element is refused at once
  (`COVERED`) instead of after the action timeout. `go_back`, `hover`, `drag`, `wait_for`.
- **Identity**: the User-Agent is derived from the running engine's version
  (`BROWSER_USER_AGENT` empty by default); no init script (`navigator.webdriver` stays
  `false`, the launch flag's value).
- **One task at a time per session**: the browser task's manifest declares
  `exclusive_scope="browser_session"`; a pipeline wave keeps one step per scope, the other
  runs in the next wave (`orchestration/step_scopes.py`), so its wall-clock bound only counts
  its run; the session's task lock covers agents running side by side. Measured parallel
  tabs were not adopted: on the Raspberry Pi a second heavy page costs memory the device
  lacks, and both tasks now succeed in turn.

**Proven.** `test_actions_real_browser.py` (26 tests: waits, page that never goes quiet,
engine identity, refusal clicked and nothing clicked without a banner, confirm held and
answered both ways, alert, new tab followed and refused when internal, select, slow typing
for suggestions, Enter, whole form, secret fields, covered button, hover menu, drag, waits
met and not, back and no history) and `test_step_scopes.py`.

## Amendment 2026-12-06 (d) — what a task reads, keeps and hands on

**Measured** (corpus pages and real sites, Chromium 156; the real reference resolver).
An action answered with the whole view repeated what the model had just read: an input
changes 0.25 to 10 % of a page's view. The task's result fed nothing: its manifest declared
`content`, its `structured_data` carried `url`, `title` and `task`, so a later step's
`$steps.step_1.content` raised `KeyError` and, embedded in a sentence, was kept as its own
text. Every page tool wrote a registry item that nothing inside the loop collected. The
thumbnail of each action's screenshot ran Pillow on the event loop (13 ms median, 23 ms
p95). A view was bounded by `BROWSER_AX_TREE_MAX_TOKENS` alone, whatever the model's
window. The five page-tool manifests (navigate, snapshot, click, fill, press_key) were never
registered (`catalogue_loader`); once the page tools left `browser_tools.py`, the
declaration guards found manifests no registered tool answered.

**Decision.**

- **Changes after an action** (`view_memory.py`, `page_view.view_changes`): after an
  action, the agent reads the lines that changed (`+` added, `-` removed) on the document
  it last saw whole. A new document (a new reference prefix), a new task, or changes past
  `BROWSER_VIEW_CHANGES_MAX_SHARE` of the new view's lines give the whole view; « nothing
  changed » is said. Earlier views stay in the history: nothing is withdrawn.
- **One view's share of the window** (ADR-286): a task bounds each view by
  `min(BROWSER_AX_TREE_MAX_TOKENS, window(browser_agent) × REACT_TOOL_RESULT_WINDOW_FRACTION)`,
  through the main loop's own function (`tool_result_token_budget`, `session.begin_task`).
  The loop itself closes before its window (ADR-083, amendment 2026-12-06).
- **The result hands its answer on**: `structured_data.content` is the agent's answer,
  unwrapped, as the manifest declares. An embedded `$steps.<id>.<field>` that names a step
  which ran without that field fails the step; a text that only looks like a reference
  stays text (`condition_evaluator._format_resolved_value`).
- **The prompt reads its numbers from the code**: the tool-round budget and the
  consolidation round derive from `BROWSER_REACT_MAX_ITERATIONS` (`tool_rounds_for`), the
  answer's language from `resolve_language`, and the open page is given as external data.
- **Page tools record nothing**: their views enter no registry; the task's result records
  the page the person sees. Pillow runs in a worker thread.
- **Removed**: the five dead page-tool manifests. The page tools are the task's own loop:
  they need the session the task holds and carry no catalogue entry. Their guards'
  exemptions went with them (`INTERNAL_DECLARATIONS`, `NOT_MOUNTED`, now empty).

**Proven.** `test_actions_real_browser.py` (changes after an input, a new document, a new
task), `test_page_view.py` (`view_changes`), `test_browser_task_output.py` (every declared
output, read by the real resolver), `test_embedded_references.py` and
`test_browser_task_outcome.py::test_a_small_window_bounds_every_view_of_the_task`.

## Amendment 2026-12-06 (e) — the pool yields, heals and sleeps

**Measured** (probes on Chromium 156). With one logical session per instance, an idle
session kept its place for the whole idle timeout (300 s): a second conversation was refused
`CAPACITY` for five minutes. A dead browser left the pool « healthy », every call failing
`TargetClosedError`; a launch that failed stayed failed until the worker restarted. Each
worker kept its Chromium for its whole life (480 MB resident at rest). The navigation limit
promised a forced close and refused instead, for ever, while each refusal restarted the idle
clock. The pool's lock covered the recovery navigation: another person's admission waited
3.5 s. The API containers ran without an init: every closed browser left zombies.

**Decision.**

- **An idle session yields its place** (`pool._yield_idle_locked`, `coordination` claim): a
  full pool retires the session ACTIVE longest ago, once idle past
  `BROWSER_SESSION_YIELD_AFTER_SECONDS`. Activity is a stamp of its own in the registry
  (`active_ms`), set by a tool call, a navigation and a task's lease, never by a worker's
  maintenance, which only keeps a record alive.
- **A task holds a lease** (`pool.leased`, around the browser task's loop): its heartbeat
  stamps the session well within the grace, so a full pool never takes a session a task
  drives. A renewal that finds the session owned elsewhere marks it lost: every later action
  refuses (`SESSION_MOVED`, in `run_page_tool`), and the next acquisition refuses too rather
  than hand the task a new page.
- **A dead browser comes back** (`_on_disconnected`, `_ensure_browser_locked`): its sessions
  leave the pool and the registry, and the next request relaunches it, at most once per
  `BROWSER_RELAUNCH_BACKOFF_SECONDS`; a failed launch is retried the same way. A worker's
  browser stops `BROWSER_IDLE_SHUTDOWN_SECONDS` after its last session (`stop_unused`) and is
  relaunched on demand. A tab whose renderer crashed leaves the tabs.
- **A worn-out session is recycled between two tasks**, on the page it showed, never during
  one (`BROWSER_MAX_NAVIGATIONS_PER_SESSION`).
- **The resume navigation leaves the pool's lock**: it runs under the session's action lock,
  so no action of its runtime meets a half-loaded page and nobody else's admission waits.
- **The API services run an init** (`init: true`, dev, production, demonstrator).
- Every event is counted (`browser_pool_events_total{event}`, dashboard 20).

**Proven.** `test_pool_lifecycle_real_browser.py` (a full pool yields its idle session and
never a task in progress, a lost lease stops the task, a closed browser is relaunched, an
unused browser stops and comes back, a worn-out session is recycled on its page) and the
registry rules on real Redis (`test_browser_pool_redis.py`: a record quiet past the grace
yields despite its worker's renewals; a record stamped active keeps its place).

## Amendment 2026-12-06 (f) — what real sites and real models measured

**Measured** (owner decision Q4, `task browser:tasks:measure`, `scripts/browser/measure_tasks.py`):
fourteen tasks through the production door (search and extract, categories, a chain of pages,
a search form, content loaded on click, a dialog, a new window, hover, a field enabled on
demand, a whole form, suggestions in a frame, a table), each judged by an oracle on what the
site states; two families, the tree before these amendments and after, two repetitions
(112 runs, 1.7 USD, 5.1 M input tokens).

| Family | Version | Passed | USD per passed task | Input tokens | Median calls / seconds |
|---|---|---|---|---|---|
| economical | before | 19/28 | 0.0039 | 1.48 M | 4 / 9.4 |
| economical | after | 27/28 | 0.0017 | 1.05 M | 4 / 9.2 |
| configured slot | before | 24/28 | 0.0351 | 1.47 M | 5 / 14.3 |
| configured slot | after | 27/28 | 0.0261 | 1.14 M | 4 / 12.4 |

Before, seven of the economical family's nine failures were ONE model call: the model wrote
its tool call as text, as the prompt's examples showed it (`[Tool Call: browser_click_tool(…)]`),
and the task ended having done nothing; the configured slot failed the prompt dialog (dismissed
in silence), the form (no list choice) and a chain. After, the only failures are a provider
error and a winner a page marks with an icon that has no accessible name: the agent said it
could not see it, where a model that answers from its own knowledge states the right film
without having read it.

**Decision.** The prompt's examples show only the thought of a turn, and its rules say a call
written as text is never executed; page actions made side by side run one after the other
under the session's action lock (`run_page_tool`). A mark with no accessible name stays a limit
of a view read from the accessibility tree, written here.

## Amendment 2026-12-06 (g) — an act that commits waits for the person

**Decided** (owner decision Q1 = a). The agent works alone until an act commits the person;
each such act becomes ONE confirmation card; once the person confirms it, it is sent and the
plan goes on.

**Measured** (corpus `forms.html` and `posting.html`, Chromium 156):

- A click on a submit control, or Enter in a field, can be read before it happens: the form it
  would send (its method and address, the control's `formmethod` / `formaction` first, a search
  role, the filled fields). A search and a GET query commit nothing; a contact form (POST) and a
  booking carrying a phone number (personal data) commit; `method="dialog"` sends nothing,
  and neither does a form its own checks find invalid (a required field left empty): the
  browser refuses to send it, so it commits nothing, where a card would have announced a
  sending that never happens.
- A form a script posts from a link escapes that reading, but its document POST reaches the
  context's route. Refused with `ERR_ABORTED`, it commits no error page: the page stays, its
  form filled (`blockedbyclient` draws Chromium's error page, and the form is lost).
- Playwright routes the first address of a redirect chain only: a 307 hop never reaches the
  route (removing the hop's permit left the 307 test green).
- Chromium draws a new multipart boundary for every request: a body compared byte for byte
  never matches its replay (the replay test is red without setting the boundary aside).
- A form a script sends with `fetch` is no document: neither the reading nor the route sees it.
  Review (the same day): the prompt's former line « never click binding purchase buttons » had
  gone with the hold, so such a control was now clicked — a regression this amendment
  closes below (the armed act), measured red without it. A route sees no `Sec-Fetch-Site`
  (neither `headers` nor `all_headers()`): a page's own site is read from the host.
- Re-measured on the bench the same evening, one family failed a task the morning's run
  passed: an audience tracker posts into its hidden frame on every page of the site, and
  the net, charging any frame's refused POST to the act, refused the NAVIGATION itself
  (« the page posted a form »), though the page had loaded. The same charge would have made
  a card of a click the tracker answered. And a booking widget another site serves in a
  frame paid on ITS site, which arming by the page's site let through (red on the corpus).

**Decision.**

- **Read before acting** (`infrastructure/browser/commitments.py`, `read_act`, a pure verdict
  `commits`): the page tools (a click, Enter, a field filled with `submit`) read what the act
  would send. A commitment (a form that is no search, and is posted or carries personal data)
  is not performed: the session keeps it for the task (`session.commitments`), the tool tells
  the agent « Not performed … » (`browser_tool_support.held`), and the task hands one
  `BROWSER_COMMITMENT` draft per act to the confirmation queue (`browser_commitments.drafts_for`,
  `pending_drafts`), shown one at a time (ADR-288). A search the act would post passes.
- **The post net** (`infrastructure/browser/post_net.py`, asked by
  `ContextNetworkGuard.on_request`): every document POST of the context asks it. A permit names
  ONE request — method, address and, for an act the net held, its exact body — and is spent by
  it; any other POST is refused with `ERR_ABORTED` and counted
  (`browser_requests_blocked_total{reason="form_post"}`). A POST refused during a click or an
  Enter is the second detector: the act becomes the same card (`held_commitment`, raised as
  `CommitmentHeld`), its body digest part of the fingerprint. Refused during any other act, it
  is said (`FORM_POST_REFUSED`). A POST answers to the act only when it comes from the page's
  own frame or from the frame the act's element lives in (`ContextNetworkGuard.begin_act`,
  named by the act's reading); the first such refusal names the act. Another frame's POST —
  a tracker's hidden frame — is refused all the same, in silence: nothing leaves, and the act
  is charged neither with a card nor with a refusal it did not cause.
- **The page stays as the card shows it** (`session._refuse_while_held`): once an act is
  held, every act that would change the page — a click, an input, a navigation, a tab — is
  refused (`COMMITMENT_PENDING`); reading stays. « Autonomous until a commitment » is held by
  the code, not only asked of the model: an act after it would leave the confirmed one on a
  page that is no longer there. The task hands its held acts up as it ends, under its lock;
  only the executor of a confirmed one acts on the page next. A retried act is still ONE card.
- **The armed act** (`commitments.arms`, `PostNet.arm` / `withholds`): a control outside any
  form whose words commit (`COMMITMENT_WORDS`, six languages: order, pay, book, send…; never
  add to cart, checkout, apply, remove), and a form its own script sends (no method, no
  address) that is no search, run ARMED: what the page sends to its OWN site with `fetch`
  or XHR, other than a GET, is refused and becomes the card (kind `send`). Its own site is
  the page's AND the act's frame's: a booking widget another site frames pays on the
  widget's site. Arming holds nothing by itself — a « Réserver » that only opens a window
  goes on — and any other site's send (an audience count, a payment token) passes. Every hold has a kind (`form`,
  `document`, `send`), and each kind is replayed its own way.
- **The page waits for the person** (`session.await_person`, `quiet_since`): a session
  whose cards are pending is neither retired nor yielded, and the owning worker renews it
  as active so no other worker takes its place, for `BROWSER_COMMITMENT_HOLD_SECONDS` at
  most (30 min); the executor releases it once answered. Before, a card confirmed past the
  5 minutes a quiet session lived replayed on no page.
- **The confirmed act** (`execute_browser_commitment_draft`, claimed and closed by the draft
  gate, ADR-263) runs in the discussion's session under its locks. An act read before it
  happened (`form`) is read again (the fingerprint: page, method, address, every non-secret
  value, the control); a `document` is checked on the wire, its permit admitting the exact
  body, the multipart boundary set aside; a `send` checks the page, the control and the
  values again, then runs unarmed, its sends passing — the person confirmed the act, not
  its bytes, which carry a script's nonces. Anything else sends nothing and says so
  (`BROWSER_COMMITMENT_STALE_MESSAGES`). The card is not editable: what it shows is the page's,
  and a change would send what the person did not read.
- **The prompt states it** (ADR-284): an act that sends a form the person stands behind is the
  agent's to attempt, through the page's own control for it, and is held; one whose result
  does not say « Not performed » WAS performed and is reported as done, never as awaiting;
  a secret field stays the person's (`SECRET_FIELD`).

**Limits, written.** A control whose words commit nothing (an icon, « Continuer ») that sends
to its own site by script, and an act whose site sends to another registrable domain (a
commerce API hosted elsewhere), commit unseen: the agent then reports the act as done.
The site is read from the host, two labels (three under a country's generic second level):
where the public suffix list knows better, the rule holds more, never less. A confirmed
`form` or `send` is reported performed when the act ran: whether the site accepted it shows
on the page it answers with. A click on the page whose script posts a form inside ANOTHER
frame is refused in silence, never carded: nothing is sent, and the act seems to do nothing.

**Proven.** `test_commitments_real_browser.py` (the rule on the corpus),
`test_commitment_execution_real_browser.py` (a confirmed form is sent once; a value changed
since the card sends nothing; Enter in a field), `test_post_net_real_browser.py` (a form a
link posts is held and the page stays; once held, the page is acted on no more; sent once
confirmed; a changed value sends nothing; a multipart form is replayed whatever its boundary; a
posted search passes; a « Payer » that sends by `fetch` is held — red without the arming —
and replayed once confirmed; a « Réserver » that opens a window goes on; a form its script
sends is held, a search its script sends is not; a tracker posting into its hidden frame
neither stops the page nor is charged to a click, nor gets through — both red before the
frame rule; what the act's own frame posts is held and sent once confirmed; a widget from
another site holds what its act sends home — red with the page's site alone),
`test_post_net.py` (the site rule, another site's send passing, both sites armed, another
frame's refusal naming no act, the act's first refusal naming it), `test_pool_lifecycle_real_browser.py` (a page waiting for its
person is neither yielded nor retired), and `test_browser_commitment_holding.py` (every page
act holds; a retried act is one card; the task hands one draft per act, read by both modes'
one reader, and keeps its page for the person).

## Amendment 2026-12-06 (h) — one sandboxed browser, behind its own way out

**Decided** (owner decision Q3): the engine leaves the API container.

**Measured** (Playwright 1.63, Chromium 156, Docker Desktop, 2026-12-06):

- The Python client has `Browser.bind()` (it has no `launchServer`): `bind(name, host, port)`
  answers `ws://host:port/<32 hex token>`. Several clients `connect()` at once, each in its own
  contexts (cookies apart); routes run in the client; CDP passes; `route.fetch()` leaves through
  the proxy the browser was launched with. Every client SEES every context of the browser
  (`browser.contexts`): the pool never lists them.
- In the API container Chromium has no sandbox (root, Docker's default seccomp profile: « No
  usable sandbox »). Under Playwright's seccomp profile (v1.63.0, verbatim) it starts for an
  unprivileged user under `no-new-privileges`, with `SYS_CHROOT` in the bounding set and nothing
  else (without it the sandbox's zygote dies); the renderer then runs under a seccomp-bpf filter.
- The composed `Settings` requires the API's secrets (`fernet_key`…): a process importing it
  needs them in its environment.
- Squid holds every IPv4 address in its IPv4-mapped form: `::ffff:0:0/96` in a deny list
  refused the whole IPv4 Internet. Without it, a public site passes (TLS tunnelled, its
  certificate checked end to end) while cloud metadata, loopback, a Docker name, a private
  CONNECT, an IPv4-mapped literal and port 25 are refused — the same verdicts on 7.2 and on
  6.6, the release the demonstrator already pins. Its descriptor tables, sized on Docker's
  limit, cost 160 MiB; bounded to 4 096, 16 MiB (7.2) and 25 MiB (6.6).
- After one navigation: the service 247 MiB, the proxy 16 MiB.

**Decision.**

- **The `browser` service** runs the API's image (`python -m src.infrastructure.browser.server`)
  as the image's unprivileged user (`appuser`, uid 1000, who owns `/run/lia-browser`), with an
  init, `cap_drop: ALL` + `SYS_CHROOT`, `no-new-privileges` and
  Playwright's seccomp profile (`infrastructure/browser/seccomp_profile.json`), on the internal
  network `lia-browser` alone. It reads none of the API's configuration, only its own variables
  (`server.py`), so no secret is ever in its environment; the package
  `src/infrastructure/browser` imports nothing when it is imported. It launches Chromium
  sandboxed (`BROWSER_CHROMIUM_SANDBOX`, false only on a host without user namespaces), its
  traffic through `browser-egress`, binds it, publishes `ws://browser:3000/<token>` whole in a
  tmpfs volume the API mounts read-only, removes it when stopped, and exits with a failure when
  its browser ends unasked: the restart policy starts another, with a new token.
- **The pool** connects to that address when `BROWSER_SERVER_ENDPOINT_FILE` names it, read at
  every (re)connection through the existing backoff; empty, a worker launches its own engine
  (the real-browser tests, a run without the service), through the same `launch.py`.
- **`browser-egress`**: Squid, the one reference the stack pins (the demonstrator's), with its
  own configuration (`infrastructure/browser-egress/squid.conf`):
  destinations judged after resolution, every non-public range refused, ports 80, 443 and
  1025-65535, TLS tunnelled and never opened, nothing cached or logged, its own way out
  (`lia-browser-outbound`). The API's guard still judges every URL; the proxy judges the
  socket, which closes the residual of the network guard's amendment (a sub-resource's
  redirect hop, DNS rebinding).
- Both directories ship with the release (`prepare-prod.ps1`, the self-host bundle;
  `deploy-prod.Tests.ps1` refuses a mounted directory either forgets).
- The demonstrator runs no browser at all (`BROWSER_ENABLED=false` in its four environment
  files; its API reaches its providers alone, through its egress allowlist).

**Limits, written.** The service holds one Chromium permanently (about 250 MiB) where a
worker stopped its own after idle; under use, one engine replaces up to four. The sandbox on
the Raspberry Pi (arm64, the user namespaces of its kernel) is proven at the first deployment,
`BROWSER_CHROMIUM_SANDBOX=false` the stated way out.

**Proven.** `test_browser_service_real_browser.py` (a worker drives the service's browser and
the guard still refuses an internal address; a stopped service leaves no address; a worker
reconnects to a service that started again, under a new token); the service in a container
with no API secret, sandbox on, a client connected (renderer `Seccomp: 2`), stopped cleanly;
the development stack end to end (a client on `lia-browser` reached a public site through the
proxy, `route.fetch()` included, and cloud metadata was refused); `task test:deploy` (201).

## Amendment 2026-12-06 (i) — a session moves between workers with its page

**Found** on the development stack's end-to-end proof of amendment (g), and true of production:
it runs four workers (`WEB_CONCURRENCY=4`), and a confirmation is a new request, served by any of
them. Three times in four the worker that served it did not hold the page: it claimed the
session in Redis (amendment of 2026-10-15) and opened a NEW context at the same address. The form
was empty, the act « stale », nothing left — safe, but the confirmation was broken. The same
loss struck a sign-in, which the person's takeover (owner decision Q5) depends on.

**Measured** (Playwright 1.63, the browser service of amendment (h), 2026-12-06):

- Another worker's connection lists every context of the shared browser and drives its page; it
  finds one by a cookie on a reserved domain (RFC 6761), read without a page and shown to no page
  of another site.
- Two connections' routes chain on one context, each in its own worker; after `unroute_all`, the
  other's alone intercept. A context outlives its creator's connection: a worker that dies
  leaves its contexts in the browser.
- Playwright gives a context's WebSocket routing to ONE connection (« Another client is already
  routing WebSockets ») and releases it only when that connection ends: `unroute_all` keeps it,
  and emptying its patterns does not uninstall it.
- A connection with no listener does not dismiss a dialog another connection holds.

**Decision** (`infrastructure/browser/handover.py`).

- **Every context carries its scope's mark** (`BROWSER_SCOPE_MARK_COOKIE` on
  `BROWSER_SCOPE_MARK_DOMAIN`), and every session record the identity of the pool holding it
  (`BrowserSessionInfo.worker_id`).
- **A worker taking a session over asks its holder to let go** (a `browser_handoff` message on
  the cross-worker channel, `cache/invalidation.register_message_kind`), waits for its word at
  most `BROWSER_HANDOFF_WAIT_SECONDS`, then **adopts** the marked context: its guard routes it,
  its listeners hear its tabs, the current tab is the one at the recovered address, and nothing
  is opened again. Unanswered, it adopts all the same: the holder is gone (its routes left with
  its connection) or late (its routes still refuse what its own net never permitted).
- **The holder detaches, never closes**: its routes and listeners leave the context (on the
  message, or when its maintenance or an acquisition finds the session taken). Only a session
  it still owns is closed when idle.
- **WebSockets stay with the connection that first routed them**: the adopted context's are
  judged by the holder's guard, under the same policy, until its connection ends; the taker
  takes the routing up at every acquisition and maintenance (`route_websockets`).
- **A marked context no live record names is closed** by whichever worker's maintenance finds
  it (`close_orphans`), its marks read BEFORE the records: a claim precedes its context. A
  session whose context closed under it (`context_lost`) is opened again at its address.

**Limits, written.** Without the service (each worker its own browser) nothing is shared and the
address alone moves, as before. A dialog pending at the instant of a handover is not seen by
the taker. While a live holder keeps an adopted context's WebSockets, the proxy of amendment (h)
is the second line behind its guard. The mark is part of the context's storage state: whatever
exports it filters it out.

**Proven.** `test_pool_handover_real_browser.py`, two pools on one real browser service: a card
held on one worker and confirmed on the other is sent once, on the page it was held on — and
nothing is sent with adoption switched off (the defect, kept as the witness); a context whose
worker died is closed and a live one kept; a session whose context closed is opened again; an
adopted page's WebSocket to an internal host is refused by its holder's guard, then by its
taker's once the holder's connection ends. `test_invalidation.py` (a kind reaches its handler,
a failing one is said, an owner that closed unregisters only its own).

On the development stack, between PROCESSES (2026-12-07): two API instances of four workers each
(production's `WEB_CONCURRENCY`), one Redis, one browser service, each request sent to the
instance named. A card held on one instance and confirmed on the other: the holder let the page
go 74 ms after the taker asked, the order left once (`browser_commitment_sent`). A sign-in handed
over on one instance, its live view served by the other (146 ms), the « go on » back on the
first, which read the secure area; the context closed once the discussion was reset.

## Amendment 2026-12-07 (j) — a redirect comes back as a new navigation, so every hop is judged

**Found** while measuring the person's takeover on large sign-in pages: the agent's browser could
not open `google.com` nor Google's sign-in page, which loaded in 0.2 s in a context without the
guard (same browser, same proxy). And the guard's claim above held for the first hop only.

**Measured** (Playwright 1.63, Chromium 156, 2026-12-07):

- A fulfilled redirect is followed by Chromium WITHOUT routing the next hop: on a three-hop
  chain the route saw the first address alone; a public page redirecting to a public page that
  redirects to an internal address REACHED it (corpus, no proxy).
- On Google's sites the hop after a fulfilled redirect is sent and never answered (CDP: sent,
  then cancelled at the deadline), whatever headers the redirect keeps (all, none but
  `Location`); the same technique works elsewhere (httpbin, chains of 1 to 3 hops).

**Decision** (`ContextNetworkGuard._forward_document`, `_relaunched`). A judged redirect is
handed back as a small document that replaces itself with its next hop (`location.replace`, no
history entry, the redirect's cookies kept): the next hop is a NEW navigation, routed, fetched
and judged like the first, hop by hop. Only an address of the web is relaunched, as a JSON
literal with `<` escaped; a 307 or 308 answering a POST (which a navigation cannot repeat) and a
hop to an application's own scheme are fulfilled as they came, their next hop judged once.

**Costs, stated.** Each hop is a brief document of its own (an extra round trip of the page);
the next hop's `Referer` is the redirecting address; a hop is navigated by a script, without
the gesture of a click. Behind a relaunched 307 or 308, the proxy of amendment (h) stays the
second line.

**Proven.** `test_network_guard_real_browser.py`: an internal address reached by the second or
the third hop is refused before it is sent; a public chain of three lands on its last page; a
POST answered `303` lands by GET; a hop to `javascript:` and an address carrying markup never run
a script; a redirect's cookie reaches the next hop. `test_security.py::TestRelaunchedRedirect`
holds the rule. On the development stack, through the product's own path: `google.com` and
Google's sign-in page open, as does Microsoft's.

## Amendment 2026-12-10 (k) — an act commits by what it carries of the person, and a call that asks goes on

**Decided** (owner decisions, 2026-12-09 and 2026-12-10).

- An act commits the person only through what it carries of THEM: a way to reach them
  (`contact`), or their account on the site (`account`). The shape of a form (« a posted form
  that is no search ») and every word list are withdrawn: they held a posted availability
  search and let nothing be told apart.
- Each such act is asked inside the browsing task, one card per act; nobody to ask, it is
  refused and said — never queued on a wait nobody ends.
- Once the person agreed, the journey goes to its LAST page and reports it; no other browsing
  task starts in the turn; the rest of the request finishes.
- A page handed to the person (ADR-403) is a pause of the same journey: given back, the task
  goes on with no message to type.

**Measured.**

- Production, 2026-12-09: a weekly routine reading the free slots of a public booking site
  failed. Its search is sent by POST; amendment (g) held it as a commitment; in a routine
  nobody answers, so the run ended waiting. Confirmed in a chat, the same act ended the turn
  on a « form sent » card: nothing read the page it led to.
- 173 real forms, oracle written first: the form-shape rule stopped at least 8 of 102
  consultations; the rule below stops none, and catches 46 of 51 sends — the 5 others carry
  nothing of the person. 68 of them are the fixture `real_forms.json`.
- 15 real browsing tasks through the product's code: 15 pass, the one order carrying a phone
  number and an e-mail is the only act held.
- A HITL resume keeps its run id and its call id: invoked again under the same effect key,
  the call was SERVED its first part's record instead of running (a test ledger that serves
  every repeated key, then real rows).
- A verdict stated before a report that says its act « awaits confirmation » was answered
  « still awaiting your confirmation » (real turn): the model reads last what it believes.
- In Pipeline mode a READING planned on the browsing task was refused three times as « a
  write nobody asked for », then sent to a clarification — before any page opened: the tool
  was filed as a known write by its category.
- A second browsing task run beside a held act navigated the one page away from it: the
  confirmation that followed found a page that had changed.

**Decision.**

- **What commits** (`infrastructure/browser/stakes.py`, one door: `ContextStakes`, asked by
  `post_net.holds`). A send other than GET, or a form's submission whatever its method:
  the person drives → it passes; it carries a contact (an e-mail by its form, a phone number
  VALID for the owner's or the site's region, the owner's full name, a filled field that
  declares itself an identifier) → `contact`; it goes to a site under the person's account
  and does not declare itself a read → `account`; otherwise it passes. The account is
  established by provenance (a kept sign-in loaded, a page the person drove, a contact
  already sent there, an address that came from their own records), and it lives with the
  context: a worker that adopts it reads it again, unreadable meaning « every site ». A card
  number typed anywhere is refused by its VALUE (`SECRET_VALUE`). This replaces, in (g):
  `COMMITMENT_WORDS`, the search words, « a posted form commits » and the armed act.
- **Nobody to ask** (`browser_tool_support.held`): nothing is queued, the page is not
  frozen, the tool says the step needs the person; counted
  (`browser_acts_held_total{stake, outcome}`).
- **A call that asks goes on** (`tools/call_resume.py`). The TOOL states its round beside its
  drafts (`asking`, under `call_report`); the ENGINE keeps that record in the graph's state
  — it survives the wait and the worker —, gives the waiting round what became of its acts
  (`settled_acts`), and invokes the SAME call again only when every one of them was done
  (`resumed_calls`). The call recognises its record by its own arguments (`resume_for`) and
  claims as the part it runs (`effects/scope.later_parts`: `…:part2`). The draft declares
  it: `ResultChannel.CALL_RESUMED`. ReAct keeps `react_asking_call` (reset by
  `react_turn_reset()`) and resumes through its own tools node, the part's result REPLACING
  the first one's; Pipeline keeps `held_plan["calls"]`, runs the step again in the resume
  pass, and what waited for it reads the END of the journey.
- **An act refused or failed resumes nothing**: no tool runs, no effect is filed; the call's
  result becomes `stopped_notice` — what it had reported, as external content, THEN what the
  person decided, counted exactly when it asked several.
- **One browsing task that asks per turn**, by one rule and three carriers: the turn's state
  in ReAct (`_journey_guard`); the plan in Pipeline (a step sharing the exclusive scope of a
  step that asked is held in the pass, then left unrun with what needs it:
  `held_steps.closed_for_the_turn`, reason `one per turn` of the unrun-steps directive); the
  page itself for what neither sees — the items of a lot, the calls of one batch, a
  sub-agent (`act_gate.awaits_an_answer_of`: a task of the same run does not start while
  what it asked — an act it held, the page it handed over — awaits its answer, and says so).
- **The effect of a browsing task is decided inside it** (`catalogue.EFFECT_DECIDED_INSIDE`):
  `tool_effect` answers `unknown` — no « known write » for the intent rule, the admission
  net kept, the plan reviewed by the validator. This amends ADR-256 §C for this one tool:
  filing the ambiguity on the guarded side refused every read.
- **A refusal is an answer**: the drafts' door releases what a refused draft held
  (`REFUSAL_RELEASES`); the page waits no more, where it stayed kept until its bound.
  Nothing is opened or started to say so (`running_browser_pool`, `held_session`).
- **A page handed to the person pauses its task** (amends ADR-403). The request is handed up
  as ONE `BROWSER_TAKEOVER` draft whose content is its card (the site, why, until when —
  never the address); the turn pauses on it; the live view that ends « done » answers for
  the person, and the same call goes on, told they held the page and gave it back. It is no
  act of LIA's (`drafts.models.PERSONS_OWN_ACTS`): its executor ends the request and
  releases the page, the effect gate is not installed on it (`UNGATED_EXECUTORS`, closed and
  asserted), and no row is written. One question per part: a page whose act already awaits
  is not handed over too, a handed page is acted on no more (`HANDED_OVER`), and a page
  handed twice opens one request. Its answer is an ACT the server attests, never a word: only
  the live view that ends « done » gives the page back (`takeover.mark_given_back`), and one
  door reads it where the answer is admitted and where it is executed
  (`drafts/own_acts.person_acted`) — a « yes » typed or spoken leaves the card in place.
- **Only a result asks.** A task that ends with none — its sub-loop answered nothing, it
  raised, the turn was cancelled — hands no card up: the acts it held and the page it
  handed wait for nobody (`browser_tools._asked`, `_nothing_asked`), where the page stayed
  kept until its bound. Ending a request is best effort at its one door
  (`takeover.close_request`): a record the store cannot end now ends by its own deadline,
  and never fails what the person answered or did with their own hands.
- **What a card offers is what makes sense** (`draft_available_actions`): a handed page is
  taken from its card or declined; an act of the browser is confirmed or cancelled — nothing
  of it is editable. The rule is generic (ADR-132 amendment 2026-12-10): « edit » is offered
  exactly where the modifier declares a field (`draft_modifier.is_editable`), and an edit
  asked of any other draft — typed beside the card — is answered without a model
  (`hitl_dispatch_node._answerable`): it used to spend a call that changed nothing and show
  the same card again without a word.
- **An address the person wrote is no fabrication** (`plan_predicates._said`): the plan
  validator's reserved-domain rule reads the request, in the form typed and in its pivot,
  and compares addresses WHOLE.

**Costs, stated** (provider calls per trigger, ADR-414). Holding an act calls no model. Its
card asks one question (the draft-critique slot), as any draft. An agreement runs the next
part of the same sub-loop, under its own step budget (`browser_react_max_iterations`), then
the turn's answer. A refusal calls no model for the call: the engine writes the notice. A
takeover costs what a held act costs; the live view calls none.

**Limits, written.**

- Under a kept sign-in a posted search asks (in a routine: refused and said): the page does
  not say whether it books or looks. The ways out are the owner's programme, untouched here
  and not closed: lasting agreements, a sign-in loaded on demand, the credential vault.
- One browsing task that asks per turn costs the second journey of a request that names
  two: it is said, and asked again in a new message.
- An item of a lot (`FOR_EACH`) that asks has its act performed and its page named, but its
  journey does not go on: the resume pass cannot run one item of a lot again.
- A script's send is charged to an act only from the document where the act began, for a
  click, Enter, Space or an answered dialog; typing opens no window.

**Proven.** Pure rules and the 68 real forms (`test_stakes.py`, `test_stakes_real_forms.py`);
the record and its notice (`test_call_resume.py`); the real graph, checkpoint serialised, the
answer taken by a graph compiled anew (`test_react_call_resume.py`); the real plan executor
(`test_plan_resume.py`, `test_held_steps.py`); the page's own net and the refusal's release
(`test_browser_page_awaits_its_answer.py`); the takeover as a pause (`test_browser_handover.py`).
Real Chromium: a three-page journey, one agreement per act, each send once, the receipt read;
a sign-in page handed over, driven through the live view, given back, the task acting again
(`test_journey_real_browser.py`). Mutants on a copy of the code: every guard reds without
its fix. On the development stack, through the product's own doors, both engines: an
agreement reaching its result page, a refusal, two journeys asked in one request, a sign-in
taken over and resumed, and the routine that failed replayed to success.

## Amendment 2026-12-11 (l) — whoever writes a browsing task is told what the browser holds

**Measured** (production, 2026-12-11, read-only). Asked to go to a tennis club's booking site
and book an outdoor court on Tuesday at 3 pm, the ReAct loop wrote the browsing task « go to
the final booking screen, but do NOT confirm the booking, type no personal data, and do not
sign in ». The browser agent reached the public availability grid, found ten free courts,
could not select one, and stopped where it was told to. No booking was tried: the act that
amendment (k) holds for the person never came. The description the loop binds (the tool's
docstring) said nothing of what the browser holds before an act, nor of the sign-in ADR-419
gives it, and the planner's manifest said the same nothing in other words. Why the loop wrote
those limits is deduced, not read (the model's reasoning is not kept): its prompt asks before
an irreversible act that has no built-in confirmation, nothing told it the browser has one, and
it forbade the very acts the browser asks about.

**Decision.**

- ONE description, `browser/catalogue_manifests.BROWSER_TASK_DESCRIPTION`: the manifest's,
  which the planner reads, and the bound tool's (`browser_task_tool.description`), which the
  loop reads, as the interactive page already does. Its parameter likewise
  (`BROWSER_TASK_PARAMETER_DESCRIPTION`).
- It publishes what the browser enforces (ADR-184): write the task as the person asked it, the
  act included, with only the limits they set; the browser holds every act that carries
  something of the person and asks them before it happens, or refuses it when nobody can be
  asked; at a sign-in it uses the login kept in the vault once the person allows it, or leaves
  the sign-in to them.
- Its first line is kept word for word: it is what the semantic selector embeds
  (`SemanticToolSelector._extract_semantic_description`), so choosing the browser does not
  move and no tool vector is computed again.

**Cost** (ADR-414): no provider call; about 150 tokens more wherever the browser tool is
offered.

**Limits, written.** A description informs a model, it does not bind it: whether the loop now
writes the act into the task is shown by a real turn, not by these tests. A sign-in still needs
a login the person kept; with none, the page is handed to them.

**Proven.** `tests/unit/domains/agents/tools/test_browser_task_description.py`: the bound
schema and the manifest say the same words, the three facts are stated, the selector's line is
the summary.

## Amendment 2026-12-11 (m) — a form's own properties are read where the browser keeps them

**Measured** (dev, 2026-12-11, a live booking site). Its sign-in form, like each of its forms,
posts a hidden control named `action` (`<input type="hidden" name="action" value="login">`), a
common habit of server-rendered sites. In the DOM a named control stands in place of the form's
own property: `form.action` gave that input, Playwright handed it back as `ref: <Node>`, the
sign-in read the form as sent elsewhere and refused, the commitment reading named a wrong
address, and the card of a send held on the wire died on `f.action.split is not a function`.
Badly built pages are the web as it is: the reading has to hold on them.

**Decision.** The browser's ONE reading of fields (`form_fields.FIELD_HELPERS`) reads a form's
own properties through `HTMLFormElement.prototype`: where it sends (`sendsTo`), its controls
(`controlsOf`), whether it passes its checks (`passesChecks`), and the page's forms by
`querySelectorAll('form')`. A well-built page reads the same; a page whose controls are named
like the form's properties now reads true. The commitment reading (`commitments._FACTS`,
`_HELD_FACTS`) and the sign-in (`sign_in._SIGN_IN_FIELDS`, `_CODE_FIELD`) go through it. What
stays strict is where something leaves: a kept password goes only to its own site's form.

**Proven** on a real Chromium, pages built like the measured site (`login-action-field`,
`booking-action-field`): red before the fix (`ref: <Node>`, the `TypeError`), green after: the
sign-in sent to its own site, a search and a booking read for where they really send, a send
held on the wire carded beside such forms.

## References

- [BROWSER_CONTROL.md](../technical/BROWSER_CONTROL.md) — Technical documentation
- [SECURITY.md](../technical/SECURITY.md) — Browser security section
