# Who the person is, and which side of a record they are on — design

**Date**: 2026-12-09 · **Status**: approach B approved by the owner in conversation ·
**Size**: project (several lots)

## Intent

On 2026-12-08 a proactive discussion opened with « X sent you the landing of his personal
project and asks for a call » about a mail the OWNER had sent that day. Measured on
production (read-only): the context call had understood the episode, but its observation
named the owner in the third person; the decision stored « a friend shared the landing »;
the wording, which reads the raw fact and the decision only, inherited it. Eight stored
context observations name the owner in the third person, several of them mails the owner
wrote. A memory has held the owner's full name since March: retrieval did not save the
decision, so an identity must be DECLARED, never inferred.

The owner's requirements, in their words reduced to rules:

1. Knowing that the person SENT or ANSWERED a mail matters; a sent mail is necessarily the
   person's.
2. The reasoning holds for every mailbox provider (Gmail, Microsoft, Apple), not Gmail alone.
3. The application knows who the person is — name, email addresses, phone number when the
   settings hold one — because it matters in many situations.
4. Every context gets the maximum information to reason well: the chat, proactive
   discussions, proactive notifications, LIA's journal, memories and directives, and more
   generally every model call about the person.

## Root cause (proved)

- The discussion mail projection (`connectors/discussion_projections.EmailRecord`) keeps
  `from`/`to`/`subject`/`body` and drops `labelIds`, the only structural "sent" signal
  (Gmail's `SENT`); Gmail's window search covers the Sent folder by design (ADR-379 §15).
- No model call about the person states who the person is: the chat's response, ReAct,
  planner and analyzer, the background readers (memories, journals, portrait, heartbeat,
  interests, discussions, tool assists) receive no name; no call receives the person's
  addresses as theirs, none their phone. Two name values coexist (first name, full name).
- Graph and IMAP listings never mark `SENT` (only their conversation reads do), contrary to
  what `core/mail_vocabulary.py` states.

## Goals

- **One door for who the person is** (`infrastructure/owner_identity.py`): full name, the
  display name every surface already uses (`resolve_user_display_name`), the login address
  and every connected account's address, the declared phone number and whether it is
  verified — read from the database, never from a provider call.
- **One way to tell it to a model** (`owner_identity_lines.txt`, one renderer).
- **Every module that calls a model declares what it does with the identity**
  (`infrastructure/llm/identity_roads.py`, keyed exactly like `LLM_SPEND_ROADS`, guarded):
  `STATED` (the block reaches the prompt, through named builders), `OUTWARD` (the model
  writes to someone else; it gets only what the act needs, the signature's name), or
  `NOT_ABOUT_THE_PERSON` (catalogue text, OCR, a yes/no classifier), each with its reason.
- **Which side the person is on, for mail, on every provider**: the client boundary marks
  `SENT` wherever the folder is known from the request or the read (Gmail natively; Graph
  and IMAP on a routed Sent search; IMAP on any read of its `\Sent` folder); one door
  (`connectors/mail_authorship.attach_mail_authorship`) annotates each message the person
  wrote (`SENT` label, or a `From` among their addresses) or drafted (`DRAFT`); the
  annotation projection tells every model in words. Every mail lister declares how the
  side reaches what it tells (`MAIL_LISTERS`, guarded).
- **Events**: CalDAV marks `self` on the organizer and attendees whose address is the
  account's Apple ID (Google already does; Graph marks its organizer); the discussion event
  projection keeps the organizer.
- **Proactive discussions repair themselves**: the identity's fingerprint enters the
  interpretation signature (every fact is interpreted again once); the mail authorship
  enters the version of the person's own mails only (received facts keep theirs, so they
  are not paid again); drafts never become evidence.

## Non-goals

- Learning addresses a provider would have to be asked for (Gmail send-as aliases, Graph
  proxy addresses, the iCloud address when it differs from the Apple ID): the Sent folder
  covers aliases on Gmail; elsewhere the limit is stated.
- A Graph call to resolve the Sent folder id on a by-id read: every bounded read counts
  physical requests (`core/read_budget.py`); the address match covers the account's own
  address there.
- Structural marking of the person's own contact card: the stated identity lets a model
  recognise it; no reader is wrong today because of it.
- Any UI change: the person already sees what they sent.

## Anti-goals

- The identity appearing in a log line (ADR-317) or in a third party's conversation beyond
  what the person's act asks (a signature's name yes, a phone number no).
- Re-paying every received mail of every discussion context.
- A per-surface patch the next surface forgets.

## Approaches (chosen: B)

- **A. Patch surface by surface** (the first proposal): rejected — not generic, the next
  reader forgets.
- **B. Two facts, two doors, complete lists held by guards** — chosen.
- **C. Rely on memories, or exclude sent mail**: rejected — the incident proves memories do
  not suffice; excluding sent mail contradicts requirement 1 and blinds Gmail reply
  evidence (ADR-379 §15).

## Decided parts

- Identity read once per chat turn in `stream_chat_response` (the open session), carried in
  state (`owner_identity`, msgpack-safe dict, round-trip tested) and in `LiaRuntimeContext`;
  out-of-turn callers read it through `load_owner_identity(user_id)` (own short session,
  closed before any model call — ADR-304).
- The response gets an `owner_identity` section at the head of « SYSTEM GOVERNANCE &
  IDENTITY »; other builders a `{owner_identity}` placeholder or an equivalent block.
- `user_display_name` keeps its meaning and becomes equal by construction to
  `OwnerIdentity.display_name` (same function, same inputs).
- Annotation values: `sent_by_owner`, `owner_draft`.

## Left to the builder

The exact wording of the block and nuances (English, generic, measured), each module's
road and reason, where each builder places the block, and the tests that prove each.
