# Browser Control (F7) — Technical Documentation

## Overview

Browser Control enables LIA to interact with websites using a headless Chromium
browser via Playwright. It can navigate pages, search for content, click elements,
fill forms, and extract data from JavaScript-rendered pages.

## Architecture

```
User: "Find Nike Air prices on nike.com"
  ↓
Router → domain=browser (confidence 0.95)
  ↓
Planner → step_1: browser_task_tool(task="...")
  ↓
browser_task_tool → create_agent(llm, browser_tools, closing middleware)
  ↓
ReAct Loop:
  → browser_navigate_tool("https://www.nike.com/fr/w?q=nike+air")
  → reads the page view (every control with its reference) → acts by reference
  → responds with structured results
  ↓
Response Node → synthesizes final answer for user
```

### Components

| Component | Location | Purpose |
|-----------|----------|---------|
| BrowserSettings | `src/core/config/browser.py` | Configuration (timeouts, rate limits, session counts) |
| BrowserPool | `src/infrastructure/browser/pool.py` | Singleton pool, Redis coordination, session management |
| Browser coordination | `src/infrastructure/browser/coordination.py` | Atomic admission, ownership UUIDs, expiry and navigation metadata |
| Handover | `src/infrastructure/browser/handover.py` | A session moves between workers WITH its page: scope marks, handoff, adoption, detachment, orphan sweep |
| Offline runs | `src/infrastructure/browser/offline.py`, `framed_run.py` | A context that reaches nothing, lent for one run of a page LIA wrote, and the run of that page in the chat's own frame ([INTERACTIVE_PAGES.md](INTERACTIVE_PAGES.md)) |
| Takeover engine | `src/infrastructure/browser/takeover.py` | The live view: screencast frames, the person's taps, words and keys, a site's cookies (ADR-403) |
| Takeover | `src/domains/agents/browser/takeover.py`, `takeover_live.py`, `takeover_router.py`, `site_sessions.py` | The request, its ticket and card, the WebSocket relay, the sign-ins kept per site (ADR-403) |
| Takeover draft | `src/domains/agents/tools/browser_handover.py` | The handed page as ONE `BROWSER_TAKEOVER` draft the turn pauses on; its executor ends the request and claims no effect |
| BrowserSession | `src/infrastructure/browser/session.py` | Page interaction, cookie dismissal, content extraction |
| BrowserSecurityPolicy | `src/infrastructure/browser/security.py` | SSRF prevention, input sanitization, key whitelist |
| Page view | `src/infrastructure/browser/page_view.py` | Lean, budgeted view of Playwright's AI snapshot; reference normalization; page search; changes between two views |
| Browser service | `src/infrastructure/browser/server.py` | ONE sandboxed Chromium bound for every worker, its address published |
| Launch | `src/infrastructure/browser/launch.py` | The engine's flags, its sandbox and its way out, for the service and a worker alike |
| View memory | `src/infrastructure/browser/view_memory.py` | The last whole view of each tab the task's model read, so an action shows what changed |
| Stakes | `src/infrastructure/browser/stakes.py` | What an act carries of the person: the pure rules (contact, account) and what one context carries (`ContextStakes`) |
| Act gate | `src/infrastructure/browser/act_gate.py` | The session's part that reads an act before it happens, keeps the page for the person and says whose answer it awaits |
| Commitments | `src/infrastructure/browser/commitments.py` | What an act would send, read before it; the card a held send becomes |
| Post net | `src/infrastructure/browser/post_net.py` | The same rule on the wire: documents posted and an act's script sends, permits of a confirmed act, one context each |
| Commitment drafts | `src/domains/agents/tools/browser_commitments.py` | One `BROWSER_COMMITMENT` draft per held act; the executor that replays a confirmed one; the page released on a refusal |
| Call resume | `src/domains/agents/tools/call_resume.py`, `browser_journey.py` | A call that asked goes on once answered: its record, what the next part is told, the notice of a call the person stopped |
| browser_task_tool | `src/domains/agents/tools/browser_tools.py` | The one door — autonomous ReAct browsing |
| browser_navigate_tool | `src/domains/agents/tools/browser_page_tools.py` | Open a URL, return the page view (references ready to act on) |
| browser_snapshot_tool | `src/domains/agents/tools/browser_page_tools.py` | The view again, or one element unfolded whole (`target`, `depth`) |
| browser_find_tool | `src/domains/agents/tools/browser_page_tools.py` | Elements and texts anywhere on the page, each with its reference |
| browser_read_text_tool | `src/domains/agents/tools/browser_page_tools.py` | The page's (or an element's) text, whole, by stated windows |
| Waits, consent, form fields | `src/infrastructure/browser/completion.py`, `consent.py`, `form_fields.py`, `bounds.py` | Action-bound waits (Playwright MCP port), cookie refusal, field kinds and covers, bounded page calls |
| Page tools | `src/domains/agents/tools/browser_page_tools.py` | click, fill (slowly, submit), fill_form, select_option, press_key, hover, drag, wait_for, navigate_back, tabs, handle_dialog — each returns the view after the action |
| Shared helpers | `src/domains/agents/tools/browser_tool_support.py` | Session, screenshot, owned failure words, view rendering |

### Engine

Playwright is the driver; the browser it launches is the one the deployment declares
in `BROWSER_CHROMIUM_EXECUTABLE` ([ADR-059 amendment 2026-10-02](../architecture/ADR-059-Browser-Control.md)).
The API images install Debian's own `chromium` package and set it to
`/usr/bin/chromium`: a signed package on amd64 and arm64, re-resolved at every
production build because its layer follows the provenance ARGs — so the engine is the
stable release Debian ships at build time, which a version bundled in a Playwright
release stops being within weeks (Chrome ships every two weeks). It is as fresh as the
last image build: a deployment that is weeks old runs a weeks-old engine until the next
build. Unset or empty, Playwright starts its own bundled build, which only a host run
installs (`playwright install chromium`).

**Where it runs** ([ADR-059 amendment 2026-12-06 h](../architecture/ADR-059-Browser-Control.md)).
In development and production the engine is the `browser` service's: ONE Chromium for
every API worker, run from the API's image (the same Playwright, by construction) as an
unprivileged user, inside Chromium's own sandbox (Playwright's seccomp profile,
`infrastructure/browser/seccomp_profile.json`, and `SYS_CHROOT` alone), on the internal
network `lia-browser`, its only way out the `browser-egress` proxy. It reads none of the
API's configuration — no secret is in its environment — and publishes its address, whose
path is a random token, in a tmpfs volume the API mounts read-only
(`BROWSER_SERVER_ENDPOINT_FILE`). The workers `connect()` to it; with no endpoint file, a
worker launches its own engine (the real-browser tests), through the same `launch.py`. The
demonstrator runs no browser (`BROWSER_ENABLED=false`).

The engine reached is logged (`browser_pool_initialized`, with `chromium` and `mode`:
`service` or `local`). A start that fails — a service not yet published, a launch that
dies — leaves the pool unhealthy until the backoff allows another try, stops the Playwright
driver it started, and is counted as `browser_errors_total{error_type="launch_failed"}` on
dashboard 20. The service logs `browser_server_ready` (its engine, `sandbox`, `proxied`)
and `browser_server_browser_lost` when its browser ends unasked (it then exits, and is
started again with a new address).

### Tool Design

- **`browser_task_tool`** (planner-facing): Takes a natural language task, runs
  a native `create_agent` ReAct loop with all browser tools internally. The planner
  only sees this one tool. Its one description (`BROWSER_TASK_DESCRIPTION`, the manifest's
  and the schema the ReAct loop binds) tells whoever writes the task to write it as the person
  asked it, the act included: the browser asks before every act that carries something of the
  person, and signs in with the vault's login once allowed ([ADR-059 amendment (l)](../architecture/ADR-059-Browser-Control.md)).
- **Individual tools** (ReAct-facing, `BROWSER_PAGE_TOOLS`): `navigate`, `snapshot`, `find`,
  `read_text`, `click`, `fill`, `fill_form`, `select_option`, `press_key`, `hover`, `drag`,
  `wait_for`, `navigate_back`, `tabs`, `handle_dialog`, `sign_in`, `request_takeover` (bound only where a page can be handed over) — used by
  the ReAct agent, not by the planner directly. They carry no catalogue entry: they need the session the task holds
  (its lock, its view memory, its view budget), and their views enter no registry — the
  task's result records the page the person sees.

### What the agent sees ([ADR-059 amendment 2026-12-06 b](../architecture/ADR-059-Browser-Control.md))

The agent reads Playwright's AI snapshot (`aria_snapshot(mode="ai")`), where each element
carries a reference (`[ref=e12]`; `[ref=f1e3]` in a frame or a later page) that the
`aria-ref=` locator resolves to THAT element. The view is lean: every actionable control,
named or not, headings, landmarks, named images and cells, text cut at
`BROWSER_VIEW_TEXT_CHARS`, lists (and a select's options) folded past
`BROWSER_VIEW_LIST_KEEP` items behind the reference that unfolds them. A view takes no
more of the agent's window than any tool result does (ADR-286): its budget is
`min(BROWSER_AX_TREE_MAX_TOKENS, window × REACT_TOOL_RESULT_WINDOW_FRACTION)` of the
`browser_agent` slot, set when a task starts. Past it the view is cut at a line and the
tool result says how many lines it hid and how to reach them (`browser_find_tool`,
`browser_snapshot_tool` with a `target`). Frames are part of the view.
`browser_read_text_tool` reads text by the same stated windows as a document
(`agents/tools/text_window`).

After an action the agent reads only what changed ([ADR-059 amendment 2026-12-06 d](../architecture/ADR-059-Browser-Control.md)):
the lines added (`+`) and removed (`-`) since its last whole view of the same document,
every other line and reference as it saw them. A navigation to a new document, a new
task, `browser_snapshot_tool`, or changes past `BROWSER_VIEW_CHANGES_MAX_SHARE` of the
new view give the whole view again; « nothing changed » is said.

### How the agent acts ([ADR-059 amendment 2026-12-06 c](../architecture/ADR-059-Browser-Control.md))

- **Waits follow the action**: a pause, then the navigation it caused (`load`, then a quiet
  network capped by `BROWSER_NETWORKIDLE_WAIT_SECONDS`) or the requests it started (capped by
  `BROWSER_ACTION_REQUESTS_WAIT_SECONDS`) — a port of Playwright MCP's `waitForCompletion`.
  `browser_wait_for_tool` waits, bounded, for a text that shows or goes.
- **Cookie banners are refused, never accepted**; a banner the browser could not refuse stays
  in the view and the agent refuses it.
- **A dialog** (`alert`, `confirm`, `prompt`) is held and shown; nothing else runs until the
  agent answers it with `browser_handle_dialog_tool`.
- **A tab opened by an action** becomes the current one once loaded (`browser_tabs_tool` goes
  back); a tab a page opens on its own between actions is closed; a tab aimed at a refused
  address is closed with `BLOCKED_URL`.
- **Forms**: `fill(slowly=true)` for fields that suggest as you type, `submit=true` presses
  Enter (held when it would commit, below), `fill_form` fills a whole form in one action,
  `select_option` chooses a list's option by its label; secret fields are refused, a covered
  element is refused at once.
- **One task at a time** drives a session: a pipeline wave keeps one browser step and runs the
  next in the following wave (`exclusive_scope`), and agents running side by side wait for the
  session's task lock. **One action at a time** too: calls a model makes side by side run in
  turn under the session's action lock (`run_page_tool`), each reading the view the previous
  one left.

### What commits waits for the person ([ADR-059 amendments (g) and (k)](../architecture/ADR-059-Browser-Control.md))

The agent works alone until an act commits the person, and an act commits them only through
what it CARRIES of them (`infrastructure/browser/stakes.py`, one door: `ContextStakes`) —
never through the shape of its form or a word on its button:

- **a way to reach or name them** (`contact`): an e-mail address, by its shape; a phone number
  valid for a region it may come from; their own whole name; a filled field that declares it
  takes one (`type=email`, `type=tel`, the `autocomplete` names of the HTML standard);
- **their account on the site** (`account`): the context holds their sign-in there — a kept
  one was loaded, they drove the page themselves, a contact of theirs was sent there, or the
  address came from one of their own records — and the request is no read by HTTP's own
  contract (a GET never asks; a GraphQL `query` is a declared read).

A posted search for a date carries nothing of anyone and passes; an e-mail address typed in a
plain text field is an address. A payment card's number is refused by its VALUE, whatever the
field (`SECRET_VALUE`). A form is read through the browser's one reading of fields
(`form_fields.FIELD_HELPERS`), its own properties (where it sends, its controls, its checks)
through `HTMLFormElement.prototype`: a control named `action` or `elements`, as many
server-rendered sites post one, no longer stands in their place ([ADR-059 amendment (m)](../architecture/ADR-059-Browser-Control.md)).
Such an act is never performed by the agent:

1. **Before the act**, a click, Enter or a field filled with `submit=true` reads the form it
   would send (`commitments.read_act`). A commitment is kept on the session, and the tool
   answers « Not performed … held for their confirmation ».
2. **On the wire**, the post net (`post_net.py`) judges by the same rule what that reading
   cannot see: every document a page posts, at any time, and — while an act of the agent's
   runs — what the document it began on sends by script (`fetch`, XHR, a beacon). A held
   request is refused with `ERR_ABORTED` (the page stays, its form filled) and becomes the
   same held act. What the page sends on its own between two acts, what the next page sends
   while it loads and what another site's frame sends are not the act's.
3. **After a hold**, the page stays as the card shows it: every act that would change it (a
   click, an input, a navigation, a tab) is refused with `COMMITMENT_PENDING`; reading stays.
   The session keeps that page for the person — neither retired nor yielded — for
   `BROWSER_COMMITMENT_HOLD_SECONDS` at most, until they answer.
4. **Nobody to ask** (a routine, a run nobody typed): nothing is queued and the page is not
   frozen; the tool says the step needs the person (`browser_acts_held_total{stake, outcome}`).
5. **When the task ends**, it hands one `BROWSER_COMMITMENT` draft per held act and states
   its call's record (`tools/call_resume.py`). The person reads each card — the site, the
   control, the values sent, never a secret, and why LIA asks — and confirms or cancels it;
   nothing of it is editable.
6. **Once confirmed**, the executor replays the act in the discussion's session, each kind
   its own way (a `form` while its fingerprint is what the card showed, a `document` only
   with the exact body the card was built from, a `send` once the page, the control and the
   values are unchanged); otherwise nothing is sent and the person is told. Then the SAME
   task goes on: invoked again as its next part, under a key of its own, it follows what the
   act opened to its LAST page and reports it — a second act it meets is a second card.
7. **Refused, or impossible as shown**, nothing more runs: no tool is invoked and no effect is
   filed; the task's result becomes what it had found, then what the person decided
   (`call_resume.stopped_notice`). The page waits no more (`REFUSAL_RELEASES`).

**One browsing task that asks per turn.** Once a task asked the person, no other browsing
task starts in that turn: before the answer its page must stay as shown, after it no other
journey begins. The ReAct loop refuses the call (`_journey_guard`); a plan leaves the step
unrun, with what needs it, and its answer says so (`held_steps.closed_for_the_turn`, reason
`one per turn`); the page itself refuses a task of the same run while an act awaits its
answer (`act_gate.awaits_an_answer_of`) — the items of a lot, the calls of one batch. Tasks
that ask nothing are not bounded: reading two sites in one turn stays possible.

An act the net held during any other action (a list choice, a page that posts on its own) is
refused (`FORM_POST_REFUSED`).

> **Note**: The parent graph's `InMemoryStore` (`runtime.store`) is propagated to the nested
> browser ReAct agent via the `store` parameter of `create_agent`. This ensures that
> `validate_runtime_config` (and any other store-dependent validation) behaves identically
> inside the nested agent as it does in the top-level graph.

### The person takes the wheel ([ADR-403](../architecture/ADR-403-The-Person-Takes-The-Wheel-Of-The-Browser.md))

A sign-in or a human check (a CAPTCHA) belongs to the person. The agent never types a password
nor solves a check: it hands the page over and its task PAUSES (ADR-403 amendment 2026-12-10) —
unless the person kept a login for that very site, which LIA's server signs in with
(next section, ADR-419).

1. `browser_request_takeover_tool(reason)` (`sign_in` | `human_check`) records the request in
   Redis — the site, never the address; why; until when (`BROWSER_TAKEOVER_SECONDS`) —, leaves
   it on the session and pins the page: the task acts on it no more (`HANDED_OVER`). Bound
   only where a page can be handed over: a run a person typed, on a surface that draws
   cards, with the takeover switched on (`tools/browser_handover_policy.py`, ADR-403
   amendment 2026-12-26); elsewhere the task does not offer it, and neither its prompt nor
   the sign-in tool's answers name it. Bound, it still refuses on a page that closed, or
   while an act the task prepared already awaits the person (one question per part);
   asked twice, the page is handed once.
   As it ends, the task hands the request up as ONE `BROWSER_TAKEOVER` draft whose content is
   its card (`tools/browser_handover.py`), and the turn pauses on it. Only a result asks: a
   task that answered nothing, raised or was cancelled hands no card up, so its page waits
   for nobody (`browser_tools._nothing_asked`).
2. The card's « Take the wheel » asks `POST /api/v1/browser/takeovers/{id}/ticket` (the owner
   alone; a ticket valid a minute, spent on use) and opens
   `WS /api/v1/browser/takeovers/live?ticket=` (`takeover_router.py`, `takeover_live.py`). Any
   worker serves it: it acquires the session and adopts the page (amendment (i)).
3. The live view (`infrastructure/browser/takeover.py`): Chromium's screencast in JPEG frames,
   acknowledged when taken; taps as positions within the frame, words, the agent's keys,
   bounded scrolls, the page's dialogs answered — every command validated on the server. The
   page is laid out for the box the person sees it in (`fit`: a phone gets a phone's page) and
   gets its own viewport back when they let go. A tab the page opens while they drive (a
   sign-in window) is theirs: adopted, shown, and when it closes the view shows the page left
   behind; the agent goes on with the page they last saw. While the person drives, the post net
   is theirs (their form passes) and the session's task lock is held. Nothing they type is
   logged, stored or shown to a model — the field is outside the selection assist (no
   dictation, no AI act) and a phone's keyboard neither corrects nor spell-checks it; no frame
   is kept.
4. « I'm done » ends the view and answers the card for the person: the SAME task goes on from
   the page as they left it, with no message to type, and reports. The hand-back is an act
   the SERVER attests — the socket's handler writes it on the request's record
   (`takeover.mark_given_back`) before the client hears « done » — and nothing else gives a
   page back: a « yes » typed or spoken beside the card leaves the card in place and says the
   wheel is taken from it (`drafts/own_acts.person_acted`, read by `hitl_dispatch_node` and by
   the draft's executor). What the server saw, it says to the page too: the ticket route
   answers the owner of a page already given back with a conflict (`GIVEN_BACK`), which the
   live view reads as « ended, done » — so a page reloaded after an answer that did not leave
   answers the card instead of declining for the person. Where no card is drawn — a
   messaging channel — no page is handed over: the tool refuses and the answer says the step
   waits for the person in the web chat (`chat_cards_reach_the_person`). It is no act of LIA's: the
   draft's executor releases the page and ends the request (best effort: a record the store
   cannot end now ends by its own deadline), and nothing is written to the effect register.
   A view they cancelled, a page past its time or gone stops the task, whose
   result says this part needs an action of their own. « Keep me signed in » stores the site's
   cookies encrypted (`browser_site_sessions`, `domains/agents/browser/site_sessions.py`),
   loaded by a later navigation to that site when its context holds none of the site's own;
   listed and forgotten in Settings › « Sites where LIA stays signed in »; purged with the
   account; never exported.

### LIA signs in with a kept login ([ADR-419](../architecture/ADR-419-The-Persons-Vault.md))

The person keeps a site's identifier and password in Settings › Vault. On that site's sign-in
page the agent calls `browser_sign_in_tool()` first; when the act the task asks for needs the
person's account and the page only links to the sign-in, the agent opens it first: only the tool
knows whether a login is kept ([ADR-419 amendment (b)](../architecture/ADR-419-The-Persons-Vault.md)).
The takeover stays the way when no login is kept for the site, when it can no longer be opened,
and for a human check.

1. **Asked.** The tool answers only for a page whose host IS the kept site (its « www. » twin
   included, `vault/sign_in.login_for_page`): a sibling subdomain is another site, and the
   registrable domain that scopes cookies (`stakes.site_of`) never scopes a password. It asks
   only where the act could type: the page is first read with the act's own reading
   (`SessionSignIn.sign_in_refusal`), and with no sign-in form, or a form that is not the kept
   site's, nothing is asked and the agent is told where to go instead. The request
   rides the session (`SignInAsked`) as the part's one question: refused while an act is held or
   the page is handed over; a takeover and every act on the page are refused while it waits.
2. **Shown.** The task hands it up as ONE `BROWSER_SIGN_IN` draft — the site and the identifier,
   never a password, never edited (the login changes in the vault). Confirmed, the browsing call
   goes on by itself from the page reached (`CALL_RESUMED`); declined, the page waits no more.
3. **Typed by the server.** The executor (`tools/browser_sign_in.py`) checks, at the act, that
   the vault is still on, the page still the site and the login still the one the card showed
   (`vault/sign_in.confirmed_login`), opens it through the vault's door, and
   `SessionSignIn.sign_in_with` (`infrastructure/browser/sign_in.py`) reads the fields once: a
   usable sign-in password (never `new-password`, `one-time-code` or a card field) and the
   identifier of the same form; with no password shown, an identifier declared `username` in a
   form showing no secret (a sign-in in two steps, its password step awaited). A form that sends
   elsewhere is refused. Enter is the confirmed act the post net lets through; from it on, any
   error reads `uncertain` (the password may have left), before it nothing left. No model, draft,
   log line or register row carries the password. When the login keeps its site's authenticator
   key and the card said so (A3), the act then waits for a field the page DECLARES as a one-time
   code (`autocomplete="one-time-code"`), on the site, and types the code computed at that
   moment (`vault/authenticator`, RFC 6238); a site whose code field declares nothing keeps
   that step for the person, and a code still asked reads `uncertain`.
4. **After.** The context is under the person's account on that site (ADR-059 amendment (k):
   what it sends there that is no read waits for them), and the sign-in is kept like a page
   given back (`site_sessions.keep`, best effort).
5. **Without a card.** `sign_in` toward a site is dispensable (ADR-418): a grant from the card's
   « Confirm and stop asking » or typed in Settings › Permissions, or the person's own message
   naming the site. A routine, where nobody answers a card, asks only once a grant covers the
   site — read on the draft's very content — and stamps the draft, confirmed without a card
   (`standing_stamps`, `answer_by_standing`); with none, nothing is asked and the task reports the
   step needs the person. A Complete external key does not dispense it (`external_keys`).

### Failure contracts

The pool and session raise `BrowserRefusal` with a closed vocabulary owned by
`infrastructure/browser/errors.py`: capacity and navigation limits, unavailable
pool/page, blocked URL/key, or missing element. Every browser tool reads that
type; arbitrary exception text never determines a refusal code or reaches the
model as trusted instructions. Built-in and Playwright timeouts retain `TIMEOUT`.
Unknown failures tell the model to check the current page before repeating an
action, because a previous click or fill may already have completed.

A tool's declared failure reaches the agent's model marked `status="error"`, as in the
main ReAct loop (ADR-083 amendment 2026-12-06). The loop closes on an answer before its
history outgrows the model's window: its next call (system prompt, tool schemas, history
and one more round as large as its largest) must fit `REACT_RUNNER_CONTEXT_CLOSING_FRACTION`
of the window, otherwise the agent writes its answer from what it found, the task's result
carrying `budget_exhausted`.

A failed snapshot read propagates as a failure; it cannot produce a successful empty
view. A reference is checked before any action: one the current page does not have is
refused at once (`MISSING_ELEMENT`; a reference read on a page left behind included,
since each document takes a new prefix), and text that is no reference is
`MALFORMED_REF`. Every page call is bounded by `BROWSER_ACTION_TIMEOUT_SECONDS`: a page
whose renderer stopped answering fails the step (`TIMEOUT`), it never holds the turn.
Error logs above DEBUG carry only facts;
transport diagnostics and arbitrary references stay out of those logs.
The task error counter uses the refusal code in lowercase, keeping its label
set bounded (`timeout` remains `timeout`).

### Agent prompt (`prompts/v1/browser_agent_prompt.txt`)

The browser agent's behaviour is shaped by a versioned prompt loaded via
`load_prompt("browser_agent_prompt", version="v1")` (in `react_runner.py`, the browser's one
loop since its second door left: ADR-371 amendment 2026-12-06). Key contracts it enforces:

- **Two task modes** — *read/search/extract* (direct search-URL navigation
  allowed; apply filters first) vs *transactional/form* (operate the site's own
  controls — search box, autocomplete, date pickers, primary buttons; **never**
  fabricate URLs with query parameters not seen on a loaded page).
- **Observe → act → verify** loop — a navigation returns the page's view, an action
  the lines it changed, one action per round, each made through the tool interface: a
  call written as text is never executed, and an answer without a call ends the task; a `[ref=…]` reference stays valid while
  the page shows its element, a new page brings new ones, and a refused reference means
  taking one from the latest view, not retrying.
- **Budget and context from the code** — the tool rounds and the consolidation round
  derive from `BROWSER_REACT_MAX_ITERATIONS`; the answer's language and the page already
  open (given as external data) are rendered into its context.
- **Folded and cut views** — unfold with `browser_snapshot_tool(target=…)`, locate
  with `browser_find_tool`, read long text with `browser_read_text_tool`; scrolling
  only loads more content, the view already covers the whole page.
- **Element rules** — `browser_fill_tool` only on real input controls
  (textbox/searchbox/combobox/spinbutton), never a link/button/logo; for
  autocomplete fields, fill → (snapshot if the suggestions are not shown yet) →
  click the matching suggestion (not Enter).
- **Obstacles** — dismiss cookie banners/modals first; don't retry a 403/bot-
  detection URL; never attempt login/account creation.
- **Stuck detection** — same URL 3+ cycles without progress, or same action
  fails twice → change strategy once, else stop and report.
- **Stopping** — a secret field (password, card number, one-time code), a login or
  a CAPTCHA is the person's: stop there and report it, unless a sign-in page's site has a
  login the person kept, which `browser_sign_in_tool` asks LIA to sign in with (the agent
  never sees nor types it). An act that sends a form the
  person stands behind is the agent's to attempt: the browser holds it for their
  confirmation (« Not performed … »), the agent never retries it or sends the form
  another way, and reports what awaits confirmation; report only facts actually seen
  in a tool result (no fabricated URLs/prices/availability).

## Configuration

The settings that tune it, at the code's defaults. `core/config/browser.py` declares every one with
its bounds: the deployment ceiling (`BROWSER_ENABLED`), the engine's path, the navigations a session
may make, the rate limits' windows and the address checks (`BROWSER_SSRF_*`,
`BROWSER_BLOCKED_DOMAINS`) are only there and in `.env.example`. An administrator turns the browser
on in the connectors panel.

```env
BROWSER_REACT_MAX_ITERATIONS=50       # Loop recursion_limit, in graph steps (N//2 model calls)
BROWSER_MAX_CONCURRENT_SESSIONS=1     # Logical user sessions; also the per-worker fallback bound
BROWSER_OFFLINE_MAX_CONCURRENT_RUNS=1 # Runs of a page LIA wrote one worker holds at a time
BROWSER_SESSION_TIMEOUT_SECONDS=300   # Idle timeout
BROWSER_PAGE_LOAD_TIMEOUT_SECONDS=10  # Navigation timeout
BROWSER_ACTION_TIMEOUT_SECONDS=10     # Every page call: click, fill, snapshot, reading
BROWSER_AX_TREE_MAX_TOKENS=30000      # Token budget of one page view (cut stated)
BROWSER_RATE_LIMIT_READ_CALLS=40      # Rate limit for read tools
BROWSER_RATE_LIMIT_WRITE_CALLS=40     # Rate limit for write tools
BROWSER_ACTION_SETTLE_MS=500          # Pause letting an action start its requests
BROWSER_ACTION_REQUESTS_WAIT_SECONDS=5 # Bound on the requests an action started
BROWSER_NETWORKIDLE_WAIT_SECONDS=3    # Bound on a quiet network after a navigation
BROWSER_VIEW_CHANGES_MAX_SHARE=0.5    # Past this share of changed lines, the whole view
BROWSER_USER_AGENT=                   # Empty: derived from the engine's version
REACT_RUNNER_CONTEXT_CLOSING_FRACTION=0.7  # Sub-loops close on their answer past this share of the window
BROWSER_SESSION_YIELD_AFTER_SECONDS=60  # An idle session yields its place when the pool is full
BROWSER_IDLE_SHUTDOWN_SECONDS=900     # A worker's browser stops this long after its last session
BROWSER_RELAUNCH_BACKOFF_SECONDS=30   # At most one relaunch of a dead browser per this delay
BROWSER_COMMITMENT_HOLD_SECONDS=1800  # A page waiting for the person's confirmation keeps its place
BROWSER_TAKEOVER_ENABLED=true         # The person may take the wheel for a sign-in or a check
BROWSER_TAKEOVER_SECONDS=900          # How long a page waits for them; a live view's ceiling
BROWSER_SITE_SESSION_DAYS=30          # How long a sign-in they kept for a site is loaded
# The browser service (ADR-059 amendment h): compose sets the first for the API, reads the
# second for the service. Empty endpoint file: a worker launches its own engine.
BROWSER_SERVER_ENDPOINT_FILE=/run/lia-browser/endpoint
BROWSER_CHROMIUM_SANDBOX=true         # false only on a host without user namespaces
```

> `BROWSER_REACT_MAX_ITERATIONS` mirrors `REACT_AGENT_MAX_ITERATIONS` (main ReAct
> execution mode) and `MCP_REACT_MAX_ITERATIONS` (MCP iterative sub-agent): it caps
> the `recursion_limit` passed to the browser agent's native `create_agent` loop in
> `browser_task_tool`, counted in graph STEPS: N//2 model calls, the last one a
> closing pass without tools that reports what was done (ADR-083 amendment
> 2026-10-13 b). Range: 4–50 (below 4 no tool round fits), code default 50.
>
> **Step timeout:** `browser_task_tool` runs a full nested ReAct loop, so the
> parallel executor gives that step a dedicated wall-clock budget
> (`BROWSER_TOOL_TIMEOUT_SECONDS` = 300s floor, `MAX_BROWSER_TOOL_TIMEOUT_SECONDS`
> = 600s ceiling) instead of the generic 30s/120s tool timeout — otherwise the
> planner's chosen `timeout_seconds` would `asyncio.wait_for`-cancel the loop
> mid-task. `BROWSER_AX_TREE_MAX_TOKENS` bounds one page view, within its share of
> the window (`REACT_TOOL_RESULT_WINDOW_FRACTION`); past it the view states its cut and
> the agent reaches the rest with `browser_find_tool` or a `target` snapshot.

The unused `BROWSER_MEMORY_LIMIT_MB` setting and unsampled browser-memory gauge
have been removed. The dashboard uses the existing API-worker RSS sampler,
explicitly excluding Chromium children. Measure and configure container resources
separately; the session count does not enforce a per-Chromium memory ceiling.

## Security

- **SSRF prevention**: the URL the agent asks for is checked by `validate_url()` from
  web_fetch (DNS resolution, private IP check); everything the page does next reaches
  the context's `ContextNetworkGuard` (ADR-059 amendment 2026-12-06):
  - every request of every page and popup is judged at its URL (blocked scheme,
    non-public destination), installed on the context before any page opens;
  - a document is fetched without following its redirect (`route.fetch(max_redirects=0)`),
    the `Location` judged, and the redirect handed back as a document that replaces itself
    with its next hop: a new navigation, judged in turn — every hop (ADR-059 amendment (j);
    a 307/308 of a POST is fulfilled as it came);
  - WebSockets are judged before their handshake; service workers are blocked;
  - a document answered as a file is refused (`DOWNLOAD_REFUSED`), downloads are off;
  - a refused navigation surfaces as `BLOCKED_URL`, and no page standing on a
    non-public address is ever read; refusals count in
    `browser_requests_blocked_total{reason}`.
  The `browser-egress` proxy then judges the socket: every destination after resolution,
  so a sub-resource's redirect hop and a name that rebinds to a private address are
  refused too (ADR-059 amendment 2026-12-06 h); TLS is tunnelled, never opened.
- **Input sanitization**: Fill values stripped of control chars, max length enforced
- **Key whitelist**: Only Enter, Tab, Escape, Arrow keys, etc. allowed
- **Identity**: the User-Agent of desktop Chrome at the running engine's version (agrees with
  its client hints), `navigator.webdriver` as Chrome reports it, locale/timezone from user prefs
- **Cookie banners refused, never accepted**: an exact refusal label inside a consent container
  (ADR-059 amendment 2026-12-06 c); a banner without one is left to the agent, who refuses it
- **Secret fields never typed**: password, card and one-time-code fields are refused to the
  agent's tools; a kept password is typed by the server alone, in the confirmed sign-in act
  (ADR-419)
- **No form posted without a decision**: a document POST passes only with a permit (a search
  the act was read to send, or the act the person confirmed); any other is refused and counted
  in `browser_requests_blocked_total{reason="form_post"}` (ADR-059 amendment 2026-12-06 g)
- **Chromium's own sandbox**: on in the `browser` service (Playwright's seccomp profile,
  an unprivileged user, `SYS_CHROOT` alone; `BROWSER_CHROMIUM_SANDBOX=false` only on a
  host without user namespaces). A worker's own engine, inside the API container, runs
  without one (`--no-sandbox`): it is the tests' and the demonstrator's.

## Session Management

- A session's PAGE is shared, its driving is not: with the browser service, a worker taking a
  session over asks its holder to let go and adopts the marked context, page and all
  ([ADR-059 amendment 2026-12-06 i](../architecture/ADR-059-Browser-Control.md)); the holder
  detaches and never closes it; a context whose worker died is closed by a maintenance sweep.
  Without the service (each worker its own browser) the address alone moves
- Admission atomically reserves a logical user session before context allocation
- One bounded Redis hash (`browser:pool:registry`) keeps owner UUID and recovery
  metadata together, with independent field expiration (Redis 7.4+, supplied by Compose)
- Expiry support and permission are probed before writes; an unsupported server
  refuses admission, while transport outages retain the bounded local fallback
- Recovery transfers ownership; it re-navigates to the saved URL only when no context could be
  adopted (a PID is only metadata, the record's `worker_id` names whom to ask)
- Renew, update and release compare ownership; an old worker cannot overwrite a newer URL
- Every worker runs local idle/ownership cleanup; shutdown joins that task and drains in-flight allocation
- Startup is shared across callers and survives an individual request cancellation
- In-flight operations are not idle; success, failure and cancellation restart their idle clock
- Shutdown attempts every context, browser and driver cleanup before reporting its first failure
- URL/title bounds live in `apps/api/src/core/constants.py`; an oversized recovery URL is omitted, never cut
- Redis outage retains availability within the local cap; recovery retires unregistered contexts
- The logical limit allows transient physical-context overlap during takeover or worker pauses;
  deploy matching protocol/settings to all workers, with separately measured container limits
- Legacy `browser:session:{user_id}` keys are read only for transitional URL recovery
- Page crash recovery: corrupted pages are closed and recreated on next navigation

### Pool lifecycle ([ADR-059 amendment 2026-12-06 e](../architecture/ADR-059-Browser-Control.md))

- **A full pool yields its longest-idle session**, once idle past
  `BROWSER_SESSION_YIELD_AFTER_SECONDS`, locally and across workers: the registry keeps an
  activity stamp (`active_ms`) that a tool call, a navigation or a task's lease sets, never a
  worker's maintenance renewal.
- **A running task holds a lease** (`pool.leased`): its heartbeat stamps the session well within
  the grace. A lost lease marks the session `lost`: every later action refuses with
  `SESSION_MOVED`, the task ends instead of continuing on a new page.
- **A dead browser comes back on the next request**, at most once per
  `BROWSER_RELAUNCH_BACKOFF_SECONDS` (a failed launch too); an unused one stops
  `BROWSER_IDLE_SHUTDOWN_SECONDS` after its last session and is relaunched on demand.
- **A session past `BROWSER_MAX_NAVIGATIONS_PER_SESSION`** is recycled between two tasks, on
  the page it showed; within a task the limit refuses the navigation.
- **A run of a page LIA wrote is no session** (`offline.PoolOfflineRuns`): it takes none of their
  places, waits for its own, and the browser is not stopped as unused under it. A worker killed
  during a run leaves a marked context, which any worker's sweep closes.
- **The resume navigation** (recovery, recycling) runs outside the pool's lock, under the
  session's action lock.
- Every event is counted: `browser_pool_events_total{event}` (dashboard 20). Rising
  `browser_disconnected` or `page_crashed` point at the container's memory; frequent
  `session_yielded` at too few sessions for the instance's use.

## Progressive Screenshots (SSE Side-Channel)

During browser navigation, LIA streams progressive screenshots to the frontend
via an SSE side-channel. These screenshots are **not processed by the LLM** — they
provide real-time visual feedback to the user during browsing.

### How It Works

```
Browser tool action (navigate/click/fill/press_key/snapshot)
  → session.screenshot_with_thumbnail()  (one Playwright call → full-res + thumbnail)
  → _emit_progressive_screenshot()
      ├── Thumbnail (640px, JPEG q60, ~30KB) → asyncio.Queue → SSE → frontend overlay
      └── Full-res (1280px, JPEG q80, ~120KB) → browser_screenshot_store (module-level)

service.py: _interleave_side_channel() polls queue every 300ms
  → yields side-channel chunks independently of graph stream timing

On STREAM_DONE:
  → Full-res saved as Attachment (disk + DB, TTL-based cleanup)
  → URL in done_metadata["browser_screenshot"] + assistant_metadata
  → Frontend renders persistent card inside assistant bubble
```

### Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| `BROWSER_PROGRESSIVE_SCREENSHOTS` | `true` | Enable/disable progressive screenshot SSE streaming |
| `BROWSER_SCREENSHOT_DEBOUNCE_SECONDS` | `0.1` | Min interval between screenshots per user |

### Key Design Decisions

- **Side-channel queue** (`__side_channel_queue`): Generic `asyncio.Queue` in `RunnableConfig.configurable`, reusable by any tool for direct-to-frontend SSE events.
- **`_interleave_side_channel()`**: Wrapper that polls the queue every 300ms even when the graph is blocked in long node executions (ReAct browser loop).
- **`__parent_thread_id`**: Forwarded in ReAct `nested_config` to ensure the `browser_screenshot_store` uses the real `conversation_id` (not the synthetic ReAct `thread_id`).
- **Two outputs per capture**: Thumbnail for lightweight SSE overlay, full-res for persistent card (Retina-ready at 1.43x density for 448px card).
- **No auto-dismiss**: Overlay stays visible until replaced by a new screenshot or cleared by `STREAM_DONE`.
- **Final card in bubble**: Rendered before markdown content, with lightbox support (click to expand).

### Files

| File | Purpose |
|------|---------|
| `src/infrastructure/browser/session.py` | `screenshot_with_thumbnail()` method |
| `src/infrastructure/browser/screenshots.py` | One capture, its thumbnail off the event loop |
| `src/domains/agents/tools/browser_tools.py` | `_emit_progressive_screenshot()` helper + 5 call sites |
| `src/domains/agents/tools/browser_screenshot_store.py` | Module-level store for final card (pattern: `image_store.py`) |
| `src/domains/agents/tools/runtime_helpers.py` | `emit_side_channel_chunk()` generic helper |
| `src/domains/agents/api/service.py` | `_interleave_side_channel()` + queue creation + card Attachment save |
| `src/domains/agents/api/schemas.py` | `"browser_screenshot"` SSE chunk type |
| `apps/web/src/components/chat/BrowserScreenshotOverlay.tsx` | Inline overlay component |
| `apps/web/src/components/chat/ChatMessage.tsx` | `BrowserScreenshotCard` inline component |

## Measuring real tasks

`task browser:tasks:measure -- --models provider:model[@level] --budget 2` runs fourteen
real-site tasks through the production door and judges each answer by an oracle (PAID, on
demand; `--variant` names an earlier tree run the same way). Results of 2026-12-06: ADR-059
amendment (f).

## Metrics (Prometheus)

| Metric | Type | Labels |
|--------|------|--------|
| `browser_sessions_active` | Gauge | — |
| `browser_actions_total` | Counter | action_type, status |
| `browser_navigation_duration_seconds` | Histogram | — |
| `browser_snapshot_tokens` | Histogram | — |
| `browser_errors_total` | Counter | error_type |
| `browser_requests_blocked_total` | Counter | reason |
| `browser_acts_held_total` | Counter | stake, outcome |
| `browser_pool_events_total` | Counter | event |

## Limitations

- While the worker that held a session lives, the WebSockets of the page another worker adopted
  stay routed by its guard (Playwright gives that routing to one connection until it ends); a
  dialog pending at the instant of a handover is not seen by the new holder (ADR-059 amendment (i))
- A mark a page draws with an icon that has no accessible name is not in the view (it reads the
  accessibility tree); the agent says it cannot see it rather than guess (ADR-059 amendment (f))
- An act that carries nothing of the person, sent under no account, is not theirs to confirm:
  it passes (a vote, a page rating). Under a kept sign-in a posted search asks — in a routine
  it is refused and said —, since the page does not say whether it books or looks (ADR-059
  amendment (k))
- One browsing task that asks per turn: the second journey of a request that names two is
  said unrun and asked again in a new message; an item of a lot that asks has its act
  performed and its page named, but its journey does not go on (ADR-059 amendment (k))
- A script's send is charged to an act only from the document where the act began, for a
  click, Enter, Space or an answered dialog: typing opens no window (ADR-059 amendment (k))
- A click whose script posts a form inside ANOTHER frame than its own is refused in silence:
  nothing is sent and no card is drawn, so the act seems to do nothing (ADR-059 amendment (g))
- Sites with strong anti-bot (DataDome, Cloudflare Turnstile) may block
- Headless Chromium consumes ~300-600MB RAM per session
- ReAct loop latency: 15-60s per browsing task
- Token cost depends on the configured model, iterations and actual returned usage
- A sign-in lasts with its session; kept on the person's word, it is loaded again per site
  (ADR-403)
