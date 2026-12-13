# ADR-413: A personal MCP server may be managed by a platform — Composio first

**Status:** Accepted, 2026-12-09. Owner request of 2026-12-09 (a « MCP Composio » connector
and catalogue), owner answers Q1–Q5 of the same day, and three owner additions to the same
delivery (an active/inactive filter, product icons, contract-change notifications).

Design: [2026-12-09-composio-managed-mcp-design](../superpowers/specs/2026-12-09-composio-managed-mcp-design.md).
Plan and ledger: [2026-12-09-composio-managed-mcp](../superpowers/plans/2026-12-09-composio-managed-mcp.md).
Applies [ADR-280](ADR-280-Complete-Capability-Control.md) (a switch removes the capability,
never the record), [ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (nothing held
across a call to the vendor), [ADR-366](ADR-366-Personal-MCP-Catalogue-Snapshot-Served-While-Revalidated-Verified-At-Use.md) (a
catalogue's identity), [ADR-368](ADR-368-The-Person-Decides-When-LIA-Asks-Before-An-MCP-Tool.md) (when LIA asks),
[ADR-406](ADR-406-Each-Event-Has-Its-Channels-And-A-Banner-Keeps-The-Unread.md) (an event's channels),
[ADR-410](ADR-410-Every-Application-Operation-Declares-Its-Card.md) (a card per operation) and
[ADR-411](ADR-411-What-A-Page-Refuses-Is-Held-Said-And-Survivable.md) (what a page refuses).

## Context

Composio's *Platform* product gives a project key (`ak_…`) access to a catalogue of apps
(« toolkits »: 2,177 measured on 2026-12-09) and serves any chosen set of their tools as an
MCP endpoint. Measured against its API (v3/v3.1) with a test key:

- Composio's « MCP servers » API is deprecated; **sessions** replace it. A session never
  expires; `PATCH` keeps its MCP URL; a deleted one answers 404, code 4331. Its MCP endpoint
  is Streamable HTTP, stateless, `x-api-key` required; LIA's own MCP client connects, lists,
  calls and closes it cleanly.
- A creation must say `instant: false` (omitted, « Instant Tools » spend the organisation's
  balance); an update restates the shape **without** `user_id` (refused, code 10400).
- Tools must be listed at `toolkit_versions=latest` (unversioned, a base version a session
  refuses), deprecated tools apart: the listing then equals a session's set.
- Code 4300 is the tool router's generic refusal: « needs an auth config in the person's
  project » is decided structurally (no Composio-managed app, no scheme the person enters or
  Composio registers itself — 149 toolkits — and no auth config in the project), never read
  from a message.
- Composio's Python SDK costs 3.3 s and ~124 MB per import, runs a telemetry thread and
  retries non-idempotent POSTs twice: it is not used.

## Decision

1. **Per-tool enablement, for every personal MCP server.** A person switches off one tool of
   a server from its « Tools », each switch saying what it decides (`user_mcp_tool_disables`,
   presence = off, never copied by a share); a run never
   registers it, in any mode; the MCP Apps proxy refuses it; the behaviour synthesis says each
   tool's state. The assistant may switch a tool off, never on (tighten-only).
2. **A personal MCP server may be managed by a platform** (`managed_by` from the closed
   vocabulary `ManagedPlatform`, `managed_item` the platform's catalogue key, `managed_state`
   its typed facts, `auth_type = "managed"`; held together by a CHECK, one server per account,
   platform and item). Every platform is declared once (`user_mcp/platforms.PLATFORMS`,
   complete at boot): its connector, its capability, its key header, its brand and its logo.
   The key stays in the person's connector, read through one door, held 30 s (no
   connector-change signal is needed: a key withdrawn stops serving within 30 s on every
   worker). A server whose platform is unusable (switch off, connector not active) is inert
   and said — never deleted; an unknown `managed_by` leaves its server inert. A platform's
   server is never shared, its address and authentication are immutable, and its
   declarations loosen nothing but a declared read (Q5).
3. **Composio, the first platform.** One session per account × toolkit (`user_id` =
   `lia-<account id>`), exposing all the toolkit's tools when they fit under the per-server
   cap, else its « important » ones first and, at equal importance, the reads before the
   acts (the tag is unreliable: what a cut leaves out acts). A connection claims its row
   first, creates the session (releasing the claim on failure), then activates or sends the
   person to Composio's Connect Link; the return is proved by a single-use state, settled on the
   vendor's own word (the account ACTIVE, LIA's user, the same toolkit), and a lost return is
   recovered from the vendor (« Check »). A toolkit needing a project auth config the project
   lacks, or an account when the instance has no public return address, is refused before
   anything is created. Disconnecting removes the vendor's accounts and session first, then
   the row — the row alone, said, when the person's connector is off. A repair gives a new
   session, keeps the tools the toolkit still offers within today's cap, and removes the
   replaced one.
4. **The person's list.** A platform's server switched off leaves LIA's list (decided by the
   server, its count exact) and stays, switched off, in the platform's catalogue; it leaves
   through the catalogue, never through LIA's delete. The catalogue is the person's: their
   key reads it (cached per account), their servers say where they stand with each app, a
   page and its counts come from one filtered reading (ADR-185).
5. **Icons.** A server's product icon is looked up once per address and re-encoded by the
   server as a small WebP; a platform's server is never looked up (its address is the
   platform's session): it shows its item's logo from the platform's one logo host, drawn by
   the page as an image (Composio serves SVG, which an image runs nothing of).
6. **Contract changes.** A personal server whose contract changes (a tool added, removed or
   re-declared) under the same configuration tells its owner once, through the notification
   registry (event `mcp_contract`); a change the person made (their choice of tools is part of
   the configuration's identity) is never told as one.
7. **The assistant follows, through a port.** `infrastructure/mcp/composio_contract` is the
   one port its operations reach (`agents` never imports `user_mcp`); the person's catalogue
   is read, and an app connected, disconnected or given its tools through confirmed
   application operations with their cards. No vendor link ever reaches the thread: an app to
   authorize is finished from the settings.
8. **Erasure and the sandbox.** An erased account takes with it, best effort, what LIA created
   at Composio in its name (accounts and sessions, on every key it stored); deleting the
   connector deletes nothing there. A project auth config created from the setup form
   (decision 11) stays: it is a setting of the person's own project, made at their request
   from their own application's values, and serves any client of that project. A sandbox run never receives the person's Composio key:
   it could act on every app they linked, around their switches and confirmations.
9. **Switches.** Capability `composio` (family « reach »), route- and service-enforced; its
   router is mounted only with the personal MCP servers.
11. **A project auth config, created from LIA** (owner request 2026-12-09). A toolkit no
    Composio-managed app, no self-service scheme and no « no account » serves (149 measured:
    OAuth 2, server-to-server OAuth, SAML) connects through the person's OWN OAuth
    application. Measured: its session is refused even with the project's config present,
    and created only when it NAMES it (`auth_configs: {toolkit: ac_…}`; an update keeps the
    link) — LIA names it at creation and repair. Connect refused for a missing config opens a
    form built from the toolkit's own description (`auth_config_details`, read alone for
    that and nothing else): the redirect address to register at the provider is SHOWN, the
    values are asked (a secret hidden), required ones checked, and sent in one request
    (`POST /api/v3.1/auth_configs`) — never stored, cached, logged or answered back by LIA:
    the router answers a refused value with a content-free 422 and caches nothing
    (`PrivateApplicationInputRoute`). The assistant never asks for them: a chat thread is no
    place for a secret. A project that already holds a config is refused a second, checked
    just before the creation (no lock is held across the vendor call, ADR-304: two
    submissions in the same instant could each pass, and the sessions then name the first
    enabled one; the form itself never sends twice).
    Connect and Repair both open the form on that refusal and resume once it is done; met
    again after the form, the refusal is said (« check it in the Composio dashboard »),
    never answered by the form a second time. A creation refused because the project
    already holds one is the goal met (an answer lost after the vendor created it): the act
    resumes. The vendor flags no secret and a name does not say one (X's `generic_id` is a
    bearer token, measured over the 149 toolkits): a value is typed in clear only when the
    vendor gave it a default, it names an address (`…Url`, `…Host`) or it is an identifier
    known to be none (`client_id`, `issuer`…); every other one is hidden. Composio checks
    none of the values at creation: a wrong one fails at the provider's page, and is
    corrected in the Composio dashboard (LIA offers no replacement yet).
10. **Provider calls (ADR-414).** What each trigger costs at Composio, and why (a listing is
    drained page by page, `COMPOSIO_*_PAGE_LIMIT` items each: one page suffices except for the
    toolkit catalogue, some 2,200 toolkits when measured on 2026-12-09):
    - *The catalogue dialog*: the toolkit catalogue, drained once per account and served for
      `COMPOSIO_CATALOGUE_CACHE_TTL_SECONDS` to every search, filter and page of the dialog;
      vendor-wide and quasi-static, while the person's own state with each app is read from
      LIA's rows on every request. It is reused by its age, which ADR-414 refuses where the
      person would see the difference: Composio publishes no change signal, nobody waits on
      its listing, and without it every search, filter and page would drain it again.
    - *Connect*: the toolkit as the catalogue lists it — the reading its tile shows, drained
      only when the cache is cold (one toolkit read alone comes in another shape, which once
      took toolkits needing no account for toolkits needing a setup) — the project's auth
      configs only for a toolkit that needs one, its tools (the default exposure), the session
      (created once), the person's connected accounts (an authorized one is reused), then the
      Connect Link — or, nothing left to authorize, the discovery.
    - *The return*: the connected account (the vendor's word), then the discovery. *Check*: the
      connected accounts, then the discovery.
    - *Tools*: the toolkit's tools; saving reads them again (the act checks today's offer),
      updates the session, then the discovery. *Repair*: the tools, a new session, the old one
      deleted. *Disconnect*: the accounts, each deleted, the session deleted. *Account
      erasure*: per stored key, the accounts, each deleted, each session deleted.
    - *The setup form*: the toolkit alone (its creation fields) and the project's configs;
      *saving it*: the catalogue's reading of the toolkit, the toolkit alone, the project's
      configs (never a second), the creation — then Connect as above, naming the config.
    - *A turn*: the tool router through the personal MCP pool (Streamable HTTP POSTs per call);
      the catalogue snapshot spares a listing per turn (ADR-366).
    - *The page*: one logo per toolkit from `logos.composio.dev`, kept by the browser.

    Every call is counted per service and result by the shared circuit breaker; the per-route
    counter (`connector_api_requests_total{operation}`) is fed by the OAuth clients today, the
    API-key base client joining it with ADR-414's lot on attribution.

## Consequences

- What is generic is the runtime: a second platform reuses the runs, the key door, inertness,
  the switches, the listing, the icons, the contract notices, the erasure registry and the
  guards. It brings its `PlatformDeclaration`, its client, its catalogue and connection flows,
  its settings dialog, its eraser and, for the assistant, its port and operations: the
  onboarding is deliberately not abstracted while one platform exists.
- No new dependency and no new metric: vendor calls are counted by the shared circuit
  breaker per service; a Composio server's tool calls by the personal MCP pool's metrics.
- The person's browser fetches Composio's logos from `logos.composio.dev` (no referrer,
  without credentials under COEP `credentialless`); under `require-corp` the glyph shows.
- Rejected: rasterising SVG on the server (a new native dependency), a vendor link in a
  card (a URL the thread would keep), a connector-change signal seam (the 30 s hold suffices),
  per-tool enablement bound to a declaration (a restriction must survive a catalogue change).

## Amendment 2026-12-12 — a platform declares the envelope its answers come in

**Context** (owner report of 2026-12-12: « un vrai souci avec le MCP YouTube », on dev and in
production). Measured on dev with real turns and the models the database configures:

- Every Composio answer is an envelope, `{"successful", "data", "error", "log_id"}`, the
  toolkit's own answer under `data` (YouTube, AllTrails and LinkedIn answers, and the vendor's
  `output_parameters`). Read as the answer, it hid each server's list one level down: the
  adapter itemizes a list at the top of an answer only, so a search of 25 videos became ONE
  wrapper, a pipeline loop over three trails iterated one item whose `$item.trail_id` was
  empty (the parameter left out, the server refused it), and no video carried its own picture.
- The pipeline then failed on two further defects that are not the platform's: the step's
  `result` hid the tool's answer ([ADR-074 amendment](ADR-074-Structured-Data-Contract.md)), and
  the planner is shown no shape for an answer no server describes (none of the 117 Composio
  tools declares an `outputSchema` in its MCP session; the vendor's REST catalogue describes
  the answers, read under decision 5).
- Outside LIA: a YouTube account connected through Composio's managed app
  (`is_composio_managed: true`) spends **Composio's** Google project quota, shared by all its
  customers. `403 quotaExceeded` answered the channel, playlist and video calls from 22:15 to
  01:58 on 2026-12-11 after some 26 calls of LIA's that day, and again at 14:54 on 2026-12-12,
  five hours after the daily reset — while searches, drawn from another pool, still answered.
  Composio's own documentation: a managed app shares its provider quota; a session uses the
  project's own auth config only when it NAMES it.

**Decision.**

1. A `PlatformDeclaration` states its `result_envelope` (`infrastructure/mcp/result_envelope.py`,
   `ResultEnvelope`: the answer's key, the verdict's, the error's): Composio's is `data`,
   `successful`, `error`. `platforms.result_envelope_of(server)` is the one door; a server no
   platform manages, or one naming a platform LIA no longer knows, has none.
2. The adapter opens it right after the call (`open_envelope`), before anything reads the
   result — its items, the step's result, the loop's data block, its media; the transport's
   blocks and `_meta` are kept. A failure the envelope declares (`successful: false`) raises
   the error a server's own failed result raises, before the call is counted a success. A
   shape that is not the declared envelope is read as sent, never guessed at.
3. One treatment for every personal server: only the declaration differs, and a server
   without one is read byte for byte as before — the person's own servers and a platform's
   never interfere (`test_result_envelope.py` holds both on the same words).

4. A refusal stays diagnosable without its words. `ResultEnvelope` also says where the
   platform puts the provider's HTTP status (inside the answer's part: Composio's
   `data.status_code`) and its own request id (`log_id`). `result_envelope.refusal_facts`
   reads them from the server's words, which the error carries (`MCPToolExecutionError.server_text`)
   and which are never logged. The adapter's `user_mcp_tool_error` warning then keeps
   `vendor_status` and `vendor_request_id`: an integer within the HTTP range and an identifier
   of at most 64 safe characters, nothing else
   ([ADR-317](ADR-317-A-Log-Line-Carries-Facts-Never-The-Words.md),
   [ADR-345](ADR-345-Fish-Audio-Served-Whole-One-Door-One-Allowance-Cues-Each-Engine-Reads.md)). The quota refusals above were
   diagnosed from words this warning no longer carries; their status says the same thing.
5. What a platform declares of its tools' answers is kept with its server
   ([ADR-390 amendment of 2026-12-12](ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md)):
   - Composio's catalogue lists each tool's `output_parameters`. Connecting, choosing the tools
     and repairing keep, in `managed_state["answers"]`, those that describe the answer itself.
   - `platforms.declared_output_schema` is the one door. The server's own declaration first,
     the platform's next, and never for the person's own server.

**Consequences.** A platform's answers are itemized like any server's: one card and one
picture per item, a loop over the server's real items. A planner shown the fields of a
described answer passes them; « auto » sends a turn needing an undescribed one to the loop
(ADR-390 amendment). The shared quota stays outside LIA's reach. The remedy is the person's
own Google app, declared in their Composio project. LIA's session names a project config only
for a toolkit Composio serves no app for, and names none for YouTube. Measured on 2026-12-12,
after the owner declared their own app and reconnected on dev, the account nevertheless runs
on it (`is_composio_managed: false`): the vendor attached the project's config. Its Google
constraints are the person's: publishing status, 10,000 units a day.
