# ADR-406: Each event has its channels, and a banner keeps what is unread

**Status:** Accepted, 2026-12-07. Owner request of 2026-12-07 and its decisions Q1 to Q5:

- **Q1** — every channel of every event is on by default;
- **Q2** — three independent switches per event, push, toast and banner; toast and banner add up,
  and toasts show on every page;
- **Q3** — the companion's badge is the banner's exact unread total;
- **Q4** — the banner is mustard in every theme and mode with near-black words, one line on a
  phone and two on a computer;
- **Q5** — Telegram follows the event's push switch; the banner exists in the app only.

Journal: [the plan](../superpowers/plans/2026-12-07-notification-banner-per-event-channels.md).
Amends [ADR-202](ADR-202-Reading-Has-Its-Own-Place.md),
[ADR-328](ADR-328-Heartbeat-Without-A-Daily-Quota.md),
[ADR-357](ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md),
[ADR-358](ADR-358-Independent-Proactive-Discussions-And-Native-Delivery.md) and
[ADR-391](ADR-391-Ntfy-Brings-The-Notifications-To-Any-Device.md).

## Context

Five delivery chains tell the person something: the proactive dispatcher (initiatives,
interests, routines, weather alerts, films on TV, connections, calls, workboard, meetings,
incidents), the reminders, the proactive discussions, the received SMS and the routines'
results. Each chose its channels alone. A person could switch off the SMS push and nothing
else; the per-task push setting had been withdrawn on 2026-08-05 (ADR-328). Once notifications
became numerous, the owner wanted the say over each kind, and a place where nothing unread is
lost when a toast passes unseen.

## Decision

1. **One registry, one door.** `domains/shared/notification_events.py` declares every event
   (`NotificationEvent`), its section of the grid and whether only an administrator receives it;
   `TASK_TYPE_EVENTS` maps every proactive task type to its event, the boot refuses an
   incomplete registry, and an undeclared task type raises outside production. Every chain asks
   ONE door, `channel_policy.channels_for` (through `infrastructure/proactive/channel_decisions`),
   for the person's three channels. A notification outside the grid (a sign-in, a broken
   connector, an administrator's broadcast, an export) keeps its channels.
2. **Overrides only, one switch per write.** `notification_preferences` stores what the person
   switched, `{event: {channel: bool}}`, merged by ONE atomic upsert per switch: two devices
   flipping two switches never undo each other. A switch removes a channel, never the record:
   the message is still archived in its discussion and listed in the alerts, and what LIA spends
   on it is unchanged.
3. **The decision is stamped.** A live event carries `toast` (a boolean) and a push carries
   `toast: "true"|"false"`: the open app shows the toast the person chose, on every page,
   through ONE toast door (`hooks/useNotificationToasts.ts`, keyed by what it announces so two
   listeners update one toast). Telegram, ntfy and the devices follow the push switch.
4. **The banner is a queue of pointers.** `notification_notices` points at a chat message or a
   received SMS (`ON DELETE CASCADE`, one target, unique per target), bounded per account. A
   notice is queued in the archive's transaction, never at the cost of the archive; the page and
   its exact total come from one statement; « mark all as read » is bounded by the page's
   `as_of`. A change is said after commit on the person's existing channel (`notices_changed`),
   never on a new connection.
5. **The banner stands under the header on every page.** Sticky, it publishes its measured
   height; whatever sits or sticks below the header reads the stacked bars,
   `--dashboard-bars-h`. Its mustard is the fourth fixed-palette chrome element, measured in
   `design-contrast.guard.test.ts` (every pair at rest and under the pointer); its glyphs take
   its words' colour (`MonochromeIcons`). « Open » jumps to the message in its discussion (a jump the
   discussion on screen takes at once) or to the SMS, and reads the notice.
6. **The assistant switches the grid too.** `get_lia_notification_preferences_tool` reads it;
   `update_lia_notification_preferences_tool` switches named channels as reversible
   personalisation, without a confirmation card, through the settings' own door, under a
   compare-and-set on the switches it was prepared from.
7. **Measured.** `notification_channel_withheld_total` counts what the person's grid withheld
   (never the banner an instance does not offer), `notification_notices_posted_total` and
   `notification_notices_dismissed_total` the banner's traffic; both read on the proactive
   dashboard.
8. **The vocabulary is shared, the grid is offered.** `notifications` imports `agents` (the
   broadcast translator's prompt loader, the stream's session watch), so the registry lives in
   `domains/shared` (it imports no domain; the peers domain and the assistant's tools read it),
   and the assistant's tools reach the grid through a named port,
   `domains/shared/notification_grid`, whose door the boot installs and asserts
   (`registries._install_notification_grid`). Neither closes a runtime import cycle (F009,
   guarded by `test_coupling_cycles_ratchet_guard.py`).

## Consequences

- The SMS page's own push switch is gone: the grid's `sms` row replaces it, migrated so an
  account that had switched it off keeps no push and no toast.
- `NOTIFICATION_BANNER_ENABLED` removes the banner from an instance (routes, column, notices);
  `NOTIFICATION_NOTICES_MAX_PER_USER` bounds the queue.
- The public demonstrator exposes the banner's and the grid's five routes, like the rest of a
  visitor's own account: each demands a session and touches the visitor's rows alone
  (decision recorded in `test_demo_instance_exposed_routes.py`).
- Off the chat the companion keeps the person's channel open whether its avatar shows or not:
  toasts are owed on every page.

## Alternatives considered

- **Toast as an option of push.** Refused by the owner (Q2): a person may want the toast in the
  open app and nothing on the phone.
- **A third real-time connection for the banner.** Refused: a tab already holds two, and the
  production ceiling is five per account; the existing channel carries the signal.
- **Notices holding a copy of the text.** Refused: a pointer follows the record (a deleted
  discussion takes its notices with it) and keeps one source for the words.

## Amendment 2026-12-24 — a fourth channel, e-mail, and a default per channel

Owner request (2026-12-23,
[ADR-427](ADR-427-LIA-Has-A-Mailbox-Of-Its-Own-A-Private-Line-With-One-Person.md)): « e-mail »
beside push, toast and banner, off by default, shown only while LIA's own mailbox is connected.

- **A default per channel.** The decision gave every switch one default, on. Each channel now has
  its own (`NOTIFICATION_CHANNEL_DEFAULTS`, held to the channel vocabulary at boot by
  `shared/notification_events.py`): push, toast and banner stay on, e-mail is off — a channel
  that writes to a mailbox is chosen, never inherited.
- **Offered by what exists.** The grid says whether the channel is offered
  (`lia_mailbox/accounts.email_channel_available`: the capability on, the mailbox active) to the
  page, which then shows the column, and to the assistant's operations; switching it on for an
  account that has no mailbox is refused where the request is prepared, not at the write.
- **One delivery door.** Every chain that decides a push asks
  `infrastructure/proactive/notification_email.py` at the same place; an e-mail that left is a
  durable delivery, and it ends with what its message cost when a figure is known.
- **A phone shows four switches on two rows.** Measured at 320 px, four cells in one row left each
  42 px and their names overlapped; three channels keep their single row.
