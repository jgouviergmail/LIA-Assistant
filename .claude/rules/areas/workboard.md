---
paths:
  - "apps/api/src/domains/workboard/**"
  - "apps/api/src/domains/agents/nodes/draft_preapproval.py"
  - "apps/api/src/infrastructure/scheduler/workboard_*.py"
  - "apps/web/src/components/workboard/**"
---

# Workboard

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Workboard** (ADR-276, `docs/technical/WORKBOARD.md`): ONE row per ticket (`workboard/models.py`) shared by owner and holder; a NULL assignee means « the owner holds it » and the FK is `SET NULL`, the account purge releasing explicitly (`build_workboard_release`); cross-account delegation is refused from both sides; the execution mode is a column of the ROW, read at the next run; a ticket's spend is the ACCOUNT's (`total_*` adds `last_run_*` in the settle's transaction).
- **Ticket runs and questions** (ADR-276): a run ASKS instead of refusing: the ticket carries the draft in « à confirmer », the owner's last note classifies the answer without a model, the replay runs in the graph under a digest lock (`nodes/draft_preapproval.py`). The pending-question probe reads the Redis record the chat routes on, never the checkpoint. A question goes to the HOLDER alone, under the holder's flag; `assigned` is the one event no flag filters.
- **Workboard UI** (ADR-276): every list is `workboard/GlyphSelect`; below `lg` nothing drags; the priority is the card's EDGE, never a badge; `GET /workboard/summary` figures are aggregates over the WHOLE set, counts over what the account SEES, sums over what it OWNS.
- **Workboard categories** (ADR-276 amendment 2026-11-11): a category is the ticket OWNER's lane (`category_id`, `SET NULL`), drawn from `BoardPage.lanes`, never a colour; who sees one, and whose name may be read, has ONE spelling (`workboard/category_repository.on_board_of`); every category write takes the account fence; the assistant reads, filters and files by NAME and administers none.
- **Built-in lanes** (ADR-276 amendment 2026-12-24): « ideas » and « bugs » are a MARK on the ticket (`workboard/feedback_lanes.py`), never a category; the administration holds them, a kind with no account, so a reader takes the KIND before the NULL holder. A module reading the ticket table declares its sight in `workboard/ticket_sights.py` (AST guard): the board shows an administrator what the administration holds, what describes or addresses the person reads `workboard/board_queries.personal_predicate`. An administrator has a holder's rights, never the owner's.
- **Another account's words are shown to an administrator, never handed to their assistant** (ADR-276 amendment 2026-12-24): a notice about such a ticket declares itself (`workboard/notifications.told_as_an_administrator`): the history keeps none, whatever speaks to the person leaves it out (`conversations/message_reads.without_administration_notices`), the next turn reads the fact alone.
- **Workboard order and contract** (ADR-276): an order is written WITH the ticket (`after`), by its owner; a contract is judged on the TICKET's record, decided by `workboard/contract.decide`.
