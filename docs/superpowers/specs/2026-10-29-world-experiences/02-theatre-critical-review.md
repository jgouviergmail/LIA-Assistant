# Theatre — Critical framing review

**Date:** 2026-11-17. **Scope:** inline review of the full product/UX/World design,
source map, contracts, shared Language boundary and ordered plan. No independent
agent review, business implementation, test execution or provider qualification
is claimed. “Corrected” below means the documentation now addresses the defect.

[Design](02-theatre-design.md) · [Source map](02-theatre-source-refresh.md) ·
[Contracts](02-theatre-contracts.md) · [Qualification](02-theatre-qualification.md) ·
[Plan](../../plans/2026-11-17-world-theatre.md) · [Owner request](02-theatre-owner-request.md)

## Verdict

The framing is a concrete implementation proposal for writing **and true Live**,
with a dedicated east-terrace Theatre and one private native workspace. It does
not mistake current ordinary Live behavior or Focus's historical tests for an
isolated training implementation. No new material owner arbitration was found
necessary to complete this document set. Important runtime/provider prerequisites
remain unproved and gate implementation/release as specified below.

Comprehension sketches, coordinate reasoning, source inspection and declared tests
are not empirical product, geometry or concurrency evidence. The implementation
must pass its own gates on its actual snapshot.

## Findings corrected in the proposal

| ID | Failure found during review | Correction / future oracle |
|---|---|---|
| R01 | “Live direct + memory off” would still preload context and relay/learn at standby/close | Separate stored purpose and destination before ordinary builders/binding/closing; reject action/delegation doors. THE-02/03/12. |
| R02 | Training without a discussion could fall through the legacy Main binding | Purpose-aware native reservation; unknown purpose fails before legacy fallback; drain/backfill/downgrade gates. THE-05/08/12. |
| R03 | A second training Live lease could miss ordinary SQL debt or Redis loss | One native Live authority, current account fence and durable contributions; no cache/age-based takeover. THE-05/08. |
| R04 | Active count followed by registration is not proof of an instance cap | T3 requires atomic native admission/reservation and two-worker evidence. Source existence is insufficient. THE-08. |
| R05 | ElevenLabs prompt override could retain tools or detach a phone agent's tools | Effective agent/tool/knowledge/webhook qualification; safe per-session setup or separately selected training agent; otherwise unavailable. THE-03/08/12. |
| R06 | OpenAI has a native delegation wire, not just a removable tool list | Measure native no-action behavior, with backend refusal regardless; incoherent behavior withholds the offer. THE-03/08. |
| R07 | Quiet-time closure could be misrepresented as final/heard audio | Distinguish finality basis, completeness, provenance and playback; person confirmation confirms text only. THE-09. |
| R08 | Pause could relay, listen for a fictional wake word or reconnect with paid work | Close capture/connection, no training wake listener, explicit resume, honest uncertain-close state. Ordinary wake unchanged. THE-02/07/08. |
| R09 | Mid-session intensity change assumed a provider prompt-update facility | First-release downshift stops the actor and prepares a gentler linked attempt; Start stays explicit. UX-02/09. |
| R10 | Checkpoint copies could extend retention indefinitely | Fixed creation-based expiry, inherited earliest deadline, provenance and reverse invalidation. Saved selected goal is independent; full prefix is not. THE-10. |
| R11 | Origin deletion could erase a lineage or preserve unauthorized copied words | Stable exercise IDs/title snapshots, individual deletion, independent saved selections and dependent-prefix withdrawal. UX-03/05, THE-10. |
| R12 | Native composer can autosave; a registry item is not an actual saved draft | Selection/editing, opaque handoff, no premature autosave/delayed send, native save as adoption with last source check. THE-04. |
| R13 | Zero cost could hide missing usage or a lost commit acknowledgment | Native frozen-batch receive/apply/readback, explicit cost status, verified zero tariff, no provider replay for billing. THE-06/07. |
| R14 | Stop/delete could release capacity while owner/finalizers still run | Content-free execution independent of payload, durable withdrawal, joined finalizers, boot-proven recovery. THE-05/10. |
| R15 | A public stage could expose the private scene or require precise avatar movement | Static pavilion cues; same private native workspace; no spectators/content/status traffic; keyboard/touch alternative. WORLD-01/05/06. |
| R16 | Wider geometry was deemed feasible merely because it fits server bounds | Global/authored coordinates, alternative sites and radius/occlusion/camera/minimap/performance evidence, preserving old paths. WORLD-02/03/04/07. |
| R17 | Latest Focus changes could be mistaken for finished qualification | Current symbols, C01–C15 distinctions and dated ledger; no inherited test pass. T0 refreshes native prerequisites. |
| R18 | Fragmented history/privacy/recap screens could repeat rejected Focus UX | One History, date/exercise projections, exact union/pagination and individual deletion; S0–S6/B1–B10 traceability. UX-01–08. |
| R19 | Language reuse could become a universal framework or depend on Theatre's switch | Minimal lifecycle/evidence boundary and documented TR fixtures; independent slots/rubric/capabilities. No speculative Language runner. |
| R20 | Document completion could be called a written-only first release | Plan requires real Live qualification; no passing Live offer means the requested release remains incomplete. THE-08. |
| R21 | Application purge alone would leave temporary transcripts in native full-database backups | Current compose/runbook inspected; mandatory transient data exclusions, exact restore-drill expectations and restore-time expiry/withdrawal added to T1/T7 and THE-10. Historical/vendor/downloaded-copy limits stated; no backup changed here. |

## Remaining evidence and decisions

| Open item | Why it remains open | Recommended treatment |
|---|---|---|
| Native Live authority migration | Cross-purpose SQL/contributions are not implemented/tested | T3 real PostgreSQL/Redis races and ordinary regressions; reviewed migration/drain/backfill. |
| Provider feasibility/isolation | No fresh paid experiment authorized here | T4 bounded experiments per native family/wire. Failed combinations unavailable; separate ElevenLabs agent only if necessary and verified. |
| Browser/device/audio matrix | No real microphone or physical-device use here | T7 actual devices/assistive technologies; keep headless evidence separate. |
| Geometry/performance | Footprints are source-based proposals, not generated catalogue or route/render proof | T5 comparative geometry/render/mobile measurements; east extension recommended, garden fallback only if evidence justifies it. |
| Model/budget defaults | Theatre behavior/latency/cost not measured | Freeze bounds/config before tests/pilot; slot-owned ceilings and accepted D07 default; no exact euro reservation. |
| Backup/restore retention | Native full-database dumps do not yet exclude future training content | Implement declared exclusions before enabling; disposable restore proves schema/saved-data preservation and expired-text absence. |
| Comprehension/usefulness | Documentary review cannot prove benefit | Observed first-use task and baseline-defined pilot; separate useful words/self-reported readiness from model judgment. |
| Vendor retention/remote billing after loss | Outside LIA-controlled persistence and unverified | State limited LIA promise; qualify/document each offer before claiming more. |

These are implementation/evidence obligations, not requests to approve D01–D11
again. A new contradiction with accepted direction must be raised with concrete
findings and alternatives; routine reversible design choices should not stop
independent work. Business implementation, tests and paid calls require later
authorization.

## Documentary verification and preservation

Taskfile inspection showed that normal `lint:docs` and preview paths consult Git
for inventory. They are incompatible with this framing's no-Git boundary and were
not run. Compatible checks use the repository's pure filesystem link/code-path/
fact/mirror functions over scoped documents, with subprocess launch denied.
Additional checks cover Markdown anchors, balanced fences, acceptance IDs,
source-symbol/path references and preimage comparisons. This does not claim the
Git-index, orphan/map, full language-budget or CI gates passed. No feature tests
are part of these checks.

The local documentary evidence directory is `.tmp/theatre-framing-20261117/`.
Its scripts are temporary filesystem/document checkers, not feature tests or
application modules. The following commands were run from the repository root:

| Check | Exit and measured result |
|---|---|
| `apps/api/.venv/Scripts/python.exe -B .tmp/theatre-framing-20261117/check_documents.py` | 0 on the final document set: 13 documents, 199 local links, 4 anchors, 66 explicit source-path occurrences, 51 explicit source-symbol occurrences; no broken link/anchor, missing cited source/symbol, inconsistent table, unbalanced fence, decoding or whitespace finding. The mirror reader reports AGENTS current. The fact scanner matched 0 version/threshold claims in this scope; this is not a whole-repository fact audit. |
| Same scoped checker: accepted direction and prompt | All 12 THE rows exactly equal their captured preimage; `decisions.md` byte-identical. The complete owner request is present verbatim in the updated launch prompt, followed by continuation pointers. |
| `apps/api/.venv/Scripts/python.exe -B .tmp/theatre-framing-20261117/compare_filesystem.py` | 0. Rehashed all 33,782 successfully inventoried baseline files: 33,745 unchanged, 5 changed Theatre/shared documents, 32 changed paths outside this task. No baseline file missing and no new hash-read error. |
| Inline `difflib.SequenceMatcher` over shared preimages/current files | 0. README, shared contracts and handoff contain only insertions (11, 9 and 25 lines respectively); every pre-existing line is preserved. |
| Raw metadata SHA-256 comparison | HEAD, index, packed references and the main reference file all equal the captured bytes. No Git command, object traversal or index mutation was used. |

The task's durable scope is **eight new documents and five modified documents**;
the temporary evidence/checker files are outside that public documentation scope.
The filesystem also observed eight new Focus/timeline source/test paths outside
this task, in addition to the 32 changed outside-scope paths. They were left
untouched by this work. These deltas are consistent with the active Focus work,
but hashes do not attribute authorship or prove staged/unstaged status.

The final enumeration encountered 16 inaccessible directories. Two encrypted
files already unreadable in the initial inventory remain outside byte comparison;
they are not classified as newly created files. The original 523 directory
exclusions, denied paths, nested-checkout exclusion and nontransactional snapshot
limit still apply. Therefore this report does not claim a clean working tree or
complete knowledge of ignored/protected contents. `preservation.json` records
the compared paths/hashes; `documentation.diff` is a filesystem-generated scoped
comparison, not a Git diff. An initial checker run exposed a misspelled Live
request-schema symbol, corrected to `LiveSessionStartRequest`; command-token and
constant-symbol parsing in the temporary checker was also corrected before the
final run.

No business source, migration, production asset or runtime configuration was
written. No feature test, provider/device qualification, paid call, service/data
mutation, deployment, Git operation, subagent, delegation or new chat was used.
The source-backed design remains distinct from the runtime evidence still owed.
