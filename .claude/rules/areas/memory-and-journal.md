---
paths:
  - "apps/api/src/domains/{memories,journals,relations}/**"
  - "apps/api/src/domains/shared/portrait_sources.py"
---

# Memory, journal and relations

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Long-term memory lookup** (ADR-313): ONE door, `domains/memories/search.py` (`embed_lookup`, `search_memories`), read by every caller; a routable `memory` domain with `search_memories_tool`; a failure is never « nothing remembered »; on the voice the native `recall_memories` stands for it (`LiveToolSpec.stands_for`, ADR-423).
- **A fact lasts or passes** (ADR-415): the pin says which (`memories/protection`). A directive is always pinned and read whole at every turn through ONE door (`memories/directives`), a cut said, never silent. An unpinned fact fades N days after its last recall, N the person's own, by ONE statement (`memories/forgetting`), through the trail where it stays restorable. The screen's page lists the strongest first and its counts come from ONE aggregate (`MemoryRepository.count_live`): a cut drops the oldest passing facts, never a directive.
- **The portrait** (ADR-343, ADR-292, `docs/technical/JOURNALS.md`): nine records read whole under one share of the slot's window (`JOURNAL_CONSOLIDATION_SOURCES_WINDOW_FRACTION`), a cut stated; an ANALYSIS on seven facets, never an inventory; no model reviews the readings, structure refuses invention (`admit_portrait_claims`); a journal change marks it STALE, an erasure withdraws its claims (`journals/lifecycle.withdraw_journal_supports`); `consolidation_needed` pays an erasure at the next pass, what was gained or said once a background period. Measure: `task journals:portrait:measure`.
- **The journal's evidence has two doors** (ADR-079 amendment 2026-12-10): a reaction to a rule LIA applied (extraction) and a recurrence the consolidation cites by the history block's references (`journals/recurrence.py`): a person's line that pass showed, said after the rule, one event per exchange (`exchange:<id>`). The confidence a model asks for is clamped on those events.
- **Portrait sources** (ADR-292): `journals` imports no source domain: they are OFFERED through `domains/shared/portrait_sources.py`, the boot installs them and refuses an incomplete registry; a reader answers `used | empty | disabled | unavailable` with an EXACT total and never raises; the provenance is persisted with the portrait (`users.journal_portrait_sources`).
- **Relationship debrief** (ADR-269): the evidence assembly lives in `domains/relations/overview`, frozen by a golden file, shared with `get_person_overview_tool`; built lazily at card open, NEVER by a scheduler, once per the reader's local day, three legitimate rebuilds; no evidence settles `empty`, a failure keeps the previous text. In the chat it JOINS the peer block with the opposite directive (dated, facts go to the tools); an ambiguous name injects nothing.
