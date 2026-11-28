# ADR-394: An SMS leaves through the person's own iPhone

**Date:** 2026-11-19  
**Status:** Accepted. Implemented and proven in software (unit, PostgreSQL, hermetic browser).
The physical iPhone acceptance — the automation firing locked, the latency per mail provider,
accents and emoji intact — is the owner's qualification
([SMS_QUALIFICATION.md](../technical/SMS_QUALIFICATION.md#sending-adr-394)).

## Context

[ADR-357](ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md) archives the SMS the person's
iPhone receives: LIA could read them, never answer them. The owner wanted every SMS to leave
**from their own number**, never from an SMS provider's. iOS lets no third-party application
send an SMS by itself; a personal Shortcuts automation can, when an e-mail arrives, with « Run
immediately » and no compose sheet. The owner built and validated such a Shortcut.

So LIA does not send an SMS. It hands it to the person's iPhone, through the person's own
mailbox, and only the iPhone sends it.

## Decision

### 1. The transport is a command e-mail from the person's own mailbox

One e-mail per recipient, sent by the active mail connector (Gmail, Outlook or Apple): the
subject is the account's **sending code** (32 letters and digits, whole); the first body line is
the recipient in E.164; every following line is the text; no other MIME part. The Shortcut
checks the sender and that the subject IS the code, splits the lines, and sends the message.
The code never reaches a log, an export, a notification or a model.

### 2. Sending is turned on by the person, in Settings › SMS

« Sending SMS » explains the four steps and the Shortcut with the exact values to copy (sender,
recipient, subject), shows the code masked, reveals it on demand, regenerates it, and offers a
test. Nothing turns it on for the person — not the assistant either. Its switch stands at the
page's head, right under the immediate push's (owner, 2026-11-19); the setup is folded below it
and opens by itself once sending is on, or on an address that is not the default.

### 3. The address the iPhone watches is proven before it serves

By default the commands go to the mailbox's own address. Another address — one the iPhone's
Mail receives by **push** (Outlook, iCloud) rather than by fetch (Gmail, ~15 minutes) — is
proven by a 6-digit code the person's mailbox e-mails to it, typed back in Settings: an
owner-keyed HMAC bound to that address, 15 minutes, 5 attempts counted under the owner lock,
one resend per minute (all settings). A typo never hands a stranger the code and the texts. The
route the Shortcut follows is fingerprinted (`destination_digest`: the sender AND the
destination); either changing pauses sending until the person confirms their Shortcut follows.

### 4. One sending door, settled from explicit answers

`domains/sms/sending.send_sms` claims a submission whole (its idempotency key, the per-minute
and per-day caps, the archive budget shared with ingestion), writes each recipient's row
`queued → sending` before the hand-off, and settles it from the transport's answer
([ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md)):

- `emailed` — handed to the iPhone, never « sent »: LIA cannot know the SMS left the phone;
- `failed` — certainly never left: « Retry » hands the same message over again;
- `unknown` — may have left: never sent twice by itself; « Send again » is a NEW submission the
  person makes ([ADR-221](ADR-221-Timeout-Par-Emplacement-Applique.md)).

The request key identifies the whole submission, including its full normalized
recipient set. Reusing it with a different set or text is refused, even for
disjoint recipients or a strict subset. New rows retain that key as their group
identity; existing random group identities are read through their recorded
recipient keys, loading the complete group before checking a replay. Concurrent
claims are serialized under the same account fence as the sending limits.

### 5. LIA never reads its own command e-mails

One predicate, by SHAPE (`domains/shared/sms_command_mail`): the whole subject code-shaped, one
sender, one recipient, nobody copied. Which addresses are the person's cannot be read from a
message, so « self-addressed » is not the rule. Every mail lister declares what it does with
them (`MAIL_LISTERS.command_mail`, AST-guarded), readers by id refuse them, and a Gmail delta of
command e-mails queues no wake.

### 6. The archive becomes a conversation

Sent rows join the received ones (`direction`); a person's threads group their spellings and the
SMS sent to them, newest first like every SMS list (owner, 2026-11-19: older pages below). A
thread carries no answer field (owner, 2026-11-24): « New SMS » writes to anyone and a received
SMS keeps its own « Reply », so one form per sender only repeated them; every erasure scope
covers both directions and keeps a row being
handed over. What a line is, the number decides (libphonenumber, never a contact's label):
`mobile_line` for a new SMS (the autocompletion offers mobile lines only), `reply_line` for an
answer to a number that texted.

### 7. The assistant prepares; the person confirms

`send_sms_tool` and `reply_sms_tool` (`draft` policy) prepare a confirmation card
(`DraftType.SMS`): recipients resolved to ONE mobile line each, words the person dictated kept
word for word, else written by ONE writer (`agents/sms/writing.draft_sms_body`, the mail writing
slot, the thread as external data, the person's voice per
[ADR-383](ADR-383-A-Draft-Speaks-In-The-Persons-Voice.md)). The confirmed card goes through
the same door as `assistant`. The turn offers the tools only when they can run: reads and
answers with the SMS assistant consent, sending with both switches, the person's activation and
an active mail connector.

### 8. « Suggest a reply » is the same writer, from the answer field

`ToolAssist.SMS_REPLY` runs through the assists' door
([ADR-372](ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md)): both ceilings first, billed to the
account, the read filed. It reads the answered SMS and its thread through the same answer
context as `reply_sms_tool` (`agents/sms/answer_context`), so the same instruction gets the same
words. It needs the SMS assistant consent: without it the line says why and links to the setting,
and the server's refusal is `assist_consent`. The words fill the field; only the person's click
sends.

### 9. A switch removes the act, never the record

`sms_sending` is a capability of its own (route- and service-enforced, its two tools withdrawn
with it, [ADR-280](ADR-280-Complete-Capability-Control.md)). Its read, its deactivation and the
code reveal stay open. The web reads one door, `smsSendingAvailable`, where every sending act is
rendered: an act whose only answer would be a refusal is never offered.

The statistics keep the record too (owner, 2026-11-19): Settings › SMS counts the SMS sent from
LIA apart from those received, each as the page shows it, through ONE door
(`domains/sms/sent_counts.sent_outcomes`, also read by the fold's last day): an aggregate over
the settled states, the few on their way judged by `displayed_state`, exact over the whole
archive ([ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md)). The count stays once sending
is switched off; an instance that never offered sending, with nothing sent, says nothing of it.

### 10. A received SMS's notification answers and deletes

Owner request, 2026-11-19. The notification of a received SMS opens the message on its
click and offers two buttons where the device draws them: « Reply » opens the answer
field, « Delete » erases that one message through the same two-step command as the
page's trash (proposed for that message alone, its scope checked, confirmed), with the
person's own session — never a token carried by the notification. The words travel with
the push (a service worker has no translation), the address is the API's public commands
route, checked by the worker; anything but an erasure that landed opens the message. The
in-app notice offers Open, Reply and Delete; ntfy offers « Reply » as a page it opens —
a topic, the only secret there, never carries an act on LIA's data. The wire stays
content-free (ADR-357).

A browser draws two buttons at most; Safari (an installed web app on iPhone included) and
the iOS shell's contentless relay draw none — the click still opens the message; the
Android shell's native notifications would need a shell release. Whether an ntfy app
draws the « Reply » button is that app's.

## Consequences

- Every SMS sent this way, with its number, stays in clear in the person's mailbox (sent, and the
  destination's inbox), at their mail provider. No automatic cleanup in v1 (owner decision); the
  settings, the guide and the FAQ say so.
- Whoever can put in that mailbox an e-mail from the person's address whose subject is the code
  can make the iPhone send: the code is the secret. The settings advise notification previews
  « when unlocked », the automation filtered on the sender, one device carrying it, and a new
  code if it may have leaked — and before adding the mail account back to an iPhone.
- The latency is the mail provider's (Gmail is fetched by iOS, Outlook and iCloud are pushed):
  hence the proven destination.
- No model is called by sending, the settings, the autocompletion, the exclusion of command
  e-mails or the page. The assistant's writer is billed to its turn, the suggestion to its run.
- The person's own sends write no register row ([ADR-369](ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md));
  the assistant's are effects filed with their decisions.

## What is not proven

- On the owner's iPhone, with e-mails LIA really sent: the automation firing locked and without a
  notification, the latency per provider, accents, emoji and several lines intact, a wrong subject
  refused, one recipient per e-mail.
- A stronger variant — a subject that is the SHA-256 of the code and the content, computed by the
  Shortcut, so the code never travels — needs its own device qualification.

## References

- Spec: [2026-11-18-sms-sending-design.md](../superpowers/specs/2026-11-18-sms-sending-design.md);
  plan and its ledger: [2026-11-18-sms-sending.md](../superpowers/plans/2026-11-18-sms-sending.md)
- Code: [domains/sms](../../apps/api/src/domains/sms/) (`sending.py`, `sending_settings.py`,
  `sending_transport.py`, `sending_router.py`),
  [shared/sms_command_mail.py](../../apps/api/src/domains/shared/sms_command_mail.py),
  [agents/sms](../../apps/api/src/domains/agents/sms/),
  [sms_send_tools.py](../../apps/api/src/domains/agents/tools/sms_send_tools.py),
  [tool_assists/sms.py](../../apps/api/src/domains/tool_assists/sms.py)
- Documents: [SMS_INGESTION.md](../technical/SMS_INGESTION.md#sending-adr-394),
  [GUIDE_IPHONE_SHORTCUTS_SMS.md](../guides/GUIDE_IPHONE_SHORTCUTS_SMS.md)
