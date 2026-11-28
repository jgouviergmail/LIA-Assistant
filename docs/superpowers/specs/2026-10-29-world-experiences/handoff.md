# Continuity, qualification and delivery ledger

[Master plan](README.md) · [Contract evidence](contracts.md) · [Decisions](decisions.md)

## Snapshot and limits of this assessment

- Date: 2026-10-29; repository: `D:\Developpement\LIA`.
- Branch: `main`; starting HEAD: `b32961fc98b7dbed89b372a8a92c2b3e889a963d`.
- The initial inventory contained 578 tracked paths with changes, six unstaged
  entries and five untracked entries. Some staged paths were also unstaged.
  This is provenance of a local snapshot, not a codebase size or release count.
- `CLAUDE.md`, World, Live, accounting, registers and Workboard include local
  changes. A HEAD link alone would not describe the inspected state.
- Evidence: current source, root instructions, relevant ADRs and existing test
  locations. No production, deployed model configuration or provider account was
  queried; no paid model call, database migration or runtime experiment was run.
- [CLAUDE.md](../../../../CLAUDE.md) is authoritative;
  [AGENTS.md](../../../../AGENTS.md) is generated and was not edited.

The initial documentation preview passed. The final verification record below
is the evidence for this documentation delivery, not qualification of any future
feature.

## One source of continuity

Use this dossier as the entry point for the four chats. Existing code and accepted
ADRs retain authority over current behavior; the dossier describes desired changes
and the decisions accepted on 2026-11-03. Detailed design proposals and runtime
qualification remain distinct from that acceptance. If sources disagree, record
the discrepancy and
refresh the fact rather than silently changing an accepted contract.

Keep stable identifiers:

- F01–F13: dated contract evidence in [contracts](contracts.md), qualified for
  focus by the [2026-11-16 source refresh](01-focus-source-refresh.md).
- D01–D11: owner choices in [decisions](decisions.md).
- FOC, THE, LNG and CMP: feature acceptance criteria in the corresponding briefs.
- G0–G5: delivery gates in the [master plan](README.md).

Do not use another chat's implicit memory as authorization. Record an accepted
choice with date, exact scope and affected documents. If a cross-cutting choice
changes, update its shared record and affected briefs before treating it as the
new implementation target. Create or amend an ADR in a later implementation
phase only when the actual architecture decision is accepted; discover the next
number then.

## Start-of-chat protocol

1. Read current `CLAUDE.md`, applicable nested instructions and relevant skills.
   Work inline unless the owner changes that instruction.
2. Inventory branch/HEAD, index and working-tree changes. Preserve other work;
   do not reset, stage or overwrite it as preparation.
3. Read this dossier and the feature brief. D01–D11 were accepted on 2026-11-03:
   apply them without asking for repeat approval. Distinguish this acceptance from
   any newly proposed details or later explicitly recorded revisions.
4. Re-read the code for affected F contracts, especially anything changed since
   this snapshot. Resolve code/ADR/document differences visibly.
5. Produce a bounded design and implementation plan mapping changed components
   to acceptance IDs, migration/lifecycle changes, test oracles and open blockers.
   Avoid promising unverified vendor/device behavior.
6. Implement only when the owner authorizes business implementation. Authorization
   to analyze or edit these documents does not include commit, push or deployment.

The [four launch prompts](README.md#mandate-and-reading-order) request detailed
analysis and planning first. This remains the owner's authorized scope after
accepting D01–D11 on 2026-11-03. Do not interpret acceptance as permission to
write business code, commit, push or deploy.

## End-of-chat handoff

Update the affected documents and the table below with:

- Scope actually achieved and what remains proposed.
- Accepted decisions, implementation revision/reference and dirty-tree caveats.
- Shared interfaces actually implemented, their owner and compatibility rules.
- Tests run, exact command/exit outcome, environment and evidence artifact.
- Failed or unavailable checks, open assumptions, remaining provider/device gaps.
- Migrations/configuration/operator choices still needed, without exposing secrets.
- The next chat's dependency and any contract it must not recreate.

If no implementation was authorized, mark it “design only.” Never promote a gate
to passed merely because the plan is complete.

| Workstream | Current status | Consumes | Must leave for the next consumer |
|---|---|---|---|
| Shared framing | D01–D11 accepted on 2026-11-03; focus source refresh and detailed proposals documented on 2026-11-16 | Native contracts with a source refresh per feature | Accepted choices kept separate from R01–R12 fact corrections and P1–P9 proposals |
| Focus | Design and B0–B6 corrected by the 2026-11-16 critical review; no implementation or runtime qualification | G0, native World and accounting, explicit native prerequisites in B1/B4a | Next: implementation only on explicit request; prove the corrected contracts and native regressions before reuse |
| Theatre | Not implemented by this dossier | G0; focus conventions where useful | Isolated training lifecycle, Live matrix, feedback and attempt fixtures |
| Language | Not implemented by this dossier | Qualified shared training contracts | Pedagogical extension, supported language evidence, saved-progress lifecycle |
| Base camps | Not implemented by this dossier | Workboard; optional focus integration | Durable outcomes/references, permissions and real-work evidence |

## Cross-cutting acceptance matrix

Apply these checks to every relevant feature rather than assuming another
workstream proved a new code path.

| Contract | Required test oracle |
|---|---|
| Cost ownership | Join known provider usage to the authenticated account, native run and decision; no duplicate row on command replay |
| Personal key | Live vendor expenditure is separate from platform calls and absent from platform-quota sums |
| Quotas | Account blocked, instance blocked, per-account flag off with instance blocked, unknown owner, and each native error policy |
| Rates and concurrency | Duplicate client command, two tabs, two accounts, active Live conflict, session expiry and stale revision |
| Retry safety | Failure before send versus after possible send; partial stream; lost final response; reconnect only re-reads result |
| Registers | Actual decision/outcome, effects only for real native actions, direct-read consultations declared; no fictional success |
| HITL | Direct endpoint and tool entry cannot bypass required approval; edited/stale approval revalidated by native authority |
| Privacy | Guessed IDs, shared snapshots, public nameplates, observer peers, account changes and revoked capabilities expose no private content |
| Training isolation | Actor, debrief, transcript, standby, end, timeout and late callback cannot write ordinary history or invoke personal-learning extractors |
| Persistence | Explicit source of truth, export, selective delete, account purge, chat reset, expiry and late-write fencing |
| Model configuration | Effective slot/model/capability and prompt versions; missing or unsupported configuration yields an honest unavailable state |
| Recovery | Browser reload, worker restart and unavailable Redis recover only confirmed state; no private fallback process-local authority |
| Accessibility | Keyboard, touch, narrow screens, reduced motion, focus restoration and always-reachable stop |
| Resource bounds | No model/render-per-frame coupling; bounded context, work, fanout and retained data; no shared AsyncSession in parallel work |

## Qualification contract

Implementation chats must use the commands actually defined in
[Taskfile.yml](../../../../Taskfile.yml) at that time. Select the relevant unit,
real PostgreSQL/Redis integration and browser journeys, then run required
repository gates before claiming code ready. Never weaken a gate to fit the
feature.

Evidence levels must be named separately:

1. Static source contract and architecture check.
2. Automated unit/contract tests.
3. Real database/Redis races and lifecycle tests.
4. Native browser/device interaction.
5. Actual provider/transport behavior and linguistic/product evaluation.
6. Deployment/production verification, only when separately requested.

A mocked Live smoke test is not evidence for a real microphone, mobile audio
route or vendor transcript retention. Browser emulation is not a physical-device
performance claim. A passing docs preview only qualifies documentation structure.

Agree runtime latency/resource and product-success thresholds before the pilot.
Measure initial state, compare the same scenario afterward, and publish both the
effective configuration and the qualification limits. Do not hard-code a model
price, repository coverage floor or vendor feature in this dossier.

## Documentation delivery verification

**Baseline:** `task lint:docs:preview` passed on the inherited working tree.
Its historical stale-path inventory was informational; living links and stale
paths had no findings.

**Final checks:** `task lint:docs:preview` passed after dossier creation and index
linking: links/path audit, quoted source facts, living maps and language ratchet.
The separate read-only `agents_mirror.py` and `findings_register.py` checks also
passed. The latter still reports existing open findings; passing its consistency
check does not resolve them. `git diff --check -- docs/INDEX.md` passed. All local
Markdown link targets in the twelve-document dossier were separately resolved.

**Preservation:** HEAD, branch and the Git index byte hash remained unchanged at
comparison. Every initially untracked path was still present. Our writes are the
twelve new dossier documents and one added link in `docs/INDEX.md`; no business
source was edited, staged, committed, pushed or deployed by this work.

Seven other initially dirty files changed concurrently during the assessment:
the English/Spanish/Italian locale JSON files and the English/French/Spanish/Italian
`story` guides under `apps/web/`. They were not written or reverted by this task.
The other initially dirty tracked-file hashes matched the starting snapshot,
apart from the intentional index-document addition. This is a scoped preservation
check, not a claim that the whole working tree was frozen.

No business feature is marked qualified by this document.

## Acceptance update — 2026-11-03

The owner accepted all D01–D11 recommendations and requested a complete prompt
for detailed focus framing, inline and without business code. The master plan,
decisions, four briefs, contract-evidence date caveat and four launch prompts now
reflect that acceptance. The documentation index points to the accepted status.

This update started on `main` at
`a221721d6f95c6b035dd7f1d27f83009d789bb05`. The tracked working tree was clean;
an existing untracked `LIA/` entry was left untouched. The 2026-10-29
preservation and qualification record above remains historical evidence, not
a claim about this newer checkout.

**Qualification:** `task lint:docs:preview` passed, as did `git diff --check`;
all local dossier link targets resolved. Historical/roadmap path findings remain
informational and are not reported as repaired. The diff contains only the twelve
dossier documents and their documentation-index entry. HEAD and the Git index
byte hash match the starting snapshot; the pre-existing untracked entry remains.
No runtime/source re-audit or feature implementation is claimed.

## Focus framing update — 2026-11-16

**Scope achieved:** detailed focus framing only, inline. Delivered the
[complete product/technical design](01-focus-design.md),
[fresh source/reuse/drift assessment](01-focus-source-refresh.md) and
[ordered implementation and FOC validation plan](../../plans/2026-11-16-world-focus-lounge.md).
Updated the focus brief, dossier reading order, historical-contract caveat and
documentation index. D01–D11 and FOC-01–FOC-10 are unchanged; no new acceptance is
recorded by silence. No shared interface has been implemented and G1 remains open.

**Baseline:** `main`, HEAD `bde4c921c447884ac6411f660598dac0b7f38d53`, clean Git
index/tracked working tree/ordinary untracked inventory. Index SHA-256:
`17F74CA781DF1A00625C346B54BF219197949AF3E4275D51C4E26FBA4E653F1C`.
The nested checkout mentioned in older histories was not used; ignored paths
and other existing files were left alone. An initial broad file inventory met
one access-denied cache directory under the API; subsequent source inspection
used explicit paths and did not alter permissions or that directory.

**Design conclusions:**

- SQL-owned individual intervals and separately consented shared rhythms;
  World and a native route host the same private controls.
- Shared timing and admitted names are sufficient for co-presence. Private work,
  ticket selection, coaching, recap and usage never enter the shared projection.
- Proposed V1 has no pause or host-wide stop. Late arrivals accept remaining time;
  departure preserves other people's deadline and outcome.
- Optional written coaching has a stable attempt/run, requester attribution,
  native quotas/registers and no automatic retry after uncertain dispatch.
  Actual billing persistence and provider success are separate facts.
- D07's 24-hour default covers transient content; the proposed clock starts at
  effective interval termination, with bounded preparation. Saved outcomes and
  native billing follow separate lifetimes; late output cannot recreate content.
- Actual ticket changes stay in Workboard. Focus creates neither a camp, a
  training lifecycle, a voice session nor a monetary reservation service.

**Fact refresh, separate from decisions:** the current limiter's infrastructure
location, ownerless instance-quota branch, tracker cancellation/persistence,
native assist pattern, Workboard workspace/categories, effective capability
publication, discussion runtime cleanup and Live discussion affinity all affect
implementation. R01–R12 distinguish current code from historical explanatory
prose. No deployed settings, production state or provider behavior was checked.

**Remaining recommendations:** P1–P9, including independent focus/coaching
capabilities, one private slot, small invite-only cohorts, no pause and bounded
polling, remain reviewable. Numerical proposals and slot defaults require the
measurements in the plan. Pilot thresholds must be agreed before analyzing
outcomes. There is no contradiction requiring a new D arbitration now.

**Implementation dependencies:** prove native accounting under recoverable
persistence faults without double counting; make uncertain local-worker recovery
explicit; integrate peer/account revocation atomically without import cycles;
prove encrypted export/delete and physical mobile/audio behavior. Do not infer
these from source readability or a green documentation audit.

**Next step:** review this framing, then request business implementation explicitly
if desired. The implementer starts at B0 with a fresh inventory and proceeds
inline through B1–B6. Future theatre may borrow only proven contracts/fixtures;
ordinary Live still archives/relays/learns and needs its own training isolation.
Language follows that boundary; camps retain native ticket authority.

**Documentation verification:** initial `task lint:docs:preview` exited 0 on the
clean baseline. It reported no living broken links, stale code paths or orphan
documents, and no quoted-fact drift. Historical findings were informational.

| Final check, from the repository root | Exit / evidence |
|---|---|
| `task lint:docs:preview` | 0. No living broken links, stale paths or orphans; 118 quoted facts, 4 exempt, none drifted; maps current; language ratchet has no new/stale entries. Informational inventory remains 7 historical broken links, 408 historical stale paths and 24 roadmap paths. |
| `apps/api/.venv/Scripts/python -B scripts/audit/agents_mirror.py` | 0. Generated mirror matches the unchanged source. |
| `apps/api/.venv/Scripts/python -B scripts/audit/findings_register.py` | 0. Register consistent: 49 findings, 17 open including 3 P1, none past their horizon. This does not resolve those findings. |
| `apps/api/.venv/Scripts/python -B scripts/audit/claude_md_budget.py` | 0. Existing instructions remain within their current budget. |
| Inline read-only Python audit over the dossier, new plan and index | 0. 16 Markdown files, 639 local links and 11 Markdown anchors resolved; no stale source reference in this scope. Planned paths are explicitly identified. |
| `git diff --check -- docs/INDEX.md docs/superpowers/specs/2026-10-29-world-experiences docs/superpowers/plans/2026-11-16-world-focus-lounge.md` | 0. A separate inline whitespace/newline check also covered all eight changed/new documents, including untracked additions. |
| Read-only comparison with `HEAD` | FOC-01–FOC-10 rows and the complete accepted-decisions file are identical to baseline. |

The inline design review checked time/lock ordering, command replay versus fresh
source acquisition, invitation-preview consent, quota/dispatch uncertainty,
source-dependent answer revocation and hosted-export expiry. The design and
plan now state those boundaries explicitly. These checks qualify the documents
only: no feature test count or runtime success is claimed.

**Preservation:** HEAD, branch and the index byte hash match the baseline above;
the staged diff remains empty. The ordinary Git inventory contains exactly this
task's eight documentation paths: five modified files (index, dossier README,
contracts, focus brief and handoff), plus the three new linked design, source
refresh and plan documents. No unrelated working-tree change was observed in
the final comparison. Ignored paths were not modified by this work.

No business source, migration, feature test or runtime configuration was written.
No feature/runtime test, paid model call, runtime mutation, stage, commit, push,
deployment, worktree, subagent or another chat was used by this framing.

## Critical review update — 2026-11-16

The owner requested a complete critical review and documentary correction,
without business code, subagents or Git operations. The review was performed
inline against current source files. No Git command, including an audit task
that internally calls Git, was invoked in this review phase.

[C01–C15](01-focus-critical-review.md) record the original gaps, priorities,
source evidence and corrections. The detailed design, B0–B6, brief, source
refresh, contract caveat and reading order now agree. D01–D11 and all ten FOC
acceptance rows remain unchanged.

The most consequential corrections are mandatory native accounting-batch
idempotency, monotonic capability revocation, separate content-free execution
ownership, the actual peer-removal lock boundary, silent block handling,
cross-worker cancellation and complete native export lifetime propagation.
The plan now orders B3 before B4 and makes B4a a prerequisite to the paid offer.
No monetary reservation, training system or new Workboard authority was added.

This is a corrected implementation contract, not proof that those native
extensions already exist. Provider uncertainty, already-delivered copies and
unmeasured platform combinations keep the limits stated in the review. Native
accounting/publication behavior must be proved on actual disposable services;
document checks cannot pass G1.

**Current documentation verification, from the repository root:**

| Check | Exit / evidence |
|---|---|
| `apps/api/.venv/Scripts/python -B scripts/audit/agents_mirror.py` | 0. The generated mirror matches its unchanged source; no staged/index mode was used. |
| `apps/api/.venv/Scripts/python -B scripts/audit/findings_register.py` | 0. Existing audit register consistent: 49 findings, 17 open including 3 P1, none past their horizon. These repository findings are distinct from C01–C15 and were not remediated by this review. |
| `apps/api/.venv/Scripts/python -B scripts/audit/claude_md_budget.py` | 0. The unchanged instruction source remains within its existing budget. |
| Inline `apps/api/.venv/Scripts/python -B -` filesystem audit | 0. 17 Markdown documents reachable from the index, 690 local links, 12 Markdown anchors and 25 inline source-reference occurrences checked. No broken link/anchor or unannotated stale source path in this scope. Whitespace, final newline and decoding checks pass for the eight review documents. |
| Filesystem SHA-256 and accepted-row comparison against the review's captured starting files | No read failure. The complete accepted-decisions file and `docs/INDEX.md` are byte-identical; all ten FOC acceptance rows are identical. Seven existing documents changed and one critical-review document was added. |

The inline audit calls only the read-only link/path parsers with filesystem
existence (`tracked=None`), checks local heading anchors and scoped navigation,
and forbids child-process creation. No Git discovery, network request, code
generation or audit repair is part of that check. The full `lint:docs:preview`
task was deliberately not run in this phase because its index/preview discovery
invokes Git. Its earlier success above qualifies the initial framing only.

No business source, migration, test or configuration file was written. No feature
or runtime test was executed; there is no runtime pass count or provider/device
qualification. All C01–C15 are corrected in the implementation documents, while
their actual behavioral proofs remain assigned to B0–B6. This phase used no Git
operation, subagent or runtime mutation.

## Implementation authorization — 2026-11-16

After the review the owner said “si tu es prêt, alors GO !”. Implementation is
authorized inline, still without subagents or Git operations. The historical
documentation-only verification above remains a record of those earlier phases.

The [implementation ledger](../../plans/2026-11-16-world-focus-lounge-progress.md)
records actual changes, commands, limits and outstanding batches. The first
native prerequisite adds administrative setting revisions and a transaction
fence for absent keys. It does not yet implement a Focus interval, a policy
snapshot consumer or any of the ten complete acceptance journeys.

## Theatre framing handoff — 2026-11-17

The complete documentation-only Theatre framing is in the
[product/UX/World design](02-theatre-design.md), [current-source map](02-theatre-source-refresh.md),
[technical contracts](02-theatre-contracts.md), [qualification matrix](02-theatre-qualification.md),
[inline critical review](02-theatre-critical-review.md) and
[ordered T0–T8 plan](../../plans/2026-11-17-world-theatre.md). The
[owner request](02-theatre-owner-request.md) preserves the full launch and Focus
lessons; the [shared training contract and documented fixtures](training-contract.md)
prepare Language reuse independently of Theatre's switch.

Recommendation: a dedicated east-terrace pavilion and one private native workspace,
with preparation, written/true-Live rehearsal, separate optional coach and one
History. Current native accounting batches, capability revisions and Focus export
guards were inspected; their earlier design gaps must not be repeated as current
absence. Ordinary Live still needs purpose-aware isolation at every lifecycle
door. Provider/device/SQL/audio/World evidence remains to be collected.

D01–D11 and THE-01–THE-12 remain unchanged. No new material owner arbitration was
needed for this proposal. This phase authorizes no Theatre implementation and
passes neither G2 nor G3. Its read-only documentary checks and filesystem
preservation limits are recorded in the critical review; Focus implementation
authorization above does not extend to Theatre. Continue from T0 only under the
next explicit authorization and fresh source evidence.

## Language framing handoff — 2026-11-19

The [Language handoff and critical review](03-language-handoff.md) records the
actual index and working-tree comparison, later owner decisions and qualification
limits. The [brief](03-language.md) links the product and private workspace,
annotated physical implantation, reuse/contract matrix, LNG acceptance and
provider corpus, complete owner request and ordered L0–L8 implementation plan.

Recommend a paved extension from the east Theatre forecourt with a station and
café, two practical goals, one private native workspace and packs for the five approved conversation languages
for qualification in writing and true Live. Reuse Theatre's implemented
isolated training, Live and accounting paths. Both runtime independence and
Language-specific evidence still need proof. Confirm whether the 18 November
Focus/Theatre kept-until-deleted default also applies to Language. G4 is open.
This handoff authorizes no implementation or provider/device experiment.
