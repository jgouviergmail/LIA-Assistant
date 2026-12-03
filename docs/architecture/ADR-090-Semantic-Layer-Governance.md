# ADR-090: Semantic Layer Governance — Ontology ∪ Manifests + Test-Enforced Integrity

**Status**: ✅ IMPLEMENTED (2026-07-02)
**Author**: Claude Code (Fable 5)
**Related**: [ADR-062](ADR-062-Agent-Initiative-Phase.md) (Initiative phase), [ADR-070](ADR-070-ReAct-Execution-Mode.md) (ReAct mode)

## Context

The semantic layer links data types to the tools that produce and consume them.
It feeds three prompt surfaces: the planner's cross-domain dependencies section,
the initiative node's connection candidates (new, see Decision 3), and the ReAct
system prompt (new, see Decision 4).

Until 2026-07 it had **two unsynchronized sources of truth**:

1. `semantic/core_types.py` — the static ontology (99 types, schema.org-style
   hierarchy) with hand-maintained `used_in_tools` / `source_domains` links.
2. `catalogue_manifests.py` modules — `semantic_type` annotations on
   `ParameterSchema` (what a tool CONSUMES) and `OutputFieldSchema` (what a
   tool PRODUCES), maintained together with the tools.

An audit found the ontology badly rotted:

- **12 phantom tool names (~50% of all `used_in_tools` references)** — leftovers
  from the v3.2 tool renaming (`get_contact_tool` → `get_contacts_tool`,
  `search_place_tool` → `get_places_tool`, `search_email_tool` →
  `get_emails_tool`, …). Consequences: hallucination-prone tool names injected
  into the planner prompt, and initiative connection candidates silently dead
  (e.g. contact → get_places_tool never proposed).
- **Registry frozen at 12 domains** — health, hue, image_generation, brave,
  web_search, web_fetch, browser (all added after 2026-01) had no types at all.
- **Case drift**: 10 manifest outputs declared `semantic_type="text"` while the
  registered type is `"Text"`.
- **No test detected any of this.**

Meanwhile the manifests were **already correct and richer** than the ontology
(`URL → fetch_web_page_tool`, `physical_address → get_places_tool /
get_current_weather_tool / get_hourly_forecast_tool / get_route_matrix_tool`):
producers were already resolved dynamically from manifests
(`_get_output_paths_by_semantic_type`), but consumers still relied on the
rotten static copy.

A second question was whether to merge the semantic layer with the domain
taxonomy's `related_domains` (coarse product-level adjacency used by the
initiative pre-filter and routing).

## Decision

### 1. Consumers = ontology ∪ manifests (union, per request)

`collect_manifest_param_consumers(manifests)` (in `expansion_service.py`)
indexes tools by the `semantic_type` of their parameters. Both consumer
surfaces union it with the ontology's editorial links:

- `generate_semantic_dependencies_for_prompt()` (planner + ReAct): consumers =
  `used_in_tools ∪ manifest param annotations`, resolved against
  `get_request_tool_manifests()` (request-scoped → covers MCP/user tools;
  degrades to ontology-only outside a request lifecycle).
- `_build_semantic_context()` (initiative): same union, intersected with the
  adjacent read-only manifests actually available this turn.

Division of labour: **manifests are the live, rename-proof source of truth**
for formal parameter-level links; the **ontology remains the editorial layer**
for usage relations no single typed parameter can express. The enrichment rule
going forward: **annotate manifests, not core_types** — one `semantic_type` on
an unambiguous parameter creates the bridge everywhere at once. Generic
`query` parameters are deliberately NOT annotated (a contact query can be a
name, an email or a phone number — a single semantic type would be wrong).

### 2. Five test-enforced integrity locks

`tests/unit/domains/agents/semantic/test_semantic_registry_integrity.py`:

1. Every `used_in_tools` entry must exist in the real catalogue manifests
   (failure message includes a difflib "did you mean" hint) — phantoms are now
   impossible by construction.
2. Every `source_domains` entry must exist in `DOMAIN_REGISTRY` (∪ the
   documented `"agents"` pseudo-domain) — locks the SINGULAR domain vocabulary
   ("contact", not "contacts").
3. Every `semantic_type` declared in a manifest must name a registered type —
   locks typos on the manifest side.
4. Internal ontology references (`parent`, `related_types`, `broader_types`,
   `narrower_types`) must resolve — self-consistency.
5. Every taxonomy `related_domains` link must be justified by ≥1 type bridge
   (produced by one side, consumed by the other, either direction, ontology ∪
   manifests) — except pairs consciously recorded in
   `KNOWN_UNBRIDGED_RELATED_DOMAINS` (currently `(file, contact)` and
   `(reminder, contact)`: legitimate product adjacencies without a data pivot).

### 3. Initiative `<SemanticBridges>` (fixes the frontier-model dependency)

The initiative node (ADR-062) previously received NO semantic links — the LLM
had to infer every cross-domain connection alone, which only frontier
reasoning models did reliably. `_build_semantic_context()` now injects into
`initiative_prompt.txt`:

- the generic cross-domain type map (same section as the planner, no Jinja2
  patterns — initiative actions carry literal values), and
- **pre-computed connection candidates**: types PRODUCED by the executed
  domains × adjacent read-only tools CONSUMING them
  (`- physical_address (from contact results) → consumable by: get_places_tool,
  get_route_tool`). Prompt-size guards: 3 tools per type, 20 lines max, with
  explicit `(+N more)` markers — never silent truncation.

The DecisionLogic instructs the model to judge the concrete user value of each
candidate — not to rediscover the bridges. Both are gated by
`SEMANTIC_LINKING_ENABLED` and degrade to neutral fallback strings on any error.

### 4. ReAct prompt: PRECISION rule + `<CrossDomainDataTypes>`

Field bug (2026-07-02): "comment aller chez mon frère ?" — memory resolution
gave the brother's name and city, semantic expansion correctly added the
contact domain, but the ReAct LLM routed to "Montpellier, France" (city centre)
without ever calling `get_contacts_tool` for the exact address. Root cause:
memory context provides a "good enough" approximation and the ReAct prompt had
neither the semantic links (the planner had them) nor a precision directive.

`react_agent_prompt.txt` now carries a generic PRECISION rule ("memory tells
you WHO, tools give exact values — retrieve the exact value with the lookup
tool BEFORE calling the consumer tool") and a `<CrossDomainDataTypes>` section
fed by the same `generate_semantic_dependencies_for_prompt()`.

### 5. NO merge of taxonomy and type registry

`related_domains` (coarse, product intent, "often used together") and the type
registry (fine-grained, mechanical, "which field feeds which parameter") answer
different questions. A mechanical derivation of one from the other would both
add false adjacencies (generic types like `datetime` link everything to
everything) and lose usage links that have no formal pivot. Governance is
cross-checked by lock #5 instead: any new taxonomy link without a type bridge
requires a conscious allowlist entry — annotating the manifests is the
preferred path.

## Consequences

- Positive: dead bridges resurrected (contact→places/weather/route measured
  live); planner prompt free of hallucination-prone names; naming drift now
  breaks CI instead of silently degrading two prompt surfaces; new domains get
  semantic links by annotating their manifests only.
- Negative / accepted: `get_semantic_provider_tool_names()` (catalogue-filter
  protection) keeps its ontology-only gate — its behaviour is sensitive and all
  pivot types have editorial links; the ontology's `used_in_tools` remains a
  second (now test-guarded) place to look at when reading the code.
- Follow-up (not started): offline evaluation harness comparing initiative
  decision quality across models (gpt-5.2 reference vs deepseek/qwen) with the
  enriched prompt — stage 3 of the S2i plan.

## Amendment 2026-11-29 — field-level evolution controls

Absolute annotation floors cannot detect a new unclassified field. Native
contracts therefore also have a field-level drift check: every new or changed
public field declares a semantic type or a justified non-linking disposition.
Nested fields and alternative branches remain independent of their parent's
annotation. Public read projections are inspected independently of their
manifest's current output list; pending and committed action phases remain
distinct, so execution witnesses are not exposed as model-facing fields.
An operation's input model can describe a prepared private patch rather than
the callable's public input. The public input authority is the actual callable
schema. A read projection is also distinct from its tool-result envelope;
matching their annotations requires an explicit, verified binding. Matching
field names alone establishes neither correspondence.

Legacy gaps are identified by exact path and normalized contract fingerprint.
They cannot grow or silently absorb a changed shape. A shrink-only update
removes resolved entries; unknown, modified and stale entries require review.
The check uses validated code defaults before importing schemas in an isolated
process, while callable tests exercise configured runtime bounds separately.
The same audit backs `task semantic:check` and `task semantic:ratchet`; `lint`
includes the check, and the backend CI job invokes it explicitly. An independent
runtime census counters omissions in static discovery, and invalid fixtures
demonstrate that the controls can fail.

These checks establish declaration coverage and consistency, not the business
truth of an arbitrary future relation. Each added or broadened relation still
needs a positive case and a nearby rejected case at its real consumer under
the [canonical proof contract](ADR-335-Canonical-Semantic-Proofs-And-Constructible-Dependencies.md).
Implementation status and evidence are recorded in the
[implementation record](../superpowers/plans/2026-11-29-native-semantic-implementation.md).

## Amendment 2026-11-30 — optional values, dispositions and the remaining native families

A callable publishes an optional parameter `T | None` as `anyOf: [T, null]`. Its
null alternative is the parameter left out; its other alternative is the value
the manifest declares as `T`. The census therefore reads a nullable wrapper's
selected alternative, and every value beneath it, at the manifest's position for
that value, when their JSON types agree
(`registry/semantic_callable_inventory.py`). A union of two values keeps each
alternative its own, an object never lends its meaning to its properties, and a
conflicting meaning of the callable's own is still refused. Before this rule the
census reported 366 positions already classified by their manifest as unclassified.

A disposition is maintenance metadata: `schema_projection.model_schema` withholds
it from every published schema, so declaring one costs no prompt token. Reasons
that recur (a verdict, an exact count, a container, a bound, a free query, a
cursor, content text) are declared once in `registry/value_dispositions.py`, and
the outputs that carry them through `registry/output_declarations.py`. A type is
declared only where a relation is established, because a type on a parameter
also publishes its description to the planner and offers it every producer of
that type.

The remaining native families of lot 5c are closed: every position has a type or
a motivated disposition. Three identities were added. `knowledge_document_id` is a
document of the person's own knowledge spaces, never a Drive file, a mail
attachment or a Writing document. `contact_group_name` names a group of the active
contacts provider, resolved there by name: no identifier is forced on it, and a
mail label or a person's name is never offered in its place. `email_filter_id` is
the provider's handle of a filter rule. A designation accepted by id or by name
(a ticket, a Hue light, a reminder, a peer or a person the request names) keeps the
tool's own resolver and receives a control disposition rather than a type, as the
tool creation guide's measured rule on resolved designations requires (ADR-183).
Each new relation has its positive path and a rejected neighbour of the same
shape, and each positive path was shown to vanish without its type.

## Amendment 2026-11-30 (b) — dependency hints name only the tools their reader can call

The planner's `SEMANTIC DEPENDENCIES` section was written from every tool of the
request's domains, while the planner received a narrower catalogue: a hint could
name a consumer the menu did not hold and invite a step the plan could not run.
Measured offline on the lot 6 corpus (35 annotated requests, two score profiles,
the shipped catalogue, no model): 48 of the 50 sections written cited at least one
tool outside the menu of that call. The section is now written from the catalogue
the call actually received, a revision included, and a revision's own plan sources
are appended after it (`semantic/planner_links.catalogue_dependencies`). The 48
fell to 0 and the sections' tokens from 22 390 to 12 635.

The initiative's `<SemanticBridges>` hints had the same shape: written over the
executed and adjacent domains, they named every tool of those domains, writers
included, while the initiative may only call the adjacent domains' eligible read
tools. They now cite only the tools it is offered (`offered_consumers` of
`generate_semantic_dependencies_for_prompt`); the executed domains still provide
the values. On seven executed-domain fixtures the tools named outside the offer
fell from 15–34 per fixture to 0, and the hints' tokens from 4 707 to 1 825.

The ReAct loop already wrote its section from the tools it binds. Both sections
sit after the prompts' `DYNAMIC CONTEXT` marker: the cached static prefix does not
change. Held by `test_planner_dependency_scope.py` and
`test_initiative_dependency_scope.py`; the measurement and its corpus are recorded
in the native semantics implementation journal, lot 6.

