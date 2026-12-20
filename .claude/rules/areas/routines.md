---
paths:
  - "apps/api/src/core/recurrence/**"
  - "apps/api/src/domains/{scheduled_actions,reminders}/**"
  - "apps/api/src/domains/agents/registry/recurrence_parameters.py"
  - "apps/api/src/infrastructure/scheduler/{scheduled_action,reminder,routine}_*.py"
  - "apps/api/src/infrastructure/scheduler/{timezone_propagation,condition_evaluators,page_reading}.py"
  - "apps/api/src/infrastructure/routine_discussion_names.py"
---

# Routines, reminders and recurrence

`ADR-NNN` means `docs/architecture/ADR-NNN-*.md`. Each line says what to know before changing this area; read the named document before designing there. Claude Code loads this file when a session reads, writes or edits a file its paths cover.

- **Mail watches** (ADR-281): the wake serves `mail_match` watches (`scheduled_actions/mail_watches.py`) from the Gmail delta, BEFORE the pre-filter's verdict: it advances `next_trigger_at` and NEVER runs the routine, the executor stays the sole judge, and it arms past the published search-cache TTL. A finished routine CLOSES (`is_enabled = false`, `status = completed`) through its `SeriesEnd`, no second authority. Two readings of « does this mail match » are pinned by an agreement test.
- **Recurrence** (ADR-268): ONE engine, `src/core/recurrence`, importing no domain and no configuration; `anchor_date` is mandatory; caps are INJECTED per consumer (a routine's through `scheduled_actions/recurrence_limits`, published and enforced on what is WRITTEN); `rearm_after` answers `None` for a consumed occurrence (a reminder with no future is deleted), so no branch reads « does this repeat ». `POST /reminders` refuses `trigger_at` with `recurrence`. A timezone change moves routines AND reminders (`infrastructure/scheduler/timezone_propagation.py`).
- **A reminder that rang** (ADR-268 amendment 2026-11-16) is postponed or stopped through the record of its OCCURRENCE (`reminders/firing_service`), never the reminder, once under the record's row lock; the record never gates the ringing.
- **Dictating a schedule** (ADR-268): what the model may say is declared once (`agents/registry/recurrence_parameters.py`, flat parameters) and translated once (`core/recurrence/dictation.py`); the oracle is the INSTANTS (`task recurrence:corpus:measure`); a stored selector is a read selector (`SELECTORS_READ_BY`); `RecurrenceError` is raised, never Pydantic's `ValidationError`.
- **Routine history** (ADR-265): the cards sort at the DISPLAY; one row per tick in `scheduled_action_runs` (`scheduled_actions/runs.py`), written at the result inside a savepoint, never a gate; `GET /scheduled-actions/week` is declared BEFORE `/{action_id}`; the week reads its instants from the one engine (`core/recurrence.week_slots`, ADR-268).
- **One clock per routine** (ADR-322): a `time` routine has a `RecurrenceSpec`, a `condition` routine a condition and no recurrence: ONE rule (`schemas.trigger_mode_refusal`) and `ck_scheduled_actions_one_clock`. The system's clock is declared in `scheduled_actions/trigger.py` (`CONDITION_CHECKS`, `TriggerPlan`); a fact is new when its hashed KEY was never seen (`condition_ledger.py`); an unmet check writes no run row.
- **A signed call starts a routine** (ADR-386, `docs/technical/ROUTINE_WEBHOOKS.md`, `scheduled_actions/webhooks.py`): the third clock; its secret leaves the server once, in the answer that drew it, never logged or exported; a call is stored before its 202 and served from a run's explicit success, read as external content; its NULL trigger is a sleep, never an end: a reader announcing a next run reads a SCHEDULE only.
- **A routine runs in the discussion it names** (ADR-378 amendment 2026-12-18): held by IDENTITY beside its name (a rename changes nothing); a name is resolved ONCE where the person sees it (`scheduled_actions/discussion_target.choose_discussion`), never at the tick; the tick makes or remakes it under the owner's lock (`infrastructure/scheduler/routine_discussion.py`), the deletion keeps its last name (`infrastructure/routine_discussion_names.py`); a run asked in the chat answers where it is asked.
- **A watched page is read without a model** (ADR-387): `page_change` reads a public page through the one public fetcher, as the lines a person reads; its ledger is a SNAPSHOT (`scheduled_actions/condition_ledger.SNAPSHOT_CONDITION_TYPES`), so a line that comes back is news again; the run reads the new lines as external content.
