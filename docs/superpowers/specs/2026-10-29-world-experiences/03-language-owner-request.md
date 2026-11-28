# Language immersion quarter — Owner request of 19 November 2026

[Brief](03-language.md) · [Launch prompt](prompts/03-language.md) ·
[Source and qualification handoff](03-language-handoff.md).

The complete original request and its supplement are preserved below. References to
the index, runtime evidence and active work describe the owner's starting context.
Refresh them from source for a later session. The dated handoff records the comparison
made during this framing.

~~~~text
Cadre le quartier d’immersion linguistique de LIA, en écrit et en Live. Je veux un petit quartier à part dans le monde isométrique et la même qualité de fonctionnement, de lisibilité et de rendu que pour le salon de concentration et le Théâtre. Prends leurs réalisations dans le code staged comme point de comparaison pour l’application et pour le monde. Travaille strictement inline, sans sous-agent. Livre ici le cadrage et ses documents, avant toute implémentation.

Start detailed framing of the language immersion quarter in writing and Live.
Read the feature brief at
docs/superpowers/specs/2026-10-29-world-experiences/03-language.md
and the theatre handoff. Confirm whether its training foundation is actually
implemented and qualified; a planned dependency is not a delivered one.

Reuse the shared isolated rehearsal lifecycle and Live contracts; do not copy
them into a second session engine. Add communicative goals, target versus
explanation/UI language, difficulty, selective correction and explicitly saved
pedagogical progress. Keep reminders and practice scheduling deterministic unless
the user explicitly asks for paid assistance.

Do not infer pronunciation from text or advertise certified proficiency.
Build a corpus with valid paraphrases, ambiguity and missing input; identify the
supported language/provider subset to qualify. Fictional practice must not become
personal biography or real actions.

Apply accepted D01, D03–D07 and D09–D11. Map LNG acceptance criteria, verify
independent feature availability, cost ownership and retention, then leave an
accurate shared-contract and qualification handoff.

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

Owner requirements and current-source handoff — 2026-11-19

The complete reference prompt above remains the starting brief. Apply this
supplement as its current clarification wherever older wording is stale.

1. Scope, working method and preservation

Start detailed framing in the existing local repository D:\Developpement\LIA,
strictly inline, without subagents, delegation, another chat, a worktree or a
branch. Communicate with me in French. Follow current CLAUDE.md, nested
instructions, Taskfile.yml, relevant architecture decisions and relevant skills
within these restrictions. Write new repository documentation in English.

This request authorizes analysis and documentation only. Do not implement
business code, UI components, migrations, tests, production assets or runtime
configuration. Do not run feature/runtime tests, paid model/provider experiments,
migrations, service changes, commits, pushes or deployment. Earlier Focus/Theatre
implementation authorizations are not Language implementation authorization.

The owner explicitly added: “regarde dans le code staged ce qui a été fait sur
les 2 précédents chantier (concentration et théatre) dans l'application et le
monde d LIA”. Inspect the actual Git index, not only the working files, historical
designs or progress reports. Read-only Git commands needed for this inspection
and staged/working-tree comparison are authorized; no Git mutation is authorized.
Do not stage, unstage, reset, stash, checkout, switch, clean, commit, push or change
worktrees/branches. Capture the initial staged/unstaged scope and fingerprints.
Preserve every concurrent change. Reread shared documents before narrow edits
and never overwrite another chat's work.

Proceed proactively: deconstruct the need, expose implicit expectations,
anticipate ambiguities and edge cases, and state functional/technical hypotheses
with their evidence and validation plan. Remain rigorous, methodical and critical
about feasibility, consistency and overall quality. Resolve routine reversible
design details with a recommendation; ask only genuinely new material questions
or contradictions while continuing independent work. D01–D11 were accepted;
do not request repeat approval merely because this is a new chat.

2. Read the actual Focus and Theatre delivery before designing

In addition to the root dossier, read:
- docs/superpowers/specs/2026-10-29-world-experiences/01-focus-design.md
- docs/superpowers/specs/2026-10-29-world-experiences/01-focus-critical-review.md
- docs/superpowers/plans/2026-11-16-world-focus-lounge-progress.md
- docs/superpowers/specs/2026-10-29-world-experiences/02-theatre-design.md
- docs/superpowers/specs/2026-10-29-world-experiences/02-theatre-contracts.md
- docs/superpowers/specs/2026-10-29-world-experiences/02-theatre-source-refresh.md
- docs/superpowers/specs/2026-10-29-world-experiences/02-theatre-critical-review.md
- docs/superpowers/specs/2026-10-29-world-experiences/02-theatre-qualification.md
- docs/superpowers/specs/2026-10-29-world-experiences/training-contract.md
- docs/superpowers/plans/2026-11-17-world-theatre-progress.md
- docs/superpowers/plans/2026-11-17-focus-theatre-ui.md
- docs/technical/FOCUS.md
- docs/technical/THEATRE.md
- docs/technical/LIVE_MODE.md
- docs/technical/WORLD_PROTOTYPE.md
- docs/architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md,
  including the owner's 2026-11-18 amendment, plus the actual relevant training/
  Live ADRs found through the current index.

The current chat inspected selected staged sources on 2026-11-19. These are
source observations, not a full code review, deployment or runtime qualification:

- apps/web/src/components/focus/FocusWorkspace.tsx and
  apps/web/src/components/theatre/TheatreWorkspace.tsx use native headers,
  account-keyed private workspaces, a current activity tab and a single History.
  Their dashboard routes and WorldWorkspacePanel use the same workspaces.
  Preparation stays mounted across History visits; a new seed has a new form
  identity. Latest source opens a blank editable preparation when there is no
  selected/ongoing activity; do not revive an older empty-screen design.
- Focus supplies deterministic individual timing, shared-session controls,
  private notes/recap, explicit coaching and history/next-step workflows.
  Theatre supplies a private written/Live rehearsal with actor/coach distinction,
  preparation, documents, optional research, checkpoints, retained selections,
  mail handoff, separate platform and personal Live usage. Inspect actual flows;
  their presence does not prove every failure path or provider/device is qualified.
- apps/api/src/domains/training/ now contains the shared execution/lifecycle
  boundary. core/training.py declares ONLY TrainingFeature.THEATRE.
  training/features.py registers only its TrainingPolicy. Preparation.scenario,
  resistance, the feedback schema and frontend types still carry Theatre choices.
  The Language feature is not installed. Adding an enum/registry row alone is
  not a complete integration: identify concrete schema, validation, routing,
  model-slot, evidence, feedback and frontend seams that must change. Preserve
  Theatre compatibility and avoid a second session/Live/accounting engine.
- Staged features.TrainingPolicy, authority/commands/executions/runner, evidence,
  checkpoints/lineage, saved, retention, export, live_*, and native usage batches
  are candidate reusable authorities. Read their actual writer/reader paths
  before claiming any guarantee.
- The native provider registry now includes Gemini, OpenAI, ElevenLabs AND
  Fish Audio. training/live_offers.py derives admission from declared provider
  capabilities and isolated-agent support, not a provider-name allowlist.
  Its field named “qualified” is not proof of physical-device or pedagogy testing.
  Old matrices listing only three providers are historical. Reconcile the current
  offer, later owner decisions and actual proof for every applicable wire.
- training/live_usage_models.py stores cumulative personal-key observations per
  connection/repetition independently of platform accounting. Retained indicative
  usage may survive navigation/reload; unknown values remain unknown. Do not
  restore the old visit-only assumption or charge these observations to platform
  ledgers/quotas.
- The staged Theatre exchange_language currently uses the canonical language
  type, while actor language differs from coach language. Agent-bound voice
  recognition/accent can still follow the user's provider-agent settings.
  Inspect those actual limits: setting a language in a prompt alone is not proof
  of multilingual Live support or audio assessment.
- Staged definition.ts currently authors a 98×84 campus (version 22), with a
  separate Theatre pavilion through theatre-pavilion.ts. The global pavilion is
  east of the house (zone x=78,y=35,width=16,height=14), with a stage, seats,
  signs, reflection points and connecting ground paths. Focus is an authored
  lounge sofa activity in house-furniture.ts. activity-catalogue.ts, activity-entry.ts
  and WorldWorkspacePanel.tsx provide typed activity entry and the native panel.
  The server's assets/campus-v1.json contains these activities and geometry.
  Re-read all values; do not copy them into a new design as immutable constraints.
- The inspected staged/working-tree comparison also found unstaged Focus changes
  in models.py, repository.py, service.py, FocusHistory.tsx, FocusSaved.tsx and
  FocusWorkspace.tsx. Refresh the comparison, explain which snapshot each
  observation uses and preserve both scopes. Runtime reads working files, not
  the Git index.

There is substantial unrelated staged work (World visual/garden/game updates,
SMS, voice/providers, models and other domains). Never attribute all staged
changes to Focus/Theatre or modify them opportunistically. Use staged source and
working-tree comparisons, not a diff-stat, to identify relevant ownership.

3. Reconcile later owner decisions with the initial dossier

A material drift was verified in staged code and the ADR-392 amendment:
- The 2026-11-18 retention rule makes Focus and Theatre kept until owner deletion
  by default: FOCUS_RESUME_SECONDS and TRAINING_RETENTION_SECONDS are now 0,
  using core/retention.KEPT_UNTIL_DELETED. Positive deployment retention settings
  still enforce their shorter promise. Migration a3c7e5f91b24 covers this change.
- domains/shared/private_sessions.py lets LIA's own context know limited activity
  summaries: titles, dates, counts and durations over a bounded week, through
  typed registered readers. This does not expose fictional dialogue, reviews,
  documents or private notes. Title exposure differs by surface; inspect readers,
  consultation provenance, push rules and portrait exclusions.

The original D07 24-hour default and older statements of total contextual
invisibility are therefore not an accurate description of current Focus/Theatre.
Read the later owner's recorded decisions and their exact scope. Preserve them
for existing features. Explain whether/how Language should inherit current
native retention and permitted activity-summary policy. Recommend a consistent
Language rule with clear user deletion and source boundaries, and identify any
genuinely new Language-specific arbitration. Do not silently reimpose the old
24-hour default, widen biography learning or extend summary visibility beyond
the verified authority. No raw audio persistence is implied by kept transcripts.

4. A genuinely dedicated small quarter in LIA World

The owner explicitly requires a NEW DEDICATED SPACE: “un nouvel espace dédié
dans le monde de LIA (petit quartier à part)”.

Design a compact, visually identifiable neighbourhood distinct from the house,
Focus lounge and Theatre. It must remain connected and understandable within
the existing world. A renamed menu, reused theatre corner or generic panel button
alone does not meet this requirement.

Study the current staged AND working World definition, house/garden layout,
Theatre pavilion, authored props/grounds/zones, renderer, sorting/occlusion,
interaction and arrival contracts, server-authoritative navigation/collisions,
catalogue generation, minimap, camera, zoom, accessibility and performance.
The recent garden/World changes are real neighbouring constraints.

Compare feasible placements and recommend one small footprint, access path and
visual identity. Enlarge bounds if justified, documenting all implications and
how existing routes, positions, activities and server/client authority remain
coherent. This is design only: do not edit geometry, assets or generated catalogues.

Consider a tiny square/street with a few practical places, for example a café,
shop or travel desk, as design candidates. Each place must map to a useful
communicative goal. Recommend a bounded coherent first set from the user's needs,
rather than decorative storefronts without function. Do not silently add
autonomous NPC crowds, multi-actor orchestration, shops that buy real goods,
human voice rooms, public classes or peer matching.

Explain:
- how a new user finds the quarter and recognizes it at normal zoom;
- visible name/signage, entrance/exit, walkable routes, available places and
  the one clear action each place starts;
- what stays in the scene and what opens in the same private native workspace;
- how target language and level remain understandable without turning the
  neighbourhood into one separate engine or map per language;
- why spatial context improves learning and what the native non-spatial entry
  provides for keyboard/touch accessibility;
- what leaving/re-entering the quarter or World does to active practice, audio,
  acknowledged evidence, private drafts and history.

Public proximity is not permission to hear/read a lesson or inspect learning
records. Private target levels, goals, transcript, corrections and costs must
not leak via avatars, scene events or nearby chat. Preserve native peer consent.
Human practice is deferred unless separately requested.

5. Product and learning design, incorporating Focus/Theatre lessons

Start from practical accomplishment in another language: be understood, understand
the reply, repair a misunderstanding and reuse a useful expression. Distinguish
task success, confidence/usefulness reported by the user, and evidence of learning.
Avoid formal certification, a public ranking or unverifiable proficiency claims.

Define explicit requirements, hidden expectations, assumptions, feasibility
hypotheses and questions. Specify the smallest useful experience and why a user
would return. Treat target language, explanation language and UI language as
distinct. Do not equate six UI locales with all possible learning languages.
Publish only the language/provider/capability subset that can be justified and
qualified; explain scripts, variants and unsupported options.

Provide concrete first-use and returning journeys for written and true Live:
choose a place/task → choose target language, starting difficulty and correction
preference → editable preparation → start → interact/repair/ask for a hint →
pause or stop → concise evidence-based debrief → retry a difficult moment →
save selected practice targets → prepare a new scene or a later revisit.

Use the actual native design system and current Focus/Theatre presentation:
- Clear purpose and primary action per stage; no wall of lifecycle/technical
  controls. Progressive disclosure for optional context and advanced settings.
- One understandable History path linking dates, exercise/attempt identity,
  dialogue and feedback when available, selected retained items, next practice,
  duplication/retry and individual/bulk deletion where native behavior supports it.
- Distinguish an independent duplicate (same editable settings, no inherited
  transcript/checkpoint) from retrying a selected acknowledged passage and from
  preparing the next goal. Do not match identity by equal titles.
- Keep unsent input and private drafts stable across tabs, transparent refresh,
  polling and reconnect; protect account switching and out-of-order responses.
- Visibly separate the learner's words, simulated partner and tutor. Corrections
  must not destroy immersion: propose uninterrupted immersion with later review,
  and opt-in help/coaching at meaningful pauses.
- Explain what each paid AI action helps accomplish in ordinary language.
  Keep costs attributable and visible at meaningful moments; avoid ritual paid
  consent checkboxes, redundant warnings and internal vocabulary in the flow.
- Current Theatre Start/Resume connects Live in one meaningful gesture after
  admission, with no surprise late microphone activation. Inspect useVoiceOnStart
  and the native controller. A provider disconnect pauses, while the person's
  explicit Stop finishes the rehearsal; assess the same semantics for Language.
- Use readable line widths, clear speaker contrast plus non-colour labels,
  responsive container-based layout (World panel as well as dashboard),
  native panels, forms, disclosures, exact history counts, dates/timezones,
  loading/error/unknown states and deterministic focus.

Show documentary screen sketches/wireframes, representative French copy/CTAs
and state-by-state controls. Test the design intellectually with a first-time
user journey: can the person explain what to do, who speaks, how to get help,
what is saved, how to stop and how to return? Identify required user validation
rather than claiming the author's own review proves comprehension.

Develop the linguistic rubric and corpus plan: valid paraphrases, regional
variants where relevant, partial success, ambiguity, code switching, missing/
interrupted input and no usable evidence. Exact reproduction of the model's
sentence is not the success criterion. Hints, translations and reformulations
must state what they cost and why/when they run; no hidden model calls.
Do not infer pronunciation/acoustic fluency from text or unqualified transcripts.
Audio-specific feedback needs adequate actual evidence and later qualification.

Saved pedagogical targets/progress remain explicitly scoped feature data,
not inferred personal biography or psychological profile. Revisit selection,
progress views and due calculations should be deterministic. Native reminders
require the person's explicit opt-in and retain their own permissions/registers;
creating an exercise is not notification consent. Design the minimal useful
learning continuity, not an unsolicited full LMS/course platform.

Repères pour juger le fonctionnement et le rendu du futur quartier

Appuie le dossier sur des comparaisons observables et donne pour chacune le fichier indexé, le comportement à reprendre, son adaptation à l’apprentissage et la manière de la vérifier ultérieurement.

- Dans l’application, FocusJourney et TheatreJourney utilisent le même composant (apps/web/src/components/ui/journey-steps.tsx). Dessine les trois étapes de la séance linguistique dans le tableau de bord et dans le panneau du monde. Montre, avec des libellés concrets, comment distinguer la parole de l’apprenant, la réponse du personnage et une aide du coach. Test de lecture proposé : la personne trouve comment commencer, obtenir un indice et reprendre une expression sans devoir interpréter une notice. Appuie les critères pour les largeurs de lecture, le réagencement, les thèmes et le clavier sur apps/web/e2e/smoke/focus-session-layout.spec.ts et theatre-layout.spec.ts, ainsi que sur le plan d’harmonisation des deux chantiers.
- Dans le monde, consulte aussi apps/web/src/features/world/art/theatre.ts, navigation.ts, scene-interactions.ts et les tests __tests__/theatre-house.test.ts et __tests__/theatre-pavilion.test.ts dans ce même dossier. Ces tests expriment des exigences concrètes du pavillon : passage dans les deux sens, accès aux points d’activité, allée dégagée, murs proches assez bas pour voir l’intérieur. Transpose ces critères à l’échelle d’un quartier ouvert. Fournis un plan d’implantation annoté montrant le raccord au campus, un repère visible au zoom de jeu, le trajet jusqu’à un lieu, l’endroit où l’action est proposée et le retour. Précise les volumes, les lignes de vue, les matériaux, la lumière et le mobilier qui rendent chaque lieu reconnaissable. Explique comment vérifier le rendu aux différentes largeurs et qualités graphiques à partir des mécanismes existants.
- Donne un parcours complet vérifiable. Par exemple, au comptoir d’une gare, une personne demande un changement de billet, clarifie une réponse ambiguë, puis choisit une expression à réutiliser. Montre ce qu’elle voit et fait sur place, ce qui se passe en privé en écrit ou en Live et ce qu’elle retrouvera à la visite suivante. Rattache la démonstration aux critères LNG. Les vérifications à planifier couvrent aussi un mobile, un panneau du monde étroit, une interruption audio et le retour par l’entrée classique. La présence de tests dans l’index est une référence de conception ; indique séparément les preuves d’exécution datées et les validations encore requises.

6. Technical design grounded in current native contracts

Produce one reuse/adaptation matrix with real source symbols, writer/reader
owners, gaps, dependencies and proof obligations for:
- token and cost attribution, owner/run/attempt/connection identity, native
  usage batches, platform versus personal keys and persistent indicative voice
  observations, including unknown/missing versus known zero;
- both account/instance ceilings for platform spend, native quota failures,
  rate limits, operation input/output/duration bounds, concurrent attempt and
  account Live exclusivity, uncertain dispatch and no unsafe paid retry;
- decisions/effects/consultations, actual authorship, source reads, explicit
  user actions and native HITL for any reviewed real-world export;
- per-resource ownership, capabilities/revisions, source permissions/revocation,
  private projections, memory/learning isolation and allowed metadata summaries;
- storage authority, encryption, configured retention, checkpoint lineage,
  independent retained copies, account export/deletion, chat reset, backup/restore,
  late writes and externally retained provider data;
- tabs/devices, state revisions, idempotency, interrupted responses, cross-worker
  cancellation, unknown worker recovery, Redis/DB failure and resource shutdown;
- native model slots, admin configuration, supported capabilities, versioned
  prompts and scenario/rubric content; no hardcoded provider/model shortcut;
- import directions, feature registration/boot completeness and frontend/API/
  World wiring, i18n and observable errors without private content in logs.

Reuse the actual training authority and native Live destination. Isolate
fictional statements and commands from ordinary chat, personal learning and
real tools on written, credential, transcript, standby, closing and callback
paths. Preserve ordinary chat/Live/phone behavior. A prompt or memory toggle
alone is not isolation.

Identify exactly which Theatre-specific schemas and validators must be separated
or extended for Language, with backwards compatibility, rather than copying
Theatre's resistance scale or grading schema. Do not generalize every component
speculatively; keep one authority for shared facts and a justified Language
policy/rubric/content boundary. Language must function with Theatre disabled.

Trace every currently offered native provider/wire and target language through
recognition, speaking language, turn finality, transcript completeness, playback,
interruption, credential generation, isolated-agent settings, reconnect and
closing. Treat platform acting/feedback as separately admitted calls from
personal-key Live. An adapter being present or named “qualified” is not evidence
of language pedagogy, pronunciation validity or device support. Existing Theatre
vendor proofs cover only their actual measured configurations.

7. Deliverables and stopping point

Update 03-language.md and its launch prompt, create the detailed product/UX/
World/technical framing and ordered implementation plan using repository
conventions, and add narrowly scoped links and a Language handoff. Preserve
the complete enriched request in a reference document so future chats retain
the staged-source observations and the dedicated-quarter requirement.
Do not overwrite Focus/Theatre documents or change accepted decisions silently.

Include:
- target jobs, scope, assumptions, exclusions and a coherent useful first release;
- native application journey and a concrete dedicated-small-quarter proposal,
  footprint, connections and placement alternatives with a recommendation;
- Focus/Theatre lessons → Language UX rules → screen/state → acceptance evidence;
- source-backed reuse/change map, implemented-versus-proposed boundaries and
  outstanding prerequisites;
- minimal documented data/API/event/state/permission contracts and failure flows;
- pedagogical rubric, scenario/version strategy, progress/revisit model and
  representative synthetic evaluation cases;
- accounting/registers/retention/learning/cancellation/recovery flows;
- ordered implementation batches, dependencies, complexity and material risks;
- LNG-01–LNG-12 evidence mapping, added clear UX and spatial criteria, and the
  proposed target-language/provider/transport/browser/device qualification matrix;
- planned disposable PostgreSQL/Redis race/replay/export/retention tests,
  shared Theatre regressions, browser/a11y journeys, real Live/microphone and
  human linguistic evaluation required later. Plan these; do not run or write
  feature tests or paid qualification in this phase;
- content-free outcome/pilot measures, with thresholds proposed from a baseline,
  not invented percentages or learning inferred from time/tokens/streaks;
- a complete inline critical review: correct documentary contradictions and
  missing contract links before completion; retain honest external proof limits;
- only genuinely new material arbitrations, with a clear recommendation.

Run suitable read-only documentary checks after inspecting what their tasks
invoke. Do not stage or mutate Git to satisfy an index-dependent documentation
gate. Verify links and the scoped textual changes; confirm starting staged and
unrelated working content was preserved, distinguishing any concurrent edits.

End with the document links, the recommended small-quarter experience and
implantation, what can actually be reused, essential technical limits and any
new owner choice. Stop at this complete, reviewable framing; do not begin
business implementation.
~~~~
