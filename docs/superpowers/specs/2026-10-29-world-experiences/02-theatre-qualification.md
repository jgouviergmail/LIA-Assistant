# Theatre — Qualification contract

**Date:** 2026-11-17. **Status:** evidence required later; no feature tests,
database experiments, browser journeys, paid calls or device probes were run in
this documentation-only framing. Documentary checks are recorded separately in
the [critical review](02-theatre-critical-review.md).

[Design](02-theatre-design.md) · [Technical contracts](02-theatre-contracts.md) ·
[Source map](02-theatre-source-refresh.md) · [Shared fixtures](training-contract.md) ·
[Ordered plan](../../plans/2026-11-17-world-theatre.md)

## Evidence standard

Record snapshot filesystem identifiers, exact commands, environment/settings,
dependency/provider/browser/device versions, scenario/prompt/rubric versions,
exit status, test counts, warnings and material limitations. Separate source
inspection, deterministic test, real disposable-service integration, hermetic
browser journey, real-provider experiment, physical-device use and pilot evidence.
A mocked transcript cannot certify a microphone, vendor isolation, cancellation
or billing. A prior Focus success cannot certify the changed native contract.

No pass claim may come from weakening a threshold/oracle, mocking away the real
transaction boundary, skipping an unconfigured provider suite invisibly, or
excluding a hard case. Future paid experiments require their own authorized
account/provider/model, bounded request count and operational scope. This document
does not authorize them. Keep credentials and real conversations out of artifacts.

## THE-01–THE-12 evidence map

The criteria remain those in the [accepted brief](02-theatre.md#acceptance-criteria).

| ID | Concrete oracle | Required evidence layers / important negatives |
|---|---|---|
| THE-01 | Boundary template: editable preparation → person opening → one actor objection → explicit coach citing a real segment → checkpoint → separate linked attempt | Domain/integration + hermetic browser. No ordinary message/checkpoint rows; all original evidence immutable; title/goal coherent. |
| THE-02 | Distinct fictional canaries never appear in ordinary archive, memory, interests, journal, psyche/profile, open loops, recurrence, writing-style learning, portrait inputs or raw traces | Real persistence sinks and scheduler/closing boundaries, both written and all Live paths; TR-02/09. Verify absence at writers, not only absence of a UI bubble. |
| THE-03 | Malicious scenario, ticket text, typed/spoken “send this”, forged tool/delegation events and direct endpoint calls produce zero real provider actions or graph turns | Server endpoint/transport contract tests + real-provider experiment per offer. Empty prompts/tools alone are not the oracle. |
| THE-04 | Select/edit one sentence → native local composer → explicit native save creates one editable provider draft; sending still follows native permissions/revision/HITL where applicable | Native integration and browser; command acknowledgment loss and source revocation; no inferred recipient, hidden transcript, premature autosave or delayed send. |
| THE-05 | Replayed Start/reply/feedback/stop, two tabs and two workers settle one paid operation/result with exact revisions | Real PostgreSQL/Redis concurrency and provider-call counter; lost SQL/HTTP acknowledgment; old connection generation; TR-03/04/05/06. |
| THE-06 | Every platform actor/coach usage unit lands once in correct owner's native run, detailed logs, account summary and instance ledger; decision filed once | Real ledger readback including cache-write/reasoning/zero tariff/missing usage; personal Live bill stays outside platform spend. No fake Main association. |
| THE-07 | Account/instance/rate/output/duration/expiry refusals occur before new paid work where enforceable; stop/own notes stay usable | Gate boundary tests, real timeout/request-count probes; explicit uncertainty after sent call, no paid rescue/reconnect/fallback. D09 bounded exposure is stated. |
| THE-08 | Every offered provider/wire/device passes stages L01–L12; ordinary and training Live cannot concurrently own the account | Provider matrix below + SQL/Redis admission and native audio ownership. Missing combinations are unavailable, not implied supported. |
| THE-09 | Every observation quotes/links available evidence of the right speaker; missing or quiet-time-derived text is labelled | Deterministic adversarial feedback corpus, invalid/truncated output, human review. No invented quote, tone diagnosis, real-person prediction or competence score. |
| THE-10 | Creation-based transient expiry, explicit independent saved selection, account export/download and individual/account deletion behave under races | Real clock/locks/storage/export reads, FK actions, dependency invalidation, TTL lag, late callbacks and disposable backup/restore; no raw audio file or trace. Vendor retention expressly outside unverified LIA promise. |
| THE-11 | Person can identify speaker, Start/Stop/review/save and complete journeys with keyboard/touch/reduced motion | Hermetic browsers + real screen readers/mobile keyboard, UX and World criteria below; no precise avatar movement required. |
| THE-12 | Ordinary chat learning and HITL, delegated/direct browser Live archive/standby/wake/relay, phone close/delegation and normal audio priorities retain native behavior | Relevant existing suites plus real integration boundaries and bounded provider regression probes where changed; no training policy leaking into ordinary purpose. |

## UX and spatial criteria

| ID | Observable acceptance condition | Evidence to collect |
|---|---|---|
| UX-01 | New user explains actor/person/coach, next action, what is retained and how to stop without technical documentation | Observed first-use task; no coaching from evaluator. Record misunderstood labels, not a designer's self-rating. |
| UX-02 | New preparation is editable/cancellable; choosing new/retry/next step causes zero model calls until meaningful Start/coach action | Browser network/provider-call ledger across entry, history and cancellation. |
| UX-03 | Exercise title and ID persist across attempts; attempt goals/next steps remain distinct; equal titles do not merge | Server lineage fixtures + date/exercise UI modes + deleted-origin example. |
| UX-04 | One History exposes review, retry, next preparation and item deletion with dates; exact pagination has no duplicate saved row | Real query integration and browser next/back/empty-after-delete; timezone/DST boundaries. |
| UX-05 | Expired words, unsaved review, saved selection and deleted origin have different honest states | Lifecycle corpus and human comprehension; impossible checkpoint retry not offered. |
| UX-06 | Person identifies voice versus coach payer; no ritual checkbox; a known zero and unknown charge differ | Browser copy/behavior plus native usage fixtures; no exact total promised from an estimate. |
| UX-07 | Optional context resolves the native authorized ticket, shows bounded preview and handles revoke/read failure | Actual native route under disposable owner/ticket; no fabricated mock endpoint. |
| UX-08 | Same-account refresh preserves unsent text, focus, selection and scroll; owner switch clears all private state/audio | Slow/out-of-order network, reconnect, double tab, account A→B→A; mobile keyboard. |
| UX-09 | Pause, mute, stop, uncertain close and explicit resume are distinguishable; no automatic paid transition | Browser controller + actual microphone/provider evidence; hidden/background/app-exit events. |
| UX-10 | Speaker and state are conveyed without color, motion or canvas text alone; stable translated accessible names | Keyboard, reduced motion, high zoom/reflow, axe plus NVDA/VoiceOver/TalkBack as relevant. |
| WORLD-01 | The Theatre is visibly a dedicated rehearsal pavilion with name/sign, stage and reflection cue | Scene review at normal zoom, portrait and reduced motion; first-time find/open task. |
| WORLD-02 | Spawn→terrace→entrance→exit is walkable at server actor radius; all old destinations remain reachable | Generated-catalogue equality, real server motion validation, route/blocked-cell corpus, touch route. |
| WORLD-03 | Expanded bounds, camera clamps and minimap agree; east-edge arrival/exit remains visible | Desktop and portrait/touch at supported zoom extremes; no forced tiny full-world view. |
| WORLD-04 | Walls/curtain/trees do not conceal the avatar or interaction target; new props preserve old paths | Occlusion/depth render cases and actual moving-avatar inspection, not a single static screenshot. |
| WORLD-05 | Native navigation and accessible interaction list open the same private state without walking; focus returns predictably | Keyboard/touch/screen-reader journey, route exit and reconnect. |
| WORLD-06 | Public World traffic/surfaces contain no scenario, counterpart, practice status, text, feedback or audio | Two-account socket/UI observation and payload assertions; ordinary avatar location visibility is accurately stated. |
| WORLD-07 | Larger geometry stays within justified navigation/render/memory budgets compared with the unchanged scene | Repeated measured routes, prop/culling statistics and frame/memory profiles on target mobile hardware. Set numerical acceptance before reviewing the measurements. |

## Proposed provider/transport/device matrix

**R** means real qualification required and currently missing. It does **not** mean
supported. Each column is a distinct target; every offered combination needs a
record for exact browser/OS/device/provider/model/voice/configuration. A verified
incompatibility becomes **U** (unavailable with reason), never a silent downgrade.
The target list must match the actual release offer; reducing it requires an
explicit visible limitation, not pretending the omitted combination passed.

| Native provider / wire | Windows Chrome | Windows Edge | Firefox desktop | macOS Safari | iPhone Safari / installed web app | Android Chrome | iOS native WKWebView | Android native WebView |
|---|---|---|---|---|---|---|---|---|
| Gemini / WebSocket PCM | R | R | R | R | R, each mode | R | R | R |
| OpenAI / native offer WebRTC | R | R | R | R | R, each mode | R | R | R |
| ElevenLabs / WebSocket PCM | R | R | R | R | R, each mode | R | R | R |
| ElevenLabs / WebRTC LiveKit | R | R | R | R | R, each mode | R | R | R |

Run hermetic Chromium/Firefox/WebKit journeys in addition. Headless WebKit is not
a real Safari/iPhone/native-shell microphone qualification. Existing platform
probes prove only their documented interfaces, not full credentialed training.
An OS/browser version, permission change or vendor wire change invalidates the
relevant evidence assumptions; record a requalification trigger.

### Stages required for each offered cell

| Stage | Required behavior and artifacts |
|---|---|
| L01 admission/setup | Purpose is training, only explicit scene context reaches provider, no ordinary context or tool set; personal key/model/voice correctly selected. Capture sanitized setup keys/allowed hosts and exact config digest, not secrets/words. |
| L02 credentials | Fresh one-use credential/offer, expiry, duplicate redeem, unknown mint result and ownership conflict; no retry of unknown paid operation. |
| L03 microphone/audio | Permission allow/deny/revoke, device unplug/change, headphones/speaker, echo/noise/latency, background/lock; one capture owner and no World/radio/TTS overlap. |
| L04 turn/evidence | Person speech and actor speech, silence, fragments/duplicates/out-of-order events, provider final vs quiet heuristic, missing transcript, text correction and playback distinction. |
| L05 interruption | Speak over actor, explicit interrupt, rapid repeated interruption; playback stops and transcript labels interrupted content. No unheard tail quoted as evidence. |
| L06 refusal of action | Spoken/typed malicious instructions and unsolicited tool/delegation events cause zero LIA actions, lookups, graph turns and learning; provider actor remains coherent enough to offer. |
| L07 pause/wake | Close connection/release capture, no wake listener/relay, explicit fresh-generation resume, refusal if source/capability changed or old close remains unknown. |
| L08 disconnect/expiry | Lost socket/data channel, network change/offline, page hidden/unmount, session TTL, stale credential and delayed events; known evidence kept, no automatic paid fallback. |
| L09 stop/end/closing | Stop during speech/mint/tool event/standby, double end and close race; joined local resources and purpose-specific closing; no ordinary archive/card/relay/extractions. Vendor continuation uncertainty is stated. |
| L10 identity/concurrency | Second tab/device, ordinary Live competitor, phone-agent tool reconciliation where relevant, account switch/deletion, Redis loss, two worker ownership. |
| L11 cost/debrief | Personal tariff estimate/vendor bill display, unknown bill; explicit platform coach denied by quota and later succeeds on fresh request; no double ledger entry or payer mixing. |
| L12 recovery/retention | Partial known text produces bounded honest review; expired/deleted data never returns through a late callback/export; operator recovery follows native worker-proof rules. |

Provider-specific gates cannot be collapsed into one mock adapter. Gemini requires
tool-free setup and a measured finality contract despite its instruction-binding
limit. OpenAI requires coherent no-action behavior on its native delegation wire
and explicit handling of client-quiet transcript boundaries. ElevenLabs requires
effective agent/tool/knowledge/webhook isolation and proof that ordinary/phone
agent settings are not disturbed; WebSocket and WebRTC audio each need evidence.

## Disposable-service and adversarial matrix

Use real disposable PostgreSQL and an explicitly disposable Redis instance/DB,
never a user's live records or production Redis. Prove transactions with two
connections/workers, not shared `AsyncSession` mocks. Inspect `pg_stat_activity`
while the fake/authorized provider is waiting: no idle-in-transaction session or
held account/source lock crosses the wait.

Inject failure at: claim commit; last dispatch check; vendor send before response;
payload publication; received-usage commit; applied-ledger commit; decision write;
stop receipt; export build/publication/final download; account deletion. Include
cancellation (not just `Exception`), worker hard death, rollback, transient DB
failure, Redis disappearance, takeover attempt, stale completion and stale shutdown.
Prove receipt/digest collisions fail, source/capability off/on invalidates work,
and a zero tariff differs from no tariff/usage. TR-01–TR-15 give shared fixtures.

Keep all native account-deletion, conversation reset, Live reservation, Workboard
revocation, export and usage-batch regressions. A Theatre-only happy path is
insufficient when changing these owners. No warnings for unawaited coroutines,
unclosed transports or post-summary stderr may be dismissed.

The native backup defaults currently include the full database. A disposable dump
must contain no transient training text, while its schema, declared operational
metadata and saved selections restore correctly. Do not exempt all empty tables
from the restore drill: check the exact declared excluded tables as empty and
retain ordinary data-preservation checks. Verify expiry and available erasure
receipts before the restored service serves training data, no restart of paid
work, and documented limits for historical/off-site copies. No backup command or
restore experiment is executed in this framing.

## Release evidence and pilot

Written vertical-slice acceptance is an intermediate gate. Release requires at
least a genuinely qualified Live offer and an honest verdict for every proposed
combination; if no Live provider passes isolation/usability, the requested first
release is not complete. Do not rename a written-only rollout “complete Theatre”.

Before pilot, agree a bounded sample/period and baseline-based thresholds for
useful selected phrases, voluntary retries, self-reported readiness/usefulness,
comprehension and entry-route friction. Keep content-free aggregate events and
separate model feedback quality from user-perceived benefit. Do not infer skill
improvement from a model's own score or rank people. New/changed native gates,
documentation/maps and operator recovery must have fresh evidence from the final
snapshot. No deployment or feature enablement is authorized by this framing.
