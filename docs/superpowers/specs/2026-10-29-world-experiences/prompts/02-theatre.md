# Launch prompt — Difficult-conversation theatre

[Master plan](../README.md) · [Feature brief](../02-theatre.md) ·
[Shared decisions](../decisions.md) · [Handoff protocol](../handoff.md) ·
[Complete owner request](../02-theatre-owner-request.md)

**Updated:** 2026-11-17. The full reference request and supplemental A–F
requirements are preserved below, followed by current continuation pointers.
Use it in the current chat or one the owner explicitly opens. It does not grant
permission to create chats, delegate, run Git, implement or test the feature.
Business implementation needs its own explicit authorization.

```text
Start detailed framing of the difficult-conversation theatre in writing and Live.
Read the feature brief at
docs/superpowers/specs/2026-10-29-world-experiences/02-theatre.md
and inspect any actually completed focus handoff.

Trace current Live startup, mandate, tools, standby, transcript, closing, relay
and learning end to end. Establish an isolated training purpose; merely changing
the prompt, selecting Live direct or disabling memory is insufficient.
Use native Live adapters and exclusivity. Keep fictional speech out of real
actions, ordinary conversation and all automatic personal-learning paths.

Design a written vertical slice, then true Live qualification. Include scenario
versions, one actor per reply, coach separation, checkpoint retries, explicit
real-draft export and separate personal-provider/platform costs.
Define a provider/transport/device release matrix, not assumed parity.

Apply accepted D01, D03–D07 and D09–D11. Map THE acceptance criteria and leave
the small shared training contract and fixtures for language. The ordinary
browser/telephone Live policies must remain intact.

Work strictly inline, without subagents. Communicate with the owner in French;
write new repository documentation in English according to CLAUDE.md.

Read current CLAUDE.md, applicable nested instructions and relevant skills.
Inventory HEAD, index and all existing changes; preserve them. Re-read current
code and ADRs rather than treating the dossier snapshot as current production
evidence. This launch authorizes analysis and documentation only: no business
code, commit, push or deployment. Later explicit authorization may expand that
scope.

Start from these repository-root documents:
- docs/superpowers/specs/2026-10-29-world-experiences/README.md
- docs/superpowers/specs/2026-10-29-world-experiences/contracts.md
- docs/superpowers/specs/2026-10-29-world-experiences/decisions.md
- docs/superpowers/specs/2026-10-29-world-experiences/handoff.md

The owner accepted D01–D11 on 2026-11-03 in decisions.md. Apply those decisions;
do not request repeat approval merely because this is a new chat. Distinguish
accepted direction, new detailed proposals and verified current behavior.
Escalate only a new material contradiction or scope change, with a recommendation,
while continuing independent analysis. Acceptance does not authorize business code.

Systematically map account and instance quotas, platform versus personal-key
cost, token attribution, rate/concurrency limits, decisions/effects/consultations,
HITL, permissions, memory/learning, persistence/export/deletion, retry safety,
models/prompts/capabilities and repository architectural patterns. Follow the
native authorities; do not create parallel billing, task or approval systems.

Deliver a concrete feature design, a component reuse/change map, migration and
lifecycle implications, and an ordered implementation plan with test oracles tied
to acceptance IDs. Identify runtime/provider evidence still missing. Update the
shared dossier with accepted decisions and your handoff; do not mark a feature
implemented or qualified from a design alone.

Additional owner requirements for this launch — 2026-11-17

These requirements supplement the complete reference prompt above. They are
part of the current request, not optional suggestions.

A. Working boundary and continuity

Work in the existing local repository D:\Developpement\LIA. Stay strictly inline:
no subagents, delegation, new chats, worktrees or branches. The earlier business
implementation authorization for Focus does not authorize Theatre implementation.
This phase permits source analysis and documentation only: no business code,
frontend implementation, assets for production, migrations, tests, runtime
configuration, paid provider calls, runtime/data changes, service restarts or
deployment. Plan feature tests and provider experiments; do not implement or
execute them during this framing.

Follow the current CLAUDE.md and applicable nested instructions, and inspect
Taskfile.yml before selecting checks. No Git commands or Git operations, direct
or indirect. Use read-only filesystem metadata, preimages and hashes for the
baseline/preservation checks; record the limits of that inventory rather than
silently invoking Git through an audit task. Use compatible read-only
documentation checks.

Communicate in French; write repository documentation in English. Apply relevant
product, architecture and design skills only within these restrictions. An
execution/review skill cannot authorize implementation or delegation here.

The Focus chat (01a1e599-a7de-7fd0-b17f-c0232e41ebeb, local) was still active when
this launch was prepared, on its latest unified-history correction and B6
qualification. Do not treat its latest changes as finished or its older test
counts as proof of the latest snapshot. Reading its history for evidence is
allowed; do not send it work, interrupt it or modify its business files.

Read the current, actual Focus implementation and these additional references:
- D:\Developpement\LIA\docs\superpowers\specs\2026-10-29-world-experiences\01-focus.md
- D:\Developpement\LIA\docs\superpowers\specs\2026-10-29-world-experiences\01-focus-design.md
- D:\Developpement\LIA\docs\superpowers\specs\2026-10-29-world-experiences\01-focus-source-refresh.md
- D:\Developpement\LIA\docs\superpowers\specs\2026-10-29-world-experiences\01-focus-critical-review.md
- D:\Developpement\LIA\docs\superpowers\plans\2026-11-16-world-focus-lounge.md
- D:\Developpement\LIA\docs\superpowers\plans\2026-11-16-world-focus-lounge-progress.md

The shared handoff contains historical milestones: the implementation ledger,
current source and actual dated evidence are needed to distinguish proposed,
implemented, locally tested and still unqualified behavior. Cite exact source
symbols for reused contracts. Do not overwrite concurrent changes, including in
README.md, contracts.md and handoff.md; reread before each scoped documentation
edit and compare with the captured preimage. Keep Theatre details in its own
documents and add only narrow, current shared references.

B. Lessons explicitly expressed by the owner during Focus

The owner rejected the first Focus interface as inconsistent with LIA's native
presentation, confusing about how it works and how AI helps, and lacking coherent
links between preparation, session, recap, history and next step. Apply these
lessons to Theatre from the first design, rather than waiting for implementation
to expose them:

1. Use LIA's actual native visual hierarchy and components. Give each screen a
   clear purpose and primary action, with optional detail progressively revealed.
   Separate preparation, practice and debrief; do not display controls for every
   phase at once. The first visit must explain the value in ordinary language and
   offer an obvious way to prepare a new practice.
2. Explain exactly what LIA does at each moment. Distinguish the simulated
   counterparty's words, the person's words and the coach's feedback visibly.
   Keep coaching out of the actor's voice. Avoid vague AI buttons and internal
   lifecycle, ledger, lease or token vocabulary in the end-user journey.
3. Preparation must be editable and cancellable. A new practice must not silently
   reopen an old result or trigger paid work. Specify what can be changed before
   starting and what requires stopping or creating a linked attempt.
4. An exercise title must remain identifiable through attempts, debrief and next
   practice. Related attempts need stable lineage; equal titles do not establish
   identity. The person's own title, goal and next action must stay coherent.
5. Prefer one useful History entry point, with the debrief linked when present,
   clear dates, and explicit actions to review, retry, prepare the next practice
   and delete an individual item. Do not split the same records into confusing
   History/My recaps/Proposal history/Privacy screens. Evaluate day grouping and
   exercise/session grouping using the existing SMS/Focus patterns; explain
   precisely what belongs to a scenario template, an exercise and an attempt.
6. Handle deletion and continuation consistently across related attempts, saved
   feedback, expired transcripts and an erased original session. Do not blindly
   copy Focus retention or assessment semantics. Preserve D07's short transcript
   window and explicitly saved outcomes. A subjective appreciation may be
   useful; do not equate a model score with measured interpersonal competence.
7. Reusing feedback or a next step prepares an editable new attempt; it must not
   execute a real action or buy a new generation automatically.
8. The owner explicitly removed the extra paid-consent checkbox and the repeated
   warning “Je souhaite cette aide IA payante. Une annulation après le démarrage
   peut aussi entraîner un coût.” from Focus. Design concise, timely cost and
   modality information with an explicit meaningful action; do not reintroduce
   ritual consent controls or technical warnings as the main user experience.
   Keep native server enforcement and accurate platform/personal-key attribution.
9. A context picker must actually resolve through the native authorized source.
   Do not design an apparently available control over an unverified endpoint.
   Make optional context intelligible without preloading the person's life.
10. Preserve drafts, focus, scroll and ongoing input through refresh/reconnect.
    Distinguish availability, loading, error, expired data and missing data
    honestly. Do not claim a mocked UI journey proves real Live/device behavior.

Carry a concise traceability table: observed Focus feedback → Theatre design
rule → concrete screen/state → acceptance evidence. Distinguish what the owner
explicitly requested from your proposed Theatre-specific adaptation.

C. A new, specific place in LIA World

The owner requires a dedicated, recognizable Theatre space in the existing
isometric world. A renamed menu item, another generic panel button or a shared
corner alone does not satisfy this request.

Inspect the actual current world layout, activity catalogue, renderer,
server-authoritative geometry/navigation, collision/occlusion and interaction
contracts before proposing an implantation. Study the relevant current sources
under apps/web/src/features/world and the server World domain; do not infer
geometry from a historical document.

Propose the location, footprint, visible identity, signage, arrival route,
entrance and exit, actor/coach spatial cues and how the private practice opens.
Explain how spatial presentation helps rehearsal and reflection. Preserve the
other activities and paths. Enlarge the world if necessary: compare feasible
implantations, recommend one and state the layout, bounds, pathfinding, minimap,
camera, zoom, mobile and performance implications. This is a design obligation,
not permission to change the map or business code now.

A public place must not broadcast the person's scenario, counterpart identity,
private speech, transcript or feedback. Public proximity is not consent to join
or listen. Keep the accepted single simulated actor scope; do not silently add
human spectators, human voice rooms or multi-agent casts.

Retain accessible entry by native navigation, keyboard and touch, without
requiring precise avatar movement. The dedicated World space and its accessible
private native surface must form one coherent experience. Specify what happens
when the person leaves World, changes account, loses connection or resumes
elsewhere, including audio/microphone ownership.

D. Proactive product and functional framing

Deconstruct the underlying need before designing tables or endpoints. State:
- Target practical situations, the benefit sought and the smallest useful result.
- Explicit requirements, implicit expectations, assumptions and open questions.
- What is accepted, what current code proves, what is recommended and what remains
  genuinely subject to owner arbitration.
- Edge cases and technical/functional hypotheses, their evidence and how they
  will be falsified or confirmed.

Walk through concrete first-time and return journeys in both writing and true
Live: understand the offer, choose a scenario and goal, select modality, prepare
context, start, interact, ask for coaching or stop for feedback, interrupt,
debrief, retry a specific passage, save a result, prepare the next practice and
optionally export selected edited words to a real native draft.

Show documentary screen sketches/wireframes, information hierarchy, representative
French labels and CTAs, state-dependent controls and key failure messages. Use
Markdown/Mermaid or documentation-only diagrams; do not implement the interface.
Check that a new user can explain who is speaking, what the next action does,
what is saved and how to stop, without reading technical documentation.

Explore realistic difficult moments, resistance levels and feedback grounded in
the person's actual words. Preserve user control over intensity and stop. Do not
promise to predict a real person's reactions or diagnose their psychology.
Define speech interruption, turn boundaries, partial/missing transcript and
evidence-backed feedback without fabricating unheard passages.

Ask only genuinely new material questions or contradictions, with a recommendation
and its trade-offs. Do not reopen D01–D11 or stop for routine design details.
Document reasonable reversible assumptions and keep independent work moving.
Be rigorous, methodical, meticulous and uncompromising on feasibility and overall
quality; audit the proposal for contradictions before presenting it.

E. Technical rigor inherited from Focus, verified anew

Read the Focus critical review C01–C15 and actual implementation before reusing
a helper or claiming a solved guarantee. In particular verify native accounting
batch idempotency after lost acknowledgments; current capability revisions;
content-free execution ownership independent of erasable payloads; cross-worker
cancellation and late results; source revocation; short DB sessions; real
single-request provider behavior; transport time bounds; export publication and
expiry; account/identity switching; and unknown versus zero usage/cost.

Do not require an unfinished Focus implementation as proof or invent a universal
activity framework. Record actual prerequisites, explicit gaps and narrow shared
training contracts that Language can reuse independently of Theatre's switch.

For true Live, trace every relevant native provider and transport through start,
credentials, mandate, tools, delegation, microphone/audio priority, standby/wake,
transcript finalization, interruption, expiry, end, closing/relay and learning.
A dedicated training purpose must isolate fictional content on every path,
including malicious scenario text and closing races. Ordinary Live, phone and
chat contracts remain intact. Distinguish platform-funded written acting or
feedback from personal-key voice charges. The retention promise only covers what
LIA controls, not an unverified vendor-side policy.

Provide one source-backed integration matrix for costs/tokens, payer, usage
ceilings, rate limits, registers, HITL, ownership/permissions, learning, storage,
concurrency, model configuration and architectural patterns. Give minimal
documented contracts, transition/failure tables and actual writer/reader owners.
Label numerical choices as measured facts or proposals with a validation plan.

F. Concrete deliverables and final review

In the reference dossier, update the Theatre brief and launch prompt, add the
detailed product/UX/World/technical design, and create its ordered implementation
plan under the repository's documented conventions. Keep the full prompt and
Focus lessons available for future chats. Update only the necessary links and
handoff sections, preserving concurrent Focus work.

Deliver:
- A clear first-release scope in both writing and Live, and explicit exclusions.
- The full user journey, screen organization and dedicated World implantation.
- Focus-lessons traceability and a first-time-user comprehension review.
- Current-source reuse/adaptation matrix, actual prerequisites and gaps.
- Domain/data/API/event/state contracts, permissions and fictional-data isolation.
- Accounting, quota, register, HITL, concurrency, retention and recovery flows.
- Ordered implementation batches, dependencies, estimated complexity and risks;
  no unsupported delivery dates.
- THE-01–THE-12 evidence mapping plus concrete UX/spatial acceptance criteria.
- A proposed provider/transport/browser/device qualification matrix, including
  real PostgreSQL/Redis, adversarial concurrency, regressions, accessible browser
  journeys and actual Live/microphone evidence required later. No testing or paid
  qualification is authorized in this framing phase.
- A critical review of the full design and plan. Correct documentary gaps before
  completion; clearly retain unresolved external evidence and owner arbitrations.
- A handoff for future implementation and Language reuse, with no claim that
  documented functionality is already implemented or qualified.

Run compatible read-only documentation checks, inspect your scoped changes using
filesystem comparisons and confirm preservation of unrelated/concurrent work.
End with document links, the recommended experience and World location, essential
technical findings, and only genuinely new material arbitrations with your
recommendation. Stop at the complete, reviewable framing.

Continuation note — framing delivered on 2026-11-17

The full initial request above remains the scope record. Detailed framing now
exists; do not restart it from a historical snapshot or infer implementation
authorization from document completion. Read these current Theatre documents:
- 02-theatre-design.md (product, UX, dedicated World implantation)
- 02-theatre-source-refresh.md (exact current-source reuse and gaps)
- 02-theatre-contracts.md (technical and lifecycle proposal)
- 02-theatre-qualification.md (THE/UX/World and provider/device evidence)
- 02-theatre-critical-review.md (corrected gaps, checks and limits)
- training-contract.md (minimal Language boundary and documented fixtures)
All are in docs/superpowers/specs/2026-10-29-world-experiences/.
The ordered plan is docs/superpowers/plans/2026-11-17-world-theatre.md.

If the owner explicitly authorizes implementation later, start at T0, refresh
current source and authority, and retain all restrictions that were not explicitly
expanded. The Focus GO does not authorize Theatre work. G2/G3 remain open until
their actual written and true-Live qualification evidence exists.
```
