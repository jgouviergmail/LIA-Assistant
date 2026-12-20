---
paths:
  - "apps/api/src/domains/radio/**"
  - "apps/web/src/{components,lib}/radio/**"
---

# Personal radio

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **A personal radio** (ADR-324, `docs/technical/RADIO.md`): a NEWSROOM for the instance (no model, reads only while someone listens) and an ANTENNA per listener; a deterministic grid (`radio/grid.py`) decides what airs, the `radio_writer` / `radio_analyst` / `radio_verifier` slots only write, every line cites a fact and a deterministic editor repairs, drops or refuses. The music is the PLAYER's; a segment is the voice alone; nothing the radio does is an action.
- **Radio state and money** (ADR-324): every euro on the session's run row, shown live; `RADIO_BUDGET_24H_EUR` is asked at the start, before every production and translation; the instance cap is taken by JOINING the live set, then counting; an end the core decides is WRITTEN before it is published (`radio/session.ended_for`); what was heard is filed once the player passes it; `RadioNewsroomStalled` reads a stamp written only by a completed tick.
