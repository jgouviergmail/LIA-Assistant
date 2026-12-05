# ADR-335 — Canonical semantic proofs and constructible dependencies

**Status:** Accepted — implemented and qualified locally; deployment is not certified.
**Date:** 2026-10-07
**Deciders:** The owner authorized the semantic review and its improvements;
Codex recorded the implementation choices and their measured limits.
**Scope:** Ontology, field contracts, request catalogue, parameter guards and both execution modes.

**Amends:** [ADR-090](ADR-090-Semantic-Layer-Governance.md),
[ADR-120](ADR-120-Semantic-Evidence-Expansion-And-Param-Guard.md),
[ADR-121](ADR-121-Semantic-Annotation-Backfill.md),
[ADR-183](ADR-183-Catalogue-Closure.md) and
[ADR-233](ADR-233-ontology-simplification.md).

## Context and problem statement

Matching semantic type names makes a cross-domain path plausible but does not
establish its meaning or executability. A city named Nancy is not evidence for
the home address of a person named Nancy. A producer requiring its own output,
or two producers requiring each other's output, cannot start merely because
their declarations appear in a catalogue. A declared address also does not
establish that a selected record actually contains one.

The review found request readers that could omit user MCP tools or restore tools
from a global catalogue after the request catalogue had explicitly become empty.
Generic content types could create arbitrary dependencies, while some reference
paths described a collection where a consumer required one scalar value.
These defects affect planning, parameter protection and autonomous execution,
so they require a shared contract rather than separate prompt examples.

## Decision

1. **The available request manifests define semantic producers and consumers.**
   An explicitly empty catalogue remains empty. Ontology editorial links are
   resolved against the tools actually available to this request. The ontology
   retains its validated hierarchy, properties and inverses; this decision
   introduces no general OWL reasoner or unused similarity machinery.
2. **Shape, semantic value type and business role are separate contracts.**
   A field can publish its role, admitted value types, entity types and
   predicates. Reference suggestions check the declared scalar, array or object
   shape; parameter guards inspect nested annotated leaves and applicable schema
   branches. This is not a universal runtime payload validator. Generic content such as
   `Text` or `QuantitativeValue` does not authorize automatic substitution or
   create a cross-domain prerequisite by itself.
3. **Only canonical observed values supply field proof.** A binding identifies
   the exact account, selected registry entity, source reference, parameter
   path, unchanged typed value, semantic type, entity type, predicate and role.
   The server independently reconstructs the source observation and checks the
   binding against it. A planner label, text equality, unselected record,
   optional missing field or declared future output cannot manufacture proof.
   Values remain unchanged; evidence is carried beside them.
4. **Closure retains constructible read-source chains.** The catalogue computes
   a finite fixed point from sources whose semantic prerequisites can start,
   preserves their complete ancestors in execution order, and exposes absent
   sources and unseeded cycles as gaps. Only independently validated parameter
   seeds remove prerequisites. The initial filter has no concrete parameters
   and cannot invent seeds. Closure establishes a declared path, not success of
   a future remote operation or an arbitrary complete execution plan.
5. **Mutation attempts delimit proof freshness.** Both execution modes invalidate
   earlier source proof immediately before a mutating or delegated invocation
   and again on completion, including failure. The second boundary rejects a
   read that completed during an in-flight mutation. A rejected guard before
   invocation does not pretend a remote mutation occurred. Pipeline execution
   owns its serializable plan-local proof clock; historical registry cards are
   retained without conferring fresh proof.

Product taxonomy adjacency remains distinct from executable dependencies: a
domain triangle can be valid even though an execution dependency cycle cannot.
The exact request-tool ownership boundary is specified by
[ADR-338](ADR-338-Live-MCP-Contracts-And-Exact-Callable-Identity.md).

## Considered options and trade-offs

| Option | Benefit | Reason for the decision |
|---|---|---|
| Type or text equality alone | Small prompts and simple matching | Cannot distinguish a person's address from an unrelated place or a field from its container |
| Any declared producer closes a dependency | Cheap catalogue expansion | Accepts self-dependencies and unseeded cycles; a path may have no executable start |
| General ontology inference | Expressive relation discovery | More inference does not establish account ownership, selected values or observation freshness |
| Canonical field proof and constructive closure | Traceable relation meaning and executable source order | Selected; needs explicit contracts and conservatively leaves uncertain relationships unresolved |

## Consequences

Cross-domain links become reviewable at the actual field and source. Tools that
lack a useful semantic annotation retain their structural JSON contract; adding
a generic annotation solely to improve coverage would weaken this decision.
User-specific MCP business meaning remains unknown unless its live declaration
provides an admitted contract. Mutation invalidation can require another read,
which trades extra work for avoiding a stale justification.

The implementation does not claim complete semantic coverage, universal unit
conversion or optimal routing. The evolving inventory and remaining gaps are
recorded in the qualification reports rather than fixed as architectural counts.

## Validation and follow-up

The [execution qualification](../technical/SEMANTIC_EVOLUTION_QUALIFICATION.md)
records independent structural before/after oracles, mutation races and the
remaining limits. The [taxonomy qualification](../technical/TAXONOMY_QUALIFICATION.md)
records the current annotation inventory and request-identity checks.

The maintained entry points are `task semantic:audit` and
`task semantic:simulate`. Representative contracts are exercised in
[semantic value binding tests](../../apps/api/tests/unit/domains/agents/semantic/test_semantic_value_bindings.py),
[constructible source tests](../../apps/api/tests/unit/domains/agents/services/catalogue/test_constructive_source_paths.py)
and [pipeline proof tests](../../apps/api/tests/unit/domains/agents/orchestration/test_pipeline_semantic_proof_scope.py).
New relations must add a concrete producer/consumer observation and a failing
counterexample before broadening the admitted contract.

## Implementation references

- [Field contracts](../../apps/api/src/domains/agents/registry/value_contracts.py)
- [Canonical value bindings](../../apps/api/src/domains/agents/semantic/value_bindings.py)
- [Registry observations](../../apps/api/src/domains/agents/semantic/registry_value_bindings.py)
- [Constructible source paths](../../apps/api/src/domains/agents/services/catalogue/source_paths.py)
- [Plan proof scope](../../apps/api/src/domains/agents/semantic/plan_proof_scope.py)

## Amendment 2026-11-29: criteria and actual read windows

A source's mutation policy takes precedence over its descriptive category.
Draft preparation, confirmation and delegated work cannot discover an existing
identifier merely because they publish a similarly typed output. Availability
is checked separately. Required input alternatives have one owner, read by
source construction, final parameter validation and planner publication. An
unknown free-text criterion can keep a lookup offered conditionally; it cannot
prove that the lookup can start. Runtime-only context, such as an opted-in
position, is resolved by the existing tool boundary.

Reception time does not establish when a value was read. A request can start
before an effect and return after it, carrying an old value with a new reception
timestamp. The execution therefore owns an opaque revision, changed at both
boundaries of admitted effects, and records the revision throughout each read
window. A window overlapping an effect, or observing a revision change, cannot
supply proof. Equal or backward wall clocks do not alter that decision.
Cancellation and interruption close the window through the same `finally` path.

The account-scoped provenance is a server-owned sidecar keyed by the projected
registry item. It is checkpointed with execution evidence, never injected into
the model's schema, card payload or SSE. Missing, malformed, cross-account or
old provenance cannot restore presence after an effect. Historical cards remain
readable; only their use as justification changes. A prepared draft opens no
effect window; its admitted executor does.

A durable effect record can be newer than the graph checkpoint restored after
a crash. Serving that record, including an uncertain result, therefore
withdraws inherited proof without repeating the action. The record does not
establish that the restored values were observed after the effect. Ordinary
refusals before admission retain their existing behavior.

A successful invocation is not necessarily a new observation. Proof admission
also reads the canonical result verdict and the declared cache markers in its
known envelopes. Failed results never accredit their registry items. After an
effect, an explicitly cached result cannot mint a new read proof; malformed
cache markers cannot do so either. Successful partial results retain their
actual leaves. These checks neither rewrite cards nor inspect arbitrary domain
content for metadata. A missing cache marker preserves the established native
contract; this does not certify an external provider's physical reading time.

A producer must preserve the cache verdict it already knows through every
normalizer and builder. Mixed batches carry per-item flags in internal output
metadata, so cached entries cannot accredit fresh-looking cards while fresh
siblings remain usable. The registry projector transports the exact source
identity when FOR_EACH changes an item's id; neither value equality nor return
order establishes that correspondence. Missing or malformed entries in a
declared per-item map confer no freshness. The metadata is not part of a card,
structured-data block or model-facing schema. Producer-to-reader tests exercise
both cached counterexamples and fresh controls through the actual builders.

This execution evidence survives HITL resumptions and is cleared by the central
new-turn reset. Cross-turn historical-card admission and capability revision
provenance remain explicitly assigned to the situated-proof lot in the native
semantic plan. This amendment does not claim those later guarantees. The
implementation record distinguishes author tests, independent review and final
quality gates.

## Amendment 2026-11-30: situated proof lifecycle

Historical cards do not supply current presence merely because the new turn has
not yet performed an effect. The current turn must hold a server-owned reading
for the exact LIA account and producer. A reading has an opaque observation
identity, shared with its canonical field bindings: rereading the same registry
item cannot accredit an older value that an awaiting call already selected.
The central turn reset withdraws that authority while preserving the cards.
Checkpointed positive bindings retain it through HITL only while it remains valid.

Timestamp and TTL metadata are checked strictly. Missing or malformed timestamps,
future observations, boolean or negative durations and unrepresentable deadlines
cannot establish current presence. An explicit absent TTL means no expiry; a
declared duration is measured on UTC instants, including across clock changes.
The persisted deadline is checked again when the bound value is consumed, so a
confirmation wait does not freeze the age of its source.

Native admission reads the operator generation of each required capability from
the existing `SystemSetting.revision`, under the setting fence and on its own
short transaction. Source proofs retain those generations. The common argument
guard rereads the union of the selected sources' capabilities; the actual
invocation checks those selections and bindings again before admitting provider work.
A committed off/on transition therefore withdraws the earlier proof even when
the capability is enabled again. These checks open no transaction per item and
retain no session or lock across provider work. Admission is the ordering point;
it does not cancel work that was already admitted before a later operator change.

Disabling a capability removes its authority, not its retained data. Before an
effect, a new authorized reading may therefore use a still-valid declared cache
and receive a new proof under the current operator generation. This is a new
admitted observation, not a promise of a physical provider reread. An expired or
unreadable clock remains refused, and the existing post-effect rule still refuses
cached results as fresh proof. No universal cache-generation mechanism or forced
external request is introduced by this amendment.

An explicitly selected field for a consumer declaring a situated semantic role
must have current, compatible proof, even when its text collides with no person's
name. General identifier and scalar references keep their structural admission
contract: lack of a location-role proof does not block a document ID, task ID or
nested SMS ID. Resolver selections are call-local; their positive field bindings
and source observations are the checkpointed authority.

This contract does not infer a source from text equality, certify arbitrary
model-authored prose, or claim that every registry entity has situated semantics.
The registry observer currently names Contact, Place and CalendarEvent classes
through their declared fields; each added role still needs a qualified producer.
Its account proof identifies the LIA account. A native source whose manifest
declares connector scopes also requires the account fingerprint already used by
the actual client (`content_source_binding`). The common connector tool door
observes that identity in an execution-local sink; it enters the checkpointed
proof, never a card, domain payload or model-facing schema. A missing or mismatched
client identity cannot accredit a selected source. Token renewal on the same
account preserves the fingerprint.

Before consumption, the existing SQL source-authority reader verifies the current
active provider, owning account, grant ownership and stored connector entitlements.
It uses the canonical provider-specific OAuth scope contract, with Apple's own
credential identity outside OAuth. A permissions withdrawal refuses the source;
a change of ordinary preferences alone does not. Each distinct selected source
identity is checked once per admission, without refreshing credentials or opening
a provider client. This checks current stored authority, not remote introspection
of an unreported provider-side revocation. External mutation drafts additionally
bind their provider/account/container/item through their source-target contract.

## Amendment 2026-12-04: a parallel batch leaves its latest effect's revision

ReAct runs the calls of one batch concurrently, each under its own proof clock
seeded from the same state. An effect's clock moves to a new revision and cutoff;
a read beside it reports the revision it started from. The batch merge copied
each call's update in the order the model listed the calls, so a read listed
after an effect wrote the pre-effect revision back into the state. Every proof
filed before the act, the concurrent read's included, then matched the state
again: a value read before an act became admissible as a current argument.

The batch now writes the pair its latest effect left, revision and cutoff
together, taken from the effect whose cutoff falls last, whatever the order of
the calls. A batch without an effect keeps the revision its reads ran under.
Proofs filed during the batch carry the seed revision and stop matching, which
is the 2026-11-29 rule: a window overlapping an effect cannot supply proof. The
pipeline runs one plan clock per execution and is unchanged. Implementation:
`react_execution._batch_source_epoch`; proof: `test_react_batch_source_epoch.py`
(both orders, two effects, and the consequence through `read_proof_matches`).
