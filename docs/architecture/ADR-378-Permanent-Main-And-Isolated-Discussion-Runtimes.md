# ADR-378 — A permanent Main discussion and an isolated runtime for each discussion

**Accepted** · 2026-11-11

## Context

One account can pursue several topics without losing its usual place for reminders, routines and unsolicited messages. A visible title, the PostgreSQL record and the LangGraph checkpoint have different lifetimes. Reusing a checkpoint identity after a reset can expose previous context or let a late producer recreate it. A TTL, closed browser connection or SSE completion cannot establish that its producer joined.

The [analysis](../superpowers/plans/2026-11-09-secondary-conversations-analysis.md), [counter-review](../superpowers/plans/2026-11-09-secondary-conversations-counter-review.md), [implementation plan](../superpowers/plans/2026-11-09-secondary-conversations-plan.md) and [qualification report](../superpowers/plans/2026-11-09-secondary-conversations-qualification.md) record the native probes and acceptance tests.

## Decision

- **One permanent Main.** Existing users retain the original Main record and its history. Its display label is translated. PostgreSQL enforces a single Main per account. Omitted targets, automatic openings, notifications, routines and autonomous channel returns resolve through Main. A manually selected annex supports the same account preferences and learning admissions.
- **One immutable target per act.** `ConversationRef` binds account, stable discussion ID, kind, revision and runtime UUID. A confirmed request identifies the revision it reviewed. The graph, Store, pending state, file usage and SSE reattachment use the admitted target. A stale selection receives a typed refusal. The browser stores drafts and accepts late data by that identity.
- **One graph execution slot per account.** Adding discussions creates no model calls and opens no additional parallel graph slot. A browser Live session reserves its starting discussion separately, including delegated turns, standbys, direct lookups and closing. The slot is released only when its durable work is joined. An unknown stop goes to recovery.
- **One SQL transition with a durable cleanup receipt.** Reset retains the business record and rotates runtime identity. Deleting an annex removes it from the catalogue. The transition detaches historical bills and releases file usages atomically. A leader cleans the exact retired checkpoint, Store namespaces, pending keys and proven orphan files in restartable phases. Idempotent request receipts recover lost responses without retiring a later generation. Main cannot be deleted.
- **One accounting and learning contract.** Each discussion gets its own history, context footprint and attributed spend. Account memories, journal and preferences use their existing readers and consent checks. Deferred writes validate their source at publication. Previously paid attempts remain in the account and instance ledgers after retirement. Their association with the retired discussion cannot be restored by a late first write. Live standby settlement and the closing card share a short SQL authority, so either completion order keeps the recap and cost.

## Consequences

The catalogue pages metadata without loading histories or checkpoints. Background producers keep using the account's two spend ceilings and provider retry policy. Existing unscoped requests keep the Main contract, and existing annexes stay available when creation is switched off. A reviewable migration and worker rollout are required before creation is served; the switch is on by default, and an operator sets it off for the duration of a rollout. Returning to the old singleton schema would discard identities once annexes exist, so the downgrade refuses that state. The [technical reference](../technical/SECONDARY_CONVERSATIONS.md) describes the operational rollback and user-visible states.

This decision extends [conversation lifecycle management](ADR-042-Conversation-Lifecycle-Management.md), [background chat runs](ADR-117-Background-Chat-Runs.md), [chat synchronisation](ADR-320-The-Chat-Follows-The-Server-Without-A-Reload.md) and [Live mode](../technical/LIVE_MODE.md).

## Amendment 2026-11-12 — an annex may wait for its first message to give it its title

Creating a discussion asked for a title before a single word of it existed, which is the moment a
person knows least what the discussion will be about. The title is now optional.

- **A flag, not a comparison.** `conversations.title_auto` (migration `dd5668ab9b2c`, false for
  every existing row) marks an annex created without a title. It holds a placeholder in the
  person's declared language (`APIMessages.conversation_untitled`) so the catalogue's `CHECK`
  keeps holding. Reading « still automatic » from the title being equal to the placeholder would
  break on the person typing those very words, and on a language change.
- **The title is the person's own words.** `titles.derive_title` reads the first line of the
  first message that says something, on one line, cut on a word
  (`CONVERSATION_AUTO_TITLE_MAX_LENGTH`). No model is called: adding discussions still creates no
  model call (this ADR's third decision), the title costs nothing, exists before the answer, and
  is recognisable in the list because the person wrote it. A title written by a model would be a
  slot, a spend road and a measure of its own.
- **A typed title is never replaced.** The catalogue takes the derived title through ONE
  conditional `UPDATE` on `title_auto` (`claim_waiting_title`), so the order two writers commit
  in cannot overwrite what a person typed; a rename clears the flag, and so does saving the rename
  form unchanged over the placeholder. A rename begun over the placeholder after the title
  arrived is the existing stale-edit refusal.
- **Said the way a rename is.** The turn offers its archived request to
  `auto_title.title_waiting_discussion` in a short transaction OF ITS OWN, after the archive
  committed. Written inside the archive's transaction, the `conversation_metadata` signal would be
  absorbed by the archive's own `conversation_updated` — one signal per discussion and transaction
  (ADR-320) — and the open discussion's header would keep its placeholder until a reload. The
  price is one conditional statement, paid once per worker and discussion: a discussion never
  goes back to waiting, so each worker remembers the ones it already asked about (a bounded
  set of identifiers) instead of spending a transaction on the turn's latency path at every
  request typed in an annex.
- **What never names a discussion**: Main (its label is fixed), an answer to a question (not a
  subject), an automated run (nobody typed it), a request that could not be archived. A Live
  delegation names its discussion from the person's spoken words, not from the voice model's
  restatement of them.
- **The API stays strict about what is sent.** `title` omitted or `null` asks for an automatic
  title; a blank string is still refused, never read as that request.

Guards: `tests/unit/domains/conversations/test_titles.py`, `test_auto_title.py`,
`test_catalogue_contract.py`; `tests/unit/domains/agents/api/test_turn_preparation.py`; on
PostgreSQL `tests/integration/domains/conversations/test_auto_title.py`; the form in
`ConversationCreateDialog.test.tsx`.

## Amendment 2026-11-13 — the person's words are searched in every discussion, through one door

A person who opened annexes could no longer find in the history search what they had said in
another one, and LIA could not either: a question asked in one discussion had no way to the
words of another. Both now read the account's discussions, and the isolation decided above stays
what it was.

- **One door.** `conversations/discussion_search.search_discussions` reads every ACTIVE
  discussion of the account (a deleted annex is not read) and only what the chat shows (no
  hidden row, no blank progress row), with the history search's own matching (`unaccent` +
  `ILIKE`, LIKE wildcards literal), newest first, the primary key ending the order. It is
  registered `VISIBLE_ONLY` with the `ACCOUNT` scope (`message_readers.py`). Two readers:
  `GET /conversations/me/search` (an opaque, versioned cursor; `has_more`; no total, which an
  `ILIKE` over the whole account would pay for nothing) and the memory agent's
  `search_conversations_tool`.
- **The page of history searches nothing of its own.** `GET /me/messages` lost its `search`
  filter, which read one discussion: two doors would be two readings of « which messages hold
  these words ». A tab still holding the previous browser build sends a filter the API no longer
  reads and lists the newest page instead of matches until it reloads.
- **Isolation is the runtime's.** Nothing of another discussion enters a turn's context,
  checkpoint or Store. The tool reads another discussion only when the turn asks it, and returns
  cited passages — the discussion, who spoke, the minute in the person's zone, an excerpt around
  the words — never a history to continue. Reading the person's own words at their request is not
  distilling a memory: the tool calls no model, stores nothing and is not gated by
  `memory_enabled`.
- **The turn that asks is not its own answer.** Archive-first (ADR-117) stores the question
  before the run; the door leaves out the asking run's `run_id`.
- **One way out of a discussion.** A result found elsewhere opens through the switcher's door
  (`ChatDiscussionHost.open`) under the switcher's rule, one function for both
  (`lib/discussion-leave.leavingCancelsTurn`: mid-turn, only where background runs are enabled).
  The jump crosses the switch in `lib/discussion-jump.ts`, taken once by the discussion it
  names, within `DISCUSSION_JUMP_TTL_MS`, after its history loaded.
- **A page is not a total** (ADR-185): while more results follow, the panel says « the N most
  recent ».
- **Measured, not indexed.** The door reaches the account's messages through the discussion
  index and filters them: 1.1 ms for the heaviest development account (404 messages, a frequent
  word and an absent one alike), linear in the account's size, as the one-discussion filter it
  replaces was in its discussion. A trigram index on `unaccent(content)` is the lever a heavy
  account would call for; it is not added before a measurement asks for it.

Guards: on PostgreSQL `tests/integration/domains/conversations/test_discussion_search.py` and
`test_discussion_search_route.py`; `tests/unit/domains/conversations/test_search_cursor.py`,
`test_messages_pagination.py`; `tests/unit/domains/agents/tools/test_conversation_search_tools.py`;
in the browser `useChatHistorySearch.test.ts`, `ChatSearchBar.test.tsx`,
`discussion-jump.test.ts`, `discussion-leave.test.ts` and the journey
`e2e/smoke/chat-history-search-discussions.spec.ts`.

## Amendment 2026-11-14 — a return comes back to the discussion its act was begun in

A call placed from an annex returned its synthesis to Main: every return door published to Main,
and nothing remembered where the act began. Main stays the place of what LIA brings on its own;
the RETURN of an act the person began in a discussion comes back to that discussion.

- **What returns where** (owner decision 2026-11-14). To the discussion of origin: a third-party
  call and an owner call, in every mode (direct relay, Live delegation, closing); a meeting
  imported from the composer's « + »; a meeting recorded from the header while an annex is on
  screen (the annex shown when the recording starts); a routine started by hand from the chat
  (its result and its notice); the notice that a message reached a peer. Unchanged, to Main:
  reminders, scheduled routine ticks, workboard tickets, messages received from peers, every
  proactive message.
- **One origin, recorded with the act.** `ConversationOrigin` (`core/conversation_target.py`) is
  the discussion AND its revision, taken from the turn's bound source (`current_origin()`, the
  `ConversationRef` that `owned_execution` binds). `phone_calls`, `meetings` and `peer_messages`
  carry it in two nullable columns (`ConversationOriginMixin`, migration `a28ee9d98f8e`), with no
  CHECK across them (ADR-276): an origin is a fact about the act, never trusted as a destination
  by itself.
- **Resolved at publication, under the lock.** `OriginPublication` (`return_publication`) is a
  publication destination of its own. `publication_repository._origin_or_primary` takes the
  account, then the discussion `FOR SHARE`, like Main: a reset or a deletion either commits first
  and the return goes to Main (owner decision: an annex reset during the call has no previous
  generation to receive it), or waits, and retires the generation with the return inside. Never
  a late write into a retired generation, never a discussion of another account. Counted:
  `conversation_origin_returns_total{outcome=origin|retired}` (Grafana « Returns to the
  discussion of origin »).
- **The dispatcher carries it.** `NotificationDispatcher.dispatch(origin=…)` archives in the
  origin while it lives. Both halves of a notification name the annex, never Main: the live event's
  metadata (`with_discussion`) and the push data (`conversation_id`, and `url` =
  `/dashboard/chat?conversation=<id>`, followed by the service worker). A view of Main reads every
  notification naming no discussion as its own.
- **A phone session returns there too.** `VoiceSession.conversation_revision` makes the session's
  rows publish through `OriginPublication` and its turns run in that discussion
  (`turn_selection`), whatever the line (relay, delegation, closing).
- **The toast says where.** A notification naming a discussion that is not on screen names it in
  its toast (« Dans « titre » ») and offers « Ouvrir » through the switcher's door, only where
  leaving cancels nothing, asked again at the click (`lib/notification-discussion.ts`,
  `useChatServerSync`). A notification naming none went to Main: seen from an annex, its toast
  says « Dans « Principale » » and opens Main, a reminder's included. The browser's live-event
  boundary now accepts the whole `proactive_*` family it routes by prefix: listing three members
  had refused since 2026-10-20 every other task's event (a call's return, a meeting's minutes, a
  peer's message), with no toast.
- **The bill follows the return.** A call's or a meeting's spend is filed before any discussion
  is known, and a bill naming no discussion shows under Main alone: written in an annex, the
  return's bubble showed no cost, and no discussion's totals counted it. The door writing a
  run's words names the bill's discussion when none is named (`conversations/run_bills`, from
  the notification dispatcher's archive and the voice relay, an annex only while its generation
  lives: the relay reads the generation the turn's admission reads, `VoiceSession.turn_selection`,
  a browser session's reservation as a call's annex). A bill already named keeps its discussion;
  past bills are not rewritten, since a bill naming none may be legacy or detached by a reset.

Guards: on PostgreSQL `tests/integration/domains/conversations/test_origin_publication.py` and
`test_run_bills.py`; `tests/unit/domains/conversations/test_return_target.py`,
`tests/unit/infrastructure/proactive/test_fcm_payload_contract.py`,
`tests/unit/infrastructure/proactive/test_notification_run_bill.py`,
`tests/unit/infrastructure/scheduler/test_voice_relay.py`,
`tests/unit/infrastructure/scheduler/test_phone_relay_runner.py`,
`tests/unit/infrastructure/scheduler/test_scheduled_action_notices.py`; in the browser
`useChatServerSync.elsewhere.test.ts`, `notification-discussion.test.ts`,
`useNotifications.helpers.test.ts` and the journey `e2e/smoke/chat-return-elsewhere.spec.ts`.

## Amendment 2026-12-04 — PostgreSQL attests a dead worker, and whoever needs what it held frees it

**Measured.** A worker that stops cleanly closes what it holds (the ADR-117 amendment of the same
day). One killed outright — SIGKILL after the stop grace period, the out-of-memory killer, a
segfault, a power cut — runs no close, and every durable claim it held kept its resource: the
account's turn (a reset refused with 409, a page that reattached to a dead run), its Live session
and an instance awake slot, its coaching or training slot, and the file writes an account's erasure
waits for — each until an operator ran a recovery command a self-hosting person does not know. On
PostgreSQL 16, a session lock held by a process that is then killed is released by the server
22 ms after the signal: the kernel closes the process's sockets, the server ends its session.
That is not a delay read as a death; it is the server stating that the session no longer exists.

**Decision.**

- **Each worker boot holds a session lock for its whole life**
  (`infrastructure/database/worker_liveness.py`), on a connection of its own, in a key space of
  its own (two int4, which no bigint key of the application's other advisory locks can overlap).
  Every acquisition is a TRY: a session waiting on an advisory lock holds a snapshot that
  `CREATE INDEX CONCURRENTLY` waits for. The connection belongs to no pool (a pool's reset unlocks
  every advisory lock), runs in autocommit and holds no transaction, sets no idle cut and asks the
  server for TCP keepalives. Once the lock is taken the connection is never used again: each
  period the holder asks the SERVER, from the application's pool, whether its key is still held,
  and takes a lock reported free back at once, under the same boot. A question nobody answered
  changes nothing, so a frozen event loop or a slow server never ends the session.
- **The server attests each claim when it is created**, in the creating transaction: whether the
  creating boot holds its lock at that instant. `conversation_executions.liveness_attested`
  (migration `e8d1c4a7b902`); `conversation_reservation_work`, `focus_executions`,
  `training_executions`, `account_file_writers`, `rag_file_intents` and
  `attachments.io_liveness_attested` (migration `2185e268af17`). Rows written before this release,
  or by a boot that had lost its session, read false and keep the operator: a rolling deployment
  never reads an old worker's work as orphaned.
- **A death is attested at one door** (`worker_liveness.dead_boots`), and only by a worker that
  cannot itself be the one cut off: never its own boot; only while the server attests its own
  lock in the same transaction; and only once its holder has held that lock without a loss for
  `WORKER_LIVENESS_SETTLE_PERIODS` periods. A server restart frees every lock at once; a living
  holder takes its own back within four periods of the server answering again, so none is read
  dead before it had that time. The reading takes the key SHARED for its transaction, so two
  concurrent readings of one dead boot both read it gone. Outside the door, only the code that
  creates a claim reads a lock (`test_orphan_work_guard.py`).
- **Whoever needs what a claim holds frees it** — no sweep, no age — with the operator's own
  transition, for the attested claims of dead boots alone, in a transaction of its own taken
  before the caller holds any lock, owned through cancellation and never raising
  (`worker_liveness.recover_or_leave`):

  | Claim | Who needs it | What is done |
  |---|---|---|
  | a turn | the account's next admission; a reset or deletion of one of its discussions; its erasure | `orphan_recovery`: quarantined and committed under the owner lock, its Redis writes revoked, closed and settled (`execution_release.close_quarantined`, the operator's door) WITHOUT reading the lock again |
  | a Live contribution | the next Live start or reset (`prepare_live_retirement`), a training Live start or run, the erasure; a start or wake finding every awake slot taken (`make_room_for_live`) | `live_orphans`: the dead contributions closed; the reservation closed when it was closing, quarantined, or never finished opening — nobody received that session; a running session otherwise keeps its browser and gives back only a slot whose release was requested; its Redis record released after the commit |
  | a coaching or training slot | the account's next request, before it reserves; any account's when the instance is full | the operator's `close_stopped_worker` transition (`operator_closed` stays false: no operator attested it) |
  | an upload, a writer of the account's directory, a RAG path | the account's erasure (`AccountCleanupPort.release_orphan_work`, before any lock); a RAG cleanup, within the spaces it waits for (all of them for the maintenance sweep) | `account_cleanup_runtime.release_dead_file_work`, `file_lifecycle.release_dead_file_effects`: an upload becomes a failed one, a writer is released, a path is retired — kept when its document was published |

- **Reading writes nothing**: the account's occupancy reads as none when its turn was left by a
  dead attested boot (`snapshot_for_owner`), so the interface no longer reattaches to it.
- **Nobody holds the account's lock across its erasure** (2026-12-13): the unverified-signup
  purge did, so the release waited for its own caller until the lock timeout, then skipped (30 s
  and an error at every purged signup in production). A caller now hands its policy to the
  deletion (`AccountDeletionService.delete_account(still_eligible=…)`), rechecked with the
  deletion's own preconditions under its lock at both decision points
  (`tests/integration/domains/conversations/test_account_cleanup.py`).
- **Told**: `lia_orphan_work_recovered_total{work}` (`OrphanWork`, every kind exported at zero and
  counted somewhere, guarded), the event `orphan_work_recovered`, a panel, and the alert
  `OrphanWorkRecovered` — each recovery is a worker that died mid-work, whose cause is an
  operator's question. `ORPHAN_WORK_RECOVERY_ENABLED` (on by default) removes every recovery,
  never the lock or the attestations, so switching it on later covers the work already under way.

**What does not change.** A death is still never inferred from a delay: this is the end of a
session, attested by the server. An unknown stop still goes to recovery: a claim nobody attested,
and a worker alive but blocked (its session exists), keep the operator path — so does a Live
contribution a LIVING worker quarantined as « unknown ». The proof is that the SESSION is gone,
not that the process is. Safety rests on the fences already in place: a freed turn refuses every
guarded write and heartbeat of its former owner; a freed slot its dispatch, publication and close;
a closed contribution every later act on the session; a freed file claim its publication. A false
reading interrupts work and never lets two writers share a resource — except for bytes a writer
puts on disk outside the database: a writer cut from its liveness session alone, past the settle
time, could still finish a file after its claim was freed. No such cut was ever observed: it needs
that one connection lost while the process keeps working, longer than its holder's next period.

**Lost.** An operator's chance to look before an attested claim is released. It protected nothing
more than this: the operator's transitions reconcile no provider outcome either, and the recovery
records `provider_outcome="unresolved"` as they do.

**Costs and constraints.** One persistent PostgreSQL connection per worker (two while a lost
session is not yet ended), in the connection budget and its floor, and one short reading per
period on the pool. Each claim's creation reads one lock in its own transaction. A worker attests
no death during its first settle time (`WORKER_LIVENESS_SETTLE_PERIODS` periods of
`WORKER_LIVENESS_CHECK_SECONDS`): a person who asks within that time after a restart meets the
occupant as before, and the next ask frees it. A transaction-pooling PgBouncer cannot
carry a session lock: the liveness connection must reach PostgreSQL directly.

Proved on real PostgreSQL and Redis: the door (`test_dead_boots_door.py`: no holder, not settled,
its own lock reported free, switched off, a lost lock taken back at once and settling anew, an
unanswered question leaving the lock as it was); each kind — a turn
(`tests/integration/infrastructure/streaming/test_orphan_recovery.py`, a real process killed
outright in `test_orphan_recovery_process.py`, and the incident's own route in
`test_orphan_recovery_reset.py`: the Main's reset answers 200 again, its 409 back with the
recovery switched off), a Live session (`test_live_orphans.py`), a coaching slot
(`test_focus_orphans.py`), a training slot (`test_training_orphans.py`), file work
(`test_file_work_orphans.py`) — each with a living boot untouched, an unattested claim kept, the
former owner fenced and the switch; every safety condition broken on purpose was caught by its
test. Guards: `test_worker_liveness_guard.py` (one door, only `pg_try_` acquisitions),
`test_orphan_work_guard.py`, `test_worker_liveness_lifecycle.py`, `test_shutdown_order.py`,
`test_connection_budget.py`. Design and measurements:
[the liveness design](../superpowers/plans/2026-12-04-execution-liveness-proof-design.md).

## Amendment 2026-12-10 — a reset or a delete no longer removes what was said

A reset and a delete remain one SQL transition with a receipt, and still remove the
discussion's archived messages, its waiting words and its runtime. What they no longer do is
remove what was said from LIA's records: since
[ADR-416](ADR-416-What-Was-Said-Is-Kept-Beyond-Its-Discussion.md), every archived message is
also kept, as words, in the account's exchange history, which holds no link to the
discussion. The transition does not read that table and cannot reach it; the history is
governed by its own switch, its own count of days and its own erasure. The confirmations of
both acts say where the words stay. Proof on PostgreSQL, through this lifecycle:
`apps/api/tests/integration/domains/conversations/test_exchange_history_db.py`.

## Amendment 2026-12-18 — a routine runs in the discussion it names

The owner asked for a place to say where a routine runs: « L'utilisateur peut sélectionner une
discussion existante ou définir une nouvelle discussion qui sera créée à la première exécution. Si
la discussion sélectionnée ou définie a été supprimée elle sera automatiquement recréée. Si la
discussion sélectionnée ou définie a été renommée entre temps : aucun impact. » Scheduled ticks
went to Main (decision above, amendment 2026-11-14); they now go to the discussion the routine
names, Main when it names none. The [analysis](../superpowers/plans/2026-12-18-routine-discussion-cible-analyse.md)
records the verified facts and the alternatives.

- **Held by identity, with the name it is made under.** `scheduled_actions` carries
  `target_conversation_id` (a foreign key that sets NULL) and `target_conversation_title`
  (migration `1f6c3e8a9b27`). Both NULL: Main. A name alone: a discussion to create at the next
  run. An identity holds its name too (`ck_scheduled_actions_discussion_named`, one column; the
  key's action nulls the identity alone, which it accepts: ADR-276). A rename keeps the identity,
  so it changes nothing; every reader shows the discussion's CURRENT name, one read per listing
  (`ScheduledActionService.describe`, the studio's, the hub's and the assistant's door).
- **A name is resolved where the person sees it, once.** `discussion_target.choose_discussion`
  answers at the save of the form and at the preparation of the assistant's card, whose
  confirmation then writes the discussion it named: an id must be one of the account's live side
  discussions (`routine_discussion_unavailable`); a name designates the live side discussion
  bearing exactly it, several bearing it is refused (`routine_discussion_ambiguous`; the
  assistant's tools answer `DISAMBIGUATION_REQUIRED` and `NOT_FOUND`), none bearing it is
  created at the first run. Nothing is created at the save.
- **A deleted discussion is recreated under its last name.** The deletion writes the
  discussion's last name into the routines that hold it, in the same SQL transition and before
  the title is erased (`infrastructure/routine_discussion_names.py`). At the tick,
  `infrastructure/scheduler/routine_discussion.py` takes the owner's lock, rereads the pair,
  runs in the discussion while it lives, else creates it (`add_secondary`, audited
  `source: routine`) and binds in ONE conditional `UPDATE` every routine of the account waiting
  on that deleted identity or that name: two ticks make one discussion. A discussion reset
  between the choice and the admission is chosen again once; creation switched off runs the
  tick in Main.
- **What a tick sends goes there.** Its result, its failure notices and the proposal of a
  routine that asks first (its link opens that discussion with its intent). The usage-ceiling
  notice is the account's and stays in Main. A link to a discussion deleted before the click
  opens nothing; the next tick recreates it and proposes again.
- **A run asked in the chat answers where it is asked** (owner decision 2026-12-18: « pour le
  lancement à la main : on exécute dans la discussion courante, plus logique »): the 2026-11-14
  return to the discussion of origin is unchanged, and the assistant's card for a run never
  names the routine's own discussion. « Tester » from the settings is a scheduled-like run: it
  goes where the ticks go.
- **The name is the person's data.** It is a column of the routine: exported, erased and
  classified with it.

Guards: on PostgreSQL `apps/api/tests/integration/domains/scheduled_actions/test_routine_discussion_pg.py`,
`apps/api/tests/integration/infrastructure/test_routine_discussion_resolution_pg.py` (two
concurrent ticks, one discussion) and `apps/api/tests/integration/test_application_routine_discussion.py`;
`apps/api/tests/unit/infrastructure/scheduler/test_scheduled_action_executor.py`,
`test_scheduled_action_notices.py` and the routine cards
(`apps/api/tests/unit/domains/agents/application/cards/test_routine_cards.py`); in the browser
`ScheduledActionsSettings.test.tsx`, `routine-discussion.test.ts` and the journey
`apps/web/e2e/smoke/routine-discussion.spec.ts`. The [technical reference](../technical/SECONDARY_CONVERSATIONS.md)
and [the routines' document](../technical/SCHEDULED_ACTIONS.md) describe the user-visible states.
