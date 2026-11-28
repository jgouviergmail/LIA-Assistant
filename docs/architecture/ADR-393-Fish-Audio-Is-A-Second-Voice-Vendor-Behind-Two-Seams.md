# ADR-393: Fish Audio is a second voice vendor, behind two seams

**Date:** 2026-11-18  
**Status:** Accepted. Live and Live direct: implemented and measured on the real
vendor. Telephony: implemented; measured on the real vendor for everything but a
placed call (see « What is not proven »).

## Context

Live voice sessions ([ADR-299](ADR-299-Live-Voice-Mode-Two-Intelligences-One-Seam.md),
[ADR-300](ADR-300-A-Second-Live-Provider-One-Seam-Two-Wires.md),
[ADR-301](ADR-301-Voice-Sessions-One-Policy-Per-Mode.md)) already run on three
providers behind one seam (`LiveProvider`). Connected telephony
([ADR-290](ADR-290-Phone-As-A-Channel-Owner-Calls.md)) ran on ONE vendor, ElevenLabs,
named directly by the dial path, the wizard, the tools' provisioning and the
post-call webhook: there was no seam to put a second vendor behind.

Fish Audio Agents (public beta) offers the same two things — a voice agent a
browser talks to, and an agent that places phone calls — on a different model:

- an agent runs its last **published** version; a configuration write only moves
  a draft;
- a session is a LiveKit room joined with the vendor's own SDK;
- tools are workspace resources, a call-back tool posts a **templated** body;
- the post-call webhook is the **agent's**, and a call sends up to three events;
- the vendor removed answering-machine detection.

The request was to add Fish Audio « on the model of » ElevenLabs. Live is a
variation with design gaps. Telephony is not a variation: it needs the seam first.

## Decision

### 1. A voice vendor's refusal is read by two facts

`core/vendor_refusal.VoiceVendorRefusal` is the base of both vendor error
classes: a status code, and whether the stored key no longer authenticates. Code
that decides what a refusal MEANS never names a vendor, and no adapter translates
an error. A request that got no answer stays an `httpx.RequestError`: it may have
been acted on (ADR-221).

### 2. Live: the person's agent stands where a model stands

`FishAudioLiveProvider` (`connection="token"`, `delegation_wire="tool"`,
`billing="vendor"`, WebRTC only) follows the ElevenLabs Agents provider of
ADR-300, with what the published-version model forces:

- **One atomic publication, only when needed.** The version sessions run is read
  first. When it lacks LIA's client tools or still greets on its own, the draft
  is patched AND published in one vendor call, pinned to the draft that was read.
- **LIA never publishes what the person did not publish.** When the draft differs
  from the live version, or the agent was never published, the start is refused
  by name (`agent_draft_pending`, `agent_unpublished`), in six languages, with
  what to do on the vendor's portal. Nothing was created.
- **The media host is pinned exactly** in the page's policy and checked at the
  mint (`media_host_unknown`): a token naming another host is refused in words
  rather than blocked in silence. A guard holds the two equal.
- **One audible sink.** The vendor's SDK is muted; its voice track is handed to
  LIA's player. The transport sends an activity heartbeat, because the agent
  hangs up on silence while LIA works.
- **The agent waits a little past LIA's own deadline** for a tool, so LIA's
  answer — given at its deadline, in its words — is never crossed by a vendor
  timeout.

The shared bookkeeping of an agent-bound provider's tool sets moved to
`live/providers/agent_tool_sets.py`; the vendor-neutral « create whole, verify,
repair in place » algorithm to `voice_sessions/tool_sets.py`, with one binding
per vendor.

### 3. Telephony gets a vendor seam, and ElevenLabs moves behind it unchanged

`telephony/vendor.TelephonyVendor` declares what LIA asks of the vendor whose
agent phones: the wizard (key, numbers, provisioning, release), the agent before
a dial (fingerprint, sync, read, tools, cue palette), the call (dial, probe), the
call-back tools (body, fingerprint, hold, arguments), the post-call event
(signature, record). `telephony/vendors` is the registry by connector type, held
complete against the `telephony` connector category at boot.

Everything that decides stays where it was and names no vendor: one active call
per account, the mandates, the tool state a call needs, what a refusal means.
ElevenLabs' logic moved to `telephony/elevenlabs_vendor.py` as it stood. A
mandate's per-call override is now the mandate's own two fields
(`MandateOverride`); each vendor writes them on its wire.

No migration: the `telephony` category is exclusive (activating one vendor
switches the other off), and `phone_calls.elevenlabs_conversation_id` keeps its
column name under the attribute `vendor_conversation_id`.

**The exclusivity had to be made true on the API-key door.** « One connector
per functional category » was enforced where connectors arrive by OAuth and by
Apple credentials, never in `ConnectorService.activate_api_key_connector`: no
exclusive category had held two API-key connectors before. It is now ONE rule
(`_deactivate_conflicting`) both doors read, in the activation's own
transaction — proven on real rows, since a double of the repository cannot say
which row a category's switch touches.

**What is owed after a switch reads the STORED key.** The active credential
door (`get_api_key_credentials`) answers only for an active connector. Two
things remain owed once a vendor is switched off, and both read the row's
stored credentials whatever its status
(`connectors/api_key_credentials.stored_api_key_credentials`, the one
decryption the active door reads through too): the end of a call already
placed, whose signature is verified with the stored secret (ADR-280), and the
release of the agent the connector left in the person's workspace when they
unlink telephony.

### 4. Fish Audio telephony: one agent, armed by publication

- **One agent per account**, as at ElevenLabs — the voice, the language, the
  model and the duration cap stay on ONE agent the person administers on the
  portal. Three agents (one per tool state) were considered and refused: the
  person would have had to configure three.
- **The tools of a call are attached by one atomic publication** and read from
  the version calls run, never from the draft. A stranger is never dialled by an
  agent still carrying the owner's tools.
- **Pending edits never block a stranger's call** (it runs the version already
  published) and are never published for it. A call that NEEDS a publication —
  an owner call's tools, a mandate's sync — is refused with
  `agent_draft_pending` / `agent_unpublished`: the person is told what to do, not
  to « try again ».
- **LIA writes the post-call webhook on the agent** with a secret it draws; the
  wizard asks for none. An API address only this machine resolves is refused at
  activation, before anything is created.
- **A call names itself twice**: the `call_id` dynamic variable the tools read,
  and the session metadata the events echo. The dial is idempotent on that id.
  A dial the vendor ACCEPTED without naming its session is a call placed — its
  row stays open, unprobeable, as at the first vendor — never a refusal: « try
  again » would ring the same phone twice.
- **A call-back tool carries every argument inside a JSON string** and LIA reads
  it back by the declaration the tool was created from. The schema the model
  reads is closed: an undeclared argument would otherwise win over the dial's
  variable of the same name.
- **One of three events closes a call**: `call.analyzed`, or
  `phone_call.dial_finished` when nobody answered. The vendor's binding turns it
  into the record `payload.py` already reads; the others are acknowledged and
  dropped. Reception was already idempotent.

### 5. A phone prompt names only a tool the call can run

The four phone prompts named ElevenLabs' system tools (`end_call`,
`voicemail_detection`). They now take the vendor's vocabulary
(`telephony/agent_toolbox.AgentToolbox`, wording in
`prompts/v1/telephony_agent_toolbox_lines.txt`). An agent with no voicemail tool
is told to hang up and leave no message. The baked agent prompt became a
`str.format` template; frozen digests prove ElevenLabs reads the same bytes on
three frames, and one sentence on a line of its own on the fourth.

## What was measured (2026-11-18, the real API, a throwaway agent)

Through LIA's own code, not a script beside it:

- provisioning: an agent created with LIA's real configuration, opened to the
  two overrides a mandate uses, published (an empty publication creates the
  first version), read back: no recording, a signed webhook, eight typed data
  fields, the hang-up tool;
- tools: LIA's real bodies accepted in strict mode, held with no rewrite, armed
  by one publication (about two seconds), unchanged by a second arming or a sync;
- a tool's call-back: the vendor posted
  `{"limit": "3", "tags": "[\"fruit\",\"pomme\"]", "order": "", "exact": "false"}`
  for the model's `{"limit": 3, "tags": [...], "exact": false}`, and LIA read
  back exactly the model's arguments; the token header and the call's id arrived;
- the post-call events of a session: `call.ended` then `call.analyzed`, both
  really signed `t=,v1=` and verified by LIA's check (a wrong secret refused);
  the metadata echoed; the transcript, the summary and LIA's own data fields
  filled;
- Live, from inside the API: the provider's real mint, LIA's real mandate, a
  delegated request and a direct lookup, 63 catalogue-derived tools accepted
  and held;
- Live, in a REAL browser on the dev stack (Chromium, a recorded question as its
  microphone, a throwaway account on the owner's agent): a delegated session —
  the question heard, `send_to_lia` called, the turn run through the chat's own
  stream, the right result spoken in the account's personality — and a direct
  one — a read tool answered through the tool door, the words relayed at the
  end. The media socket opened on the pinned host, the page's policy refused
  nothing, LIA's player held the one audible track, and the vendor's record was
  read at the end: a duration, the model, no amount. The test account was then
  put back as its owner left it (two fields, one publication) and LIA's tools
  removed.

## What is not proven

- **No phone call was placed.** The test account holds no number, and the owner's
  calls must be France to France. `POST /phone-calls` was only seen refusing;
  `phone_call.dial_finished` and everything specific to a telephone line rest on
  the vendor's documentation.
- **Which numbers can dial is contradictory in the vendor's own material**: its
  guide says an imported SIP number places calls once its termination is
  configured; its OpenAPI describes the dial's number as « twilio provider
  only ». Platform numbers are US and Canada only, so France needs the SIP path.
- **No voicemail is ever detected.** The agent is told to hang up; a greeting it
  heard is a transcript the return synthesis reads, never a « voicemail » status.
- **The ring time is the vendor's**: no call can set it.
- **The two native shells were not re-measured** (`task mobile:probe`) after the
  page's policy gained the media host: the probe needs an emulator and a Mac.
- **The browser journey is not hermetic**: the transport plays the vendor's SDK
  in unit tests, and the real session above needs the vendor.

## Consequences

- A third vendor is one class on each seam, one registry row, one provider row
  in the browser; a guard holds the browser's list equal to the API's.
- Phone phrases name no vendor any more (« your telephony connector »).
- Three defects of the dial path were found and fixed on the way (tests first):
  a probe, a sync or a palette write that got NO answer broke the dial where a
  refusal did not; a disconnect was held by an unreachable vendor; the Live
  mode's delegation tool was never removed at deactivation.
- Two more came out of the cold review of the telephony lot, both older than it
  and made reachable by a second vendor: the missing exclusivity above, and a
  post-call event refused as a forgery — or an unlink aborted — when the
  connector was no longer active.
- The [Theatre](../technical/THEATRE.md) first withheld Fish Audio by a written
  decision: a rehearsal runs on an empty agent isolated from the person's own,
  and none had been built for a published-version agent. Lifted by the
  amendment below.
- The settings wizard drops the answer of a key validation the person left
  (another provider chosen, the key edited): its numbers belong to another
  workspace.
- `ElevenLabs` keeps the tool-wait it had: the margin past LIA's own deadline is
  Fish Audio's, proposed for ElevenLabs but not changed unproven.

## Amendment 2026-11-18: the Theatre rehearses on every Live connector

The owner asked that the Theatre's voice mode accept every available Live
connector, with no allowlist and no denylist. In production the owner's chosen
connector was Fish Audio, so the voice option stayed disabled while three other
connectors of the same account would have served it.

- **No provider is named.** The rehearsal's wire is the one the provider
  declares (`served_audio_transport`); the training domain's table of wires and
  its table of withheld providers are gone, and so is the branch that named
  ElevenLabs to build a rehearsal agent.
- **A capability replaces the name.** A provider whose sessions run on the
  person's agent (`AgentSyncing`) declares `IsolatedAgents`: create an empty
  agent from the person's sound and model, refresh it, prove it still empty.
  The training domain provisions it the same way for every such provider
  (`training/live_agent.py`: a committed marker, no blind retry, proof before
  any credential). Startup refuses an agent-bound provider without it
  (`assert_rehearsal_providers`), so a fifth vendor cannot reach the Theatre
  on the person's own agent.
- **Fish Audio's empty agent is published by LIA.** It carries the voice,
  recognition, turn-taking and platform model of the version the person's
  agent runs; its prompt is empty and silent at the opening, and tools, system
  tools, webhooks, knowledge, analysis, recording, transfers, re-engagement and
  stored variables are constructed empty. A custom model endpoint is never
  copied: its secret cannot be read back, and it would receive the rehearsal's
  words. The session's `system_prompt` override carries the rehearsal.
- What remains refused is the ordinary Live rule, not a list: a tariff-billed
  model with no tariff never starts. The screen now states which refusal
  applies instead of one generic sentence.

Proven hermetically (the stateful vendor fake, real PostgreSQL and Redis):
creation, publication, the prompt override, refresh, a drifted agent refused,
and two rehearsals on one created agent.

Measured in production the same day (four rehearsals, two accounts, the real
vendor): the empty agent was created and published once per connector, carried
the person's agent's exact voice settings, and answered every turn; each
session ended on the person's own hang-up. Two defects of the BROWSER
transport surfaced there, both older than this amendment and unreachable
before a rehearsal could open on this vendor, both fixed test first:

- **The voice had no sink.** The transport muted the vendor's own element
  whoever played the voice; a rehearsal's player takes no remote stream, so
  nothing played. It now mutes only where LIA's player takes the voice, like
  the other managed transports.
- **A text LIA sent came back as the person's words.** The vendor echoes a
  typed turn as a final user transcript; a rehearsal opened by the counterpart
  recorded the opening signal as the person's first line. The transport drops
  that echo once; the echo of a late delegated answer in an ordinary Live
  session travels the same wire and is dropped the same way (not measured
  there).

Not heard in a real browser by this work: the two fixes are held by the
transport's unit tests and by the vendor SDK's own source (its output volume
defaults to 1). The owner then heard the voice in production.

A third finding followed the same day, and it is LIA's, not the vendor's. For
seven minutes the vendor's agent did not join its rooms (the session record
says `agent_join_timeout`, no agent joined); its browser SDK gives up after
fifteen seconds (`AGENT_JOIN_TIMEOUT_MS`), and LIA's controller closed every
rehearsal connection the provider ended with « stop » — so each exercise was
FINISHED, in review, before a word was said. A connection the provider closes
now PAUSES the rehearsal (`endTrainingByProvider`): only the person's Stop
finishes it, the attempt stays resumable, and the panel says the connection was
interrupted. A vendor that is slow to send its agent costs a retry, never the
exercise.

A fourth finding, the same afternoon, is LIA's too. The two rehearsal agents
were deleted on the vendor's portal; each connector's record still read
`ready`, the proof read answered 404 on the agent's versions, and the start
died on an unhandled exception — a server error, shown to the person as
« Connection closed ». The record names a resource the VENDOR holds, and three
of its states are now told apart:

- **Gone is rebuilt.** A provider says its empty agent is no longer held
  (`LiveAgentGone`): on Fish Audio a 404 the agent's own entity confirms, on
  ElevenLabs the entity's 404. Nothing of the person's lives there, so another
  is built under a fresh marker, by the same committed creation. A 404 the
  entity does not confirm, and a 404 on the PERSON's agent, are never read as
  « gone ».
- **Changed is still refused**, never written back to empty.
- **A failure is the provider's refusal.** Whatever the provider raises while
  the agent is prepared leaves as `provider_refused`, counted and logged by its
  type, the live work quarantined when the outcome is unknown; the person's own
  unpublished agent says `agent_unpublished`. Nothing is rebuilt on a failure.

The panel now says why a start failed, and the Theatre's status blocks read
the envelope its own doors refuse in (`detail.error_code`): until then a
refused command showed the general sentence, whatever it had been refused for.

Once rebuilt in production, the agent surprised its owner: a second agent on
their workspace, holding the rehearsal, with nothing saying whose it was. It
now carries a description in the person's language (creation, and one write on
an agent built before), the vendor's own field for it; the person's agent is
never described by LIA.

Left as it is, and stated: a creation whose outcome is UNKNOWN keeps its
`creating` marker, which refuses every later start on that connector until the
marker is cleared by hand. Reading the workspace for the agent the marker names
would settle it without a guess; it is proposed, not built.

## Amendment 2026-11-22 — completing a private rehearsal after a refused final meter

The owner approved closing a private Live rehearsal with its last accepted
personal-key usage when the final observation is definitively refused. This
applies to Theatre and Language Quarter across providers. HTTP 422 must carry
the training command's usage refusal or validation errors confined to the
request's `usage` field. The browser reads the status first because vendor-bill
processing can fail after the close has committed. A closed status releases
the owner. Otherwise the browser sends one further close with the same
command ID, generation, action and provider conversation ID, omitting the meter.
If that answer is lost, recovery keeps the amended payload. The trade-off is
the possible loss of the last interval of indicative usage on the person's
own key. [Private Live accounting](../technical/THEATRE.md)

## References

[LIVE_MODE.md](../technical/LIVE_MODE.md) · [TELEPHONY.md](../technical/TELEPHONY.md) ·
ADR-184 · ADR-221 · ADR-263 · ADR-280 · ADR-284 · ADR-290 · ADR-299 · ADR-300 ·
ADR-301 · ADR-304 · ADR-317 · ADR-373
