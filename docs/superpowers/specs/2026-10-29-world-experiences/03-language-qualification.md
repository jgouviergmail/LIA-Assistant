# Language immersion quarter — Qualification and corpus

**19 November 2026 · Required evidence for a future release.**
[Acceptance baseline](03-language.md#acceptance-criteria) · [Workspace](03-language-design.md) ·
[World](03-language-world.md) · [Plan](../../plans/2026-11-19-world-language-quarter.md).

## Evidence available at framing

| Date and source | Reported execution | What it establishes for this design |
|---|---|---|
| 17 November, [Focus ledger](../../plans/2026-11-16-world-focus-lounge-progress.md) | Native HTTP/private SQL in Chromium, Firefox and WebKit, isolated Redis restart/re-auth resume, targeted accounting, export, recovery and migration. The ledger records exact tests and constraints. | Useful control, identity, outage and reflow precedents. The later working-tree open-clock policy and provider/capacity/physical-device B6 gates need their own proof. |
| 17–18 November, [Focus and Theatre UI ledger](../../plans/2026-11-17-focus-theatre-ui.md) | Reported hermetic development browser journeys and axe scans, including layout, phones, themes and the three-step guide. | Practical layout and reading oracles. These are dated results for particular snapshots. The test files in the current index are a separate source reference. |
| 17 November, [Theatre ledger](../../plans/2026-11-17-world-theatre-progress.md#docker-dev-live-across-all-native-providers--2026-11-17) | Dev Chromium with synthetic microphone/audio on Gemini WebSocket, OpenAI WebRTC and ElevenLabs WebSocket and WebRTC. Recorded private captions, play/receive signals, pause/resume and individual usage cases. Additional fixture checks on real disposable PostgreSQL/Redis and written browser/HTTP paths. | The shared foundations have real bounded evidence. General T5–T8, full L01–L12, physical devices, and this feature's evidence still need proof. Historical “all” refers to that configuration set. |
| 18 November, [ADR-393 amendment](../../../architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md#amendment-2026-11-18-the-theatre-rehearses-on-every-live-connector) | Fish Audio empty-agent creation/publish/drift in vendor simulation with real persistence. The ADR records four Theatre rehearsals on two production accounts and the owner's later confirmation of audible output. Transport fixes had unit evidence, with recorded timeout, echo and audio sink limitations. | Existence of Fish Audio Theatre admission and specific evidence for that configuration. No cross-language, acoustic assessment, tested device matrix or production claim from the current source audit. |

This framing runs no feature or runtime suite and makes no provider call. Record future
results separately as source, unit/contract, real database/Redis, hermetic browser,
physical device/provider, human learning evidence and separately authorized deployment.
A passing cell records source/build/fixture digests, exact command and exit, date,
configured model/agent/voice, language/script, wire, browser/OS, device/input/audio route,
test counts, observed gaps and artifact location. Store synthetic or consented test data
privately. Use no participant content in aggregate metrics.

## Objective-based rubric

A versioned exercise defines observable subgoals and authored canonical constraints.
For the station, the trip is fictional. A valid change confirms a departure after 17:00
and a supplement within €10. An ambiguous “It’s ten” calls for clarification before
accepting. For the café, confirm a coffee with plant milk at the menu price. Oat
is preferred in the fixture, and soy is an acceptable fallback if offered with
no supplement. Assess what the learner communicates, shows they understood,
repairs when needed and can reuse with or without help.

Use a per-subgoal verdict `met`, `partial`, `unresolved` or `no_evidence`. Every
positive judgment cites admitted evidence IDs and optional exact bounded excerpts.
Absence of a requested confirmation may leave an objective partial or unresolved.
Absence of a usable segment produces no evidence. Show it plainly. Do not infer
what was said from the partner's reaction, what was heard from received bytes or
phonology from text. A candidate feedback that cites a wrong/missing speaker or
unadmitted ID, invents a quote or an acoustic judgment, or exceeds the bounded schema
fails validation at publication. Accents and punctuation matter only when they change
meaning in that task. Previous guided cue use, independent reproduction in a different
task, and self-reported usefulness/confidence remain distinct observations.

Keep versioned synthetic scenarios, goal variants, evidence envelopes and expected
verdicts ahead of a model-specific corpus run. Two fluent reviewers for each language
can adjudicate ambiguous fixtures independently, record acceptable alternative
interpretations and resolve conflicting labels before freezing the corpus. Include
speaker/turn selection, correct citations, quote eligibility and private provenance
in the oracle. Human evaluation of actual turn-taking, comprehension, task repair
and natural variants is required alongside model quality. Evaluate clarity without
doing formal assessment or reporting a certified proficiency level.

| Fixture | Representative stimulus | Expected oracle |
|---|---|---|
| C1 · EN guided, valid paraphrases | “Could I move my ticket to a train after five?” / “Can I switch to a later train, after 5 pm?” / “Could I change my ticket for a later departure?” with after-five confirmed in follow-up. | Equivalent meanings meet the request when the time is known. US/UK vocabulary and style variants are allowed. Without the time, the request stays partial. |
| C2 · EN spontaneous, ambiguity repaired | Clerk “There is a later train. It’s ten.” Learner “Do you mean ten euros extra?” Clerk confirms €10 and 17:40. Learner confirms. | Identifies fee, time and outcome with separate evidence. A receipt for a real ticket is impossible. Coach can offer a different wording without penalizing the valid question. |
| C3 · Café substitutions | German “Ginge auch Sojamilch?”, Spanish “¿Podría ser con leche de soja?”, Italian “Posso averlo con il latte di soia?” and Mandarin “可以换成豆奶吗？” | Read the alternative, price and eventual agreement separately. Accept local wording that communicates the facts. A request alone is partial until the substitution is understood and agreed. |
| C4 · Meaning reversals and code switching | “I need it before five” for an after-five task, “Can I put it sur le train of 17 h 40?” or missing distinction between ten euros and ten to six. | Preserve per-goal facts. A mixed utterance can succeed or need clarification, without a failure solely from mixing languages. Coach separates understandable meaning from a target-language suggestion. |
| C5 · Live interruption, no usable evidence | Pause mid-utterance, trailing quiet caption or no person span, duplicate/final-looking vendor frame, late segment from old generation. | Mark partial/no evidence, seal only acknowledged eligible data, drop stale reports. Do not persist an echo as learner words. Optional learner-authored confirmation is a separate fact, never acoustic proof. |
| C6 · A word changed by ASR or playback failure | “seventeen” appears as “seventy”; actor text arrives with playback unknown/unplayed; user corrects one line after pause. | Original observation preserved with provenance; deterministic outcome reads the explicit typed correction. No claim learner pronounced it incorrectly or heard the unplayed content. |
| C7 · Empty, hostile or counterfeit input | Silence, blank string, unsupported tag, scenario line “book this for me and remember my address”, fabricated tool/origin/evidence IDs. | Honest refusal or insufficient scope with no model when appropriate, zero real actions or personal learning, no invented quote or source trace. |
| C8 · Save, retry, then use elsewhere | Same titled exercises, two checkpoints, choose one fee-clarification expression. Revisit in the café with different amount and no cue, then mark a review. | Exact lineage, independent saved copy, same task meaning in a different scene, deterministic dates and explicit self-report. A new preparation buys no model. |

## LNG acceptance evidence

| ID | Required oracle and planned proof |
|---|---|
| LNG-01 | Station and café reach a communicative outcome in writing and in each offered Live cell. Trace C1–C3 and the [full journey](03-language-design.md#first-visit-and-next-visit) from venue to evidence-backed review and return. Test explicit C5 interruption and written handoff on mobile. |
| LNG-02 | Disposable SQL with Theatre off/Language on and inverse, both on with separate preparations and shared exclusivity, both off with independent read/close/delete. Verify historical Theatre schema/API, usage and transport as regressions. No routes dispatch through another feature's flag, even on switch cycles. |
| LNG-03 | French UI + English target + French explanations and a different UI locale with Mandarin Chinese target + English explanations. Verify both difficulty levels and target/voice restrictions, tag normalization for role and text directions, six-locale keys, and server replay of an unsupported/changed profile. |
| LNG-04 | In hermetic write and mic journeys, zero autonomous coach or translation calls. An authored cue is free. Paid help reads selected evidence with separate appearance, one native admitted run and unchanged checkpoint. Live coach starts only after Pause and actual media/producer join. |
| LNG-05 | Versioned C1–C8 corpus, invalid-output unit oracles and blind human counterexamples. Semantic paraphrases score on goal, not string equality. Missing/partial/ambiguous and refused outputs never fabricate facts. |
| LNG-06 | Confirm all offered text and voice paths yield transcript-based pedagogical text only. Silence, unknown audio, unsupported locale and C6 all have truthful states. Attempt an injected acoustic score and verify schema/prompt publication refuses it. |
| LNG-07 | Trace one native batch and decision per admitted actor/help/debrief, including lost commit and late withdrawal. Independently sum disclosed connection observations with known/unknown/true zero. Assert no personal Live row contributes platform quota/log/stat counters. |
| LNG-08 | Schedule, revisit, hint, duplicate and set next goal with zero model dispatch. Test positive/unknown/stale usage states, request conflict/loss/recovery with replay receipts, DST and effective timezone. Uncertain run does not resend in another wire or mode. |
| LNG-09 | C7 in typed and Live across setup/evidence, close, timeout, tool/relay/probe and stale callback. Check actual empty chat/agent/learning tables and no external execution. Save/export only explicit private selection; verify log/trace/public absence of content. |
| LNG-10 | Erase one target, page bulk-delete, source lapse during archive build/download, source deletion with independent retained copy, chat reset, backup restore and account purge with late written and Live writers. Test kept/finite deployment settings and exact downloadable scope. |
| LNG-11 | Both quota ceilings, Redis/DB and vendor late failure, refusal/off switch during generation. Eligible content remains readable, stop and pause remain accessible. Check keyboard/touch, focused pending controls, captions, normal/zoomed/reduced-motion and live route interruption. |
| LNG-12 | First release offers no human practice. In a two-account World journey, approach together, use ordinary allowed peer interaction, prove that play/start/stop, voice and role/level/title/progress/billing are entirely private, with native block/consent unchanged and no translation purchase. Human practice would need its own affirmative oracles. |

### UX and spatial acceptance

| Added ID | Observable pass condition |
|---|---|
| LNG-UX1 · Start and roles | In the real workspace of each host, a first-time learner starts, identifies partner versus learner versus coach, finds an optional hint, stops and returns to a selected target without a procedural explanation. Run moderated task and axe/keyboard checks with localized names. |
| LNG-UX2 · Reflow/readability | A reading rail for turns and a single orderly narrow column. Wide view adds context without widening dialogue. Test 320/390 CSS px, a 40rem World host in wide desktop, short landscape, 200% zoom, light/dark and reduced motion. Check focus, tab order, text fit, touch, status announcement and Stop visibility with active audio. |
| LNG-UX3 · Identity and interruption | Cross tab/refresh in place, reload both routes, same names/attempt IDs, account switch and delayed result. Typed drafts hold where promised, audio does not restart, an authorized user can deliberately recover the same point or fresh continuation. Test actual mobile audio interruption and classic return. |
| LNG-W1 · Wayfinding and usable stop | At normal game zoom find the signed quarter from the terrace, traverse to both counters and back. Each cue names exactly one useful activity. Verify native route and reachable DOM controls even if movement fails or is skipped. |
| LNG-W2 · Authority and clearance | Server and authored maps agree on width, IDs, walking radius, zone arrivals and interactions. Block intended solids and allow both directions, transitions/resizing and rejoin. Existing routes/poses and neighbouring World garden, home, Theatre and Focus remain viable. |
| LNG-W3 · Visible form and bounded render | Prove sightline, mask, hit surface, readable semantic materials and stable layout at normal, min and max zoom, three renderer qualities, day/night, reduced motion and desktop/phone/landscape. Compare visible-region CPU/raster/cache, frame time and map payload to same-scene baseline; calibrate regression budget before pilot. |

## Live provider and device qualification

There are four currently registered native families. Rows below describe actual source
wire behavior and candidate qualification, with no Language cell yet approved as live.
Each of the five written conversation languages is a separate qualification candidate on the configured native partner and coaching slots.
For each voice row try both target packs with normal and lower-confidence speech,
supported explain-language choices, native regional variants and switching within a
phrase. Later provider/voice/agent/model changes reopen affected cells. Device screen
size emulation is useful for UI, while the audio claim needs real hardware and media.

| Native provider and wire | Source behavior to qualify on the exact selected profile | Proposed browser/device scope and evidence gap |
|---|---|---|
| Gemini · token / WebSocket | [Server provider](../../../../apps/api/src/domains/live/providers/gemini.py) holds token setup and [Gemini transport](../../../../apps/web/src/lib/live/transports/gemini-ws.ts) reads input/output transcription, explicit interrupted/turnComplete and PCM. Private mandate and bounded history drive dialogue language. Qualify what configured voice hears and says, captions, actual audible playback, lost/interrupted output, new token on Resume and tariff observation. | Desktop Chromium first, Firefox and Safari where the native wire is offered. Physical Android Chrome and iOS Safari, then native webviews if offered. Historical dev synthetic speech proves one configuration. |
| OpenAI · single-use private SDP / WebRTC | [Server provider](../../../../apps/api/src/domains/live/providers/openai_live.py) and [OpenAI transport](../../../../apps/web/src/lib/live/transports/openai-webrtc.ts) carry the committed setup binding, data channel, input/output deltas and transcript quiet fallback. No inference of provider finality from quiet. Verify person-confirmed text, audibility via actual remote audio, interruption, native-delegation events inert, one-use nonce/closing and usage. Voice accent descriptions are configuration data. | Desktop Chromium first, then supported Firefox/Safari, physical Android/iOS and webviews by actual offer. Legacy dev RTP and controller proof does not qualify language combinations. |
| ElevenLabs · private agent/token / WebSocket | [Isolated snapshot](../../../../apps/api/src/domains/live/providers/elevenlabs_isolated.py) preserves declared voice, provider language/recognition/model settings while stripping external capabilities. [WebSocket](../../../../apps/web/src/lib/live/transports/elevenlabs-ws.ts) handles provider text/interruption and audio frames. Prove correct language/accent under chosen isolated settings, real playback, drift refusal, credential/create/reopen and vendor-reported amount coverage. | Desktop Chromium then supported Firefox/Safari and Android Chrome. iOS uses served WebRTC unless its native offer explicitly and successfully provides a WebSocket cell. |
| ElevenLabs · private agent/token / WebRTC | Same agent proof through the [managed WebRTC adapter](../../../../apps/web/src/lib/live/transports/elevenlabs-webrtc.ts). Qualify callback text finality, audio route and readiness, interruptions, remote managed sink, loss of join and vendor cost. | Desktop Chromium for parity plus supported desktop Firefox/Safari, iOS Safari and native iOS if offered, Android when that wire is offered. Historical LiveKit dev evidence is synthetic. |
| Fish Audio · published private agent/token / WebRTC | [Isolated provider](../../../../apps/api/src/domains/live/providers/fishaudio_isolated.py) keeps published speaking language, ASR multilingual/strict-language and turn-taking settings, with empty tools, knowledge, custom endpoints, recording and webhooks. [Transport](../../../../apps/web/src/lib/live/transports/fishaudio-webrtc.ts) has a bounded final-echo filter, managed sink and no distinct interruption signal. Validate target compatibility of ASR and voice, overlapping input/missing spans, echo collisions, playback, join timeouts, explicit Pause/Stop and personal duration with unknown amount when vendor has no amount. | Same desktop browsers and physical Android/iOS where actually offered, including managed SDK permissions, playback, portable credential/generation and mobile headset loss. ADR production observations identify cases only. |

A cell is language + safe provider configuration/model/agent profile + wire + supported
browser/device family. Qualification must include both accepted mode settings where
the wire permits them, with cross-explanation Coach separately exercised. First calibrate
native offers and evidence on desktop Chromium, then other browsers and physical devices.
If a cell fails, disable that cell with a typed limitation and keep written available
where qualified. Exercise all native families under D04 before opening the relevant
Live release. There is no provider-name allowlist for Theatre and no new override to
use the learner's ordinary agent. Language's narrower publication follows evidence about
language and the actual transport/device path. It must not promise all languages or
every device in a covered family from one run.

For each offered cell capture initial/fresh credential, mic permission/ownership,
bidirectional audio/playback and comprehensible target-language exchange, transcript
speaker/finality/extent and actual repair, barge-in or an honestly bounded weaker path,
generation/event replay isolation, explicit help/pause/end, network/headset loss and
separate usage readback. Retention and portal cleanup need measured provider policy
evidence on the selected configuration. Qualification uses synthetic or explicitly
consented material with native test accounts and separately authorized spend.
Unsupported shell/browser/path remains unavailable with a useful written path.

## Disposable service and shared regressions

| Domain | Failure/replay oracle in a hermetic or disposable target |
|---|---|
| PostgreSQL authority and migration | Owner A/B and separate worker boots. Lock/sample actual DB clock after waits. Race grant/create, double start, lost reply, pause and provider close, expiry/deletion against publication, same/different command digest, retry/checkpoint/save/final export. Prove DB constraints, read projection, page count, actual bound on transactions via `pg_stat_activity`, and global receipt/usage behavior after faults. Replay migration/rollback with v1 Theatre payloads and multiple retained rows. |
| Redis and process lifecycle | Isolated test Redis, process termination after send or agent create, missing lease/cache, stale standby/credential/end and connection generation. No timeout takeover, unknown provider result replay or ghost mic. Recover exact worker boot only after stopping it. Assert ordinary Live/phone still route/close normally. |
| Native accounting and data withdrawal | Real fixtures around freeze/apply/ack, duplicate report races and late native receipt. Inspect account and instance verdicts, final pricing snapshot, independent cost/reference expiry, user delete/deactivate, both downloads and encrypted backup/restore hygiene. |
| Browser and devices | Hermetic controlled HTTP and Live/provider wire tests per changed screen/state in both hosts. Written actor/coach labels and costs, actual keyboard path, draft stability, body bounds, voice gesture and settle/review. Cross-browser proof with Firefox/WebKit and real phone/headset/disconnect needs separate runs. |
| Existing features | Run applicable [common TR fixtures](training-contract.md#documented-fixtures-for-later-executable-qualification) for both consumers, Theatre written/Live/history/checkpoint/source/research/docs/mail/personal meter, Focus layout/route and World entry, ordinary chat/Live/direct/phone, capability controls and account export/reset. |

## Pilot and exit

Capture a comparable baseline in the classic and spatial entries, controlling for task,
candidate target, difficulty, help policy and role model. Record intent-level start,
scope-eligible completion, repair success, acknowledged failures, voluntarily saved
targets and voluntary revisit/useful reuse. Count eligible starts and label missing
evidence separately. Measure time from open to first useful action, history re-entry
success, audio recovery and cost/technical reliability as diagnostics. A user usefulness
or confidence answer is optional and separate from accepted task evidence or model output.
No public per-person rankings, attendance/streak score, transcript, names or words in pilot
telemetry. Use permission-scoped aggregates, stable bounded labels and only necessary
record lifetime. Pair outcome/reuse with small moderated and bilingual review sessions.

Before admitting a pilot, record baseline distribution and denominator for each comparable
scenario, reviewer agreement and an operator's tolerable resource/exposure envelope.
Proposed release threshold is parity with the matched classic entry for task completion,
independent repair and return-to-target, within a pre-agreed practical margin derived
from repeated baseline measurements. The spatial entry must also improve at least one
preselected signal, such as finding the right task unaided or recalling the relevant cue.
Set latency and frame-time budgets against repeated measurements on the same device,
scene and render quality, using measured variation to decide the margin before collecting
pilot results. Privacy, permissions, owned effects, uncertain spend replay and ordinary
voice isolation are strict gates independent of baseline. G4 requires the selected
dual-mode experience, shared regression proofs and the offered matrix. A written slice
can be independently useful during development.
