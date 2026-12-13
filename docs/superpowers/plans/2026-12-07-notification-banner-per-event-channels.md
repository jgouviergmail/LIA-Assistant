# Notification banner and per-event channels — Implementation Plan

> **For agentic workers:** executed INLINE by the owner's request (no subagent), lot by lot, TDD,
> with a cold adversarial review at the end of every lot. Steps use checkbox (`- [ ]`) syntax.

**Goal:** every event LIA notifies about gets three switches the person sets — Push (devices, iOS relay,
ntfy, Telegram), Toast (in-app, every page), Banner (a persistent dark-yellow strip under the header,
shared across devices) — and the banner lists what is still unread, with « open », « mark as read »,
« mark all as read ».

**Architecture:** ONE registry (`NotificationEvent`) and ONE policy door (`channels_for`) read by the
five delivery chains (dispatcher, reminders, proactive discussions, SMS, routines). The banner is a
server-side queue of POINTERS (`notification_notices` → chat message or SMS, `ON DELETE CASCADE`),
signalled after commit on the existing SSE channel (`notices_changed`), never a third EventSource.
Preferences are per account, overrides only, one atomic upsert per switch.

**Tech stack:** FastAPI, SQLAlchemy 2 async, Alembic, PostgreSQL JSONB, Redis pub/sub; Next.js 16,
React 19, zustand, sonner, Tailwind v4, vitest, Playwright.

**Spec:** the analysis and the owner's decisions of 2026-12-07 (conversation), recorded in memory
`project_notification_banner_per_event_channels_2026_12_07.md`; the ADR (ADR-406) is written in Lot 9
with the maps, so the shared tree's `lint:docs` never sees a half-declared ADR.

## Global Constraints

- Owner decisions: Q1 every channel ON by default; Q2 three INDEPENDENT switches (reading B), toast and
  banner cumulate, toasts on every page; Q3 the companion badge = the exact pending banner count;
  Q4 mustard identical in light/dark/OLED, near-black text, ONE line on a phone, TWO on a computer;
  Q5 Telegram follows the event's Push switch, no banner on Telegram.
- Outside the grid (system, unchanged): new sign-in (Security), broken connector (red banner),
  admin broadcasts (modal), account export ready.
- A switch removes a CHANNEL, never the record: the chat archive and the « Alertes » hub never change.
- No new SSE connection; a toast/banner decision is made ONCE server-side and stamped in the live event
  (`toast`) and the push data (`toast: "true"|"false"`).
- No LLM call, no prompt change; no token cost except the two assistant tool manifests (Lot 8).
- Backend files stay under 600 logical SLOC (`notifications/router.py` is at 512, `users/models.py`
  at 578): new modules, never growth of those two. CC ratchet: no new function over 15.
- i18n: 6 locales (en, fr, de, es, it, zh), zh `_one` duplicated; labels resolved client-side.
- PII: no content above DEBUG in logs; previews only in the authenticated owner's API answers.

## Review Focus

1. A notification arriving while the SAME notice is dismissed on another device → no resurrection
   (idempotent delete, unique pointer, `ON CONFLICT DO NOTHING`).
2. « Mark all as read » must never swallow a notice that arrived after the list was read (`up_to`
   bound = the server's `as_of`).
3. Conversation reset / annex deletion / SMS erased while the banner shows its notice → the notice
   vanishes (cascade) and « open » on a stale one says « gone », never a crash.
4. The chat composer stays inside the viewport with banner + recorder + radio at 320/390 px.
5. An SMS account that had `push_enabled=false` keeps EXACTLY today's behaviour (no push, no toast).

---

## Lot 1 — Registry, preferences, storage

**Files:** create `domains/notifications/events.py`, `preferences.py`, `preference_repository.py`,
`channel_policy.py`, `preferences_router.py`, `preferences_schemas.py`; modify `models.py`
(`NotificationPreference`, `NotificationNotice`), `api/v1/routes.py`, `core/config/` (setting
`notification_banner_enabled`), `core/constants.py`, `users/user_data_map.py`, `.env*.example`,
`startup/registries.py`; migration `…_notification_channels_and_notices.py` (both tables + SMS data
migration). Tests under `tests/unit/domains/notifications/` and `tests/integration/domains/notifications/`.

**Interfaces (produced):**
- `NotificationEvent(str, Enum)`: heartbeat, interest, discussion, reminder, routine, weather_alert,
  media_airing, sms, peers, phone_call, workboard, meeting, incident.
- `NotificationChannel(str, Enum)`: push, toast, banner. `NotificationGroup(str, Enum)`: initiative,
  scheduled, messages, work, administration.
- `EVENT_SPECS: Mapping[NotificationEvent, EventSpec(group, superuser_only)]` (display order).
- `TASK_TYPE_EVENTS: Mapping[str, NotificationEvent]`, `TASK_TYPES_OUTSIDE_GRID: Mapping[str, str]`
  (reason), `event_for_task_type(task_type) -> NotificationEvent | None` (raises
  `UndeclaredNotificationTaskType` on an undeclared one), `assert_notification_registry_completeness()`.
- `ChannelChoice(push, toast, banner)` frozen; `choice_from(overrides, event) -> ChannelChoice`.
- `NotificationPreferenceRepository(db).overrides_for(user_id) -> dict[str, Any]`,
  `.set_channel(user_id, event, channel, enabled) -> dict[str, Any]` (one atomic upsert merge).
- `channels_for(db, user_id, event: NotificationEvent | None) -> ChannelChoice` (None → push+toast,
  no banner; banner forced off when `notification_banner_enabled` is false).
- `GET /notifications/preferences` → `NotificationPreferencesView`; `PATCH /notifications/preferences`
  (`{event, channel, enabled}`) → `EventChannelsView`.

- [ ] Tests first: registry completeness; every producer task type declared (AST guard over dispatch
  calls, dynamic sites listed with their values); `choice_from` tolerance (non-bool ignored, unknown
  keys ignored, defaults ON); router GET/PATCH (unknown event/channel → 422); PostgreSQL: two
  concurrent `set_channel` on different keys both survive; migration up/down; SMS data migration
  (`push_enabled=false` → `sms: {push:false, toast:false}`, key stripped, other keys untouched).
- [ ] Implement, run targeted tests, `task lint:backend`, migration replay-check.
- [ ] Cold adversarial review.

## Lot 2 — The notice queue

**Files:** create `domains/notifications/notices.py` (door), `notice_reader.py` (page + exact total in
ONE statement, previews), `notice_router.py`, `notice_schemas.py`, `notice_signal.py` (after-commit
`notices_changed`); modify `conversations/message_readers.py` (declare the reader), metrics module.

**Interfaces:**
- `post_notice(db, *, user_id, event, message_id=None, sms_message_id=None) -> bool` (insert or
  nothing, trims beyond `NOTIFICATION_NOTICES_MAX_PER_USER`, arms the signal).
- `GET /notifications/notices?limit=` → `NoticePage{items, total, as_of}`; `DELETE
  /notifications/notices/{id}` → 204; `POST /notifications/notices/dismiss` `{up_to}` → `{dismissed}`.
- `NoticeView{id, event, created_at, preview, preview_truncated, sensitive, title, target, snooze}`,
  `target` = chat `{conversation_id, message_id, message_created_at}` | sms `{message_id}`.

- [ ] Tests first (PostgreSQL): cascade on message delete / conversation reset / SMS delete / account
  delete; duplicate post → one row; cap trimming; ordering keyset + exact total; dismiss-all bounded by
  `up_to`; foreign id → 204 and nothing deleted; SMS notices filtered when SMS is unreadable; signal
  only after commit, none after rollback.
- [ ] Implement, review.

## Lot 3 — The five delivery chains

**Files:** modify `infrastructure/proactive/notification.py` (+ extracted `delivery_channels.py`),
`scheduler/reminder_notification.py`, `reminder_delivery.py`, `proactive/discussion_delivery.py`,
`proactive/discussion_persistence.py`, `domains/sms/notifications.py`, `domains/sms/preferences.py`,
`scheduler/ingestion_delivery.py`, `ingestion_transport.py`, `scheduler/scheduled_action_notices.py`,
`scheduled_action_executor.py`; SMS assistant schemas; `runner.py` comment; metrics.

- [ ] Tests first, per chain: push OFF → no FCM/relay/ntfy/Telegram, archive + live event unchanged;
  toast flag stamped identically in the live event and the push data; banner ON → one notice pointing
  at the archived row (routine: the answer found by its run id); explicit caller `push_enabled=False`
  still wins; SMS: blocked sender → nothing; push OFF → live signal still sent with `toast=false`.
- [ ] Implement, review.

## Lot 4 — Front data layer

`lib/notifications/events.ts` (order, group, Lucide icon, availability), `stores/noticeStore.ts`,
`hooks/useNotices.ts`, `hooks/useNotificationPreferences.ts`, `useNotifications.ts` (`notices_changed`
→ store; `toast` flag parsed; dead `subagent_result` removed), backend↔front sync test.

## Lot 5 — The banner

`components/notices/NoticeBanner.tsx` + slot (sticky `top-16`, publishes `--notice-banner-h`), tokens
`--color-notice*` + contrast guard + design readme deviation, layout placement, height consumers
(chat, settings rail, workbench) and recorder/radio offsets, companion badge = pending total, gaze
target, i18n.

## Lot 6 — Toasts on every page

One toast door used by the chat sync and the companion, honouring `toast`, keeping reminder « later »,
SMS Open/Reply/Delete, annex placement; off-chat « open » = chat jump.

## Lot 7 — Settings grid

`components/settings/NotificationEventSettings.tsx` in `NotificationSettings` (3 switches per row,
`busy`, availability, hints), SMS push switch removed from `SmsSettings`/`SmsConfirmation`/types.

## Lot 8 — Assistant parity

`get_lia_notification_preferences_tool`, `update_lia_notification_preferences_tool` (catalogue,
operations, effects labels × 6), SMS tool schema without `push_enabled`, registry smoke test.

## Lot 9 — Observability, documentation, gates, proofs

Metrics panels; ADR-406 + amendments (202, 328, 357, 358, 391) + ADR_INDEX + INDEX + maps × 6; guides,
FAQ × 6, knowledge corpus, NTFY, SMS, heartbeat docs, proactive-task template; CLAUDE.md lines →
`docs:sync-agents`; env templates; full gates one at a time; Playwright journeys; captures light/dark/
OLED × desktop/390/320.

## Progress log

- 2026-12-07 18:50 — plan written; Lot 1 starts.
- 19:30 — Lots 1-3 DONE (backend). Migration `d720f0ec4fd3` applied in DEV only. Facts to keep:
  - `infrastructure/proactive/channel_decisions.py` is the chains' adapter: `decide_channels(db, …)`
    (SAVEPOINT, fail-open to the defaults), `decide_channels_now(user_id, event)` (own session),
    `queue_notice(…)` (SAVEPOINT, never costs the record), `event_of_task_type` (raises outside prod).
  - Live events and pushes carry `FIELD_TOAST` (`core/field_names.py`): bool in SSE, "true"/"false" in
    FCM data. SMS SSE now ALWAYS leaves (lists follow); devices/ntfy only with push on; banner notice
    queued at fan-out (`_expand`), a push switched off later cancels pending device destinations.
  - `SmsPreferences.push_enabled` REMOVED (grid row `sms`); `from_stored` drops the retired key.
  - Routine answer → notice via `domains/conversations/run_answers.answer_of_run` (declared reader),
    written LAST in `notify_result` (ADR-304), best-effort in a SAVEPOINT; `TickEnd.run_id`.
  - `sync_signal` now rides the generic `infrastructure/database/commit_signals.py` (also notices).
  - `plain_text_for_notification` moved to `domains/agents/display/plain_text.py`.
  - user data map family `user_data_map_notifications.py`; boot validator raises
    `StartupCompletenessError` from `events.py`.
  - Gates: lint:backend green; targeted unit+integration green; metrics NOT yet added (Lot 9).
- 21:15 — Lots 4 and 5 DONE (front). Facts to keep:
  - `lib/notifications/events.ts`: registry mirror (sync test `test_notification_events_frontend_sync.py`),
    `OFFERED` decision table (interests/discussions read the capability map, offered when it says
    nothing), `noticeBannerOffered(config)`, unknown event → `NOTIFICATION_FALLBACK_ICON` +
    `notices.event_fallback` (a newer server must never break the layout).
  - `useNotices`: `dismiss`/`dismissAll` resolve whether the server agreed; the last loaded notice
    while more remain re-reads the page. `useNotificationPreferences`: each answer settles ONLY its
    own switch (answers may come back in any order).
  - Banner: `components/notices/NoticeBanner{,Slot}.tsx`, fixed mustard tokens `--color-notice*`
    (in `@theme` only, measured in `design-contrast.guard.test.ts`), `notice` button variant,
    sticky first in `<main>`; `--dashboard-bars-h` (globals.css) = notice + recording + radio,
    read by chat shell, settings rail, workbench, News aside, pinned workboard lanes.
  - « open » = `lib/notifications/notice-open.ts` + `subscribeDiscussionJumps` (a jump left for the
    discussion already on screen is taken at once). « later » reuses the toast's
    `useReminderSnoozeAction` (its `onClick` now resolves whether the reminder was postponed);
    backend `NoticeSnooze.short_minutes` added.
  - Companion badge = banner's exact total (store `total`), reception kept while the banner listens.
  - i18n: `notices.*` (16 keys) + `notifications.events.<event>.label` × 6 locales.
  - e2e `smoke/notice-banner.spec.ts` WRITTEN, NOT RUN: the dev server is HTTPS, the hermetic
    harness needs the container production build (README recipe) — run once in Lot 9 with the
    other new journeys and the captures.
- 22:05 — Lots 6 and 7 DONE. Facts to keep:
  - ONE toast door `hooks/useNotificationToasts.ts` (builders = the route handlers' own
    signatures, stable identity, keyed toast ids so two listeners — World page: companion +
    embedded chat — update one toast). The router passes `shown` = `n.toast !== false` as each
    handler's last argument; the SMS toast reads `signal.toast`.
  - Off the chat the companion toasts too (« open » → `discussionRoute(notificationAnnexOf(…))`,
    `lib/notification-discussion.ts`); its channel now stays open off the chat whatever the avatar
    does, so the listener counters (mail analysis, notices) and `smsEnabled` were dead → removed.
  - Grid `components/settings/NotificationEventSettings.tsx` at the end of `NotificationSettings`;
    phone: switches under the words, `sm+`: columns. SMS push switch gone (types, confirmation,
    settings → link to the grid); i18n `notifications.{grid,channels,groups}`, event `title`/`hint`,
    `sms.notifications_*`, search keywords.
  - TRAP: never `prettier --write` a folder in this shared tree (undone by an index triage).
- 22:35 — Lot 8 DONE + owner's layout requests. Facts to keep:
  - Operation `notification_preferences.read/.update` (`application/notification_preference_spec.py`,
    `_schemas.py`, `notification_preferences.py`): reversible via `CONFIRMATION_FREE_FIELDS`
    (`{"changes"}`), before/after keyed under `changes` (the field the UI invalidation names),
    CAS under user + grid row locks, written through `NotificationPreferenceService.switch`; resource
    `notification_preferences` (backend Literal + `types/application-state.ts`, the grid re-reads).
    Semantic census: every new field classified (no new debt; 2 stale SMS entries removed).
  - Tools in `tools/application_notification_tools.py`, manifests in `notification_catalogue.py`,
    labels `execution.steps.*` + `effects.labels.app.*` (6 locales, both sides).
  - Owner requests 22:10-22:23: section renamed « Notifications »; three nested panels (devices,
    ntfy, by event); one sub-panel per group; grounds alternate (devices/ntfy rows → card, phone
    cells → page ground); desktop group title on the channels' header row; phone: 3 equal cells.
- 23:10 — Lot 9 in progress. DONE: metrics (`notification_channel_withheld_total`,
  `notification_notices_posted_total`, `notification_notices_dismissed_total`, row on dashboard 13);
  ADR-406 + amendments 202/328/357/358/391, ADR_INDEX, INDEX, living maps (stamped), counts synced,
  CLAUDE.md pointer + AGENTS.md; guides (heartbeat, proactive checklist, HEARTBEAT_AUTONOME, SMS),
  knowledge corpus, FAQ settings q35 x 6; gates green: lint:backend, lint:frontend, doc instruments
  (with unstaged files), semantic census. TRAP met: Python `write_text` on Windows writes CRLF; 104
  working files normalised back to LF (git content unchanged). `task lint:docs` / `docs:maps` report
  ADR-406 `nofile` until the owner STAGES the new files (index-based by design).
  e2e WRITTEN, NOT YET RUN: `smoke/notice-banner.spec.ts`, `smoke/notification-settings.spec.ts`
  (grounds measured, phone cells, desktop header row), `smoke/ntfy-settings.spec.ts` adapted.
- 23:20 — Gates, continued. GREEN: lint:hygiene, lint:ci-parity, lint:i18n, lint:observability,
  lint:lockfiles, lint:docs (index: the owner staged the work, ADR-406 included), release:check
  (after `release:sync-counts`: the FAQ count quoted by README and GETTING_STARTED went 658 -> 659),
  test:markers (79 520 collected), 65 integration tests (notices, preferences, channels migration,
  proactive push delivery, SMS actions/worker/erasure/migration/cross-surface, hub counts).
  DEFECT FOUND AND FIXED: `tests/unit/domains/interests/test_sources.py` imported
  `markdown_links_to_plain` through `infrastructure/proactive/notification.py`, which no longer
  re-exports it since `plain_text_for_notification` moved to `display/plain_text.py` (Lot 3): it now
  imports the function from its owner. Caught by the marker gate's collection, missed by the targeted
  suites run per lot.
  e2e journeys aligned with the change: `sms-settings.spec.ts` no longer drives the retired SMS push
  switch (its failure/retry/focus oracle moved to the assistant switch, plus the link to the grid);
  four SMS journeys' mocks drop `push_enabled`, which the API no longer sends; `ntfy-settings.spec.ts`
  reads its panel by role; `notice-banner.spec.ts` text lengthened so the two-line clamp is tested.
  Docs: NTFY (push switch decides devices/ntfy/Telegram for grid events), CHANNELS_INTEGRATION (fr),
  DATABASE_SCHEMA (two tables, wording checked against the models).
- 23:45 — Full suites. Vitest: 1 936 files, 26 494 tests, all green. Backend unit fast: 70 145
  passed, 3 FAILED, all three real and now fixed:
  1. `test_coupling_cycles_ratchet_guard`: two NEW runtime cycles, `agents<->notifications` (the
     assistant's grid tools imported the grid's service; `notifications` already imports `agents`
     for `load_prompt` and `session_watch`) and `notifications<->peers` (`peers` named its event
     from the registry; `notifications` already reads `PeersRepository` for the hub counts). Fix
     (F009 doctrine, `habits/usage_ports` pattern): the registry moved WHOLE to
     `domains/shared/notification_events.py` (it imports no domain; 33 importers rewritten, its three
     tests moved to `tests/unit/domains/shared/`), and the tools reach the grid through a named port,
     `domains/shared/notification_grid.py` (`Grid`, `GridRow`, `NotificationGridDoor`), whose door
     (`notifications/assistant_grid.AssistantGridDoor`, the settings' own service, plus
     `NotificationPreferenceRepository.lock_for`) the boot installs and asserts
     (`registries._install_notification_grid`). New tests: a missing door is an error never an empty
     grid, the boot installs the settings' door, the projection keeps every field. ADR-406 decision 8
     + consequence; CLAUDE.md pointer, guide, checklist and web comment follow the path.
  2. `test_demo_instance_exposed_routes`: the five banner/grid routes became reachable on the public
     demonstrator. Recorded as a decision under the file's doctrine (a visitor reaches every feature
     their own account owns): session-bound, the visitor's rows only, no spend, no outside call.
  3. `test_tsconfig_dist_dirs_guard`: the e2e build appended `.next-e2e` globs to
     `apps/web/tsconfig.json`; removed (working tree and index now equal HEAD).
  Also fixed: FAQ answers still naming « Notifications push » (rappels q5/q9, heartbeat q2 rewritten
  for the grid, scheduled_actions q12, self_hosting q13) and the SMS page's retired immediate push
  (settings q31/q33), six languages, plus the knowledge corpus (03, 07, 10, 29).
- 00:10 (08/12) — Browser proof and the two runs the machine stopped.
  e2e (production bundle in lia-web-dev, Playwright 1.64 image, 17 files): 110 tests, 109 passed,
  1 FAILED, a real defect: axe measured the unfolded headline's time at 4.34:1 on the HOVER tone
  (the pointer that unfolded it stays on it). The guard measured secondary words at rest only: the
  pair « secondary words on a control under the pointer » is added (red at 4.37), and
  `--color-notice-muted` goes from oklch(36% 0.06 78) to oklch(33% 0.06 78) (4.91 under the
  pointer, 6.10 at rest). Looking at the captures found a second one: the banner's control glyphs
  were drawn in the person's icon style (Fluent's fixed blues on the mustard); the banner is now
  wrapped in `MonochromeIcons` (owner rule 2026-11-11), with a test (red first: `fluent`).
  Both stopped by Claude Code for low system memory: the backend re-run (orphan `task` tree kept
  running, stopped by hand) reached 96 % with 49 failures, all in subprocess/import-order tests;
  the 18 files rerun alone on a calm machine: 265 passed (memory pressure, not code). The e2e
  container finished on its own before it could be stopped (status above, `.last-run.json`).
  NOT RE-RUN, waiting for the owner's go (the system asked not to restart them unasked): a full
  backend unit pass after the cycle fix, and the e2e banner journey on a rebuilt bundle (proof in a
  browser of the two banner fixes). `.next-e2e` is left in apps/web for that rebuild (delete it
  from INSIDE the container if not needed: its standalone tree links node_modules).
