# Agentic Telephony — Technical Reference

Per-user, agentic **outbound calls**: LIA phones a third party on the user's
behalf, pursues a stated objective (read-only), and reports back asynchronously
in the chat. Vendor: **ElevenLabs Agents** or **Fish Audio Agents**, ONE per
account, behind one seam (see
[Two vendors, one seam](#two-vendors-one-seam-adr-393)). Since
ADR-290 the phone is also a **channel**: LIA calls the account holder on a
number they declared and verified, with no confirmation card, and what they say
on the call comes back as their own turn (see
[Phone as a channel](#phone-as-a-channel-adr-290)).

- Architecture decisions: [ADR-127](../architecture/ADR-127-Agentic-Telephony.md)
  (third-party calls), [ADR-290](../architecture/ADR-290-Phone-As-A-Channel-Owner-Calls.md)
  (owner calls, verified number, relay, live tools),
  [ADR-393](../architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md)
  (the vendor seam, Fish Audio)
- Feature flag: `TELEPHONY_ENABLED` (default off). Per-user connector of the
  exclusive `telephony` category (`ELEVENLABS_TELEPHONY` or
  `FISHAUDIO_TELEPHONY`) in *Préférences → Mes connecteurs*.
- Status: implemented à blanc; vendor E2E gated on the P2.0 spike (see below).

## Architecture

```mermaid
flowchart TD
    U[User: "call Marie, ask if she's free Tuesday"] --> Tool[place_phone_call tool]
    Tool -->|connector active? resolve contact→phone| Draft[PHONE_CALL draft]
    Draft --> Critique[draft_critique — HITL confirm]
    Critique -->|confirm| Exec[execute_phone_call_draft]
    Exec --> Svc[TelephonyService.initiate_call]
    Svc -->|read-only, fields=start/end| Avail[availability.py — free/busy only]
    Svc -->|commit dialing row BEFORE dialing| DB[(phone_calls)]
    Svc -->|dynamic_variables incl. call_id| EL[Vendor dial through TelephonyVendor]
    EL -. post-call webhook (HMAC) .-> WH[POST /telephony/webhook — one route per vendor]
    WH -->|foreign-filter → per-user HMAC verify| Recon[authenticate_and_reconcile]
    Recon -->|fire-and-forget| PCC[process_completed_call]
    PCC -->|tool-less LLM synthesis| Synth[summary + proposal]
    Synth -->|mark_completed exactly-once| DB
    Synth --> Notif[NotificationDispatcher → chat + push]
```

**Key modules** (`src/domains/telephony/`):

| File | Role |
|---|---|
| `vendor.py`, `vendors.py` | **The vendor seam (ADR-393).** `TelephonyVendor` declares what LIA asks of the vendor whose agent phones — the wizard, the agent before a dial, the call, the call-back tools, the post-call event — with its neutral values (`PhoneLine`, `DialRequest`, `DialAnswer`, `ConversationProbe`, `AgentState`, `AgentNotReady`). `vendors.py` is the registry by connector type, held complete against the `telephony` category at boot (`assert_telephony_vendor_completeness`), and the ONE reader of « which connector phones for this account » (`active_telephony_connector`). |
| `elevenlabs_vendor.py`, `fishaudio_vendor.py` | One class per vendor. ElevenLabs' logic moved behind the seam as it stood; Fish Audio's is described [below](#two-vendors-one-seam-adr-393). |
| `agent_toolbox.py`, `tool_wire.py`, `webhook_signature.py` | The system tools a vendor's agent holds, in the words a phone prompt takes (`AgentToolbox`, `toolbox_words`); the call-back tool's shared wire facts (`LIVE_TOOL_HEADER`, `CALL_ID_VARIABLE`, `LiveToolParameter`); ONE timestamped-HMAC check both vendors' signatures go through (`verify_timestamped_hmac`, the scheme's version its only parameter). |
| `connector.py` | Activation wizard backend, by the vendor the request names (validate key → provision guardrailed agent → store encrypted connector); a vendor whose webhook LIA writes gets a secret LIA draws, and an API address only this machine resolves is refused before anything is created; activating a vendor switches the other off in the same transaction (`ConnectorService._deactivate_conflicting`, the OAuth doors' own rule); `deactivate` releases every telephony connector — the switched-off one included, with the key its row still stores — best-effort at the vendor. |
| `router.py` | Two routers under `/telephony`, both mounted by `TELEPHONY_ENABLED`: `router` is the capability and refuses under the operator's switch; `record_router` serves what the switch leaves reachable (ADR-280) — what the person already has, and the end of a call already placed: `DELETE /connector`, `GET /identity`, `DELETE /identity/number`, `GET /calls`, `GET /calls/{call_id}`, `POST /webhook` (ElevenLabs), `POST /webhook/fishaudio`. |
| `client.py` | Thin async ElevenLabs Agents client (`xi-api-key`); `call_recording_enabled=false`; injectable transport for tests. Fish Audio's is `infrastructure/llm/providers/fishaudio_agents.py`, shared with the live provider. |
| `agent_prompt.py` | Fixed guardrail system prompt + per-call dynamic vars — including the localized `current_datetime` anchor: the voice agent has no clock of its own, so a callee's "tomorrow" was unresolvable without it (observed: agreed "tomorrow"=Saturday spoken back as Sunday) — + the `data_collection` schema (contract with the webhook extractor) + the config fingerprint powering the lazy agent re-sync (`initiate_call` PATCHes the vendor agent on drift — prompt/settings changes need no reactivation). |
| `availability.py` | Free/busy projection — **busy ranges only**, never titles/attendees/locations. |
| `service.py` | `initiate_call`: guard → no call beside an awake Live session (`live_in_progress`, read through `domains/shared/voice_exclusivity`, and again once the dialing row is committed — ADR-301 amendment 2026-12-16) → **self-healing** one-active pre-check (vendor conversation-status probe closes rows whose webhook never arrived, then the stale threshold inline — the guard no longer depends on the reaper's tick) → lazy agent config re-sync → ONE read of the agent, its tools put in the call's exact state (refused when they cannot be) and its palette → availability → **commit dialing row → dial → persist conversation id**. |
| `webhook_handler.py` | The vendor's binding turns the event into the call record (or drops an event that closes nothing) → foreign-filter → resolve → agent match → per-user HMAC verify (Stripe-style `t=,v0=` at ElevenLabs, `t=,v1=` at Fish Audio) with the secret the connector row STORES, whatever its status (`connectors/api_key_credentials.py`): a call placed before its vendor was switched off still reports its end (ADR-280). |
| `return_synthesis.py` | Tool-less synthesis (structured output **through the central `get_structured_output_with_retry` chokepoint** — a direct `with_structured_output` bypasses the provider constraints it carries, e.g. DeepSeek V4 thinking rejects the forced `tool_choice` with a 400 (prod incident 2026-07-29: every return degraded to the raw English vendor summary); enforced repo-wide by the AST guard `test_no_direct_structured_output_guard`. Token usage is read via the shared `TokenCaptureHandler`, and the `telephony_synthesis` budget is calibrated for the debrief-era output *plus* reasoning tokens on thinking models) + `process_completed_call` (exactly-once, minimized persistence, token tracking, **arms + delivers the durable return outbox**). |
| `repository.py` | `PhoneCall` data access: F12 active-guard, `mark_completed` (atomic conditional UPDATE **+ PENDING outbox arm + SYNTHESIZED inbox close + transcript purge**), `mark_notification_delivered` / `fetch_recoverable_notifications` / `record_notification_failure`, **`persist_return_inbox` / `fetch_recoverable_returns` / `expire_stale_returns` (T1-A inbox)**, reaper queries. |
| `reapers.py` | Stale-call recovery (interval) + **return-notification recovery (interval, T1)** + **pre-synthesis return recovery (interval, T1-A)** + retention purge (daily). |
| Tool | `agents/tools/telephony_tools.py::place_phone_call` (draft-producing) + `execute_phone_call_draft`; refuses the owner's own verified number (`callee_is_the_user`). |
| i18n | `core/i18n_telephony.py` (all backend strings, 6 languages). |
| `phone_numbers.py` | ONE normaliser to E.164 (`normalize_phone`, `to_e164`, `same_line`) — the section shows the number WHOLE so a typo is visible. |
| `identity.py` | `TelephonyIdentityService`: the declared number (encrypted), its verification date, the rich-context switch; `verified_number` is the ONE seam the no-card exception rests on. |
| `verification.py` | `TelephonyVerificationService`: places a `VERIFICATION` call reading a `secrets`-drawn code aloud; code + attempt counter in Redis (`telephony_verify*`, `USER_RUNTIME`), constant-time compare, 429 lock past the attempt cap. |
| `mandates.py` | One vendor agent, three mandates (`CallKind`): the baked third-party mandate, and the owner / verification overrides rendered server-side (`build_override`), boot-asserted (ADR-085). |
| `self_call_context.py` | The context block an owner call carries — memories, agenda, reminders, open loops, recent exchanges (each with when it was written, in the person's zone and words, [ADR-381](../architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md)) — under `TELEPHONY_SELF_CONTEXT_MAX_TOKENS`, cuts stated, every read filed on the `phone_call` surface. |
| `owner_call.py` + `infrastructure/scheduler/voice_relay.py` | The owner-call completion path by the mode the row RAN (ADR-301): a DIRECT call is synthesised (`synthesize_relay`, the chokepoint, `SelfCallRelay`: `owner_confirmed`, `relay_message`, `summary`) and relayed (RELAYING outbox, fallback notification, `RelayOutcome`); a LIVE call closes with no return to deliver and the voice session's own books (`voice_session_closing`). |
| `delegation_tool.py` + `callback.py` | The Live mode's ONE vendor tool (`send_to_lia`, asynchronous, the browser's own description and schema), provisioned by fingerprint and held against the workspace before every Live owner call; where the vendor calls back (`TELEPHONY_CALLBACK_BASE_URL`, else `API_URL`) and whether it can (`is_public_host` — a private host makes Live unavailable). |
| `infrastructure/scheduler/phone_relay_runner.py` | Runs the relayed turn through `stream_instruction(spoken_by_person=True)` with a VISIBLE `phone_call` origin; retries a busy thread, stands aside for a pending question, settles the outbox. Lives outside `telephony` so the domain never imports `agents`. |
| `live_tools.py` (telephony) + `agents/telephony/live_tools.py` + `agents/telephony/live_provisioning.py` + `live_tools_router.py` | Live read-only lookups during an owner call (flagged): derived token, vendor tool bodies, fingerprinted provisioning verified against the workspace before every owner call (`live_provisioning.py`), the session-less call-back, which reads the call on short sessions closed before the lookup or the delegated turn (ADR-304). |
| `workspace_tools.py` | The ONE door both voice surfaces use to keep LIA's tools exact in the person's ElevenLabs workspace (ADR-373 amendment 2026-11-11): `holds` (everything LIA sent served as sent), `repair_set` (a drifted tool rewritten in place, a lost one re-created), `create_tools` (all or nothing), `agent_tool_ids`. |
| Tool | `agents/tools/telephony_self_tools.py::call_me` — `reversible` with a written reason: no card, and a routine may plan it. |

## Voicemail: the portal owns the spoken message

All outgoing mandates (third-party, owner direct, owner Live and number
verification) delegate a detected answering machine to ElevenLabs'
`voicemail_detection` system tool, once, without accompanying speech. The
provider plays the message configured in its portal, if any, and terminates the
call. LIA neither composes an additional message nor calls `end_call` on that
path. This takes precedence over the ordinary greeting, identity check, recap
and goodbye; a verification code is never read to a voicemail.

The versioned prompts carry this rule explicitly. Their former instructions and
examples asked the model to speak a message itself, competing with the provider's
configured message. The HTTP client enables the system tool without supplying a
`voicemail_message` value. The portal remains the place to edit that text.

**A vendor with no detection tool (ADR-393).** The four prompts no longer name
a tool: they take the vendor's own vocabulary (`AgentToolbox` — at ElevenLabs
`end_call` and `voicemail_detection`, at Fish Audio `_end_call` and nothing for
a voicemail, the vendor having removed its detection). Where no voicemail tool
exists the agent is told to hang up and leave NO message: nothing is detected,
so the call is never filed `voicemail`, and a greeting the agent heard is a
transcript the return synthesis reads. The wording per family lives in
`prompts/v1/telephony_agent_toolbox_lines.txt`; frozen digests
(`test_agent_toolbox_prompts.py`) hold what an ElevenLabs agent reads.

**One message for every mandate, kept (owner decision 2026-11-14).** The portal's
text belongs to the agent, so it plays wherever a mandate meets an answering
machine: a third-party call, an owner call reaching the owner's own voicemail, a
number verification (whose code is never read there). A text per mandate would move
it from the portal to LIA; the owner kept the portal's single message.

The baked third-party prompt participates in the existing agent-config fingerprint
and is synchronized before the next call after deployment; the owner and
verification prompts travel as per-call overrides. HTTP contract tests verify
that neither create nor update supplies a voicemail message. A real phone call is
still needed to verify acoustic timing and the provider's delivered speech.

**A tool is called, never written (2026-11-14).** The provider's conversation log
showed the model SPEAKING the tool call the prompts' examples wrote as text: the
voicemail recording began with « voicemail_detection reason = automated greeting… »
before the portal message, and an answered call ended on « [Action: end_call()] ».
The four voice prompts (`telephony_agent_system_prompt`, `telephony_self_call_system_prompt`,
`telephony_self_live_system_prompt`, `telephony_verification_prompt`) now describe each
tool in their context lines, never as a call notation, and carry one rule line: every
character written is spoken aloud. A guard holds them to it
(`tests/unit/domains/telephony/test_voice_prompts_speak_only_words.py`: no bracketed
action, no tool signature written as speech, the rule line present).

See the [ElevenLabs voicemail tool documentation](https://elevenlabs.io/docs/eleven-agents/customization/tools/system-tools/voicemail-detection).

## Post-call language and unanswered calls

The provider's transcript summary is model input, not a localized fallback. When
the return synthesis fails, both owner and third-party calls use the central
`get_return_phrases` notice in the account's language; the raw vendor summary is
neither appended to that notification nor stored as its recap. A failed synthesis
also supplies no evidence that the owner answered.

An owner call answered by voicemail needs no model or chat relay. Its terminal
status reads the provider's explicit phone result or an executed
`voicemail_detection` tool, as well as the legacy status/reason fields. A prose
summary mentioning voicemail is never evidence by itself. Before tool cleanup or
notification delivery, the durable outbox already holds the localized unanswered
notice (or the separate line-failure notice). An interruption at that point cannot
turn a known unanswered call into a claimed chat-relay failure. These rules apply
to both direct and Live owner calls and are exercised in all supported languages.

**A third-party call's return states the provider's facts (2026-11-14).** Measured in
production: the two calls of 14/11 that reached a voicemail returned « I placed your
call but could not produce a detailed summary ». The synthesis had failed three times
on each (the structured door rejected five blank-string lists), and it had never been
told what the provider recorded (`call_result: voicemail`, the voicemail tool's result
carrying the message it played). Now:

- `telephony/call_facts.read_call_facts` reads, once, the status and whether the
  provider left its voicemail message (`voicemail_message_left`: yes, no, unknown);
- when nobody on the line spoke (no answer, a voicemail, a failed line), no model is
  asked: the return is the fixed sentence of its case in the account's language
  (`RETURN_PHRASES`: `voicemail_left`, `voicemail_not_left`, `voicemail_unknown`,
  `no_answer`, `line_failed`, six languages), naming the callee;
- otherwise the synthesis receives a `CALL FACTS:` line it must not contradict, and its
  failure falls back to that same sentence; the generic refusal remains only for a
  call that connected;
- a blank where a list is expected is the absent value
  (`tool_call_rescue._blank_where_a_structure_is_expected`), and the prompt writes
  empty lists as `[]`.

**A call nobody reports on is told (2026-11-14).** Two sweeps close a call without
its return: the stale-call reaper (no terminal webhook, `stale_no_webhook`) and the
return reaper giving up a synthesis (`return_synthesis_gave_up`, its transcript
purged). Both closed the row in silence (production, 2026-07-17). Each now arms the
call's return outbox in its own transaction (`telephony/closing_notices.py`):
`PENDING`, the words in the owner's language and `completed_at`, so the notification
reaper delivers it past its grace window, to the discussion the call was placed from.
A third-party call says that no report came, naming the callee (`no_report`), or
that no summary could be made (`fallback`); an owner call says the same in the
second person (`relay_no_report`, `relay_failed`). A verification call owes no
return, and a Live owner call brought every request to the chat during the call.

**The return comes back to the discussion the call was placed from** (ADR-378
amendment 2026-11-14): third-party and owner calls, direct, Live delegated or
closing, record their origin (`phone_calls.origin_conversation_id` /
`_revision`); the synthesis, the unanswered notice and the owner's relayed turn are
archived there while that generation lives, in Main otherwise, and the push opens it.
Its bill follows it: the call's spend is filed before any discussion is known (the
lookups, the synthesis), so the door writing the call's words names the bill's
discussion (`conversations/run_bills.attach_run_bill`, from the notification
dispatcher's archive and the voice relay). The return's bubble shows the call's cost
there, and that discussion's totals count it. A bill already named keeps its
discussion; past bills are not rewritten.

## Security invariants (do not weaken)

1. **Read-only, minimized by capability.** The agent only ever receives a
   free/busy snapshot (`fields=["start","end"]` → busy ranges). Meeting details
   are never fetched, so they cannot leak — regardless of what the callee asks.
2. **Per-user HMAC, foreign-filter first.** The webhook secret is per-connector;
   resolve `call_id → PhoneCall → connector` **before** verifying the signature.
   Unknown/foreign/malformed → 200 + ignored counter; known-call + forged
   signature → 4xx. No PII on any webhook log path.
3. **Secrets encrypted, never in JSONB.** API key + webhook secret live in
   `credentials_encrypted`; only non-secret ids in `connector_metadata`. The
   callee phone is encrypted at rest (`callee_phone`); the calls API
   (`GET /telephony/calls`) omits it entirely.
4. **No recording, transcript never persisted (D-8).** Only `summary` +
   minimized `StructuredCallData` survive; the transcript feeds synthesis then
   is discarded. The retention reaper clears content past its TTL.
5. **No PII at INFO/WARNING.** Logs carry IDs/counts/status only — never names,
   phones, summaries, or collected values (a `ValidationError` message is logged
   by type, not value, to avoid leaking a collected detail).
6. **Mandate boundary (no unrequested spending).** The voice agent's mandate is
   exactly the objective: it never accepts a surcharge, upsell, substitution or
   commitment beyond it — even a small one. It captures the offer and its price,
   defers, and announces a call-back; the deferred item flows through two
   dedicated structured fields (`additional_costs`, `pending_user_decision`)
   that the synthesis MUST surface (every cost stated, every open point flagged
   with a how-to-proceed question). Enforced in the system prompt (Goal step 4 +
   guardrail) and in the synthesis prompt's hard rules.
7. **No card only for a VERIFIED number (ADR-290).** `call_me` runs without a
   confirmation card because the person who would confirm is the one who picks
   up — and that holds only if the number is proven theirs: declared in the
   settings, then heard reading a code LIA spoke. Never a name match. The
   third-party tool refuses that same number, so an owner call can never go
   through the stranger's mandate by another door. **The spoken code is bound
   to the number it was dialled on**: the Redis value carries the number, and
   a code heard on A never verifies B (declare A, hear the code, switch to B,
   type it — refused, the code voided). A verification call counts against
   the same hourly cap as every paid call (`TELEPHONY_RATE_LIMIT_PER_HOUR`),
   so a stolen session cannot make LIA ring arbitrary numbers at will.
8. **Nothing of the owner's context is ever baked into the agent.** The
   provisioned agent also phones strangers; the owner mandate travels as a
   per-call override. Its live tools (lot 7) are attached to the agent for the
   owner's call ONLY — the vendor refuses `tool_ids` inside an override
   (measured on a real call 2026-09-16, the call died at pickup) — and the
   connector remembers it: they come off when the call ends, and the dial path
   detaches them again before any third-party or verification call leaves,
   while the third-party prompt names any attached lookup as refused.
9. **The live-tool call-back opens only for an active owner call.** No session;
   a token DERIVED from the connector's webhook secret (never the secret
   itself); the call must be `SELF`, on the line and younger than the
   stale-call timeout; the tool must be allow-listed, read-only by
   construction, and currently offered; a per-call budget bounds the lookups.
   Every refusal short of a wrong secret on a qualifying call reads « not
   found ».

## Data model — `phone_calls`

One row per placed call. `status` (dialing → in_progress → completed/no_answer/
voicemail/failed/cancelled), `outcome` (objective_met/partial/declined/
unreachable), `call_seconds` (factual, never money — D-9), `summary` +
`structured_data` (purged after `expires_at`). `debrief` (ADR-174, JSONB
nullable with `none_as_null=True` — an EMPTY debrief must persist as SQL NULL,
not the JSONB `'null'` literal, or `IS NOT NULL` lies and the retention purge
leaves a ghost): commitments, follow-up tasks/reminders, message draft, points
to verify, and `key_points` — the factual findings the call produced (opening
hours, availability, an answer), populated even when nothing is actionable;
same retention as `summary`. Return-outbox columns (T1):
`notification_status` (pending/delivered/failed), `notification_payload`
(minimal `{content, title}` to re-dispatch without re-synthesizing),
`notification_attempts`. Three partial indexes: one-active-call-per-user (F12,
unique), the ElevenLabs conversation id (unique), and PENDING notifications by
completion time (the reaper's scan).

## Return durability (T1)

The return notification (summary + proposal) delivered to the user after a call
completes is a **transactional outbox**, so a hard crash cannot lose it:

1. `mark_completed` writes the terminal call state **and** `notification_status =
   PENDING` + `notification_payload` in ONE atomic conditional UPDATE. The return
   is a committed durable record *before* it is dispatched.
2. `process_completed_call` dispatches, then flips PENDING → DELIVERED **only once
   the dispatch reached a channel the person finds later** — archived in the
   conversation, pushed, or sent on an external channel
   (`dispatch(..., require_durable=True)`, read through
   `NotificationResult.durably_delivered`). The dispatcher never raises for a
   channel failure, and an SSE event alone reaches an open tab or nobody, so a
   dispatch without a durable channel leaves the row PENDING (audit AC-003; until
   2026-10-23 any dispatch that did not raise was filed as delivered). A dispatch
   error is swallowed (not re-raised — the old retry loop could never re-dispatch,
   since `mark_completed` is already terminal) and the row is left PENDING.
3. `telephony_notification_reaper` (interval, single-instance under leader election
   + `max_instances=1` = the lease) re-dispatches PENDING rows from their payload
   once past a grace window (so it never races the live dispatch of a
   just-completed call), bounded by `TELEPHONY_NOTIFICATION_MAX_ATTEMPTS` before a
   row is retired to FAILED. A failed attempt is counted **on a session of its
   own**: a database error in the dispatch's archive aborts the dispatch session's
   transaction, and a COMMIT on an aborted transaction rolls back in silence
   (measured on PostgreSQL) — counted there, the attempt was lost and the row
   never reached its cap. Proven end to end on PostgreSQL by
   `tests/integration/domains/telephony/test_notification_reaper_durability.py`.

### Pre-synthesis inbox (T1 approach A)

The outbox above only protects the window *after* synthesis. The webhook itself
is delivered by the vendor exactly once, so a crash *during* synthesis (before
`mark_completed`) previously lost the return. The pre-synthesis inbox closes that
window:

1. The webhook handler persists `return_status = RECEIVED` + the **Fernet-encrypted**
   raw payload (`return_webhook_encrypted`) + `return_received_at` and COMMITS
   **before responding 200**, so the transcript needed to (re)synthesize survives a
   crash — encrypted at rest (D-8 relaxation validated by the product owner).
2. `mark_completed` flips `RECEIVED → SYNTHESIZED` and **purges the encrypted
   transcript** in the same atomic transition, so it only rests on disk for the
   synthesis window.
3. `telephony_return_reaper` (interval, single-instance) re-runs the idempotent
   `process_completed_call` for `RECEIVED` rows past `TELEPHONY_RETURN_GRACE_SECONDS`
   (never racing the live synthesis), decrypting the persisted payload; a row still
   stranded past `TELEPHONY_RETURN_MAX_AGE_MINUTES` is retired to FAILED and its
   transcript purged.
4. The stale-call reaper explicitly **excludes `RECEIVED` rows** (the return reaper
   owns them), so it can never fail a recoverable call out from under recovery.

Crash matrix: *before `mark_completed`* → the encrypted `RECEIVED` inbox is
committed; the return reaper re-synthesizes from it after the grace window (incl.
after a restart), or gives up + purges past max-age; *after commit, before/mid
dispatch* → PENDING, the notification reaper recovers it on the next tick. A
duplicated webhook loses the `mark_completed` race (exactly-once) and never
reverts a SYNTHESIZED row back to RECEIVED. Worst case is a rare duplicate
notification on a mid-dispatch crash — deliberately preferred over a lost return.

## Vendor refusal — the 200 that means "no"

`POST /convai/conversations/outbound-call` answers **HTTP 200 even when it
declines to dial**: the refusal lives in the body, as `success: false` with a
`message` (observed: *"The source phone number provided … is not yet verified
for your account"*).

Treating that as a placed call left a `DIALING` row that nothing would ever
close. Worse, such a row carries **no conversation id**, so the self-healing
probe of the one-active-call guard cannot even ask the vendor about it: the row
blocked every further call until the 15-minute stale threshold elapsed.

`TelephonyService._dial_and_interpret` therefore tells its outcomes apart:

| Vendor answer | Status | Row transition | What the user is told |
|---|---|---|---|
| `VoiceVendorRefusal` with `is_auth_error` (at ElevenLabs: 401, or a 4xx whose body carries `detail.type == "authentication_error"`) | `auth_failed` | `mark_dial_failed(initiate_auth_failed:<code>)` | the stored connector key is no longer valid — reconnect the telephony connector; retrying will not help |
| `VoiceVendorRefusal` 408, 429 or 5xx | `failed` | `mark_dial_failed(initiate_failed:<code>)` | transient — "try again in a moment" |
| `VoiceVendorRefusal`, another 4xx | `refused` | `mark_dial_failed(initiate_refused:<code>)` | the request itself was refused — retrying as is will not help |
| transport failure that never reached the vendor (`request_outcome.never_reached_the_server`: refused connection, connect timeout, no pooled connection) | `failed` | `mark_dial_failed(initiate_unreachable)` | transient — "try again in a moment" |
| transport failure after the request left (a read timeout, a cut answer) | `unknown` | none: the row stays active | the outcome is unknown; the return, or the stale sweep's notice, follows |
| `DialAnswer(accepted=False)` — ElevenLabs' `200` + `success: false` | `rejected` | `mark_dial_failed(initiate_rejected:<message>)` | configuration — retrying will not help |
| `DialAnswer(accepted=True)` — ElevenLabs' `200` + `success: true`, Fish Audio's accepted dial | `placed` | `set_conversation_id(...)` | the call is ringing |

Before the dial, a vendor whose agent runs a PUBLISHED version may refuse to be
prepared (`AgentNotReady`): `agent_unpublished` and `agent_draft_pending` say
what to do on the vendor's portal — no row is dialled, and « try again » would
be a lie. Every class above is `core/vendor_refusal.VoiceVendorRefusal`, the
base of both vendors' errors: the dial path names no vendor.

The auth classification is structural (the vendor's `detail.type` taxonomy
field, read on the full body before log truncation) — never a message
substring. Observed in production 2026-08-15: ElevenLabs stopped accepting a
legacy key-ID-shaped credential with 400 `invalid_api_key`, and every call
died behind the generic "try again" message. Until 2026-11-14 every other 4xx was
told "try again" too (production: `initiate_failed:404` and `:400`), and a lost answer
escaped as an unhandled transport error. An `unknown` dial stays active because the
call may be ringing; the confirmed tool still files its effect as failed (the
register has no unknown outcome, ADR-263), and a call that did ring returns normally.

A `placed` call **without** a conversation id keeps its row active on purpose:
it may well be ringing, and closing it would let a second call start in
parallel — the one thing the guard exists to prevent. It is simply unprobeable,
and a `telephony_call_initiated_without_conversation_id` warning says so.

`_STATUS_TO_PHRASE` (`agents/tools/telephony_tools.py`) maps each non-placed
status to a locale key. The mapping is a module constant so the completeness
test imports it rather than re-parsing the source, and it asserts the set of
statuses equals `get_args(_InitiateStatus)` minus `placed`, with every phrase
present and non-empty in all six languages.

## Calls surface (A6)

`GET /telephony/calls` shipped with the domain and was consumed by nothing.

Relations links each call to `dashboard/settings?section=telephony-calls&call=<uuid>`.
The selected call opens with its details and keyboard focus. A call already in the
recent page is reused; an older one is read through authenticated
`GET /telephony/calls/{call_id}`, using an owner-scoped SQL predicate and the same
public projection as the recent list. Missing and foreign calls have the same 404
response. This read never calls a provider or model and does not expose the stored
phone number. Changing accounts cancels the old read; manual refresh also reloads
an older selected call.
Two frontend surfaces read it now:

- `TelephonyCallsSection` — a deep-linkable settings section
  (`?section=telephony-calls`) listing name, objective, status, outcome, recap
  and duration. Never the number: `TelephonyCallSummary` has no field for it.
- `ActiveCallBanner` — a status line above the chat thread, visible only while
  a call is `dialing` or `in_progress`.

`useTelephonyCalls` polls **only** while a call is in flight (15 s) and stops as
soon as none is: there is no intermediate webhook, only a post-call one, so
there is nothing to stream and the hook does not pretend otherwise. A 404
(feature flag off) silences it permanently. The banner also re-reads on every new
conversation turn, because a chat opened *before* the call would otherwise never
see one start.

## Phone as a channel (ADR-290)

```mermaid
flowchart TD
    S[Settings: number declared] -->|PUT /telephony/identity/number| ID[(users.phone_number_encrypted)]
    S -->|POST /telephony/identity/verify| V[VERIFICATION call reads a code]
    V -->|POST /telephony/identity/confirm| OK[phone_number_verified_at]
    C[call_me_tool — chat or routine] -->|verified number only| Ctx[self_call_context — budgeted sections]
    Ctx --> Svc[TelephonyService.initiate_call kind=SELF]
    Svc -->|sync agent — permission in fingerprint| EL[one vendor agent]
    Svc -->|attach live tools to the agent, then conversation_config_override| EL
    EL -. webhook tool call-back .-> LT["POST /telephony/tools/{name}"]
    EL -. post-call webhook .-> WH["POST /telephony/webhook"]
    WH --> OC[owner_call.process_owner_call]
    OC -->|synthesis: owner_confirmed, relay_message| RL[phone_relay_runner]
    RL -->|stream_instruction spoken_by_person| Turn[the person's own turn]
    Turn -->|drafts wait in the chat| Chat
```

- **Identity**: `GET/PUT/DELETE /telephony/identity[/number]`,
  `POST /telephony/identity/verify` and `/confirm`, `PATCH /telephony/identity`
  (the rich-context switch). The settings section `TelephonyIdentitySection`
  shows the number whole, offers the verification call, and asks for the code
  only while one is pending; a 409 (the code expired, the number changed)
  re-reads the identity so the form stops asking for a code nobody can type.
- **Mandates**: `THIRD_PARTY` (baked), `SELF` (owner prompt
  `telephony_self_call_system_prompt` and greeting), `VERIFICATION`
  (`telephony_verification_prompt` and greeting). An override is the prompt
  and the greeting, nothing else: the language and the duration cap are the
  portal's (owner decision, 2026-09-16). The override is rendered with
  `str.format`; a `{{…}}` inside a value is neutralised so the vendor never
  reads it as a variable.
- **Relay**: exactly-once and crash-safe. Once the turn ran, a push (and only
  a push: the rows are already in the chat) tells the person LIA acted —
  `relay_answered`, or `relay_drafts_waiting` when a draft waits for them —
  because the person who hung up may not be looking at the app. Their draft
  cards render as the chat's `lia-card`: `card_surface()` reads the origin's
  VISIBILITY, not its mere presence (a hidden origin is a ticket, a visible
  one is the chat). `mark_completed` arms the outbox as
  `RELAYING` BEFORE the turn; `mark_relay_delivered` / `mark_relay_fallback`
  settle it by conditional update; `recover_stale_relays` (notification
  reaper) hands a `RELAYING` row older than `TELEPHONY_RELAY_MAX_AGE_MINUTES`
  back to `PENDING`. `RelayOutcome` (`answered`, `waiting`, `empty`,
  `not_owner`, `pending_question`, `busy`, `quota_blocked`, `failed`) is
  counted (`telephony_relay_total`), stored in
  `notification_payload.relay_outcome` and drawn on the calls list. The relayed
  turn is a `phone_call` origin with `hidden=False`, so the archived message
  carries the badge the chat draws.
- **Live tools (lots 7-8, `TELEPHONY_LIVE_TOOLS_ENABLED`)**: the phone
  reads everything the chat reads (owner decision 2026-09-16). The tool set
  is a RULE over the catalogue, not a list (`derive_live_tool_specs` in
  `agents/telephony/live_tools.py`): every tool that only reads (`search`
  category or an explicit `read` policy — never the `readonly` inference
  fallback), is not a `system` tool (those answer inside a turn), runs
  outside the pipeline's executor, belongs to a domain the voice is offered
  (`domains/shared/phone_domains.PHONE_DOMAINS`, the register's own
  vocabulary), and whose required parameters a voice can fill
  (`agents/telephony/voice_parameters.py`): an identifier — by its name or
  by the ontology's `RESOURCE_ID` category — hides its parameter, and a
  tool that requires one is left out; a tool whose only required parameter
  is a request OBJECT is offered by that object's speakable fields and
  called back re-nested; every bound the tool enforces is published.
  `PHONE_DOMAINS` is no list any more: it is derived from the decision
  table every agent domain has a row in
  (`domains/shared/domain_surfaces.py`, ADR-423), which the boot holds
  complete — `generated_file` is withheld there because it SHOWS cards no
  voice surface draws, `setting` because it configures the application.
  A native lookup declares the catalogue tools it stands for
  (`LiveToolSpec.stands_for`) and exists only while one of them is mounted:
  `recall_memories` stands for `search_memories_tool`, the SMS adapter for
  the catalogue's SMS reads — which is what lets `memory` be offered for
  what was SAID in past exchanges. What the PERSON withdraws is the chat
  turn's own door (`turn_catalogue.without_person_withdrawals`: a connector
  they have not connected, the SMS conditions, an inbox analysis switched
  off). Measured on the real catalogue with every gate open (2026-12-15):
  72 derived tools and the 2 native lookups, over 31 domains, all of them
  served. The domains THIS deployment serves are published at boot
  (`publish_served_phone_domains`): Media and News, off by default, give
  no switch on an instance that does not mount them. The vendor description
  is the voice line of
  `telephony_live_tools.txt` when one exists, else the manifest's own first
  paragraph. Provisioned per connector by fingerprint
  (`connector_metadata.live_tool_ids` / `live_tools_hash`), concurrently
  under `TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY` (sixty sequential
  creations would hold a dial for a minute; measured 2026-12-16 with the full
  set of 74 on throwaway agents: ElevenLabs and Fish Audio each held 74 on one
  agent, Fish Audio once a parameter description of 529 characters was cut —
  it refuses one over 500, and the whole set with it, so every description
  the voice sends is held to 500 by a test), deleted at deactivation after the
  agent; attached to
  the AGENT before an owner call (`set_agent_tool_ids`,
  `connector_metadata.live_tools_attached`) — the subset the PERSON left on
  (`users.phone_disabled_domains`, the DISABLED set so a new domain is on by
  default; switches in *Mon téléphone*, vocabulary published by
  the API as `available_domains`) — and detached once it ended (`owner_call`)
  or before the next stranger is dialled (`_arm_agent_tools`); measured
  2026-09-16 on a real owner call, the vendor refuses `tool_ids` inside the
  per-call override (« Tool IDs not attached to this agent ») and the call
  dies at pickup. **Never out of date or incomplete** (owner decision
  2026-11-11, ADR-290 and ADR-373 amendments): before every owner call the
  recorded tools — the lookups and the Live delegation tool — are held against
  the workspace's webhook tools through the door the live sessions share
  (`telephony/workspace_tools.py`): edited on the portal, rewritten in place;
  lost, re-created and recorded (`live_agent_tools_repaired_total{surface="phone"}`).
  Before EVERY dial the agent is read once (`TelephonyService._read_agent`,
  the palette's read too) and put in the call's exact tool state — a stranger
  or a verification gets an agent carrying nothing, whatever
  `live_tools_attached` says. Tools that cannot be made exact, or an agent that
  cannot be put in the call's state, refuse the call (`agent_sync_failed`)
  instead of dialling it without its tools or with someone else's. The owner
  prompt names the DOMAINS it may look into, in
  words, never fifty tool names. The call-back runs the
  registered tool on a synthetic runtime, arguments validated through the
  tool's own call schema, bounded `TELEPHONY_LIVE_TOOL_INNER_MARGIN_SECONDS`
  under `TELEPHONY_LIVE_TOOL_TIMEOUT_SECONDS`, result reduced to what a
  VOICE can say (`agents/telephony/voice_projection.py`: identifiers, links
  and wire details dropped, a nested value spoken through its `formatted` /
  `name`, a list of records counted — measured 2026-09-16: four weekend
  events were returned and the agent heard ONE, the raw event JSON having
  eaten the budget) then paged under `TELEPHONY_LIVE_TOOL_RESULT_MAX_TOKENS`
  (the cut stated), consultation filed under the section named after the
  tool's domain, inside a collector the route opens itself. The call-back
  reads the person's switches from THEIR row at every call: a tool still
  attached by a stale PATCH answers « not found » on a domain switched off
  since. Needs a PUBLIC `API_URL` the vendor can reach.
- **The assistant's personality (lot 9, ADR-373)**: the instruction the person
  configured for LIA (`PersonalityService.get_prompt_instruction_for_user`,
  the chat's and the voice flow's own door) is read once at the dial,
  best-effort, and rendered into the owner prompt as the voice sessions' ONE
  personality block (`voice_sessions/mandate.personality_block`, neutralised
  like every value; LIA's default manner when none could be read): facts and
  acts first, the personality over every other word and the delivery. A
  STRANGER never hears it: the baked third-party agent's
  `<personality_profile>` slot always receives LIA's cordial manner
  (`mandates.third_party_manner`) as the `personality_profile` dynamic
  variable (owner rule 2026-11-07).
- **The agent's expression (ADR-373)**: the provisioned agent drops the
  vendor's default persona (`client.agent_prompt_settings`, in the body AND
  the fingerprint). Before every dial, `TelephonyService._arm_agent_expression`
  reads the agent: when its engine performs audio tags, it writes the palette
  of the call it is about to make — the person's whole vocabulary for an
  owner call (whose prompt then lists the cues), the cordial one for a third
  party or a verification — only where it drifted, inside the agent's whole
  `tts` block sent back as stored (`voice_sessions.expression.palette_block`,
  shared with the live sync), best effort (a refusal costs the cues, never
  the call). The vendor's transcript keeps the tags the agent's engine
  performed, unspoken: the agent's turns are read through
  `expressive_cues.strip_transcript_cues` where they become a `VoiceTranscript`
  (the archive, the relay, the learning) and where the third-party synthesis
  reads them (`payload.extract_transcript_text`); the person's own words are
  never touched.
- **The call's bill (lot 8)**: the live lookups during the call, the
  synthesis after it and the relayed turn all spend under ONE run id
  (`telephony/spend.phone_call_run_id`, `phone_call_<hex>`): each lookup
  opens a `TrackingContext` on it and hands its `TokenTrackingCallback` to
  the synthetic runtime's config (a structured door handed no config builds
  one nobody tracks), the synthesis passes it to `track_proactive_tokens`,
  the relay drives the turn under it. The per-run summary the chat meter
  already reads (`message_token_summary`, unique on `run_id`, accumulated by
  column arithmetic) is therefore the call's cumulated bill by construction:
  the relayed answer's bubble shows it, and `GET /telephony/calls` carries it
  as `usage` (tokens in/out/cache, euros, Maps requests) drawn on the calls
  list. **Every report a call archives names that run** (2026-10-24): the
  owner call's fallback (nothing relayed: `empty`, `unanswered`, a ceiling…),
  the third-party call's debrief and the reaper's re-dispatch used to archive
  WITHOUT it, so their bubble showed no cost although the synthesis had one
  on record (measured on production: 0,01026 € on an `empty` call, shown
  nowhere). They now all leave through ONE door,
  `telephony/call_notifications.dispatch_call_notification`, which stamps
  `phone_call_<hex>`; the history joins the bill on it like any turn's. A
  guard (`test_call_notification_door_guard.py`) refuses any other dispatch
  of the `phone_call` task type, spelled as a literal or a constant. Joining
  on the run is not enough in an annex: a bill naming no discussion shows
  under Main alone, so the door writing the words also names the bill's
  discussion (2026-11-14, `conversations/run_bills`). **A lookup that spends on Google alone is filed too** (ADR-272
  amendment, 2026-09-20): a Places or Routes lookup makes no model call, so
  its tracker held one Google record and — until then — both persistence
  doors of `TrackingContext`, which counted the model's records alone, wrote
  nothing; `pending_families()` now counts every billable family, and the
  `usage.cost_eur` shown is the summary row's billed total (model + Maps +
  images), not the model column alone. Measured on dev: 0,034904 € of
  Places under `phone_call_<hex>`, in all four ledgers. **It is the bill of what LIA pays, and nothing else — by decision,
  not omission** (owner rule 2026-09-16, `cost_bearers`): the voice agent's
  own LLM, the TTS, the ASR and the line run on the person's ElevenLabs key
  and are never counted nor shown in LIA. Measured on a 198 s owner call with
  eight lookups: LIA 28 k tokens / 0,0065 €; the vendor 409 k voice-LLM
  tokens, 2 079 credits ≈ 0,41 $ on the person's account — twenty times more,
  and not ours to account.
- **Measured on production, 2026-09-16**: the verification call succeeded
  (19 s, the code read twice). Two owner calls died at pickup with the
  vendor's `tool_ids` refusal above — and were reported to the person as
  « someone else answered ». Both fixed (agent-level attachment;
  `unanswered` / `call_failed` told apart from `not_owner` — ten
  `RelayOutcome`s). A third owner call then ran end to end: 179 s, four live
  lookups (agenda ×3, tasks ×1, 478-783 ms each), detached at the webhook,
  relayed as the person's turn in 38 s, `answered`. What that call revealed
  is what lot 8 fixed: no e-mail or memory lookup existed, and the agenda
  projection showed 1 event of 4. The flag stays off by default: an owner
  call under the derived tool set has not been measured end to end yet.

## Live mode: the browser's live session, on the phone line (ADR-301)

Réglages › Mon téléphone offers « Live » (the default) or
« Live direct » (`users.phone_call_mode`, the CHOICE; `phone_calls.call_mode`,
the mode a call RAN, written at the dial and read at the closing). Under
**Live** the voice on the phone holds no context and no lookup: every request
about the person's data, an action, a search goes through one asynchronous
webhook tool, `send_to_lia` — the same function the browser's live mode
declares to its provider, the same description, the same schema — and the
server-side bridge (`infrastructure/scheduler/voice_delegation.py`) runs it as
the person's own chat turn: HITL (a question LIA asks IS the result, the
next request resumes the run that asked), the registers, the quotas, the
archive, the learning — exactly what a browser live session gets, with a
trace in the conversation while the call goes on. **Live direct** is the
call of ADR-290 (context, lookups, relayed at the end). Strict symmetry with
the browser (owner decision D5): no read tool is offered to a Live voice.

- **Availability is derived, never assumed**: the vendor must be able to
  call this API back, so Live is offered only when the callback base URL's
  host is public (`telephony/callback.py` — a wildcard DNS name such as
  `192.168.1.20.nip.io` is judged on the address it embeds, since that is
  what it resolves to: the dev instance's own `API_URL` read as public
  until it was); `GET /telephony/identity`
  publishes `live_available`, `live_unavailable_reason` (`callback_not_public`)
  and `call_mode_effective` — what a call placed now RUNS — and the settings
  list is disabled with the reason rather than offering a mode the dial will
  not honour (ADR-184). `TELEPHONY_CALLBACK_BASE_URL` lets a development
  machine name a tunnel; production names nothing (`API_URL` is public).
  Under the list, the « rich context » switch is drawn for a DIRECT
  effective mode alone (a Live call reads nothing itself), while the DOMAIN
  switches are always drawn: `users.phone_disabled_domains` governs every
  direct voice surface — the browser's direct live session reads it too
  (ADR-300 wave 4) — so a person whose calls run Live must still be able to
  tune it (review 2026-09-20).
- **The dial** (`initiate_call(call_mode, delegation_tool_id)`): the Live
  mandate (`telephony_self_live_system_prompt.txt` — the direct frame around
  the voice sessions' shared delegation block, rendered for an ASYNC
  delegation) is sent as the per-call override, the delegation tool is
  attached to the agent (and detached when the call ends, like the lookups);
  a tool the vendor refused to provision degrades the call to DIRECT and says
  so (`telephony_live_call_degraded_to_direct`) — and the call is then
  handed what a direct call needs, the lookups and the context block, because
  the tool's `_initiate_owner_call` settles the mode BEFORE building for it
  (review 2026-09-20: it used to degrade a call that had skipped both).
- **A call nobody answered has no mode** (`owner_call._close_unanswered_call`):
  no answer, a voicemail or a failed line closes the row the same way
  whatever the person chose — no model, no session books, the fallback push
  « nobody answered » / « the line failed » — decided before the mode
  (review 2026-09-20: a Live call closed with `notification_status` NULL and
  told the person nothing).
- **The call-back** `POST /telephony/tools/send_to_lia` (before the generic
  route; no flag — the row's mode is the switch): the lookups' authorisation
  (an active OWNER call, the derived token), `refused_mode` on a direct row,
  the request bounded by `CHAT_MESSAGE_MAX_LENGTH`, the call's own budget
  (the lookups' counter), the bridge's wait = `TELEPHONY_DELEGATION_TIMEOUT_SECONDS`
  minus the inner margin (measured lot 0: past the vendor's timeout the
  voice hears an error and the late answer is lost), the answer
  `{"result", "tone"?}` — the browser's function response, verbatim. The
  newest request wins (a Redis marker, `voice_delegation:newest`, polled by
  the running bridge, proven on real Redis with two tasks); a wait past the
  bound leaves the turn running in the thread and the voice says so.
- **The closing** (`owner_call._close_live_owner_call`): the row is
  completed with NO return to deliver (`notification_status` NULL), the
  agent gives the tool back, and `close_voice_session` archives the
  voice-only exchanges from the vendor's transcript (an exchange that holds a
  delegation is the graph's, WHOLE — measured on the vendor's real engine:
  the async call is an empty agent entry with `tool_calls`, its
  acknowledgement another, then a second pair and the restitution), draws the
  card with the EXACT figures, files the decision and learns from each thing
  the person said in the voice-only rows (`voice_learning`) — the browser's
  own closing.
- **The bill**: each delegated turn under its own run id, the session's own
  under `phone_call_<hex>`; `GET /telephony/calls` sums them
  (`session_run_ids_by_key`, two batched reads for the page) and names the
  mode; the card wears « Live » / « Live direct ». The card is drawn before
  the learning of the voice-only exchanges spends under the session's run,
  so it is RESTATED once that spend is persisted
  (`voice_session_closing.restate_card_bill`, 2026-10-24): redrawn only when
  the bill grew, the closing's figures kept, and said to the open tabs
  (ADR-320) like every rewritten card.
- **Proofs without a phone**: `task telephony:simulate:live` (the vendor
  played in HTTP against the dev API: real turns, a HITL question and its
  answer, the signed webhook, the books) and `task telephony:probe:live --
  --callback <public URL>` (the vendor's REAL engine on the production
  mandate and tool, a text-only conversation, the call-back through a tunnel,
  the closing on the vendor's own transcript). Both live in
  `apps/api/scripts/telephony/`.

## Two vendors, one seam (ADR-393)

Everything that DECIDES names no vendor and did not move: one active call per
account, the mandates, the tool state a call needs, what a refusal means, the
return. `TelephonyVendor` (`vendor.py`) is what the dial path, the wizard, the
tools' provisioning and the post-call reception ask instead of a client; the
`telephony` connector category is exclusive, so activating one vendor switches
the other off and no row needs migrating (`phone_calls.elevenlabs_conversation_id`
keeps its column name under the attribute `vendor_conversation_id`).

| | ElevenLabs Agents | Fish Audio Agents |
|---|---|---|
| What a call runs | the agent's stored configuration | the agent's last **published** version |
| Per-call mandate | `conversation_config_override` | `overrides` (`system_prompt`, `first_message`), opened on the agent at provisioning |
| Tools of a call | `tool_ids` patched on the agent | attached by ONE atomic publication, read back from the version calls run |
| Call-back tool body | the vendor sends the model's arguments as JSON | a **templated** body: every argument inside a JSON string, re-read by the tool's own declaration (`tool_arguments`); the schema the model reads is closed |
| System tools | `end_call`, `voicemail_detection` | `_end_call`; no voicemail detection |
| Post-call webhook | set by hand in the workspace, the person pastes its secret | written by LIA on the agent, with a secret LIA draws; route `/telephony/webhook/fishaudio` |
| Signature | `ElevenLabs-Signature: t=,v0=` | `X-Fish-Webhook-Signature: t=,v1=` (HMAC-SHA256 over `{t}.{raw body}`) |
| Events of a call | one `post_call_transcription` | up to three: `call.ended` (dropped), `call.analyzed` (the record), `phone_call.dial_finished` (the record when nobody answered) |
| Call identity | `call_id` dynamic variable | the same variable for the tools AND the session metadata the events echo; the dial is idempotent on it (`Idempotency-Key`) |
| Ring time | `TELEPHONY_RINGING_TIMEOUT_SECONDS` | the vendor's: no call can set it |
| Cue palette | the agent's engine, armed before a dial | none (`NO_CUES`): words alone |

**Fish Audio, one agent armed by publication.** ONE agent per account, as at
ElevenLabs — its voice, language, model and duration cap stay on the portal.
The tools of a call are attached by one publication (measured: about two
seconds) only when the version that runs holds another set, so a stranger is
never dialled by an agent still carrying the owner's tools. LIA never publishes
the person's own pending edits: a stranger's call runs the version already
published and is not blocked by them; a call that NEEDS a publication is
refused by name (`agent_draft_pending`, `agent_unpublished`).

**Measured on the real API (2026-11-18, a throwaway agent, LIA's own code):**
provisioning and its read-back (no recording, a signed webhook, the typed data
fields, the hang-up tool); LIA's real tool bodies accepted, held with no
rewrite, armed by one publication and unchanged by a second arming or a sync; a
tool's call-back as the vendor really posts it — strings for a number, an array
and a boolean, an empty string for an absent argument — read back as exactly
the model's arguments; the events of a session really signed and verified by
LIA's check, the metadata echoed, the transcript, the summary and LIA's data
fields filled.

**Not proven: a placed call.** The test account holds no number, and platform
numbers are US and Canada only. `POST /phone-calls` was only seen refusing;
`phone_call.dial_finished` and everything specific to a telephone line rest on
the vendor's documentation, which contradicts itself on which numbers can dial
(its guide: an imported SIP number once its termination is configured; its
OpenAPI: the dial's number is « twilio provider only »). The wizard lists
active numbers of the three providers that do not declare
`supports_outbound: false`.

## Configuration

All knobs are deployment-wide (`TelephonySettings`, `.env`); per-user secrets
live in the connector. **What the voice agent SOUNDS like is NOT a setting**
(owner decision, 2026-09-16): its LLM and reasoning effort, its language, its
voice, its audio format and its duration cap are administered on the
ElevenLabs portal, for the agent, and changed there without restarting the
application. LIA sends none of them at creation or on sync — it passes only
what is its own: the prompts, the greeting, the tools, the context, the
data-collection contract. The reason is measured: the vendor MERGES a PATCH
with what the agent already stores and validates the pair, so a model pinned
by LIA collided with the portal's `reasoning_effort` (« Not supported
reasoning effort ») on every sync — and since the sync is mandatory for the
owner and verification mandates, every such call was refused while
third-party calls kept running on the stored config. A freshly provisioned
agent therefore starts on the vendor's defaults until they are set on the
portal (runbook step 5 below); the vendor's own constraints apply there (a
non-English agent needs a turbo/flash v2.5 TTS model; a Twilio line wants
`ulaw_8000` in both directions — a mismatch is the vendor's documented cause
of garbled call audio). Notable knobs:
`TELEPHONY_PROBE_NOT_FOUND_GRACE_SECONDS` (age before a 404
conversation-status probe closes an active row as gone — a mid-call connector
deactivation deletes the vendor agent and its conversation, so the end-of-call
webhook can never arrive; the grace window protects freshly dialed calls whose
conversation may not be readable yet),
`TELEPHONY_DEFAULT_COUNTRY_CODE` (e.g. `+33` — converts
national numbers with a single leading 0 to E.164 before dialing; empty = as-is),
`TELEPHONY_PREFETCH_WINDOW_DAYS`, `TELEPHONY_CALL_RETENTION_DAYS`,
`TELEPHONY_STALE_CALL_TIMEOUT_MINUTES` (also the age past which a live-tool
call-back and its budget no longer recognise an owner call, since the
application cannot read the portal's cap), `TELEPHONY_RATE_LIMIT_PER_HOUR`,
`TELEPHONY_WEBHOOK_TOLERANCE_SECONDS`, `TELEPHONY_STALE_REAPER_INTERVAL_MINUTES`,
and the return-outbox knobs `TELEPHONY_NOTIFICATION_GRACE_SECONDS`,
`TELEPHONY_NOTIFICATION_REAPER_INTERVAL_MINUTES`, `TELEPHONY_NOTIFICATION_MAX_ATTEMPTS`,
plus the pre-synthesis inbox knobs (T1 approach A) `TELEPHONY_RETURN_GRACE_SECONDS`,
`TELEPHONY_RETURN_MAX_AGE_MINUTES`, `TELEPHONY_RETURN_REAPER_INTERVAL_MINUTES`.

Phone as a channel (ADR-290):
`TELEPHONY_VERIFICATION_CODE_LENGTH`, `TELEPHONY_VERIFICATION_CODE_TTL_SECONDS`,
`TELEPHONY_VERIFICATION_MAX_ATTEMPTS`, `TELEPHONY_SELF_CONTEXT_MAX_TOKENS`,
`TELEPHONY_RELAY_TRANSCRIPT_MAX_TOKENS`, `TELEPHONY_RELAY_TIMEOUT_SECONDS`,
`TELEPHONY_RELAY_BUSY_RETRIES`, `TELEPHONY_RELAY_BUSY_DELAY_SECONDS`,
`TELEPHONY_RELAY_MAX_AGE_MINUTES`, and the live-tool knobs
`TELEPHONY_LIVE_TOOLS_ENABLED`, `TELEPHONY_LIVE_TOOL_TIMEOUT_SECONDS`,
`TELEPHONY_LIVE_TOOL_RESULT_MAX_TOKENS` (spent on WORDS since lot 8 — the
items reach the budget reduced to what a voice can say),
`TELEPHONY_LIVE_TOOL_MAX_CALLS_PER_CALL`. Which DOMAINS a call may read is
the person's own setting, not the deployment's (`users.phone_disabled_domains`).
Live mode (ADR-301): `TELEPHONY_CALLBACK_BASE_URL` (empty = `API_URL`; a
private host makes Live unavailable), `TELEPHONY_DELEGATION_TIMEOUT_SECONDS`
(the vendor's timeout on the async delegation, the bridge answers under it),
and the bridge's own `VOICE_DELEGATION_RUN_TIMEOUT_SECONDS` /
`VOICE_DELEGATION_LEASE_WAIT_SECONDS` (`LiveSettings`, shared with the
browser's result budget `LIVE_DELEGATION_RESULT_MAX_TOKENS`). How the person's
own calls RUN is theirs too (`users.phone_call_mode`, Live by default).
Defaults in `core/constants.py`; every one present in the four application
`.env` files.

## Observability

Prometheus (`metrics_telephony.py`): `telephony_calls_total{status}`,
`telephony_call_duration_seconds` (histogram), `telephony_webhook_ignored_total{reason}`,
`telephony_notification_recovered_total{result}` (delivered/failed/skipped — the T1
reaper's recovery outcomes; a non-zero `failed` means returns exhausted their retries).
The synthesis LLM spend is tracked via `track_proactive_tokens` (task type
`phone_call`) — visible in the user's consumption export alongside briefing /
heartbeat. ADR-290 adds `telephony_relay_total{outcome}`,
`telephony_live_tool_calls_total{tool,outcome}` and
`telephony_live_tool_duration_seconds{tool}`; dashboard 24 draws all of them
(rows « Calls », « Recovery reapers », « Owner calls — relay into the chat »,
« Webhooks »).

## Setup runbook (per user, spec §17)

1. Create an ElevenLabs account and generate an **API key** (workspace settings).
2. **Import a phone number** into the ElevenLabs workspace (Twilio import or SIP
   trunk — ElevenLabs sells no numbers). This is the number LIA calls *from*.
3. In LIA: *Préférences → Mes connecteurs → Téléphonie* → paste the API key →
   validate → pick the number.
4. In the ElevenLabs workspace, create a **post-call (`post_call_transcription`)
   webhook** pointing at the URL LIA shows you
   (`<public-host>/api/v1/telephony/webhook`), and copy its **signing secret**.
5. Paste the secret in LIA and activate. LIA provisions a guardrailed agent in
   your workspace and the connector goes active. Then open that agent on the
   ElevenLabs portal and set what it sounds like — LIA never overwrites any
   of it, and none of it needs a restart:
   - its **LLM** (and reasoning effort): the vendor's default is a thinking
     model that was once observed reciting its reasoning aloud, so pick a
     fast, thinking-free one;
   - its **language** (the greeting LIA sends is already in the account's
     language, but the agent speaks the portal's);
   - its **voice** (the vendor default is an ENGLISH voice — garbled speech
     was observed on French calls with it) and **TTS model** (a non-English
     agent needs a turbo/flash v2.5 model, the vendor refuses otherwise);
   - its **audio format** in BOTH directions (`ulaw_8000` on a Twilio line —
     the phone network is 8 kHz mu-law, anything higher is inaudible and a
     mismatch is the vendor's documented cause of garbled audio);
   - its **maximum call duration** (the vendor's cap on a runaway call).
6. Calls are billed on **your own** ElevenLabs/telephony accounts (D-9).

**With Fish Audio Agents instead** (ADR-393) the wizard has no webhook step:

1. Create a Fish Audio account and an **API key**; add a number that can place
   calls to the workspace (a platform number, US and Canada only, or an imported
   SIP number with its termination configured).
2. In LIA: *Préférences → Mes connecteurs → Téléphonie* → choose Fish Audio →
   paste the key → validate → pick the number → activate. LIA creates and
   publishes a guardrailed agent and writes the post-call webhook on it itself,
   so the API must be reachable from the internet (`TELEPHONY_CALLBACK_BASE_URL`,
   else `API_URL`): a private address is refused before anything is created.
3. On the Fish Audio portal, set what the agent sounds like (voice, language,
   model, duration cap) and **publish**: a call runs the last published
   version, and LIA never publishes your edits for you — an owner call that
   needs LIA to publish while edits are pending is refused by name.

## Spike owed (P2.0 — before go-live)

Confirm against a real ElevenLabs + Twilio account (all marked `spike:` in code):

- create-agent body: exact prompt-text key + **data-collection config path**
  (assumed `platform_settings.data_collection`) — the identifiers
  (`agreed`/`proposed_datetime`/`location`/`notes`) are the contract with
  `return_synthesis._extract_structured` and are unit-test-guarded.
- webhook: exact signature header name (`ElevenLabs-Signature`) + post-call
  payload field paths (`call_id` in `dynamic_variables`, `agent_id`,
  `transcript_summary`, `data_collection_results`, `call_duration_secs`).
- `built_in_tools` shape (`agent.prompt.built_in_tools` keyed by tool name —
  `end_call` + `voicemail_detection` are now sent; without `end_call` the agent
  can never hang up). The maximum call duration is the portal's
  (`conversation_config.conversation.max_duration_seconds` there, never sent
  by LIA).
