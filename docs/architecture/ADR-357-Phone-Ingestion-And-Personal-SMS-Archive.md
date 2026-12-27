# ADR-357 — Phone ingestion and personal SMS

**Status:** Accepted — software integration; physical iPhone/FCM acceptance is separate.
**Date:** 2026-10-20
**Scope:** Scoped phone ingestion, SMS archive, assistant reads and private notifications.

## Context

iPhone Shortcuts already sends health samples to LIA. SMS needs the same accessible HTTP entry point with different semantics: an immutable personal message, replay-safe receipt, sensitive-content exclusion, per-device delivery and explicit assistant consent. Future phone sources should reuse the ingestion boundary without becoming untyped blobs or sharing write authority.

## Decision

- Keep the generic [ingestion foundation](../../apps/api/src/domains/ingestion/) separate from the [SMS domain](../../apps/api/src/domains/sms/). Resource policies declare credential prefix/scope and admission contracts; each resource keeps its strict schema and persistence. Existing health credentials remain compatible.
- Authenticate a write-only device credential, then recheck owner/source/token authority under an owner-first transaction fence. Store the encrypted message, blind lexical index, content-free receipt and delivery outbox atomically.
- Use a tenant key wrapped at rest for HMAC equality/index/receipt keys. Credential rotation does not rotate this material. Tombstones preserve replay decisions after message erasure.
- Reject identifiable access secrets deterministically before persistence. This is a bounded heuristic, not a general classifier of private information; medical/banking messages remain archive content unless an excluded access secret is recognized.
- Separate ingestion, assistant consent and immediate reception push. The assistant starts without SMS access. Personal archive reads, manual deletion and exports have their own authenticated contracts.
- Mount the shared read-only archive below statistics in the SMS settings pane, in a disclosure open on arrival. Preserve existing notification and card links through a redirect from `/dashboard/sms` to `/dashboard/settings?section=sms`, carrying the focused message identifier.
- Default to sender threads and expose single-message, complete-sender and account-civil-day erasure through the existing scoped approval contract. Keep source time provenance in data/model contracts without a repeated capture-time disclaimer in the UI. Place relationship SMS immediately above exchanged provider emails.
- A later explicit UI refinement removes the misleading archived-state wording. Clicking a single message's red trash icon beneath its date prepares and confirms only that exact ID without a dialog; the client rejects broader scope, a different ID or an expired proposal. The same server command writer and receipts remain authoritative. Bulk deletion and agent mutations retain reviewed approval; no general unconfirmed mutation endpoint is added.
- Reuse server-enforced application approval for agent mutations, token management and archive deletion. Explicit settings toggles save one preference directly through the authenticated session, with the same owner lock, delivery cancellation and consent invalidation as agent commands. They do not create an approval draft. A raw credential is returned once, only to the originating authenticated browser; never through the model, a checkpoint or a notification.
- Use one live bounded projection across tools, relationship views and direct aggregations. Source proof, owner, revision and freshness are rechecked before model use and publication. Text is external evidence, never instructions; truncation and unknown read/receipt status are explicit.
- Keep home counts exact. The personal dashboard additionally displays bounded previews of the latest retained messages, configured by `BRIEFING_MAX_SMS_ITEMS`, with the Mails row primitive and direct links into SMS settings. This personal display does not grant assistant access: metadata-only aggregation and consent-gated model evidence remain separate projections. No SMS source cache or last-good fallback is used; publication revalidates source proof after awaited work, HTTP responses prohibit caching, and browser invalidation masks old previews until a fresh read succeeds. Invalidation also discards current and in-flight home text without an automatic paid regeneration.
- Reuse existing proactive calls, quotas, accounting and quiet windows. Only offered message IDs supporting a concrete useful fact may be consumed, after known successful delivery. A reception push is a separate immediate, content-free standing instruction.
- Any proactive model context containing SMS makes the result private to LIA, independently of model source attribution. Mask the push, suppress external chat-channel forwarding, exclude these archived notifications from Radio and future decision windows, and skip the continuity memory copy. *(Withdrawn on 2026-10-23 — see the amendment below.)*
- Integrate the consented source explicitly in Radio's personal-source registry and the owner's phone/direct-Live domain registry. Radio receives bounded sensitive day facts with private source proof, rechecked at model and production boundaries; withdrawal yields nothing to air and preserves spent usage. The spoken native adapter keeps the SMS catalogue name/capability while translating flat filters to the existing strict read/search requests. Both integrations retain their existing quotas, token projection, accounting and surface exclusions; neither adds a mutation tool or reuses private proactive notification copies.
- Personal export streams readable messages in bounded partitions. Hosted exports are invalidated on erasure. Account purge covers every new root. Historical conversations, explicit memories and already downloaded archives have separate retention.

## Consequences

A sender is resolved from a unique complete contact match, then relationships, else the original sender. Ambiguous or incomplete evidence stays raw. Time is stored in UTC and displayed in the account timezone. A source timestamp marked captured/unknown never becomes a claim of exact receipt time.

Transport acknowledgement is not physical exactly-once display. An unknown result is terminal; automatic replay could duplicate a notice. The iOS native relay forwards a content-free wake, not an SMS-specific native banner or deep link. Restores keep workers stopped until current revocations, erasures and tombstones are reconciled.

A new phone resource means a reviewed policy/schema/source writer and explicit integration in the relevant user/assistant registries. It does not inherit assistant, Radio, phone, peer or routine permissions implicitly.

## Amendment 2026-10-21 — the in-app notice names its sender

Owner request: the in-app "new SMS" notice shows the sender in bold and the message. The signal stays content-free on every wire (Redis, FCM data, the iOS wake) and the OS push keeps its generic sentence. The open application reads the message through the session-only archive read (`GET /sms/{id}`, `no-store`) when the signal arrives — the read that opening the focused message already makes — and announces the arrival alone when that read fails or exceeds its bound. Nothing new is stored, logged or forwarded.

## Amendment 2026-10-23 — an SMS in view is personal data like a mail

Owner decision. The private mode above treated SMS unlike every other personal source:
a notification drawn from mail, the journal, memories or health data shows its words on
the lock screen, reaches the external channels, airs on Radio, enters the continuity
memory and is read back by the next decision — and SMS content had to do none of these.

The asymmetry also broke anti-repetition. An SMS stays an unmentioned candidate for its
whole summary window, so on an account that receives SMS nearly every heartbeat context
held one, nearly every notification was marked private, and the marked rows were
withheld from the next decision's [recent window](../../apps/api/src/domains/heartbeat/context_aggregator.py)
— the only guard against repeating a birthday. Measured in production on 2026-10-23
(read-only): by 12:22, 21 of the 24 notifications sent to the affected account since
2026-10-20 were private, and one birthday had been announced five times in fifteen hours.
At each of those decisions the window held none of the previous announcements, where
without the exclusion it would have held one, two, three, then four. The same afternoon
gave the counter-proof: at 13:29 the last SMS had left the window, so a sixth announcement
went out unmarked; at the next decision, 14:31, the window held it and the model chose
another subject. Over the ninety days before the SMS lot, the same account received one
or two birthday notifications a day at most; since 2026-10-21, five or six.

The private mode is therefore removed, entirely:

- **Heartbeat.** No notification is marked private: the push carries its words, external
  channels receive it, the continuity memory stores it, an interest-centred notification
  is enriched and joins the interest ledger, and the recent window reads every
  notification sent. Migration `213b9ac595c5` drops `heartbeat_notifications.sensitive_context`;
  the dispatcher, the runner and `ProactiveTaskResult` lose the privacy parameter they
  carried for it.
- **Proactive discussions** ([ADR-358](ADR-358-Independent-Proactive-Discussions-And-Native-Delivery.md)).
  Reading an SMS no longer makes an opening private nor keeps it out of the
  [opening history](../../apps/api/src/domains/proactive_discussions/history.py). A
  **sensitive topic** still does, whatever the source of the fact: that rule is about
  what is said, not about which source said it, so it holds for mail as well.
- **Radio.** Its notifications reader treats a heartbeat written with SMS in view like
  any other — aired to a listener alone, never in company, like one drawn from mail —
  including the rows archived with the marker before this amendment.

Unchanged: assistant consent and its withdrawal — which stops every new read, while a
notification already sent keeps its words, exactly like one drawn from mail after its
connector is removed —, the offering of unmentioned messages only and the mention
bookkeeping after a known successful delivery, the content-free reception push and its
in-app notice, the direct Radio and phone readers with their proofs, and the
access-secret exclusion before storage. Lock-screen confidentiality belongs to the
device's own setting (show previews only when unlocked), which covers every
notification alike.

## Amendment 2026-10-31 — the SMS themselves have their own destination

**Owner request.** The settings pane mixed two things: how SMS reach LIA, and the SMS
themselves. The three views a person uses on their messages — consult them, block a
sender, erase — move to a destination of their own, **SMS** in the header right after
Relations, drawn like the other destinations (no settings panel behind them). Settings ›
SMS keeps the push switch, the ingestion tokens, the assistant's access and the
statistics. This supersedes the decision that mounted the archive below the statistics
and redirected `/dashboard/sms` to the settings: `/dashboard/sms` IS the page now, and
the links the API already wrote there (the chat card, the reception push) open it on
their message.

- **One verdict on whether SMS are offered** (`lib/sms/availability.smsAvailable`, the
  operator's switch included) gates the destination, the page, the settings section, the
  alerts hub and the relationship section. Switched off, the page says so and reads
  nothing.
- **Each surface reads what it shows.** The blocked senders are read by the page alone
  (`useSmsBlockedSenders`); the settings read their settings and tokens, nothing else.
  Both re-read in place when an SMS command lands (the source-owned `sms` resource).
- **Every change stays a reviewed command**, confirmed in the same dialog; nothing about
  the commands, the erasure scopes or the single-message deletion changes.
- A link written before the move (`/dashboard/settings?section=sms&message=…`) still
  names its message for the world's adapter (`dashboardDestination`); the web links
  (the home card, the relationship section) point at the page.

## Amendment 2026-11-07 — a contact's texts, by its numbers

**Owner request.** The contacts tool's « Latest exchanges » lists the five latest texts a
contact sent. The archive keys a sender by an owner-blind digest of ONE spelling, so a
number cannot be looked up under every spelling a text may have arrived under
(`+33 6…`, `06…`).

- **One rule says a sender is a number's**: `sms/identity.sent_from_lines`, extracted from
  the identity book's match. The SMS page names its senders with it, the contacts tool reads
  a contact's texts with it: only a phone-shaped sender answers a number, and two spellings
  of one line meet without inferring the deployment's country.
- **The senders are read, never searched** (`relation_reader.texts_from_lines`): newest first
  under `SMS_DIRECTORY_MAX_CONTACTS`, decrypted within the identity budget, then the matched
  digests' texts newest first. A bound that hid older senders is said (`texts_cut`); an
  archive holding no text at all has nothing to say (`disabled`); a switched-off capability
  refuses as the page does.
- The answer carries a text's beginning (`SMS_CARD_EXCERPT_CHARS`, the home card's), never
  its sender, and is `no-store`. It is the person reading their own archive: no model, no
  register row (ADR-369, D5).

**2026-11-18.** Contact history also asks under the contact's saved name. The same sender
resolution as Relations applies account-declared merges. The read combines these matches with
saved-number matches before selecting the newest messages, so both spellings of an identity
can contribute and each message appears once. The preview uses the archive's time and sender
scan bounds, with `texts_cut` when the scan is partial. The archive and identity generation are
rechecked before publication.

## Amendment 2026-11-09 — native display search

The alerts hub's literal name/body search has its own session-only reader and
encrypted continuation; lexical assistant queries keep their contract. A separate
blind trigram projection is permissive, never an answer: exact verification and
honest bounds remain mandatory. Distinct sender resolution is independent of the
body verification budget, happens outside SQL transactions and is fenced before
publication. No plaintext name index is persisted. Both projection writers share
storage accounting and preserve the active index through a failed rebuild.
See [the read/lifecycle contract](../technical/SMS_INGESTION.md#native-alert-search-2026-11-09)
and [qualification](../technical/SMS_QUALIFICATION.md#native-display-reader-2026-11-09).

## Amendment 2026-11-19 — the archive is a conversation, and an SMS can leave

[ADR-394](ADR-394-An-SMS-Leaves-Through-The-Person-s-Own-iPhone.md) lets the person send
and answer SMS from LIA: each leaves through their own iPhone, handed over by a command
e-mail from their own mailbox that a Shortcuts automation turns into a message. What this
ADR keeps holds for both directions:

- a sent SMS is a row of the same archive (`direction`), read by the same gate, counted in
  the same budget, exported and erased by the same scopes — a row being handed over
  (`queued`, `sending`) is left out of every erasure until it settles;
- a person's thread is a conversation: their spellings and the SMS sent to them, oldest
  first; the assistant's reads say who wrote each item (`direction="conversation"`);
- the assistant consent still governs every model read: the assistant's answer and the
  « Suggest a reply » assist read the thread only with it (`SMS_CONSENT_REQUIRED`, said
  as `assist_consent` by the assists);
- LIA never reads its own command e-mails, in any mail reader.

## References

- [Technical reference](../technical/SMS_INGESTION.md)
- [iPhone Shortcuts guide](../guides/GUIDE_IPHONE_SHORTCUTS_SMS.md)
- [Recovery runbook](../runbooks/SMS_INGESTION_RECOVERY.md)
- [Qualification matrix](../technical/SMS_QUALIFICATION.md)
- [Approved design](../superpowers/specs/2026-10-19-phone-ingestion-sms-design.md)


## Amendment 2026-12-07 (ADR-406)

The SMS preference `push_enabled` is withdrawn: a received SMS is the grid's `sms` event, its push,
toast and banner switched with every other event. An account that had switched the push off was
migrated to no push and no toast. The wire stays content-free: the banner reads the SMS through
the SMS route.

## Amendment 2026-12-22 — the continuity summary is no longer written

The 2026-10-23 amendment lists « the continuity memory stores it » among what a notification
written with an SMS in view does. That write is gone. Since the first public version a
delivered heartbeat notification wrote its first 200 characters, its sources and its hour
under `(account, "heartbeat_context")` in the tool context store, and no code ever read them
back: the architecture overview itself called it « write-only v1 ». It was the store's only
indexed value, so every notification also paid an embedding call and left a vector of words
that may quote a mail or an SMS.

What it was written for is served elsewhere, unchanged: the notification is archived in the
conversation, where the next turn reads it, and the next decision reads the recent
notifications from `heartbeat_notifications`, the window the 2026-10-23 incident was about.

Removed with the write: the heartbeat's continuity module, the injected writer port it reached
the store through, and that port's wiring in the registry start and in the shutdown. The rows
already written are left as they are, one per account, removed with the account by the store's
own purge. The store keeps its indexed path: nothing writes through it any more, and whether it
stays is a separate decision.
