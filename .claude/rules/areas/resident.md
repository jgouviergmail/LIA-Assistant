---
paths:
  - "apps/api/src/domains/resident/**"
  - "apps/api/src/infrastructure/resident/**"
  - "apps/api/src/infrastructure/scheduler/resident_sweep.py"
  - "apps/api/src/domains/agents/api/resident_*.py"
  - "apps/api/src/domains/agents/authority/disclosure.py"
  - "apps/api/src/domains/agents/drafts/disclosure*.py"
  - "apps/api/src/domains/agents/application/outward_words.py"
  - "apps/web/src/components/settings/residents/**"
  - "apps/web/src/components/settings/{AdminResidentsSection,ResidentNotebookSettings}.tsx"
---

# Accounts lived in by a model

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Whether a model holds an account has ONE door** (ADR-430, `docs/technical/RESIDENT.md`): `resident/authority.lived_in`, read at each use, cached nowhere; whoever may not import the domain asks `infrastructure/resident/lived_in_account`. LIA is not told: no branch of its own in routing, planning or tools. `resident` and `agents` import nothing of each other, their port is `infrastructure/resident/assistant_gateway.py`; `usage_limits` and `auth` never import `resident`.
- **A wake is written, never started** (ADR-430): « due » is ONE statement (`resident/repository._due`); a new reason to wake is a `WakeTrigger` going through `bring_wake_forward`, never under the minimal rest, and `scheduler/resident_sweep.py` alone claims. A claim is freed on a dead worker's boot, never on its age; a failed session is not retried: its rest doubles (`resident/rest.py`) and nothing that arrives shortens it.
- **A session asks before EACH call of its model** (ADR-430): `resident/session.py` says whether it may go on (rest, capability, claim, account, ceilings), `agents/api/resident_mind.py` asks it once the last call's cost is written; the account is given back whatever happens, a cancellation included.
- **What it reads is information, and quoted** (ADR-430): an arrival is set in (`resident/charter.set_in`), so no line of it passes for one of the packet's; how far it has read is the newest arrival counted (`resident/wake_packet.mark_after`), marked once a reply came back, never the clock. Its charter gives no goal, no role and no personality, and its figures are the settings'. No person stands behind its cards (`resident_gateway.py` answers them): no protection counts on a confirmation there.
- **What leaves the account says a model wrote it** (ADR-430): a draft type, or an operation naming somebody, declares how in `drafts/disclosure.py` or the boot refuses it (`drafts/disclosure_check.py`); the sentence is added where the draft is BUILT, so the card shows it, and the ACCOUNT decides, never the session. What no code can sign is listed there (`CHARTER_ONLY`), never passed over.
- **The administration reads facts, never words** (ADR-430): `resident/admin_view.py` and `settings/residents/ResidentCard.tsx` hold states, instants, counts and costs; a note, a message or the line it left itself has no route there. An instant is shown only where a session will start at it. One name on every screen: « Autonomous accounts ».
