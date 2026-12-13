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

## Amendment 2026-12-06: the meaning of a chained field is the ontology's

**Measured.** From 2026-12-02 to 06 a daily routine « today's weather at my current
position, else at home » lost its only data step four mornings out of five. The
planner chained `locations[0].formatted_address` into the weather location; the
guard refused it as `unproven_source` because that output carried no hand-written
producer role, while the planner's linking hints and its dependency section had
offered that very field first. One build answered on one day and failed on the
next: a draw of the model decided. The census behind it showed the same split
everywhere a role was declared: producer roles were a second, partial copy of the
ontology (a contact has no city property, it has a postal address that holds one),
and three readers — hints, examples, guard — judged a link three different ways.

**Decision.**

1. **A card field's meaning is derived, never declared on the field.** The card
   kind names its ontology entity in ONE table (`semantic/card_entities.py`,
   asserted complete over every `RegistryItemType` at boot; `None` declares a
   kind without an entity). The relation from that entity to the field is the
   composition of declared ontology properties through nested classes, ending
   exactly on the field's declared semantic type — Contact → `address`
   (PostalAddress) → `addressLocality` (locality) or `formatted`
   (physical_address); Place and CalendarEvent likewise. Shortest path first,
   bounded by `ONTOLOGY_RELATION_MAX_DEPTH`, primitive ranges never walked
   (`semantic/ontology_links.py`). ADR-233 holds: composition of declared
   relations only, no subsumption, no reasoner.
2. **Producer roles are gone; a consumer declares its role.** A role-bearing
   parameter states the role and the types it accepts beside its own
   (`SemanticFieldRole(role, accepted_types)`), published to the planner as is.
3. **One rule, four readers.** `source_grounding.chained_output_admitted`: a
   chained card field is admitted for a role-bearing parameter when the ontology
   relates its card's entity to the field's type and the role accepts that type.
   The linking hints, the dependency section's examples, the pre-execution check
   and the runtime guard read it; the guard reaches it through the observations it
   binds (`binding_satisfies_consumer` re-checks the relation of a binding). On a
   concrete path (`chained_field_admitted`), a card field the manifest does not
   declare has no type and relates to nothing: the guard observes declared fields
   only, so a contact's `names[0].displayName` chained as a place is refused at
   every door, while a path that reads no card field stays unselected.
4. **Two refusals, two reasons.** `unrelated_source`: the field does not mean what
   the parameter accepts. `unproven_source`: a related field whose reading is
   stale, foreign or changed. The recoverable message tells the model which.
5. **A meaning refusal is caught before execution** (ADR-346). The routing sends a
   plan holding such a chain to the semantic validator
   (`validation_reason=unadmitted_link`), which rejects it without a model call
   (`WRONG_PARAMETERS`), naming each refused reference and the references from
   the same step that pass; the planner re-plans (`orchestration/plan_link_check.py`).
   A plan whose chains all pass keeps its route and pays no validation.
6. **Only what can be consumed is observed.** A field is observed when some
   offered role-bearing parameter accepts its type (`role_value_types`): the
   turn's state does not grow with observations nobody could bind.
7. **What still reaches the guard is said.** `semantic_link_refusals_total{door}`
   counts meaning refusals at `pre_execution` and `runtime`, exported at zero
   (ADR-119); `SemanticLinkRefusedAtExecution` fires on the runtime door.
8. **Every card kind has an entity, every output an owner.** Every native card kind
   names its class (`semantic/card_entity_types.py` declares the classes beyond
   the core ones); the dynamic MCP kinds are declared without one, each with its
   reason (`UNDECLARED_CARD_KINDS`). A structured copy outside a card belongs to its
   nearest class-typed container (`collection_output(..., of=...)`, a container
   typed with its class), else to the tool's `result_class`; a path with no owner
   means nothing. An array of values a role takes declares its element (`path[]`,
   a string): an array without an element shape never supplies a scalar.
9. **The path no longer decides.** Every form the executor resolves is judged by
   the same rule (`semantic/reference_sites.py` parses, `semantic/site_meaning.py`
   judges): `$steps`, `$context` / `$contexts` / `context.`, a bare card key,
   `items[N]` by the registry card it reads, list selectors (`[*]`, `[?(@.f=='v')]`),
   step references joined by commas, references embedded in a text, and the
   accesses a composed Jinja template renders (filters, concatenations, both
   branches of a conditional, loop and `set` aliases). A FOR_EACH item travels as
   its concrete reference (`$steps.<step>.<list>[i].<field>`, a private attribute
   of the expanded step a plan cannot write), exact or embedded, so the guard reads
   the item's card. At execution a chained value no card selection holds is judged
   by its declared meaning; a reference standing for an array is judged by its
   root parameter, its items under it.
10. **An empty chained value is refused** (`empty_source`), unless its card is the
    role's implicit subject: `SemanticFieldRole.empty_means` (`OWN_POSITION` for a
    location) — a position read without coordinates is « the person's own
    position », the routine's fallback to home.
11. **A FOR_EACH parameter its item could feed is not left to one value.** When the
    iterated item holds a field the parameter's role admits and the step reads
    nothing of the item, or leaves the parameter to the role's implicit subject,
    the pre-execution check names it with the item fields that pass
    (`$item.where`). A value the plan wrote while reading the item
    elsewhere (« in Lyon, at each meeting's hour ») stays the request's.
12. **A plan resuming from an earlier pass of itself reads that pass's proofs.** A
    plan whose lookups run first (« which one? », ADR-367; the FOR_EACH count)
    files their reads in that pass's own clock, then resumes from their results:
    `execution_evidence` travels with the results, persisted beside them across a
    question, and `config_with_execution_evidence` hands it to the plan's next
    clock.
13. **The meaning is published to both producers** (ADR-184): the five
    location-taking tools read ONE description (`LOCATION_DESCRIPTION`) in the
    planner's manifest and in the tool schema the ReAct loop binds.
14. **An event names its place once, through ONE door, on every calendar** (owner
    directive, 2026-12-06 evening: a free entry naming a correct city must
    resolve). The card carries `where`: its structured address when the calendar
    declares one, else its label as written, lines joined, unless the label holds
    a link (`event_location.event_place`, set where the date alias is set,
    `tools/event_card_aliases.py`). Its type is `physical_address`, which the
    ontology already defines as « a postal address or a location description »
    (« Eiffel Tower » is one of its examples): the event's location, formatted
    (`CalendarEvent` → `location.formatted`), so every consumer of a place — the
    weather role, a route, a place search, an event to create — is offered it,
    and no type or role was added. The label stays `Text`: shown, never chained as
    a place. A calendar's structured address is no field of its own any more: it
    is what `where` holds, and a chain to it is refused with `where` named. Measured
    on the replay: three meetings of one calendar — two with a structured address
    and a room for label, one with only a venue and its city — had no single field
    naming every place; once `where` existed beside the address, the production
    routing still chained the address in three plans of five and lost the lunch
    whose calendar holds only a label, while the other family chained `where`
    every time. A plan is written before it knows which calendar answers: a field
    only some calendars fill is a chain that breaks on the others. What changes:
    the guard no longer guarantees that an event's place is a postal address, only
    that it is the event's own place as its calendar holds it; the consumer's
    geocoder decides, and the answer names the place it found. Replayed on the
    four place cases after the change (Pipeline, three families; 0.34 € for every
    trial of the evening): the production routing reached the event's place in nine runs
    of ten, the second family in four of four, the third in two of eight; three
    free labels were refused before execution and re-planned onto `where`; every
    miss is a plan that left the location to the person's position outside
    FOR_EACH (the stated limit below), none a link refused at execution. Typing
    `where` as a distinct designation type instead was tried and measured no
    better (three runs of eight on the same cases): the type was not the cause.
15. **One text names a place, for every entity that has one** (owner decision,
    2026-12-06 evening: no regression, no misreading). `core/place_text.place_text`
    writes the name a person gave the place, when its address does not already
    hold it, then the address — « Musée des Confluences, 86 Quai Perrache, 69002
    Lyon » — the address alone without a distinct name, the name alone without an
    address, never a link (`names_no_place`, the one rule the Graph address reader
    shares). An event's `where` is its label then its structured address; a place
    card carries the same field (`place_text_output`, one declaration for every
    card kind), so an event created at a place keeps the venue's name beside its
    address instead of trading it for a bare street. Measured on the real geocoder
    before choosing the form: a name before an address moved no result (0 m on four
    addresses, 13 m for a museum, its own point). The Places formatter no longer
    writes « Unknown » where Google gave no name: an invented fact (ADR-332).
16. **Every parameter that takes a place declares the location role** (owner
    decision, 2026-12-06 evening, after the census: 268 typed consumer parameters,
    five judged). One role (`registry/consumer_roles`): a chained value is a place
    of the entity read — its `where`, its address or its locality — or it is
    refused before execution with the fields that pass; a locality stays a place,
    since a route to a town and a search near it are requests the tools serve. It
    now covers a route's destination and origin, a route matrix's origins and
    destinations (each item, its role declared natively on the tool as on the
    manifest), a place search's centre, an event's location to create or change and
    a contact's address to change, beside the weather and environment tools. Where
    the tool reads an empty value as the person's own position (a route's origin, a
    search's centre), the role publishes it. ONE sentence tells every producer what
    to chain (`CHAIN_A_PLACE`), read by the planner's manifest and, where a tool's
    schema shares the description, by the ReAct loop. A role is written in its
    published form (`semantic_role_dict`) wherever a schema carries it, so a role
    read back confirms itself instead of conflicting with its other spelling.
    Replayed on six place cases (Pipeline, three families) and two in ReAct (the
    production routing), judged on the arguments the guard saw: every place reached
    but one plan that left a weather location to the person's position (17 of 18,
    2 of 2); a meeting's label refused before execution and re-planned onto
    `where`; an event created « at the same place as » a meeting kept « Salle
    Horizon » beside « 3 Place Bellecour » in all three families (0.11 €).
17. **Every parameter that takes an e-mail address declares the e-mail role**
    (owner decision, 2026-12-06 evening; the census's 22 address parameters, every
    one in a tool that acts): a mail sent, forwarded or drafted (`to`, `cc`, `bcc`),
    an invitation's attendees, a shared file's recipient, a contact's address. A
    chained value is an address the ontology relates to the entity read — a
    contact's, a mail's sender, a meeting's attendee, a file's owner — or it is
    refused before execution with the same person's address named. A name the plan
    writes itself stays the request's: the mail tools resolve a contact's name, and
    the role only refuses a CHAINED name, which a lookup could resolve to someone
    else. Becoming consumable, the type held its producers to the guards of decision
    8: two arrays declared their element (a group's members, a person's overview),
    a send-as alias found its class (`MailboxIdentity`) and an inbox analysis row
    its mail (`EmailMessage`); four outputs left the list of those without meaning.
    Replayed (Pipeline, three families, four cases; ReAct, two): a mail to a
    contact and an attendee added to a meeting reached the right address in every
    family, one plan refused before execution for an undeclared path and re-planned
    onto the contact's address; a mail to a meeting's attendees still went to the
    first attendee only (the planner's judgment, measured before any role); a
    forward stopped upstream of any role, the Outlook search answering NOT_FOUND to
    a Gmail-only `in:anywhere` (reported, mail search, ADR-287) (0.09 €).
18. **An identifier, an instant, a name or a label keeps its structural admission**
    (measured 2026-12-06, the owner's condition being no regression and no
    misreading). Declared on the census's 102 identifiers (parameters and list
    items), an identity
    role (an event's id for an event) refused what the amendment of 2026-11-30
    admits on purpose — a document chosen from a card no qualified producer read
    (`test_situated_identifier_transport`), a nested SMS
    (`test_nested_sms_execution`) — refused an earlier turn's SMS id before
    execution while the guard admitted it (the three doors parted on 119 earlier
    card pairs), and doubled the observations a ReAct turn checkpoints. An
    identifier's exact type already names what it designates, and the hints match
    it; a wrong kind is answered NOT_FOUND by its provider, a failure that is said
    (ADR-303). The role was withdrawn. What it asked of producers stays, since it
    gives meaning: five classes (`EmailFilter`, `DevopsSession`, `PlatformIncident`,
    `Routine`, `KnowledgeDocument`) type the results and containers whose
    identifiers no card holds, and eight outputs left the list of those without
    meaning (84 to 76). An instant is a scalar under the same contract, and a role
    could not tell a meeting's start from its end, both of which a request may
    mean. A name, a phone number or a label goes to tools that resolve it
    themselves — a contact's name, « a contact name or a raw phone number » for an
    SMS or a call, a label by its name — so a role refusing a name would refuse the
    request. The families judged are those where a value situates the act: a place,
    a recipient's address.
19. **A value a role judges is judged wherever a parameter takes it** (owner
    request: no omission in a future enrichment). At boot,
    `registry_integrity.role_coverage_errors`: once a role accepts a type, every
    native parameter taking that type declares a role accepting it, the items of a
    list by their list's role. The roles declared are the only list, so a future
    family extends the obligation by itself. Proven on two failing cases, a mail
    recipient and a route's stops without their role (`test_role_coverage_guard.py`).

**Proof.** `test_link_agreement.py` holds the three doors equal on every
role-bearing parameter × card field of the native catalogue (676 pairs over the
four role contracts, 33 admitted once every card kind has its entity, an event and
a place by their `where`), for the same reason, and on an undeclared field of every card kind the
catalogue produces; every hint offered and every dependency example rendered,
each producer offered alone beside the consumers, is admitted. Each door was
mutated in turn (a static rule admitting or refusing everything, a lax
pre-execution check, unfiltered hints, unfiltered examples, undeclared fields
admitted): every mutant fails the suite. `test_ontology_grounded_links.py` proves the matrix through the real
guard: a position's address and locality, a contact's postal address and city,
an event's place and a place's address are admitted for the weather
consumers; a contact's name, an event's free label, a place's name and a weather
card's location are refused for their meaning; a related field read for another
account is refused for its reading. Without the narrowing filter, the dependency
section taught `weathers[0].location.name` to two narrowed catalogues.

**Proof, paths.** `test_reference_site_agreement.py` runs every form above through
the real resolver then the real Jinja evaluator over marked fixtures: the fields
rendered are exactly the fields the parser reads. `test_link_agreement.py` holds
the three doors equal on every structured copy (732 pairs, 35 admitted) and
every card of an earlier turn as well; `test_chained_paths_at_runtime.py` and `test_plan_link_check.py` prove
each path at execution and before it. Each net was mutated in turn (embedded
references, templates, selectors, comma joins, embedded items, the root-parameter
fallback, the prefix match, the evidence carry): every mutant fails the suites.

**Guards against omission.** At boot (`registry_integrity`): every card kind
declared, every card field related to its entity, every output of a type a role
accepts given a meaning, a role-typed array given its element, every parameter of a
type a role judges given that role (decision 19). In CI: the
agreements above, and a shrink-only census of typed outputs without meaning,
measured on the catalogue every gate open (`test_output_meaning_ratchet.py`).

**Real replay, 2026-12-06.** The real chat route and routine engine ran on the
proof account, every model call real, every provider answering from fixture bytes
(Microsoft Graph, Google geocoding, weather, places and routes; no write reaches
anyone): ten requests — the morning routine, « here », a brother's home, tomorrow's
appointment, the route to it, each of tomorrow's meetings, a follow-up on an
earlier contact card, a route then its arrival, a lunch whose event holds only a
label, a mail to a meeting's attendees — in Pipeline and ReAct on three model
families (the production routing and two others), 1680 model calls, 0.96 € in all.
Five defects were found and fixed: a FOR_EACH item chained right was refused at
execution, its lookup having run first under another clock (decision 12); bare
addresses declared as an array without element were neither offered nor admitted
(decision 8); a FOR_EACH left the location to the person's position for every
meeting (decision 11); the ReAct schema and the planner's manifest described the
location differently (decision 13); forms the executor resolves were not read
(decision 9). On the final run (fifty cases; one family's ReAct calls are
excluded, its provider answering HTTP 500 to every one, unrelated to links), no
link was refused at execution; the pre-execution check refused three wrong chains,
each naming the field that passes, and 36 cases chained the right field to the
right place. The rest is the planner's or the model's own judgment: a lunch's free
label left unresolved (4), a location approximated to the city or left to the
person's position outside FOR_EACH (5, one family), a mail addressed to the first
attendee only (2), a FOR_EACH dropped after its refusal (1), an invented
reference syntax (1), a re-plan correct but reading a record the fixture lacks (1).

**Limits, stated.**

- **MCP consumers stay exempt**, as before: their schemas are discovered at run
  time and carry no role.
- **A route's stops are judged as a list, not one by one** (decision 16): the tool
  takes them as `list | None`, whose items sit under a union branch a manifest item
  cannot mirror without changing the schema inventory every tool shares. A `[*]`
  reference standing for the list is judged; a stop the plan writes in the list is
  the request's. A route matrix's lists are plain on both sides and judged item by
  item.
- **Only situating values are judged** (decision 18): of the census's 268 typed
  consumer parameters, the places and the recipients' addresses carry a role (36);
  identifiers, instants, names, phone numbers and labels keep their structural
  admission, their exact types published to the planner and matched by the hints.
- **An event's place is resolved by the consumer's geocoder, not proven an
  address** (decision 14). A label naming a venue and its city resolves; a label
  naming only a room, or an online meeting's product name, is geocoded like any
  text: it resolves to nothing (an honest `location_not_found`) or, rarely, to an
  unrelated place the answer names. Holding a partial geocode to a locality the
  text names is not applied: it would also refuse a landmark a person types.
- **Outside FOR_EACH, a location left to the person's position is the plan's
  choice**: « the weather at my appointment » planned with an empty location is
  not judged, since « the weather here, before my appointment » is a request too.
  Measured after decision 14, it is the remaining miss: one family left the
  location so in six single-event cases of six, the production routing in one
  of eight.
- **Proofs keep their clocks**: evidence carried across a question expires as its
  observations do.
