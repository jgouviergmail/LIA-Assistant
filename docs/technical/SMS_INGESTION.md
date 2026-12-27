# Phone ingestion and Mes SMS

[Decision](../architecture/ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md) ·
[User guide](../guides/GUIDE_IPHONE_SHORTCUTS_SMS.md) ·
[Recovery](../runbooks/SMS_INGESTION_RECOVERY.md) ·
[Qualification](SMS_QUALIFICATION.md)

## Source ownership

| Responsibility | Authority |
|---|---|
| Resource policies, principals, receipts, token lifecycle, delivery leases | [ingestion](../../apps/api/src/domains/ingestion/) |
| Strict SMS wire contract and atomic ingestion | [schemas](../../apps/api/src/domains/sms/schemas.py), [ingestion service](../../apps/api/src/domains/sms/ingestion.py) |
| Shared read/consent gate and sender resolution | [reads](../../apps/api/src/domains/sms/reads.py), [facade](../../apps/api/src/domains/sms/facade.py) |
| Limits and prompt budgets | [IngestionSettings](../../apps/api/src/core/config/ingestion.py) |
| Management approval and original-browser secret | [application commands](../../apps/api/src/domains/agents/application/sms_ui_commands.py) |
| Personal data lifecycle | [table map](../../apps/api/src/domains/users/user_data_map.py), [user columns](../../apps/api/src/domains/users/user_column_map.py), [export](../../apps/api/src/domains/account_export/) |
| Assistant proof, state filtering, projection and cards | [agents/SMS](../../apps/api/src/domains/agents/sms/) |
| Exact home counts, bounded personal previews and separate model evidence | [summary](../../apps/api/src/domains/sms/summary.py), [briefing source](../../apps/api/src/domains/briefing/sms_context.py) |
| Proactive eligibility and mention bookkeeping | [heartbeat source](../../apps/api/src/domains/heartbeat/sms_context.py), [mention writer](../../apps/api/src/domains/sms/proactive.py) |
| Explicit Radio source and spoken phone/Live adapter | [Radio reader](../../apps/api/src/domains/radio/sms_context.py), [spoken reader](../../apps/api/src/domains/agents/telephony/sms_output.py), [phone catalogue](../../apps/api/src/domains/agents/telephony/live_specs.py) |
| Content-free reception push | [delivery worker](../../apps/api/src/infrastructure/scheduler/ingestion_delivery.py) |

## End-to-end contract

~~~mermaid
flowchart TD
    P[Shortcuts HTTPS POST] --> A[Owner, source, token and admission]
    A --> T[Receipt + encrypted SMS + index + outbox transaction]
    T --> D[Leased content-free delivery]
    T --> R[Authenticated SMS reading and exact counts]
    R --> X[Bounded external assistant evidence]
    R --> E[Streaming personal export]
    X --> F[Fresh owner, consent and source check]
~~~

POST /api/v1/ingest/message uses Authorization: Bearer, not a session cookie. The compact wire fields are sender, date, body and o; event_id, schema_version and date_kind make retry and time provenance explicit. See the [wire model](../../apps/api/src/domains/sms/schemas.py) rather than duplicating its limits here.

Use an aware ISO 8601 string. Preserve text, normalize the instant to UTC and reject unsupported versions, invalid text, unknown fields or an excessively future timestamp. Shortcuts' capture time must be labelled captured; omission remains unknown.

A stable event UUID identifies one source event. The same event and payload is duplicate; different content under that identifier is conflict. Without an event UUID, the canonical payload digest is the identity. Changing the event identifier, timestamp or source can represent another event: this is not semantic cross-device deduplication.

Single-item responses distinguish stored, duplicate/ignored, conflict and invalid outcomes. A batch carries per-item verdicts; a successful HTTP response alone does not prove that every item was stored. A storage failure may leave commit acknowledgement unknown: retry the identical event, never invent a new identifier to get around it. Admission depends on Redis; unavailable admission fails before a write.

## Data, authority and privacy

Bodies and senders are encrypted at rest. Stable tenant HMAC material is wrapped separately from write credentials. The blind index supports bounded lexical search with exact verification after decryption; it is not an embedding index. Ambiguous broad searches ask for narrower criteria instead of claiming no match.

Receipts, credential hashes and index terms are operational, not plaintext export records. Erasure removes content/index/deliveries and keeps content-free replay tombstones. Receipt and retained-message limits are distinct; logical SMS bytes are not a physical PostgreSQL disk cap. A retry with the same source/event and payload cannot resurrect an erased SMS; without an event identifier the full canonical payload must remain identical. A new event identifier, another source or a changed payload without an identifier may represent a new event.

Confirmed source mutations take the owner lock before credentials and source state. Provider contact IO runs outside the SQL fence, followed by fresh publication checks. Each concurrent source fetch uses its own session. Pending, leased, sent, cancelled and uncertain deliveries are not interchangeable; see the [uncertain-delivery runbook](../runbooks/alerts/PhoneIngestionDeliveryUncertain.md).

The SMS filter excludes recognized OTPs, passwords/access/recovery secrets, identifiable sign-in/reset links and blocked senders before storage. It cannot recognize every sensitive free-text message. No ingestion-triggered model or automatic memory extraction is added.

Assistant consent permits necessary excerpts to reach the configured model. Existing platform/BYOK quotas, pricing and LLM tracing policies still apply. SMS technical logs and metrics carry content-free codes and bounded labels, not the sender, body, raw credential or search text.

## Application integration

The SMS themselves have their own destination, **SMS** in the header right after Relations (`/dashboard/sms`, offered where `smsAvailable` says SMS are offered now — the operator's switch included): reading, in an initially open disclosure, then blocked senders and bulk deletion, folded, drawn like the other destinations with no settings panel behind them ([ADR-357 amendment 2026-10-31](../architecture/ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md)). Every link a notification, a chat card, a home card, a relationship or a bookmark carries opens that page on its focused message (`?message=`); a link written before it (`/dashboard/settings?section=sms&message=…`) still names the message for the world's adapter. Settings › SMS, after Meetings, keeps how SMS reach LIA: at its head a link to the notification grid, where a received SMS's push, toast and banner are set with every other event ([ADR-406](../architecture/ADR-406-Each-Event-Has-Its-Channels-And-A-Banner-Keeps-The-Unread.md)), sending from LIA right under it (its switch unfolded, its setup folded, [ADR-394](../architecture/ADR-394-An-SMS-Leaves-Through-The-Person-s-Own-iPhone.md)), then the ingestion tokens and the assistant's access folded, and the statistics open on arrival: the SMS received, the SMS sent from LIA by what became of them (handed to the iPhone, not handed over, uncertain, on the way: one count, `domains/sms/sent_counts.py`), the archive's quota (sent SMS included), the receipts and the push deliveries. Focused text is withdrawn before rereading on SMS invalidation; subsequent refreshes preserve keyboard focus. The two preference switches (ingestion, the assistant's access) save directly through session-only `PATCH /sms/preferences`, one strict boolean field per request. They share the command writer's owner fence, delivery cancellation and consent invalidation without creating an approval draft. SMS reading has descending day and sender views, account-timezone grouping, bounded pagination, literal text and read-only content; block/bulk-delete/token actions use the approval UI. Contacts and relations are best-effort identity evidence, not verification of who sent a message.

SMS reading initially selects **By day** — what arrived last, first (owner request 2026-11-14) — and **By sender** is one chip away. A red icon below a message's date deletes that one message without a confirmation dialog. Its explicit browser click reuses the existing command preparation/confirmation transaction, accepting only the same single ID, no sender/date/all scope and at most one affected row. It retains owner lifetime, expiry, duplicate-click and uncertain-acknowledgement guards; agent commands and bulk deletion still present their approval UI. Search results do not silently narrow a sender-wide deletion. Day scopes use two civil midnights, including daylight-saving transitions. The bulk dialog stays open while confirmation is pending and a removed direct-action trigger restores focus to a surviving disclosure. The visible capture-time disclaimer is omitted; source timestamp provenance remains in the data and assistant contracts. The interface calls these retained messages SMS, with no separate archived state.

The search and inclusive-from/exclusive-to date fields sit above the reading
disclosure, using the shared dashboard search style. Date labels sit before their
inputs on the same line and omit the timezone; dates still use the account's civil
midnights. Search applies after the shared typing delay and valid date changes apply
immediately, without a submit button. Editing these controls reopens the reading
disclosure. Invalid periods leave the previously applied query intact. Day/sender
chips sit below the fields; refresh and name resolution sit beside the page title.

Relationships expose exact SMS totals and a bounded list, immediately above exchanged provider emails on both desktop and mobile. Explicitly SMS-derived debriefs are invalidated when their source changes; SMS does not silently expand an existing debrief scope or become a portrait source.

The home card shows exact SMS counts and the latest retained messages as bounded personal previews, using the same row primitive as Mails. `BRIEFING_MAX_SMS_ITEMS` controls their number; its default and bounds live in [BriefingSettings](../../apps/api/src/core/config/briefing.py). Selection spans all retained messages, in descending source-date order, independently of the recent-count window. Each row opens its message directly on the SMS page; there is no additional section footer link. Display uses the account timezone and preserves captured/unknown timestamp provenance.

These personal previews do not require assistant consent and never become implicit model evidence. Other aggregation readers retain the metadata projection. The card uses the shared owner/capability gate and batched identity resolver, rechecks source proof after directory lookup and before publishing a completed bundle, and has no source cache or last-good fallback. Authenticated briefing responses prohibit HTTP caching. Browser invalidation immediately masks previews until a fresh read succeeds, including when an older initial read is still in flight.

Greeting/synthesis use only separately authorized bounded evidence; source changes after an awaited profile lookup prevent a paid SMS call, and changes during the model call suppress its text while retaining spent usage. SMS invalidation cancels in-flight home text, leaving regeneration to an explicit user action.

Both assistant modes use the same read-only list/search/get tools, strict schemas, proof, external-content envelope and native card. Long bodies continue at returned code-point offsets. Missing, stale, withdrawn or cross-owner proof fails closed at model boundaries and context re-serving. Those boundaries are the graph's own nodes (`guard_sms_state`): a sub-loop (research sub-agent, browser, MCP server, skill) makes its own model calls and binds no tool that carries SMS, which `apps/api/tests/unit/domains/agents/sms/test_sub_loops_hold_no_sms_guard.py` holds ([ADR-107](../architecture/ADR-107-Dead-Code-Remediation-S7.md), amendment 2026-12-22 (c)). Ordinary non-SMS reference rendering retains its established output.

Immediate reception pushes follow the `sms` row of the notification grid (push, toast and banner, ADR-406; an account that had switched the former SMS push off was migrated to no push and no toast), at any hour, and contain no message text. The banner's notice points at the SMS and reads it through the SMS route. The in-app notice shows the sender in bold and the message: it reads both through the session-only archive read once the content-free signal arrives, and announces the arrival alone when that read fails. Proactive useful-fact notifications use the heartbeat's own source switch, quiet windows and quotas. They require actionable offered IDs, not a receipt/unread claim; only successfully surfaced IDs receive mention metadata. A notification written with SMS in view is delivered, remembered and read back by the next decision like one drawn from mail ([ADR-357 amendment 2026-10-23](../architecture/ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md)).

Radio offers SMS as an explicit personal source in its settings. It reads the consented SMS source directly, under the shared identity timeout and a projection bounded by the receiving writer/verifier slots and the SMS context budget. Its fact limit lives in [personal.py](../../apps/api/src/domains/radio/personal.py). SMS belongs to the journal's day material, remains sensitive, and is excluded in company, when its source is disabled or when the personal journal is off. Source proofs travel privately with the facts, outside serialized prompt data, and are revalidated before model work, before speech production and after awaited production. Withdrawal suppresses publication while retaining already spent usage. No ingestion-triggered model call is added.

The owner's phone and shared direct-Live host expose the same read-only source through the native `list_sms_tool` adapter. The catalogue's required request object is unsuitable for spoken flat parameters: the adapter validates spoken sender/date/search filters with the existing SMS request schemas, then reuses `SmsToolReader`, source authority and the normal voice external-content/token projection. Capability hiding, the SMS feature flag, assistant consent and the owner's disabled phone domains all apply. The phone settings panel exposes this source under an inset accessible heading. No SMS mutation is offered through the spoken adapter.

An SMS in view is personal data like a mail: proactive content it informed has no private mode of its own (ADR-357 amendment 2026-10-23). Its push shows the words, external channels receive it, Radio may come back to it, and the next decision window reads it — the anti-repetition guard depends on that last point. Only the reception push stays content-free. The separately authorized direct Radio/phone/Live readers above grant no unrelated peer/routine access.

## Lifecycle and extension

### Native archive and alert search

The personal archive and the alerts hub use `POST /sms/display-search`: literal fragments in the displayed
sender name OR body, before pagination. The existing `/sms/search` and assistant
tools retain their lexical contract. Queries stay in POST bodies. The display
reader uses the same session, capability, ownership and publication fences.

A separate purpose/version of blind trigrams narrows body candidates. Exact
decrypted matching remains mandatory: missing, outdated or incomplete projections
remain candidates, and a short fragment narrows nothing. Exceeding the verification,
SQL-time or distinct-sender allowance returns `QUERY_TOO_BROAD`; no partial count
is presented as exact. The always-visible period controls allow narrowing and
retrying even when a section has no result. Defaults and limits are owned by
[IngestionSettings](../../apps/api/src/core/config/ingestion.py).

Name sorting resolves distinct senders outside the caller's transaction, validates
that resolution again, and passes ephemeral numeric ranks to SQL. It does not
decrypt every body or persist an index of names. The encrypted native continuation
binds owner, criteria, ordering, creation cut, erasure revision and the current
identity mapping; a contact refresh or local relation rename invalidates it.
An unavailable identity remains explicitly qualified by the existing identity
contract. Legacy assistant cursors are unchanged.

Ingestion and rebuild share the same projection and logical-byte accounting,
including both stored binary indexes. CPU hashing runs off the API event loop.
The rebuild validates capacity and catches concurrent receipts before swapping;
failure keeps the previous index. Migration `c83a51f09d62` is additive and does
not backfill during deployment. Until an explicit rebuild, old messages remain
readable/searchable under the same verification limits. Its downgrade subtracts
the removed projection's logical charge. Logical bytes remain distinct from
physical database size; see the [qualification measurements](SMS_QUALIFICATION.md).

Personal export includes readable SMS and user-owned metadata in bounded streams; encrypted internals and HMAC/search material are excluded. The structured JSON preserves source text; the readable Markdown quotes it literally so supplied HTML, image or formatting syntax cannot become active content. Hosted archives become unavailable after a source erasure that invalidates their snapshot. A downloaded copy, an earlier chat/phone answer, already delivered Radio audio or a memory retained under the existing conversation preferences is not recalled by deleting the source SMS.

## Sending (ADR-394)

[Decision](../architecture/ADR-394-An-SMS-Leaves-Through-The-Person-s-Own-iPhone.md) ·
[spec](../superpowers/specs/2026-11-18-sms-sending-design.md)

An SMS leaves through the person's own iPhone: LIA e-mails a **command** from their active
mail connector, a Shortcuts automation sends the message. LIA never claims an SMS was
sent — only that it was handed to the iPhone.

| Responsibility | Authority |
|---|---|
| Activation, the code, the proven destination, the status fold | [sending_settings.py](../../apps/api/src/domains/sms/sending_settings.py) |
| The one door: claim, caps, budget, hand-off, settle, retry | [sending.py](../../apps/api/src/domains/sms/sending.py) |
| The command e-mail (subject = code, line 1 = E.164, then the text) | [sending_transport.py](../../apps/api/src/domains/sms/sending_transport.py) |
| Routes (`/sms/send`, `/sms/{id}/retry`, `/sms/recipients`, `/sms/sending/*`) | [sending_router.py](../../apps/api/src/domains/sms/sending_router.py) |
| What a line is (`mobile_line`, `reply_line`) | [phone_numbers.py](../../apps/api/src/domains/telephony/phone_numbers.py) |
| LIA's own command e-mails, set aside by shape | [sms_command_mail.py](../../apps/api/src/domains/shared/sms_command_mail.py) |
| The assistant's two tools, its card, the one writer | [sms_send_tools.py](../../apps/api/src/domains/agents/tools/sms_send_tools.py), [agents/sms](../../apps/api/src/domains/agents/sms/) |
| « Suggest a reply » | [tool_assists/sms.py](../../apps/api/src/domains/tool_assists/sms.py) |

**The code and the route.** The code is 32 letters and digits, encrypted at rest, revealed
on demand, regenerable; it never reaches a log, an export, a notification or a model. The
commands go to the mailbox's own address, or to another one the person proved with a
6-digit code their mailbox e-mailed to it (`SMS_DESTINATION_CODE_*` settings). The sender
and the destination are fingerprinted together: either changing pauses sending until the
person confirms their Shortcut follows.

**One door.** `send_sms(owner, request, author="person" | "assistant")` claims the whole
submission under its idempotency key (`SMS_SEND_MAX_PER_MINUTE`, `SMS_SEND_MAX_PER_DAY`,
the archive's byte budget shared with ingestion), writes each row `queued → sending` before
its e-mail, and settles it from the transport's explicit answer: `emailed` (handed over),
`failed` (certainly never left — retryable) or `unknown` (may have left — never resent by
itself; « Send again » is a new submission). The person's sends write no register row;
the assistant's confirmed card is one `draft:sms` effect with its outcomes.

**What a line is.** The number decides, never a contact's label: a new SMS goes to a
`mobile_line` (the autocompletion offers nothing else, a typed number is shown in E.164 or
refused with its reason); an answer goes to the `reply_line` that texted, or, for a sender
that is a name (what an iPhone gives for a contact it knows), to one mobile line of its
contact: the ONE line the contacts give that name starts chosen, the contact validated
(`useSmsSoleRecipient`, owner 2026-12-14), and several lines, a cut list or none open the
search for the person to choose — never a guess. On the page a received SMS carries a
« Reply » icon at the left of its deletion, which opens that answer field in a dialog
(`SmsReplyAction.tsx`, owner request 2026-11-25); the message a notification opens keeps
its own « Reply » under the text and carries no second door (`SmsMessageCard.replyDoor`).

**The exclusion.** A command e-mail is recognised by its shape — the whole subject
code-shaped, one sender, one recipient, nobody copied — and every mail lister declares what
it does with it (`MAIL_LISTERS.command_mail`); a reader by id refuses it; a Gmail delta made
only of command e-mails queues no wake. The mailbox's unread figures keep counting them
(no cleanup in v1).

**The assistant and the suggestion.** `send_sms_tool` / `reply_sms_tool` prepare a card;
the person confirms it. The words are the person's when dictated, else the one writer's
(`draft_sms_body`, the mail writing slot). « Suggest a reply » runs the same writer on the
same answer context (`read_answer_context`) through the assists' door, with the SMS
assistant consent; the sending status publishes it (`assistant_reads`) so the answer field
says why and links to the setting instead of asking.

**The notification of a received SMS** (ADR-394 § 10): its click opens the message; a
device push carries `reply_url`, `reply_label`, `delete_label` and `sms_commands_url`
(`infrastructure/scheduler/ingestion_transport.py`), and the service worker draws
« Reply » and « Delete », the latter erasing that one message through the two-step command
with the person's session (`public/firebase-messaging-sw.js`); the in-app notice offers
the three on one row under the message, at one height, centred (`useSmsReceivedToast`,
`ToastActions`, `lib/sms/erase.eraseOneSms`, shared with the page's trash); ntfy carries « Reply » as a `view` action, never an HTTP one
(`ntfy_delivery.NtfyViewAction`). « Reply » opens the focused message's answer field
(`?reply=1`); once the answer is handed over, what became of it is said by a notice in the
state's words (`SmsReply`: « handed to your iPhone », never « sent ») and the page returns
to its normal display: the message leaves, the address drops `message` and `reply`, the
keyboard lands on the archive, and a reload never reopens anything (`SmsFocusedMessage`,
`SmsArchiveSection`, owner 2026-12-14); a refusal keeps the field and its words.
« Cancel » closes the field without sending, the focus back on « Reply », and the address
drops `reply` too; it waits while an answer is already leaving.

**Switches.** `sms_sending` closes every sending route but the fold's read, the deactivation
and the code reveal; the web reads one door (`smsSendingAvailable`) wherever a sending act
is rendered, so no button stands whose only answer would be a refusal.

For another phone resource, add a strict resource contract and policy, reuse authority/admission/receipts/delivery where semantics agree, and declare its own models, purges/exports, readers, feature/consultation/action registries and UI. Do not bypass server approval or let a new catalogue entry grant unrelated surfaces access automatically.
