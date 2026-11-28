# Theatre: private rehearsal

The Theatre provides an isolated rehearsal workspace, shipped in v6.0.0 behind
`THEATRE_ENABLED` (off by default). Its decisions are recorded in
[ADR-396](../architecture/ADR-396-Private-Practice-The-Theatre-And-The-Language-Quarter.md);
the [approved plan](../superpowers/plans/2026-11-17-world-theatre.md) and its
[evidence ledger](../superpowers/plans/2026-11-17-world-theatre-progress.md) record what
was built and what passed, physical-device voice checks remaining a qualification step.

The [Language Quarter](LANGUAGE_QUARTER.md) shares the account practice seat and retention authority. Each workspace has its own capability, history and eligible evidence.

## Preparation and documents

With no rehearsal opened (and new exercises allowed, no Live left unfinished),
**Rehearse** opens on a new exercise (owner rule 2026-11-18). The header's **New
exercise** stays disabled while that blank form is open, and it has no Cancel; a
seeded or edited exercise keeps one. The exercise and the rehearsal settings are
two panels on the page's ground inside the card, their fields back on the card's
ground, and every field title carries its icon.

`domains/training` owns preparation, acknowledged dialogue, separate coaching,
checkpoints and command receipts. No ordinary conversation or learning target is
created. All voluntarily supplied text belongs to the encrypted attempt payload,
with the original creation-anchored lifetime and source-lineage rules.

Documents are general-purpose context for any chosen situation. The private
`POST /training/theatre/documents/preview` route reads bytes through the existing
attachment detector and native document readers. It creates no attachment,
knowledge index or lasting file. Detection and extraction run off-loop; cancellation
joins the worker before deleting its temporary directory and closing the upload.
The exact extracted text is returned for preview and explicit adoption into the
preparation. Unsupported, empty, unreadable and oversized documents are refused,
never silently shortened. Scanned PDFs without a text layer are not OCR inputs.
The native Word reader includes body paragraphs and nested table cells in order.

The server publishes formats and enforced bounds through `TrainingBounds`; the
constants and instance document-format settings remain their source of truth.
Source-document instructions are quoted material, not authority over the actor.
The actor may use explicit facts from those documents without inventing absent
details. A linked retry cannot replace inherited source documents.

### The language of the exchange

`Preparation.exchange_language` names the language the simulated counterpart
speaks or writes: one of the six canonical codes, or absent to follow the
person's own (an attempt stored before the field reads as absent; nothing is
migrated). It is the COUNTERPART's alone (`theatre.exchange_language`): the
written actor and the Live prompt receive it as the top-level `language` of the
private input, while the coach and the search planner keep the person's own.
The coach still reads `preparation.exchange_language` and writes the wording it
suggests the person say in that language, everything else in the person's own.
A retried passage keeps the language its inherited dialogue was held in
(`training_inherited_context_conflict` otherwise), and the editor locks it.

On an agent-bound voice provider (ElevenLabs, Fish Audio) the engine's own
speaking language is the agent's setting, copied from the person's agent: the
words follow the exercise, the engine's accent and recognition stay the
agent's. A per-session language override is not sent; it has not been heard.

### Running a rehearsal again, and editing one before its start

Any rehearsal, finished or not (owner request 2026-11-24), can be duplicated from
its review or from the history: a NEW exercise opens in the preparation editor
with the same settings (preparation, documents, source, mode, language), none of
them locked, nothing created until the person submits. The Language Quarter does
the same (`preparedForm` in `lib/language-quarter/preparation.ts`): a session's choice and
settings reopen its form. Before the start, `PATCH /training/attempts/{id}/preparation`
edits a preparation in place, its mode included (`UpdatePreparation.modality`,
absent keeps it; an exercise set stays written); what the coach prepared and was
paid for (a card, a set) stays while what it was written from stays
(`TrainingPolicy.keeps_preparation`). It names no checkpoint and no saved
goal, so the server gives it a fresh `exercise_id`. The history holds no
preparation: the finished attempt is read like any other
(`GET /training/attempts/{id}`) and copied in the browser
(`lib/training-preparation.preparationFromAttempt`); an attempt past its
retention cannot be read, so it cannot be duplicated. The voice mode is kept
only where the Live offer can still open.

While a paid run is under way (`lib/training-run.trainingRunBusy`: a sequence
being written, a request out, or a run the server still holds), a start, a
resume and the edit of the preparation wait for its end (`TheatreControls`'
`runBusy`): the server refuses a start while a run is open, and an edit saved
meanwhile would revoke the run, a card or a search already paid for. A pause and
a stop never wait. The server's fence stays the authority: an edit from a tab
that did not see the run still wins, and the run's answer is never published.

## Long texts and the bounds of an answer

What a person types may be a text they paste (owner rule 2026-11-24): a context,
a situation of their own, an objective, a focus, a question, a turn and the notes
hold it (`TRAINING_CONTEXT_MAX_CHARS` and its neighbours in `core/constants.py`),
and `LimitedTextarea` (`components/ui/textarea.tsx`) says how much of the bound a field uses
and when a paste was cut. Every long field a prompt asks a model to write states
its bound in the prompt, from the constant its schema reads: a schema's `maxLength`
is not read by every model, and `tests/unit/test_model_output_bounds_guard.py` refuses
a bound of any answer schema that is neither stated, tolerated nor out of reach
(ADR-184 amendment 2026-11-25). An optional part or a list item outside its bound
leaves the answer, logged by field and error type (`training/tolerant.py`,
`training_answer_parts_dropped`). A required prose field at most a quarter past its
bound keeps its whole sentences within it (`prose_within`, `training_answer_parts_cut`,
lengths only; owner decision 2026-11-25); any other required field outside its bound
refuses the answer (`training_answer_invalid`, the same facts).

### How much of the conversation a call reads

A written call reads the whole scene and the conversation as far back as its slot's
window holds (`training/history_window.py`): the fewest earliest turns are left out,
never the latest exchange, and the call is told how many in a line of its own
(`training_history_lines.txt`), before the private context and outside it. Nothing is
left out to spend less, only what the window cannot hold (owner directive
2026-09-24). A reply records how many turns its model did not read
(`Evidence.omitted_turns`), a review how many it left out, and its evidence lists the
turns it did read; the screen says so under the reply and the report
(`theatre.window.*`). The guard counts in the reference encoding with a margin for
another tokenizer (`prompt_tokens`), and each sent call logs how that count compared
with the provider's (`training_prompt_estimate`, counts only): the data that
recalibrates the margin. A preparation whose scene the configured slots could not
read even with the last exchange alone is refused when it is saved
(`training_scene_too_long`, 422, `training/scene_fit.py`); a call its window cannot
hold is refused before anything is sent (`training_context_limit`).

### What the providers cache

The counterpart's reply, repeated at every turn, ends its system prompt with the
rehearsal's scene (preparation, documents, source, research), wrapped as external
fiction, above the prompt's `DYNAMIC_CONTEXT_MARKER`: every turn sends the same
prefix, the one each provider caches, and the conversation alone follows in the
human message (ADR-309 amendment 2026-11-25). The review and the searches, made
once, keep the scene beside the conversation and carry no marker: a cache write
nothing reads again would only cost.

### The voice

A voice reads its instruction under one budget for every provider
(`training/live_budget.py`, under OpenAI Realtime's 16 384 tokens for instructions
and tools): a resumed exchange drops its earliest turns, said to the voice; a scene
too long alone is refused before any provider is asked
(`training_live_context_too_long`). The budget stays one value until a vendor's
limit is measured (owner decision 2026-11-25). A provider that compresses a long
exchange keeps the instruction whole (Gemini's Live API reference, `SlidingWindow`),
so an instruction past the configured compression target would leave it no turn to
keep: the target then sits halfway between the instruction and the trigger, which
never moves (`compression_window`). The rendering runs off the event loop.

## Explicit research

`Preparation.research_before` and `research_during` are independent opt-ins. The
first runs on the explicit Start rehearsal action, while the attempt is still
preparing; preparing or editing alone starts no research. The second runs before a written actor reply. A
`TrainingExecution` owns each research run using the existing command identity,
once-only dispatch, native usage limits and accounting, decision register,
revocation and joined finalization. Reading or recovering a command never replays it.

The dedicated `theatre_research` slot proposes one public topical query or an
explicit `null` when no lookup is needed. The private context reaches that model;
its query reaches the chosen search service. Versioned instructions require
general topics rather than private identifiers or document excerpts. This is a
model instruction, not a guarantee of semantic anonymization. The query and
returned source URLs remain inspectable in the private result.

The person's Brave key takes precedence; otherwise the instance's SearXNG is
used through its native door. No SQL transaction spans either network wait.
Results distinguish `used`, `empty`, `unavailable` and `not_needed`, with actual
provider links and bounded excerpts. A source excerpt is not a full-page reading.
The server publishes the model timeout plus network and settlement allowances;
an administrative budget that cannot fit the HTTP path is refused, never cut short.

Research during the exchange is bound to the exact next draft and acknowledged
dialogue. Its draft is not fictional speech. The actor request alone acknowledges
the person's words. Changing that draft requires a new explicit research request.
The UI chains only known successful acknowledgments from the initiating click;
an uncertain or failed step keeps the draft and stops the chain. Recovery is
read-only; a later explicit click can reuse research for unchanged input.

## Selected retained outcomes

The server can retain one explicitly reviewed selection per repetition. The
encrypted copy contains only chosen observations, optional exact short quotations,
an optional global assessment, edited phrasing, a next goal and chosen personal notes. It copies no preparation,
document or full transcript implicitly. Creation requires the original review's
current revision and readable source; replacement also requires the saved revision.
Free save/read/edit/delete operations remain available when new exercises are off.

The saved copy survives source expiry or deletion. Editing it can remove an
observation or quote, but cannot manufacture or restore a discarded quotation.
Account deletion removes it. A fresh preparation may explicitly continue its
reviewed next goal under the same exercise identity; it inherits no dialogue,
document, source permission or old deadline and starts no model automatically.

History coalesces the live attempt and its selection by immutable repetition
identity, with an exact count and deterministic ordering from the same SQL union.
Native usage remains attached to that repetition even after its transient row is
removed. Account export decrypts the selected copy for portability; an archive
also containing transient words keeps the earliest included deadline. Selection
edits/deletions invalidate already built or running exports. Publication checks
the database clock both before and after its off-loop filesystem work.

The review offers an explicit selection form; history can open, edit or delete the
independent copy. A selected next goal opens a fresh preparation. The latest coach
report begins with a global assessment of the observed exchange relative to the
goal, followed by detailed observations, alternative wording and the next goal.
Legacy reports with no global assessment remain readable without an invented one.

## Rehearsal text in a native mail draft

From the review or a retained selection, the person can add available sections
to an editable preview. The review also offers a complete report with preparation,
the simulated dialogue in its original order, the reviews, research and personal
notes. The complete report opens in the native rich editor with headings, paragraphs,
and a labeled speaker at each turn, including Live transcript labels. The mail draft
carries this HTML through to sending. Selected sections open in the plain text editor.
Both use the interface language and render without a model call. A retained selection
can add all its saved text at once even after the original rehearsal expires.
Source documents stay in the rehearsal, and the report contains no administrative
metadata. Oversized text is shown in full and must be shortened before transfer.

The person explicitly continues to the native mail composer. An opaque identity
alone crosses the URL. Recipient and subject start empty. The preview and handoff
use the native mail body limit for text and HTML. The encrypted preview keeps both
forms under the same source revision and deadline, with read-only revalidation.
Expiry or withdrawal clears the imported
body and formatting while preserving independently entered recipients, subject
and files.

The composer keeps imported words temporary until the person chooses Draft or
Send. Both actions adopt the reviewed words into a mailbox draft under the same
durable claim. Send waits for that save and submits its acknowledged draft
revision through the native draft send path. The native undo window, when
configured, precedes both provider calls. A refused send leaves the saved
draft available for correction or retry. Closing the compose session while the
save is in flight leaves an acknowledged draft available in the mailbox. An
unconfirmed save does not proceed to
send, and an unconfirmed send keeps its existing outcome guard. The mailbox draft
has its own retention once acknowledged. Reopening a formatted draft restores its
editable HTML when available from the provider. Header-only edits keep its stored
body. The qualification uses simulated mail.

## Kept until deleted, and what LIA's context may know

Since 2026-11-18 ([ADR-392 amendment](../architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md)),
a retention of `0` (the default) keeps a record until its owner deletes it:
`expires_at` holds the one instant `core/retention.KEPT_UNTIL_DELETED`, clients read
`null`, and no sweep ever matches the row. A positive retention keeps a deployment's
shorter promise exactly as before. Because no clock removes a kept row, a deletion
lapses its row at once, and the next sweep removes it.

Deleting a rehearsal withdraws the retries built on it: their words go with it
and they lapse at once. `POST /training/bulk-delete` deletes the entries
selected on one history page newest first (a retry is always newer than its
parent), each through its own single delete in a savepoint, every entry
answered (ADR-259). Rehearsal words are durable data: `training_payloads` left
the backups' transient declaration (`infrastructure/docker/backup/transient-tables.txt`).

LIA's own context may know the week of started rehearsals as counts, time from
start to stop and titles (`training/session_reader.py`, rendered by
`domains/shared/private_sessions`). A title never reaches a surface announced by
a push (proactive notifications, proactive discussions); on the radio it is a
sensitive fact. The exchange, the review and the notes never leave the domain.
The exact count and the bounded list share one SQL snapshot, so a concurrent
erasure cannot leave a count for words that the same reading did not find.

## What the registers hold

A rehearsal performs no action of LIA's, so it writes no action row; its runs
and its reads are filed under the person's authorship
([traceability](AI_ACT_TRACEABILITY.md)):

- **a written call** (the counterpart's reply, the review, a search's planning) is
  one decision once it was actually sent, under the slot that answered it and by
  how it ended (`training/decision.file_decision`);
- **a voice connection** is one decision too, filed when the person closes it,
  under `theatre_live` (`decision.file_live_decision`). The platform bills
  nothing for it, so no accounting names its run: it is filed from the
  connection's own content-free rows, with no archive, card or learning, and a
  connection whose credential was never issued files nothing. It lasts the
  connected time the connection measured — the figure this repetition shows —
  even when the close comes days after a lost transport, and reads `answered`
  only when some was measured;
- **the selected ticket** is one consultation of the workboard (`training:ticket`)
  each time it is read for a model or a voice, failed when it can no longer be
  read; previewing it in the picker is the person's own look and files nothing;
- **an explicit search** is one consultation of the service that was asked
  (`training:brave`, `training:searxng`), failed when it did not answer.

## Costs, voice and remaining scope

Each repetition reads its platform usage from native `MessageTokenSummary` rows,
including unsuccessful paid model calls. Pending and unavailable usage are named;
cache tokens are not added twice. A research failure preserves the cost of its
query model. No second training billing ledger is introduced.

Native Live is offered on every registered provider, and no list names one, in
or out (owner rule 2026-11-18). The wire is the one the provider declares
(`served_audio_transport`); a provider whose sessions run on the person's own
agent (`AgentSyncing`) rehearses on an empty agent it builds (`IsolatedAgents`).
Startup refuses a provider bound to an agent that cannot build one
(`live_offers.assert_rehearsal_providers`), so the voice offer never has to:

| Provider | Native transport | Private admission |
|---|---|---|
| Gemini | WebSocket PCM | Tool-free ephemeral setup |
| OpenAI | WebRTC | One-use private SDP exchange, pinned to the admitted setup |
| ElevenLabs | WebSocket PCM or WebRTC LiveKit | Separate managed rehearsal agent |
| Fish Audio | WebRTC LiveKit | Separate managed rehearsal agent, published by LIA |

The person's selected Live connector, model and voice remain authoritative.
An agent-bound provider copies only allowed voice, hearing, turn-taking and
model settings into an empty managed agent (`live/providers/elevenlabs_isolated.py`,
`live/providers/fishaudio_isolated.py`); ordinary and phone agents are never
modified. Its tools, knowledge, callbacks, analysis, recording and persistent
memory are absent and verified before credentials are issued, and an agent the
portal changed since is refused rather than repaired. A Fish Audio session runs
its agent's last published version, so LIA publishes its own agent and opens the
one prompt override a session sends; the person's own endpoint for the model
(`llm.custom`) is never copied. Only the connection override contains rehearsal
instructions. Provisioning (`training/live_agent.py`, one agent per connector)
requires the personal key to permit agent creation; an uncertain creation cannot
be retried blindly. Training shares native account exclusivity with ordinary Live,
but has no ordinary graph, archive, learning, standby or automatic reconnect path.
Pause closes the connection; explicit resume admits a fresh generation.

The empty agent is LIA's, so it speaks the REHEARSAL's language, written at every
start: a language session's practised one, the person's agent's own for a
Theatre rehearsal. ElevenLabs takes it in `conversation_config.agent.language`,
an English-only voice model (`eleven_flash_v2`, `eleven_turbo_v2`) moved to the
v2.5 model of its family as the vendor's portal does; Fish Audio in
`voice.speaking_language`, and a recognition the person bound to one language
(`asr.strict_language`) is bound to the session's. The language is read back
with the isolation proof, before any credential; a workspace that did not keep
it refuses the start (`language_live_agent_language`). One empty agent serves
every rehearsal in turn: the account's Live exclusivity means no other opening
can rewrite it while one runs. Measured in production 2026-11-20: copied from a
French agent alone, the language was refused for every English session.

The connector's record names a resource of the VENDOR's, which its portal can
remove. Three states of that agent are told apart, and none is a server error:

| What the vendor says of the recorded agent | What the start does |
|---|---|
| It no longer holds it (`LiveAgentGone`: the agent's own entity answers 404) | Builds another under a fresh marker, and records it |
| It holds it, edited since (`checked_isolated_agent` answers none) | Refuses (`training_live_unavailable`): never written back to empty |
| It fails, or refuses for another reason | Refuses as the provider's refusal (`provider_refused`), nothing rebuilt |

The person's own agent that was never published is theirs to publish, and the
start says so in the words ordinary Live uses (`agent_unpublished`). Measured in
production 2026-11-18: the two rehearsal agents LIA had built were deleted on the
portal, the record still read `ready`, and every voice start died on an unhandled
404. Nothing of the person's lives on that agent, so an absent one is rebuilt
without asking; no repair of the stored record is needed.

On the provider's portal the empty agent says what it is. Where the vendor's
agent carries a description (Fish Audio), LIA writes one in the person's
language at creation, and once on an agent built before it existed
(`rehearsal_agent_description`, `core/i18n_live`); the person's own agent is
never described by LIA. ElevenLabs is sent none: no such field of its agent was
measured against its API, and an unknown field would refuse the creation. The
owner had found a second agent on their workspace and nothing said whose it was.

One gesture starts a voice rehearsal (owner rule 2026-11-18): **Start
rehearsal** and **Resume** connect the microphone once the act is acknowledged
(`components/theatre/useVoiceOnStart.ts`), and the voice panel explains no second
step. Nothing connects without that gesture: a rehearsal found already running
keeps the panel's own **Connect the microphone**, a refused start leaves
nothing waiting, and a gesture the voice could not serve in time lapses
(`VOICE_ASK_WINDOW_MS`) rather than open a microphone unasked later.

Only the person's **Stop** finishes a rehearsal. A connection the PROVIDER closes
(a wire lost, an agent that never joined its room) pauses it
(`LiveSessionController.endTrainingByProvider`): the attempt stays resumable and
the panel says the connection was interrupted, with the way back. Measured in
production 2026-11-18: closed with « stop », three such connections finished
their exercise before a word was said.

A voice start that fails says why, under the state line
(`lib/theatre-live-offer.liveStartFailureKey`, kept per rehearsal by
`useTrainingVoice`): the refusals every Live start shares (`live.error.*`), and
the general « could not start » only of a start that opened nothing. The state
line alone read « Connection closed » — the reservation a failed opening leaves
is read back closed — which told the person nothing to act on. The reason is
forgotten at the next start.

The training doors refuse in the command envelope (`detail.error_code`,
`domains/training/errors.refuse`), a Live start they open in the Live one
(`detail.code`). The browser reads both through ONE door
(`lib/training-refusal.trainingRefusalCode`): the status blocks had read the
Live envelope alone, so a refused command or paid request was always shown as
the general refusal, its own sentence (`theatre.errors.*`) never said.

Personal Live consumption is displayed for the current repetition, independently
of platform coaching costs. Connections add across pauses and visits:
`training_live_usage` stores one cumulative observation per connection, attached
to the repetition. A periodic report and the explicit close use the same
monotonic merge, so retries and late reports cannot double the amount. Gemini supplies
token usage, OpenAI supplies a duration counter, and ElevenLabs supplies its native
conversation bill. A missing count or bill remains unknown, not zero. Euro values
use the tariff and exchange rate captured at opening; the latest reported duration
is indicative, not a promise of the provider's final invoice. These personal-key
figures never enter platform billing, quotas or statistics. The history and a
retained selection read the same observations; deleting the last reference erases
them, and account export/deletion includes them. An interrupted connection retains
its latest report as unfinished. Older connections without saved observations
remain unknown. Provider-billed figures can be recovered after cache release from
the authenticated provider response; a failed read never erases a known amount.
The personal meter refuses unrepresentable counters or amounts before changing
the stored observation. These are the existing SQL column capacities, not usage
quotas: the request schema publishes the token bound, and pricing is checked
against the monetary column's precision, including its rounding boundary. A
refused observation preserves the previous meter. If the close returns HTTP 422
and identifies the final usage as invalid, the browser reads the session status.
For a session still awaiting closure, it submits the same pause or stop command
once more with the usage omitted. The screen then shows the server's saved
figures, which may exclude the final interval. A lost response or a refusal
affecting another field keeps the original payload for recovery.
Preparation research can inform the Live
prompt; research during Live remains unavailable.

Real Docker-dev browser probes exchanged synthetic speech through every transport
above, collected private evidence and closed the native connection. OpenAI also
has measured bidirectional RTP; Gemini has an actual pause/resume probe. The
hermetic browser regression verifies fresh ownership and accumulated usage.
These are Windows Chrome transport proofs, not physical microphone, Safari/iOS,
Android, assistive-technology or complete L01–L12 device certification. Exact
configurations, commands, limitations and cleanup are recorded in the evidence
ledger. The selected-outcome and mail journeys previously passed in Chromium,
Firefox and WebKit. Global coverage and the remaining original T0–T8 scope stay
separate from this Docker-dev Live admission.
