# ADR-209 — Execution chronology and visibility-owned diagnostics

**Original decision:** 2026-08-05  
**Amended:** 2026-12-03, 2026-12-04  
**Status:** Accepted

## Context

The original panel replaced a manually ordered list with run-anchored timing and
themed sections. It corrected collisions between per-context call sequences and
exposed previously missing execution facts. Its fixed phase layout, end-of-stream
aggregate and delayed updates nevertheless accumulated stale assumptions: background
data could merge into the newest unrelated row, and diagnostic work continued when
the interface was hidden.

The refactor preserves business execution, accounting, confirmation, memory and
registry contracts. Observation must add no model call, replay, extraction or business
write. Visibility must own the complete optional diagnostic lifetime.

## Decision

- Separate diagnostic control and SSE from chat. Reserve before attach; renew only
  while effectively visible; close and abort when hidden. Authorize account, role,
  conversation revision and runtime on the server, not from a browser flag.
- Use an atomic, bounded Redis lease and independent diagnostic pools. The existing
  cache bus only wakes an owner; it never waits on the diagnostic drain. A partition
  has an explicit lease-bound stop, not an impossible promise of instantaneous remote close.
- Make every producer passive through one typed core port. Gate lazy factories before
  copying; freeze bounded facts immediately; isolate projection failure. Remove legacy
  diagnostic collectors and checkpoint copies after checking their readers.
- Identify each event by conversation revision, run, invocation, producer and sequence.
  Display received chronology with its coverage limits. Repeated attempts remain distinct;
  plan, transport closure, waiting and business result are separate facts.
- Read durable billing and the existing three registers explicitly, in short sessions,
  through their canonical owners. Missing costs/times remain unknown. Parallel work is
  not summed into a wall duration.
- Use native LIA controls, translated labels, account timezones and a mobile dialog.
  Mount observation owners only while the whole panel is visible. Discussion and native
  capture/read owners stay active together; a tab changes presentation alone. Keep the
  views mounted but hidden to preserve the selected run and disclosures across tab changes.
  Store/export only a bounded technical allowlist; administrator-only source remains
  gated again at publication.

## Consequences

Legacy panel aggregation and its frontend-only sections are removed, together with
unused diagnostic types and readers. Message traces, normal billing records and data
needed for HITL resumption remain business-owned. Native JEV detailed tracing has an
independent scope under the same visible-panel lifetime; its decisions and costs do not depend on the panel.

Opening late cannot reconstruct uncaptured events. The UI states partial coverage and
offers existing durable facts separately. Old and new clients retain chat compatibility;
diagnostic incompatibility is explicit, with no permanent-capture fallback. Complete
inactivity requires the refactored client/server pair.

No new schema, provider, prompt, scheduler or dependency is introduced. Capacity and
timing bounds remain in source constants/settings, not duplicated in this ADR.

## Amendment 2026-12-04 — A complete, fair and readable copy

**Context.** The owner found « partial detail » on most steps and the step details hard
to read (each label above its value). Measured on the dev stack over 30 days, a ReAct call
reads 113 k tokens at the median, a response call 13 k (25 k at p90), an analysis 13 k,
while each fact carried 24 KB of text and 4,096 characters per string: every prompt was
cut, from its end, without saying where. Replays of the real projection showed three more
losses: the analysis (`QueryIntelligence`) and routing decision crossed as an opaque type,
a `StrEnum` became `null`, and a field named `code` or `command` was removed even for an
administrator.

**Decision.**

- The event bound is sized on the inputs the panel must show whole (constants in
  `core/constants.py`, the viewer's feed and the worker's queue sized for a burst of full
  facts). The copy is two passes: it measures every text, then gives each the same share
  (water-filling), so a question or an answer stays whole and a long prompt or tool result
  is cut in its middle, keeping both ends. A cut always keeps fewer characters than its
  text, and its kept ends are measured, so an estimated size (past the exact-measure
  bound, a wide script after a narrow one) never overflows the event.
- Every loss is a marker at its place: a cut text with its omitted count, members left
  out, a masked value (credential always, script from a non-administrator), an unreadable
  object named by its type. A real `null` reads « — ».
- Standard scalars are read through their base classes; the agents domain's data
  contracts cross by their declared fields; any other object stays opaque. A node's input
  is an index of its state (the values themselves are shown where they were produced).
- A model message carries its reasoning and the provider's stop reason; an administrator
  viewer receives scripts, on administrator leases only.
- The panel reads as a property sheet: one line per short value, long values under their
  heading, model conversations as messages, one notice per step for what was cut.

**Consequences.** A visible panel holds more memory: the browser keeps its recent facts
under a larger in-memory bound, while the session archive and export keep their small
technical one. Copying a worst-case fact costs a few milliseconds on the event loop, only
while a viewer is visible (measured 4 ms for a 400,000-character prompt with a 120,000-
character tool result, 32 ms for a pathological ten-thousand-string payload). A lagging
reader still loses frames under a burst; the loss is counted, as before.

## References and evidence

- [Functional contract](../technical/DEBUG_PANEL.md)
- [Transport and ownership](../technical/DEBUG_PANEL_ARCHITECTURE.md)
- [TDD plan](../superpowers/plans/2026-11-30-debug-panel-plan.md)
- [Lot-by-lot qualification](../superpowers/plans/2026-12-03-debug-panel-implementation-evidence.md)
- [Shared bus ownership, ADR-063](ADR-063-Cross-Worker-Cache-Invalidation.md)
