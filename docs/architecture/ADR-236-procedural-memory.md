# ADR-236 — Procedural memory: the assistant learns HOW to work for its user

**Date**: 2026-08-19
**Status**: Accepted
**Context**: LIA memorized facts about the user (six categories) but
nothing durable about how the user wants the ASSISTANT to behave. A
correction ("answer shorter", "stop suggesting X", "sign my emails like
this") evaporated with the conversation window; the same friction
returned every session. This is the LangMem "procedural memory" insight
mapped onto LIA's existing memory store — no new subsystem (Lot 3-B2/D6
of the evolution program).

## Decision

- **Seventh memory category `procedural`** (`MemoryCategory.PROCEDURAL`):
  an EXPLICIT standing instruction or correction about assistant
  behavior. Extraction criteria are strict (durable intent addressed to
  the assistant — never inferred from a one-off mood, never the user's
  own habits, which stay `pattern`). A contradicting new instruction
  emits an `update` on the old rule — which, since ADR-235, supersedes
  with a trail instead of overwriting.
- **Injected as binding directives, first after sensitivities**: the
  section headers file (single source of truth, completeness-asserted
  against the enum) gains `procedural|### RÈGLES DE FONCTIONNEMENT…`
  right after the sensitivity block — standing orders read before any
  factual section. No new injection mechanics: same profile, same caps,
  same retention scoring.
- **Correction repair directive (D6)** in
  `response_system_prompt_base.txt`: a fresh correction is acknowledged
  ONCE, plainly, without over-apology, and applied IN the same answer —
  "a visible change of behavior is the apology". The psyche side needed
  nothing: rupture-repair detection and its trust bonus were already
  wired (`PsycheService` → `detect_rupture_repair`).
- **Reflexion on tool failures (B3) is deliberately NOT shipped here.**
  The verified plumbing (typed `ToolErrorCode`, tool metrics) exists,
  but an automatic LLM self-critique on error paths needs the ReAct
  budget rework (evolution Lot 5-C4) to be cost-bounded, and a
  deterministic lesson string would be memory pollution. The
  cross-session lesson loop rides on `procedural` extraction until C4
  lands; revisit there.

## Consequences

- No migration: `category` is an open string column; the enum, the
  extraction prompt, and the headers file are the three synchronized
  authorities (the completeness test pins enum↔headers).
- Procedural rules obey the existing lifecycle: retention scoring,
  pinning, consolidation (same-category only), supersession (ADR-235),
  GDPR wipe.
- The user can read and delete every learned rule in the memories UI —
  a rule the user cannot see would be an enforced-but-hidden bound
  (ADR-184 doctrine).

## Amendment — pin standing instructions at creation (2026-10-05)

At the owner's request, `MemoryService.create_memory` now pins every new
`procedural` memory automatically. This includes extracted instructions,
manual creation and successors reclassified into this category. Other
categories keep the unpinned default; existing rows are unchanged.

The existing pin contract applies: automated extraction cannot update or
delete the pinned rule, and cleanup/consolidation leave it alone. The person
may still edit, unpin or delete it. Unpinned procedural memories retain the
category protection against automated deletion.

## Amendment — the pin protects only from forgetting (2026-12-07, ADR-405)

The amendment of 2026-10-05 and the owner arbitration of 2026-09-10 are superseded by
[ADR-405](ADR-405-A-Memory-Pin-Protects-Only-From-Forgetting.md). Every new memory is now
pinned at creation, whatever its category, and the pin protects it from the retention purge
alone. A pinned directive is corrected, merged with a duplicate, and retired when the person
explicitly revokes it, and no category shield remains. An unpinned directive fades like any
memory. Migration `77a522764a21` pinned every active directive, so no rule changed its
forgetting behaviour.

## Amendment — a directive is always pinned and read at every turn (2026-12-10, ADR-415)

[ADR-415](ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md) changes two
things for a directive. It no longer reaches a turn through the semantic search: every active
directive is read at every turn, as its text and the day it was given, while their texts fit
together under `MEMORY_DIRECTIVES_MAX_CHARS`. And it is always pinned: every write door pins
it, the pin's door refuses to remove it, so a directive never fades. Maintenance is unchanged:
it is corrected when the person changes it and retired when they revoke it, and the
extraction is offered every directive so that a revocation always finds its rule.
