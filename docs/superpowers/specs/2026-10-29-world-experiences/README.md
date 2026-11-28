# LIA World experiences — cross-cutting reference dossier

**Reading update — 2026-11-19.** The Focus
[implementation ledger](../../plans/2026-11-16-world-focus-lounge-progress.md)
and Theatre [implementation ledger](../../plans/2026-11-17-world-theatre-progress.md)
record implemented flows and the scope of their actual qualification. Theatre's
legacy framing remains available in its [design](02-theatre-design.md),
[source refresh](02-theatre-source-refresh.md), [technical contracts](02-theatre-contracts.md),
[qualification matrix](02-theatre-qualification.md), [critical review](02-theatre-critical-review.md)
and [ordered plan](../../plans/2026-11-17-world-theatre.md). The
[complete owner request](02-theatre-owner-request.md) preserves the Focus lessons.
The staged Theatre code implements private written and native Live practice, with
bounded evidence and open G2/G3 qualification work. The [shared training contract](training-contract.md)
and [Language source handoff](03-language-handoff.md) cover reuse and later retention
and provider decisions.

Language has detailed [product and workspace design](03-language-design.md),
[quarter implantation](03-language-world.md), [contracts](03-language-contracts.md),
[qualification](03-language-qualification.md) and an [ordered plan](../../plans/2026-11-19-world-language-quarter.md).
This workstream remains at framing, with G4 open.

**Shared framing and D01–D11 accepted on 2026-11-03.** See also the
[Focus design review](01-focus-critical-review.md), dated 2026-11-16.

**Original assessment date: 2026-10-29.** Repository evidence was the local working tree on
`main`, starting at `b32961fc98b7dbed89b372a8a92c2b3e889a963d`, including
pre-existing staged and unstaged changes. This is not a production assessment.

## Mandate and reading order

The owner selected four outcomes: accompanied concentration, rehearsal of difficult
conversations in writing and Live, language immersion in writing and Live, and
base camps for real projects. The owner also required reuse of LIA's existing
accounting, limits, registers, authority, memory and architecture contracts.

The owner accepted the recommendations on **2026-11-03** and authorized the
documentation update and detailed focus-lounge framing prompt. The accepted
directions do not authorize business implementation. The original source evidence
remains the 2026-10-29 snapshot. Focus now has a
[dated source refresh](01-focus-source-refresh.md); other feature chats must
refresh their affected sources. Neither assessment is production evidence.

Read the dossier in this order:

1. This master plan.
2. [Verified contracts and reuse map](contracts.md).
3. [Shared decisions and owner arbitrations](decisions.md).
4. The four briefs: [focus](01-focus.md), [theatre](02-theatre.md),
   [language](03-language.md), [base camps](04-base-camps.md).
5. [Continuity, qualification and delivery ledger](handoff.md).
6. Launch prompts: [focus](prompts/01-focus.md), [theatre](prompts/02-theatre.md),
   [language](prompts/03-language.md), [base camps](prompts/04-base-camps.md).

For focus implementation review, continue with the
[detailed journeys and technical design](01-focus-design.md),
[current-source reuse/drift matrix](01-focus-source-refresh.md), and
[ordered implementation/validation plan](../../plans/2026-11-16-world-focus-lounge.md).
The [critical review](01-focus-critical-review.md) records the identified gaps,
their corrections, current source evidence and added acceptance oracles.
The accepted D decisions and FOC identifiers are unchanged. P1–P9 are detailed
recommendations, and candidate limits still need measurement. G1 is not passed.

New documentation is in English under the repository convention. Product copy
must use the existing localization system; discussion with the owner may remain
in French.

## Product thesis

World earns its place when the spatial and social setting changes what a person
can accomplish: beginning work together, practising in a believable situation,
revisiting a learning route, or seeing the next useful step of a real project.
Walking to another chat box is not an acceptance criterion.

| Experience | Useful loop | Concrete outcome | Spatial or social contribution |
|---|---|---|---|
| Focus | Choose one intention → work for a bounded interval → reflect | A completed work interval and an explicit next step | Voluntary co-presence and a shared rhythm, with private work |
| Theatre | Set a situation → rehearse → inspect feedback → retry a passage | A better opening, boundary or response for a real conversation | A staged situation and a clear separation between acting and coaching |
| Language | Enter a practical scene → communicate → receive selective feedback → revisit | Successful communication of an intention and reusable practice targets | A distinct quarter cues practical goals, with private practice inside the native workspace |
| Base camps | Define an outcome → choose work → produce evidence → review | Real progress supported by native tickets and results | A persistent place to resume a project and launch a focus interval |

These benefits are hypotheses to validate. No retention, learning or productivity
gain is claimed as measured.

## Accepted delivery order and actual dependencies

**Accepted sequence: focus → theatre (written and Live) → language (written
and Live) → base camps.** Begin each with a thin, useful end-to-end slice.

- Focus exercises entry, session lifetime, privacy, bounded optional coaching and
  accounting with a useful deterministic core.
- Theatre establishes isolated rehearsal, scenario state, feedback and the
  training-specific Live lifecycle. Written rehearsal comes first inside this
  workstream, followed by true Live before claiming its selected scope complete.
- Language extends the implemented rehearsal lifecycle with its own pedagogy
  and proves the shared contracts and qualified target-language Live cells.
- Base camps can then link these activities to durable outcomes. However, their
  hard dependencies are native Workboard contracts and the optional focus link,
  **not completion of both training experiences**.

```mermaid
flowchart LR
  G0["Shared contract decisions"] --> F["Focus"]
  G0 --> S["Isolated rehearsal contracts"]
  S --> T["Theatre: written then Live"]
  T --> L["Language: written and Live"]
  G0 --> C["Base camps"]
  W["Existing Workboard authority"] --> C
  F -. "Optional focus launch and result link" .-> C
  T -. "Optional rehearsal link" .-> C
  L -. "Optional learning link" .-> C
```

The theatre-to-language edge is the recommended reuse sequence, not a reason to
make the theatre feature switch a runtime prerequisite for language. A shared
training implementation must remain independently available to each feature.

## Accepted architecture direction — detailed design still required

Distinguish three lifetimes:

- **Activity entry:** a World place opens an authorized private native interface.
- **Bounded session:** one focus interval or rehearsal, with its owner,
  participants where applicable, revision, termination and paid attempts.
- **Durable project:** an outcome and references to native work; it outlives visits,
  connections and individual sessions.

World keeps scene, movement and presence authority. Domain services own business
state. PostgreSQL is the proposed authority for durable session receipts, saved
learning and project data; Redis remains appropriate for expiring coordination,
presence and leases. Do not place every project's state in the shared World CAS
document or confuse the existing visual `ExperiencePreferences` with training.

Reuse concrete lifecycle contracts first. Do not begin with a generic game engine,
an agent-per-avatar framework or a new workflow platform. A small shared training
boundary is justified by theatre and language; focus and projects need not inherit
a universal session class. The feature chats must choose actual modules after
checking import boundaries and the current implementation.

## Delivery gates

| Gate | Deliverable and exit evidence | Workstream |
|---|---|---|
| G0 — framing | D01–D11 accepted on 2026-11-03 in [decisions](decisions.md); each feature chat still refreshes source contracts and identifies detailed unknowns | This dossier, then each affected chat |
| G1 — focus | Deterministic interval works without an LLM; optional private coaching passes accounting, concurrency and privacy acceptance | Focus |
| G2 — written rehearsal | Isolated scenario, explicit attempts, feedback and zero automatic personal learning; roleplay cannot execute real actions | Theatre |
| G3 — Live rehearsal | Provider-by-provider evidence for isolated startup, transcript handling, standby, failure and closing; personal-key/platform cost split proven | Theatre |
| G4 — learning | Same training contracts support language goals and selective correction in both modes | Language |
| G5 — project continuity | Native ticket authority and actual results remain authoritative; focus links and account lifecycle proven | Base camps |

A gate is not passed by documentation, unit tests alone, or a checkbox in a chat.
See [qualification](handoff.md#qualification-contract).

## Operating the four future chats

Keep this dossier as the common reference. Each workstream gets its own chat,
scope, acceptance IDs and recorded decisions. A chat reads current code and
refreshes the dossier before implementation. It must not assume access to another
chat's history.

The accepted order is sequential implementation, with independent product
refinement allowed earlier. If development later overlaps, each chat must
coordinate ownership of shared files and dependency versions. The first consumer
of a proposed abstraction supplies its concrete proof before the next extends it.

No business code, model calls, runtime mutations, commit, push or deployment is
part of this framing delivery.
