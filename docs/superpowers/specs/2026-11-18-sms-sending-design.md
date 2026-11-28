# Sending and answering SMS from LIA, through the person's iPhone

Status: approved by the owner on 2026-11-18, person-grouped threads included; implementation
authorized. No product implementation is claimed by this document. Decisions marked **owner** were taken by the owner in the design
conversation; decisions marked **call** are the designer's, open to correction.

## 1. Intent

LIA already archives the SMS an iPhone Shortcut forwards to it (ADR-357). The person
cannot answer them, nor write a new one. iOS lets no application send an SMS without a
tap; only a Shortcuts personal automation can, when the trigger runs immediately and the
« Send Message » action does not show its compose sheet.

The person wants to send an SMS and answer a received one from LIA (web, phone, assistant),
the message leaving from their own iPhone, on their own number. LIA hands each message to
the iPhone as an e-mail the iPhone's automation obeys. The archive becomes a conversation:
what was received and what was sent, side by side, in time order.

## 2. Goals, non-goals, anti-goals

Goals:

- Send an SMS to one or several people; answer a received SMS. Several recipients are
  handled one by one: one e-mail, one archived message, one outcome per recipient (**owner**).
- A true conversation view: received and sent messages interleaved by their instant, in the
  « by day » view and in every sender's thread (**owner**).
- Contact autocompletion offers only contacts with a mobile number, the number's own format
  deciding, never the contact's label (**owner**).
- Explicit activation in Settings › SMS, with the Shortcut explained there (**owner**).
- The assistant can do what the page does, under confirmation (parity, ADR-369).

Non-goals (v1): MMS and attachments; group conversations; scheduled sending; automatic
cleanup of the command e-mails (**owner**: not in v1); delivery or read receipts; sending
from routines, the heartbeat, the phone channel or Live; e-mail handles as iMessage
recipients; Android.

Anti-goals — the feature fails, even if it works, if LIA:

- says an SMS was sent: it only knows the e-mail was handed to the mail provider;
- sends without the person's click or confirmed card;
- e-mails anyone but the person's own connected mailbox;
- lets the sending code reach a model, a log line, an export or a notification;
- re-sends a message whose outcome is unknown;
- feeds its own command e-mails back to its mail readers (prompts, heartbeat, writing style).

## 3. Constraints established in the code and on the platform

- iOS has no periodic Shortcuts trigger; an e-mail trigger exists since iOS 17, filters on
  sender, subject, account and recipient, and can run immediately. Apple Mail pushes iCloud
  and Exchange/Outlook mail; Gmail in Apple Mail is fetched (15 minutes at best, or when Mail
  opens); Low Power Mode suspends fetching. The owner validated the Shortcut on a device.
- The SMS ingestion token (`pi_`) is persisted as a digest only (`ingestion/token_auth.py`):
  LIA cannot write it into an e-mail, and it carries a different power (writing into the
  archive). The sending code is a separate secret. ADR-357's « external credentials can only
  ingest » stays true: this design adds no endpoint reachable without a session.
- The three mail clients already send a single-part `text/plain` UTF-8 message without a
  signature, log no subject, and attempt once (`single_attempt=True` on Gmail; Graph and IMAP
  equivalents). `EmailClientProtocol.get_own_address` states the mailbox's address (ADR-314).
- Every archive read goes through `sms/repository.message_query` and is ordered on
  `(received_at, id)`; a sender thread is a `sender_hash`
  (`blind_digest` of `normalize_sender`); `reads.SmsReadService.senders` ranks the latest
  message per `sender_hash`.
- `connectors/mail_listers.py` declares the eight modules that list the person's mailbox, under
  a guard; `heartbeat/gmail_delta.py` turns a Gmail push into new INBOX message ids and a wake.
- The contact directory is People-shaped for all three providers, and each phone line carries a
  kind (`mobile`, `home`…). The kind is NOT trusted to say what a line is (**owner**: a contact
  is often mistyped; CardDAV even keeps only the first type of a line, `contacts_normalizer._kind`).
  The number itself decides (§ 5.6).
- `email_share/recipient_match.py` already matches the directory by name, first name and number
  for the e-mail recipient field, with a per-worker projection keyed by the directory version.
- `tool_assists` (ADR-372) is the one door of a click asking LIA something (`run_assist`): both
  ceilings first, billing, the consultation filed, no retry. An assist names its slot, and « a
  slot is the assistant's own wherever the assistant already writes the same thing »: the mail
  reply assist calls the very writer of the mail reply tool (`reply_drafting.draft_reply_body`).
  Generic assists already serve words being written (`/tool-assists/text/rewrite`, `/translate`).
- libphonenumber's Python port, lite edition (`phonenumberslite`, no geocoder or carrier data),
  measured on 25 spellings on 2026-11-18: every French mobile spelling (`+33 6…`, `06…`,
  `06.…`, `0033…`, `+33 (0)6…`, `07…`) reads `MOBILE` with one E.164 form; `01…` `FIXED_LINE`,
  `09…` `VOIP`, `08 99…` `PREMIUM_RATE`, `0800…` `TOLL_FREE`; short codes, `112` and a truncated
  number are invalid; German, Belgian and Swiss mobiles read `MOBILE`; North American numbers
  read `FIXED_LINE_OR_MOBILE` (the plan cannot tell them apart); a range reserved for drama is
  invalid. Import 77 ms, about 1 ms per number, 1.4 MB.

## 4. Approaches considered

1. **A queue polled by a Shortcut with the `pi_` token** — rejected: no periodic trigger on
   iOS, latency bounded by dozens of hand-made automations, and it would turn a write-only
   credential into a read credential.
2. **An e-mail that only wakes the polling Shortcut** — rejected by the owner in favour of 3.
3. **The e-mail IS the command** (**owner**, chosen): the subject carries a code the Shortcut
   checks, the first body line the recipient in E.164, the following lines the text. Sent by
   the person's own mail connector to its own address (**owner**: « restriction to the e-mail of
   the user's mail connector »). Simplest to run; the price is a shared secret travelling in
   every subject and copies of each SMS in the person's mailbox, both written down below.

## 5. Design

### 5.1 The e-mail contract (owner)

- **From**: the active mail connector's own address, as `get_own_address` states it; without an
  active mail connector able to send, or without a stated address, sending is unavailable and
  the screen says which of the two.
- **To** (amended 2026-11-19, owner: « l'utilisateur pourra modifier l'email à laquelle envoyer
  l'email de SMS » — an address the iPhone's Mail receives by push): that same address by
  default, or another one the person PROVED by typing back a 6-digit code their mailbox
  e-mailed to it (an owner-keyed HMAC bound to the address, `SMS_DESTINATION_CODE_*` settings:
  length, lifetime, attempts, resend wait). Nothing else is accepted: a typo never hands a
  stranger the code and the texts.
- **Subject**: the account's sending code, exactly — `SMS_SEND_CODE_LENGTH` (32) characters of
  `[A-Za-z0-9]`, plain ASCII, so no header encoding or folding can alter it.
- **Body**, `text/plain` UTF-8, no other part: line 1 the recipient in E.164 (`+336…`); the
  following lines the SMS text, line breaks kept, `\r\n` and `\r` normalised to `\n`, trailing
  line breaks removed, control characters other than `\n` refused.
- One e-mail per recipient (**owner**). The Shortcut is the owner's; the guide documents it.

### 5.2 Activation and the sending code (owner: explicit, in Settings › SMS)

A row of `sms_sending_settings` per account: `enabled`, `code_encrypted` (`encrypt_data`),
`code_rotated_at`, `destination_digest` (owner-keyed HMAC of the sender AND the destination
confirmed last — amended 2026-11-19 — to stop when either changed), the proven destination and
a pending proof (address, code digest, sent at, attempts; a CHECK holds them whole). **call**: a dedicated table, not `users.sms_preferences`,
because activation has a side effect (minting a secret) that a one-boolean toggle must not have.

- Activating mints the code if none exists (`secrets`, the alphabet above) and needs, checked
  live: the `sms_sending` capability, an active mail connector that can send, a stated address.
- The code is revealed in the authenticated settings only (`no-store`), copyable, and
  regenerated by an explicit click behind a confirmation (« your Shortcut must be updated »).
- Deactivating stops every send at once and keeps the code (**call**: re-activation should not
  force a Shortcut edit; regeneration stays one click away).
- When the sender or the destination no longer matches `destination_digest` (another mail
  connector, another account, another proven address), sending stops with `DESTINATION_CHANGED`
  until the person confirms in the
  fold that the iPhone's automation listens to the new address (**call**: a message handed to a
  mailbox the iPhone does not watch would be lost in silence).
- The code is never logged at any level, never exported, never shown to a model or in a
  notification. The assistant never activates nor deactivates sending (amended 2026-11-19, ruling
  of Task 8: the owner wants it turned on explicitly in Settings, beside the Shortcut's
  explanation); it never sees the code.

### 5.3 The archive becomes a conversation

**call** — sent messages live in `sms_messages`, not in a parallel table, because the page's two
views, search, pagination, exact totals, erasure, export and the storage budget are already one
reader each over that table; a union of two tables would re-implement each of them.

- `sms_messages.direction` (`in` | `out`, default `in`, CHECK). `receipt_id` becomes nullable,
  with CHECKs: `in` ⇒ a receipt, `out` ⇒ none (the FK action is a cascade delete, so no CHECK
  spans a column an FK action rewrites — ADR-276).
- An `out` row stores the recipient's E.164 line in `sender_encrypted` (the counterpart), the
  text in `body_encrypted`, `origin = 'lia'`, `date_kind = 'captured'`, and `received_at` = the
  instant the person sent it. `received_at` therefore reads « the message's instant » for both
  directions; the ADR says so. Search terms and logical bytes come from the same projection as
  ingestion (`prepare_index_projection`), so search and the storage budget cover both.
- `sms_outgoing` (1:1 with an `out` row, composite FK, cascade): `submission_id`,
  `idempotency_key` (UNIQUE with `user_id`), `author` (`person` | `assistant`), `state`,
  `attempt_token`, `attempts`, `error_code`, `in_reply_to_id` (FK to `sms_messages`,
  `ON DELETE SET NULL (in_reply_to_id)` so the composite key's `user_id` survives), `settled_at`.
- The partial index `ix_sms_unmentioned` gains `AND direction = 'in'`.

**Every reader declares its direction.** `message_query` takes a required keyword
`direction: Literal["received", "conversation"]` — no default, so the type checker finds every
caller. Modules selecting `SmsMessage` outside the repository are declared in
`sms/message_readers.py` (`RECEIVED_ONLY` or `CONVERSATION`, each with a reason), under an AST
guard modelled on `conversations/message_readers.py`. Initial declarations:

| Conversation (both directions) | Received only |
|---|---|
| SMS page readers (`reads`, `display_reads`, `facade`), focused message | home card counts and previews (`summary`) |
| assistant and spoken reads (`SmsToolReader` and its projections) | heartbeat, proactive discussions, Radio, briefing evidence |
| relationship section and contact « latest exchanges » (`relation_reader`) | reception notice and push (`notifications`), mention bookkeeping (`proactive`) |
| erasure (`management_commands`), export, search/display index rebuilds, statistics | alerts hub counts (`notifications/hub_counts`) |

**Threads are people (owner: in this project).** An `out` row's `sender_hash` is the digest of
its recipient line (`normalize_sender` of the E.164 line): the data says what it is. The thread a
message belongs to is decided at READ time, so a person's spellings (`Alice`, `+33 6…`, `06…`)
and what was sent to them form one conversation:

- `sms/threads.py` derives each sender's group key from the identities `display_identities`
  already resolves for the name sort (every distinct sender, outside SQL, bounded by
  `SMS_DISPLAY_MAX_SENDERS`): `person:<relation key>` when the identity resolved;
  else `line:<E.164>` for a sender that reads as a number in the deployment region; else
  `raw:<digest>`. Two contacts sharing a name share a relation key: the relations' identity rule
  (ADR-185), not a second one.
- SQL receives the grouping as an ephemeral `case` over `sender_hash`, like the name ranks: no
  identity is stored in clear and no table is added. The senders view partitions by it; a thread
  selected by `sender_id` (one of its SMS) reads every sender of its group.
- Cursors of the senders view and of a thread carry the identities fingerprint: a contact
  refresh or a relation rename that regroups answers `STALE_CURSOR`, never a page from two
  groupings.
- Beyond `SMS_DISPLAY_MAX_SENDERS` distinct senders the senders view groups by spelling and says
  so (`grouped = false`); it never refuses the page. Without the identity (contacts unavailable),
  spellings group by line, and the identity state already shown says why.
- Erasing a thread stores, at preparation, the exact digests the thread covers (private scope of
  the approved command); the confirmation runs under the owner lock with no identity resolution,
  and the fingerprint refuses a thread that changed meanwhile (`STALE_STATE`).

**Sender view.** `SmsSenderView` carries the thread's person label, its received spellings
(`senders`: blocking stays per spelling, offered spelling by spelling), `latest_direction` and
`grouped`; `total` counts the whole conversation.

### 5.4 Sending: one door

`sms/sending.py` is the only writer of `out` rows and the only caller of the transport (AST guard).
It serves the page, the settings test, the assistant's executor and a retry.

1. **Claim the whole submission**, in ONE short transaction under `lock_active_owner`:
   capability fresh, sending enabled, the destination not changed (§ 5.2), every recipient line
   valid by § 5.6 (`reply_line` for an answer, `mobile_line` otherwise), the caps not reached for ALL its recipients together (`SMS_SEND_MAX_PER_DAY`
   over 24 rolling hours, `SMS_SEND_MAX_PER_MINUTE`), the archive's logical-byte budget able to
   hold them (the budget ingestion reads: a send never makes received SMS `storage_full`). Then
   insert one row per recipient with its `sms_outgoing` (`state = queued`) and its search terms;
   read the code. A replayed `idempotency_key` returns the stored outcomes and sends nothing.
   Commit. (**call**: a group message is never half refused by a cap or a budget.)
2. For each recipient, in order (**owner**: one by one):
   1. **Mark the attempt** (`queued → sending`, a fresh `attempt_token`), committed BEFORE the
      hand-off (ADR-263: claimed before it happens).
   2. **Hand off**, with no session open (ADR-304): the e-mail of § 5.1, once, through the
      mailbox the submission opened ONCE before its claim (`sms/sending_transport.open_mailbox`):
      the address the claim checked against the activation is the one every recipient's e-mail
      goes to (*amended 2026-11-19*).
   3. **Settle**, conditioned on `(attempt_token, state = sending)`: `emailed` (the provider
      accepted it), `failed` (a certain failure: nothing left — no connector, no address, a
      provider refusal, a request that never left), `unknown` (the answer was lost once the
      request left). The classification is the providers' act contract
      (`connectors/act_refusals.classify_provider_failure(error, act=True)`, moved there from the
      workbench, which reads it too — *amended 2026-11-19*: the SMS door importing the workbench
      closed an import cycle), not a second one. A cancellation settles through
      `write_through_cancellation`.

- What a crash leaves is read exactly: a `queued` row was never attempted (shown « not handed
  over », retryable); a `sending` row older than the transport bound reads `unknown` (one pure
  function). Nothing is taken over on that basis.
- Per-recipient keys are derived from the submission's key and the line (UUIDv5), so a double
  click or a replayed confirmation sends nothing twice. A replay is answered from the record
  before any mailbox is opened; a key reused for other recipients or another text is refused
  (`SMS_SUBMISSION_REUSED`), never half replayed (*amended 2026-11-19*).
- A `failed` or abandoned `queued` row may be retried (re-claimed, new token, `attempts + 1`). An
  `unknown` row is never retried; « Send again anyway » is a NEW submission the person makes.
- The text: 1 to `SMS_SEND_MAX_BODY_CHARS` code points, holding no access secret: the archive
  keeps none, received or sent (ADR-357's filter), so such a text is refused
  (`sms_text_sensitive`) and sent from the phone (*amended 2026-11-19*).
- An answer goes to the line that texted (`sms_reply_line_mismatch` otherwise); a sender that is
  a name is answered on a mobile line (*amended 2026-11-19*: `in_reply_to` must not widen
  « mobile lines only »).
- Recipients per submission: at most `SMS_SEND_MAX_RECIPIENTS`. The answer lists each
  recipient's outcome; a partial success is a success carrying its failures (ADR-303).
- The handler does not depend on the client staying connected: a dropped connection does not
  stop the remaining recipients, and the page re-reads the states when it comes back.
- The transport is one module behind this door: another one (a native Android shell, say)
  would change no reader, no screen and no tool.
- The session routes (`POST /sms/send`, `POST /sms/{id}/retry`, `GET /sms/recipients`, the
  settings fold's activation, code reveal, regeneration, destination confirmation and test)
  authenticate through `get_current_active_session_for_stream`, hold no session across the
  hand-off, and sit behind the workbench's send and read rate windows. `SmsView` gains
  `direction`, `state`, `author` and `in_reply_to_id`; the web types follow.

States as the person reads them: `queued` and `sending` « Sending… » (an old `queued` row « Not
handed over — retry »), `emailed` « Handed to your iPhone », `failed` « Not handed over —
retry », `unknown` « May have left — check Messages ». No state says « sent ». The vocabulary is
one `Literal`, each member produced and read (ADR-303).

### 5.5 LIA never reads its own command e-mails

The command e-mails land in the mailbox LIA reads. Unfiltered, the code would reach prompts
(chat mail tool, briefing, heartbeat, proactive discussions, relationships), the writing style
would be learned from « +336… » lines (ADR-383 reads SENT mail), Radio's journal would read them
as « sent today », and each Gmail push would wake a paid heartbeat decision.

- One predicate, `domains/shared/sms_command_mail.is_sms_command_message(message)` (the listed
  message in the provider-neutral vocabulary: `subject`, `from`, `to`):
  its whole subject is a code-shaped token (§ 5.1), it has one sender and one recipient, and
  nobody is copied (amended 2026-11-19: by SHAPE, no longer « self-addressed » — which addresses
  are the person's cannot be read from a message, and the commands may now go to another
  address). It reads no
  database, so retired codes stay excluded and a read failure cannot let one through. It lives in
  the shared kernel because connectors, heartbeat, Radio and the agents import it.
- Every entry of `connectors/mail_listers.py` applies it; the registry gains the requirement and
  its guard refuses a lister that does not call it. A lister that pages fills its page past what
  it dropped, or states the cut (ADR-185): a dropped command e-mail never silently shortens what
  the person or a model is told. The Gmail delta's wake (`heartbeat/wake_context.fetch_mail_metadata`, which reads the delta's
  headers) applies it before a
  wake is queued: a push whose new mail is only command e-mails wakes nothing.
- **call**: the Tools mail screen (the person's own mail client, ADR-369) shows the mailbox as
  it is; no model reads it.
- A provider unread count that includes an unprocessed command e-mail is the builder's to verify
  (§ 8): marking the e-mail read right after sending is the fix, if the iPhone's trigger still
  fires on a read message.

### 5.6 What a line is: the number decides (owner)

The contact's label is not read (**owner**). The number is parsed by libphonenumber
(`phonenumberslite`, pinned in `requirements.txt` and the lockfiles, ADR-112/331; imported where
it is used, declared in the heavy-import guard's `LAZY_ONLY` with its measured cost). A national
spelling is read in the deployment's region, derived from `TELEPHONY_DEFAULT_COUNTRY_CODE`
(`+33` → `FR`); without it, only international spellings can be read, and the screen says so.
Two predicates, in the one module that says what a phone number is
(`telephony/phone_numbers.py`), each returning the E.164 line or nothing:

- `mobile_line(raw)` — valid, and `MOBILE` or `FIXED_LINE_OR_MOBILE` (where the numbering plan
  cannot tell them apart, as in North America, the line is offered). It decides what the
  autocompletion offers and which typed number a new SMS accepts. A landline, a premium-rate,
  shared-cost, toll-free or VoIP number is refused with its reason, never guessed.
- `reply_line(sender)` — the answer to a number that texted the person: valid, and not
  `PREMIUM_RATE` or `SHARED_COST`. It texted, so it can be texted back (**call**: evidence beats
  a format guess, a VoIP number that sent an SMS stays answerable). A sender that is a name
  answers through its contact's `mobile_line` numbers: one is used, several are offered, none
  leaves the person to type one.

The existing helpers of that module (`to_e164`, `same_line`…) stay as they are for telephony in
this lot; moving them onto the library is a follow-up (§ 10).

Autocompletion:

- `recipient_match` is generalised to two projections over the same directory and the same
  matching (names, first names, digits): addresses (unchanged) and mobile lines (one entry per
  number for which `mobile_line` answers). `GET /sms/recipients?q=` serves the second,
  rate-limited, under the same per-worker memo, recording its consultation on its own surface
  (ADR-263). A query that is itself a number is answered too: its E.164 line, or the reason it is
  refused, so the chip shows the normalised number before anything is sent. The classification
  stays on the server: no phone library ships to the browser.
- The web reuses the e-mail recipient combobox primitive with a suggestion source per kind; no
  second combobox.

### 5.7 The page, the settings and the other surfaces

Settings › SMS gains « Sending SMS », a fold placed after the push switch:

- what happens, in four steps; the live prerequisites (capability, mail connector able to send,
  its address); the switch; the code (masked, show, copy, regenerate);
- the Shortcut, step by step, with the exact values to copy: the e-mail automation (sender = the
  address, subject contains = the code, run immediately, notification off), then the actions
  (subject equals the code → split the content by lines → first line = number → the rest = text →
  Send Message, compose sheet off);
- latency by provider (Gmail: fetched, 15 minutes at best; Outlook and iCloud: pushed), the
  security advice of § 6, and a « Test » button sending a fixed localised text to a typed number
  (prefilled with the verified telephony number when there is one);
- counts: handed over today, failed, uncertain.

The SMS page:

- a « New SMS » action while sending is enabled (otherwise a link to the settings fold): a
  recipients field (chips, mobile suggestions, typed numbers shown as E.164) and a text area
  (16 px at least, characters and an SMS segment estimate announced politely);
- « By day»: received and sent interleaved, newest first; sent messages are the same card
  primitive (`SmsMessageCard`) in its `out` variant: « Me → Alice », the state, retry or
  « send again anyway »;
- « By sender»: a thread lists newest first, like every SMS list (owner, 2026-11-19; first
  written oldest at the top), the answer field above the newest, addressed to the thread's
  reply line, and older pages loaded below;
  a thread with no reply line (alphanumeric sender, short code, a name with no mobile) says why;
- the focused message (`?message=`) offers « Reply » under a received message; `?reply=1`
  opens the field; `?to=<E.164>` prefills a new message. A link never sends anything.
- row actions through `RowActions` (ADR-208): reply, delete (a row being handed over, `queued` or
  `sending`, cannot be deleted).

Entry points from existing surfaces: the relationship SMS section reads the conversation and offers
« Send an SMS » when the person has a mobile line; a mobile line in the contacts tool offers
« SMS »; the in-app « new SMS » notice offers « Reply ». Each opens the SMS page; one composer.

Erasure: a message, a thread, a day and everything cover both directions. A row being handed
over (`queued`, `sending`) is left out of every scope until it settles, and the confirmation says
how many were kept. Deleting a sent message never recalls the e-mail or the SMS, and the
confirmation says so.

### 5.8 The assistant

- `send_sms_tool` (recipients: names or numbers; `body` or `content_instruction`) and
  `reply_sms_tool` (`message_id`; `body` or `content_instruction`), in `sms_agent`, Pipeline and
  ReAct, `mutation_policy="draft"`, `@track_tool_metrics`, `@rate_limit`, bounds published in the
  manifest and the `@tool` schema from one constant each (ADR-184).
- Offered only while the capability, the person's activation and an active mail connector hold
  (`turn_catalogue.build_turn_catalogue`); refused unattended (routines, heartbeat); absent from
  the phone and Live catalogues, which are read-only by construction.
- Names resolve to `mobile_line` numbers only, through the contact resolution extracted from
  `telephony_tools._resolve_callee` into one module both tools use; several candidates ask.
- Words: both tools join `WRITING_TOOLS` and settle through `settle_words` (ADR-383). Without
  dictated words, ONE writer, `agents/sms/writing.draft_sms_body`, writes on the mail writing
  slot (`agents/emails/reply_drafting.LLM_TYPE`, the slot the mail tools and the mail assists
  already share: no new slot) from `prompts/v1/sms_content_prompt.txt` (placeholders produced by
  its loader: the character bound, the language, the style profile and, for an answer, the recent
  conversation of the thread in both directions, under a token budget). `TOOL_LLM_SLOTS`
  declares the call. The « Suggest a reply » assist (§ 5.9) calls the same writer.
- `reply_sms_tool` reads the answered message and needs the assistant's SMS consent; sending a
  new SMS reads no archive.
- One `DraftType.SMS` (an answer carries `in_reply_to_id`), registered in `drafts/display.py`,
  `preview_renderer.py`, `summary_renderer.py` and `services/draft_executor_registry.py`. The card
  shows each recipient (name and E.164) and the text, and says the message will be handed to the
  iPhone by e-mail. The executor calls § 5.4 with `author = assistant`; each recipient's effect is
  claimed and closed from its explicit outcome (ADR-263; `unknown` closes `failed` with
  `OUTCOME_UNKNOWN`); the result reads « handed to your iPhone », never « sent ».
- Read tools return both directions; each item carries `direction` and, for `out`, `state`;
  their descriptions, the context registry items (`sms_messages`) and the spoken projection say
  who wrote each message.

### 5.9 « Suggest a reply » (owner: the Tools' assist principle, the same LLM)

- `ToolAssist.SMS_REPLY` in `tool_assists/catalogue.py`, on the mail writing slot (the assistant's
  own, by the catalogue's rule — no new slot), reading a new section `SECTION_SMS`; it passes
  through `run_assist` like every assist: both ceilings first, billed to the account, the read
  filed, a failure said, nothing retried (ADR-372, ADR-272, ADR-263).
- `tool_assists/sms.propose_sms_reply(run, message_id, instruction)` reads the answered message
  and the thread's recent conversation through the SMS read gate, then calls
  `draft_sms_body` (§ 5.8). It returns words: they fill the answer field, the person edits them,
  and only their click sends. It needs the SMS assistant consent, because it hands SMS words to a
  model (ADR-357); without it the button says why and links to the setting.
- The answer field also offers the generic words assists already served to the Tools' composers
  (`/tool-assists/text/rewrite`, `/translate`), unchanged.
- Shown where both the SMS and the tool-assists capabilities are on, and the button is absent
  for a message with no reply line.

## 6. Security and privacy

- Who can make LIA write a command e-mail: the person's session, or a card they confirmed.
  Nobody else: no new door accepts a token.
- Who can make the iPhone send: whoever puts in that mailbox an e-mail from the person's address
  whose subject is the code. The code is the secret; it travels in every subject, sits in the
  mailbox and may show on a lock-screen banner. Written advice: notification previews « when
  unlocked »; the automation filtered on the sender; regenerate the code if it may have leaked,
  and BEFORE adding the mail account back to the iPhone (old e-mails could otherwise be obeyed
  again); one device only carries the automation.
- A stronger variant exists for later: subject = SHA-256 of code and content (Shortcuts'
  « Generate Hash »), so the code never travels; it needs its own device qualification.
- Each SMS (number and text) stays in clear in the person's mailbox, inbox and sent, at their
  provider, and Shortcuts cannot delete an e-mail. Owner decision, said in the settings fold,
  the guide and the FAQ.
- Caps bound a runaway or an injected request; every assistant send is confirmed; LIA logs codes
  and counts only (ADR-317), never the recipient, the text or the subject.

## 7. LLM, quotas and registers

- No model call in sending, settings, autocompletion, the exclusion filter or the page.
- The assistant: two write manifests in the SMS family (offered only when the domain is
  selected); one writer call only when the person did not dictate the words (in the order of
  2 k input tokens with the style profile and the thread excerpt, a short bounded output); the
  existing draft critique when the person edits the card. Both ceilings apply (ADR-272); the
  road is the turn's; no new spend road.
- « Suggest a reply »: one writer call per click, the same size as the assistant's, on the same
  slot, through the assists' door and its ceilings; nothing runs without the click.
- Spend avoided: one heartbeat decision per sent SMS, which a Gmail push would otherwise wake.
- Registers: the person's own sends write no register row (ADR-369 D5); the assistant's are
  effects with their decisions; the autocompletion's contact reads are consultations.

## 8. What the builder settles

- The exact connector failure classes behind `refusal_for(error, act=True)` for each provider's
  send, including Graph's `sendMail` (no id returned).
- Whether each provider files a self-addressed message in the inbox, unread or read; whether the
  iPhone's trigger fires on an already-read message (decides § 5.5's last point).
- `keyed_state_tables` (`ingestion/registry.py`): whether `sms_sending_settings.destination_digest`
  belongs there.
- Whether a Gmail push's new ids already carry, or cheaply get, the subject and recipients the
  predicate needs, and whether a wake that finds nothing new still asks a model.
- The capability's family, the guide's place for screenshots, the counter's segment rule
  (GSM-7 / UCS-2) wording.

## 9. Tests and qualification

- Unit: the e-mail builder round-trips (build → parse → split) for accents, emoji, right-to-left
  text, blank and leading-space lines, a line starting with « From », long lines; subject equals
  the code byte for byte, no other MIME part; `mobile_line` and `reply_line` on the 25 spellings
  measured in § 3 (kept as a table-driven test: every French mobile spelling one E.164 line;
  landline, VoIP, premium-rate, toll-free, short code, emergency, truncated and reserved numbers
  refused; foreign mobiles accepted; North America accepted as `FIXED_LINE_OR_MOBILE`; no region
  configured → national spellings refused); the command-mail predicate (by shape: a whole
  code-shaped subject, one sender, one recipient, nobody copied; a mail with another subject
  passes); the destination proof (wrong, expired, too soon, attempts); state display; thread
  choice.
- Integration on PostgreSQL: the submission claim under concurrency (caps and budget exact for a
  whole group, double click, replayed confirmation), `queued → sending` written before the
  hand-off, settle conditioned on the token, a crash between recipients (`queued` stays
  retryable, `sending` reads `unknown`), retry of `failed` and abandoned `queued` only,
  cancellation, every erasure scope across directions with in-flight rows kept, export, purge,
  budget shared with ingestion, direction CHECKs, the readers' guard, the senders view grouping a
  person's spellings and sent messages into one thread (label, `senders`, totals, `grouped`),
  the fallback beyond the bound, a thread read and a thread erasure across spellings, a cursor
  refused after a regrouping, an erasure refused when the thread changed after preparation.
- Assist: « Suggest a reply » through `run_assist` (ceilings asked first, spend billed, read filed,
  refusal without SMS assistant consent), and the same words as `reply_sms_tool` for the same
  thread and instruction (one writer).
- Transport doubles: accepted, refused, never left, answer lost after sending, per provider.
- Exclusion: each mail lister drops command e-mails; a Gmail delta of command e-mails queues no
  wake; no prompt, log, export or notification carries a code-shaped subject (rendered-prompt and
  log guards).
- Assistant: drafts in both engines, recipients by name (one, none, several), dictated words
  kept, written words through the writer, unattended refusal, catalogue absence when inactive.
- Web (vitest, hermetic Playwright): compose to several recipients with mixed outcomes, reply from
  a thread and from the focused message, mobile-only suggestions, activation, code reveal and
  regeneration, keyboard and focus paths, phone width, six locales.
- On the owner's iPhone, with e-mails LIA really sent through the connector: the automation fires
  locked and without a notification; latency measured for the provider in use; accents, emoji and
  several lines arrive intact; a wrong subject is refused; one recipient per e-mail.

## 10. Known limits and follow-ups

- **Threads group by person within a bound.** Beyond `SMS_DISPLAY_MAX_SENDERS` distinct senders
  the senders view falls back to spellings and says so; two contacts with the same name share a
  thread (the relations' rule); while the contacts cannot be read, a person's named and numbered
  spellings show apart.
- **Two phone parsers coexist in `telephony/phone_numbers.py`**: the library for SMS lines, the
  hand-written helpers for telephony. Moving telephony onto the library is a follow-up with its
  own tests (a stricter validation could refuse a number already verified).
- Outside LIA: the code travels in clear in every subject; Gmail in Apple Mail is fetched, not
  pushed; iOS picks iMessage or SMS; an e-mail obeyed twice (account added back) sends twice.

## 11. Documentation

ADR-394 (this decision, its security model and its privacy consequence), an ADR-357 amendment
(the archive now holds both directions; the `pi_` token unchanged), `SMS_INGESTION.md`,
`SMS_QUALIFICATION.md`, the iPhone guide (the sending Shortcut), FAQ entries in six languages,
the living maps in six languages, `ADR_INDEX.md`, `INDEX.md`, one pointer line in `CLAUDE.md`,
the environment templates and the four live `.env` files for the new settings.
