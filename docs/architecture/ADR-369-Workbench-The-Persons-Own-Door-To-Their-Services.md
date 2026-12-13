# ADR-369 — The workbench: the person's own door to their connected services

**Status**: Accepted, 2026-10-31.
**Date**: 2026-10-31

**Amends**:
[ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) — the registers record what
LIA did; an act the person does by hand in the workbench is no act of LIA, and every module that
opens a client for it is declared as such (`NOT_A_CAPABILITY_READ`, decision D5).
[ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) — the connector door gains
`open_client_by_type` (Drive, the Hue bridge: no category); no session is held while a provider
answers, on either door.
[ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) — what a provider bounds is
published to the page that writes (`PROVIDER_BOUNDS`, `limits`), and a gesture a provider lacks is
refused unsent.
[ADR-287](ADR-287-Email-Content-First-Detail-Levels-Digests-And-Neutral-Message.md) — an e-mail's HTML is a
DISPLAY contract (`get_message_html`), drawn in an isolated frame and never handed to a model.
[ADR-260](ADR-260-Redis-Key-Families-Scope-And-Reset-Purge.md) — three `USER_RUNTIME` families:
`workbench:idem`, `workbench:download`, `mail:generation`.
[ADR-297](ADR-297-Drive-Folder-Is-A-Tree-And-The-Count-Is-Exact.md) — a linked folder names its
drive (`rag_drive_sources.provider`, 2026-11-05).
[ADR-261](ADR-261-Push-Driven-Heartbeat-Wake-And-Incremental-Drive-Sync.md) — Graph's delta feed and
subscription ride the same drain (2026-11-05).
[ADR-268](ADR-268-Generic-Recurrence-And-Reminder-Management.md) — an event repeats on the one
recurrence engine (2026-11-05).
[ADR-288](ADR-288-Independent-Drafts-Reviewed-One-At-A-Time.md) and
[ADR-289](ADR-289-Draft-Surfaces-Drawn-From-One-Description.md) — three more draft types
(`EVENT_ANSWER`, `FILE_SHARE`, `DOCUMENT_REPLACE`, 2026-11-05).

## Context

A person connects their mailbox, calendar, tasks, contacts, Drive and Hue bridge so the assistant
can act on them. Until now the only door onto those services was a conversation: to check what LIA
did, tidy a mailbox, move a meeting or switch a light off, the person asked a model. That costs
tokens, takes seconds, and is not deterministic. The design (2026-10-30, owner decisions D1–D6)
asked for the opposite: a section « Tools » where the person consults and acts **by hand, with no
model in the path**, at the provider's own latency, doing exactly what was clicked.

## Decision

### 1. A REST bounded context, no graph, no model

`domains/workbench/` serves six tools under `/workbench` — mail, calendar, tasks, contacts, files,
lights — one router per tool, mounted by `router.py` behind the capability
`PlatformCapability.WORKBENCH` (route-enforced, family `work`; off on the demonstrator, whose
connectors are closed). No route calls a model, opens a `TrackingContext`, or writes a decision
row; nothing is learned from what the person does.

`GET /workbench` publishes, per tool, one of four states — `ready`, `not_connected`,
`reconnect_required`, `unavailable` (the instance withholds the provider) — with the active
provider, its features and its bounds, and the section's `limits`. A tool whose connector is not
connected stays drawn, under « To connect » (D6); a tool the instance switches off is not.

### 2. One door, one failure contract, one vocabulary

`clients.open_tool_client` opens a tool's client through the category door (`open_active_client`)
or, for Drive and the Hue bridge, `open_client_by_type`; either way the connector session is
closed before the provider is asked. Every provider call runs inside `calls.provider_call`, which
turns a client failure into ONE stable refusal by its type and answered status — never by its
words — knowing whether the call was an act (a lost answer to an act is `outcome_unknown`, never
« unavailable »), and counts it under closed labels. The codes (`errors.py`) each carry a sentence
in six languages on the page.

Identifiers travel in the query string or the body, bounded and pattern-checked (`ids.py`), and
every client that puts one in a URL path quotes it as ONE segment
(`connectors/clients/path_segments.path_segment`; a segment of `.`, `..` or nothing is refused
before any request, since the HTTP client folds it away).

### 3. One provider per category, and a descriptor of what it accepts (D1)

`features.py` declares, per connector type, the gestures its client accepts (read state, labels,
drafts, all-day events, conferences, attendee notification, occurrence edits, multi-valued
contacts, groups, exports…) and the bounds it imposes (`PROVIDER_BOUNDS`). The page offers only
what the descriptor says; a gesture outside it is refused unsent (`not_supported_by_provider`).
A boot assert refuses a connector type of a workbench category with no entry
([ADR-085](ADR-085-Draft-Display-Registry.md)'s completeness rule).

### 4. Parity, and the assistant gains what the clients gain (D2)

A gesture one provider's client has exists for the others, and whatever the clients gain for the
workbench reaches the assistant's tools in the same lot:

- **read state** on the three mail clients (`mark_read`) and a provider-neutral
  `set_email_read_state_tool` (`reversible`, no confirmation);
- **all-day events** on the three calendar clients and `all_day` on the calendar tools, their
  manifests and the confirmation card;
- **multi-valued contacts** on the three contacts clients — a typed list sent REPLACES that list,
  one left out is KEPT — and an `update_contact_tool` that no longer drops a contact's other values;
- **contact listings in family-then-given order** on the three contacts clients (2026-10-31): the
  assistant's listings read the same order;
- **calendar ids as path segments** and attendee notification on an update (`send_updates`, Google;
  Graph notifies on its own, CalDAV cannot);
- **Drive**: file ids as path segments, every value in a `q` expression escaped as Drive's grammar
  asks (the backslash before the quote), a search paged by Drive's cursor, and no `orderBy` beside a
  full-text term (Drive refuses it — the assistant's full-text search failed on every call).

A display-only contract (an e-mail's HTML) reaches no tool: a model reads text, never markup.

**Whoever reads a person's tasks reads ALL their lists (owner rule, amendment 2026-11-10).** The
list a tasks connector's settings name as the default is where a NEW task goes when the chat names
none, and nothing else. The Tools' views across the lists and the home's card came first; the
assistant's tools, the heartbeat and the radio's journal followed in the next lot, through the one
walk (`connectors/clients/task_lists.py`: a few lists at a time, a failed list named, a cut stated,
and « no task » never told on a list nobody could read — `EveryTaskList.tasks_or_failure`). Three
defects were measured on the way and are closed by `agents/tools/task_list_scope.py`:

- a list the model names, by its id or by its name, is THAT list or a refusal
  (`INVALID_INPUT`, pointing at `list_task_lists_tool`): the list's own id was looked up as a name,
  found nowhere, and silently became the provider's default list — a task created where nobody
  asked;
- an act on a task that exists runs in the task's OWN list: the one named, else the one the
  conversation last looked it up in (each task read carries `tasklist_id` and `taskListName`),
  else the one that HOLDS it — every list is asked, the default one first
  (`find_task_lists`; measured on Graph, a list answers 400 for another list's task and 404
  for an id nobody has). A task no list holds is refused (`INVALID_INPUT`), never acted on in
  a list picked for it, and a list that could not be asked is never read as not holding it;
- the creation card says which list the task goes in, and `list_task_lists_tool` gives each
  list's id and name in `structured_data`, the default one marked only when it is known.

The Tools' tasks screen follows the same rule: an address that names nothing opens on « All
tasks » (`useTaskPlaces`), not on the default list; a task named without its list is the one
case still looked for there.

Two readers followed on the owner's explicit decision the same day, each keeping what makes it
what it is:

- **a PEER's tasks** (`get_peer_tasks_tool`, amending ADR-182 §D1ter): every list of theirs is
  read — their default list is where THEY create a task, not what they share. What leaves stays
  what the share level names: the TITLES, the most pressing first, never a list's name. The
  share's label and the FAQ say « every list », so the person sharing reads what they open;
- **the discussions' tasks source** (`connectors/discussion_tasks.py`): each list is its own
  CONTAINER, so a task's reference is minted under its list's scope and read back there only
  (a reference minted under the provider's alias, before this, is still read). The read's
  physical-call budget bounds the lists read (`DISCUSSION_READ_CALL_LIMIT` − 1: one call lists
  them, one reads each) and a page that could not cover them all is `truncated`. A provider's
  failure stays the READ's failure, never a list set aside: the gateway's backoff depends on it.

**An instant is the same for both providers** (same amendment). Measured on Graph: a To Do
`$filter` refuses a numeric offset (`…T00:00:00+01:00`, HTTP 400) and accepts the same instant in
UTC. The radio's journal sent local midnight with its offset: its two tasks readers had never
read a To Do account. `MicrosoftTasksClient` now sends the three filter instants in UTC
(`_filter_instant`); Google is handed them as given.

### 5. An e-mail's HTML, isolated (D3)

`get_message_html` on the three mail clients follows one rule: every `text/html` part in document
order, joined, leaving out a part that carries a file name and anything inside an attached message;
charsets honoured. The page draws it in an `<iframe sandbox="" srcdoc>` — no script, no form, no
same origin — whose document opens with its own Content-Security-Policy, a `no-referrer` policy and a
light colour scheme, cut at `WORKBENCH_MAIL_HTML_MAX_BYTES` and said so. The text reader stays one
click away. Navigation attributes are removed from links, including SVG links and
links inside templates or `noscript`; a sender's base and refresh are removed too.
The browser parses under the document's policy before applying these changes,
and the reader is loaded without SSR because it uses browser DOM APIs. The walk
of template fragments is iterative, independent of sender-controlled nesting depth.

Release review, 2026-10-31: a real-browser probe showed that an explicit
`target="_self"` overrides the base target and navigates the frame to an origin
allowed by the parent's `frame-src`. An empty sandbox alone does not forbid that
navigation. Unit regressions and the hermetic original-layout browser journey
cover explicit targets, SVG, `noscript` and retained readable layout.

Amendment 2026-11-04 (owner, A1): the frame reads as a mail reads. Its sandbox gains
`allow-popups allow-popups-to-escape-sandbox` and nothing else: it stays an opaque origin,
with no script and no form. Links are no longer removed: an `http`, `https` or `mailto` address
survives, rewritten to a new tab that cannot reach back; any other loses its address. Embedded
images always show. Remote images load on the reader's click, for that one message: the sender
then sees the opening and the address. The page offers the button alone (owner, 2026-11-05); what
it tells the sender is said in the help.

### 6. No register row for the person's own acts (D5)

The registers answer « which capability did LIA use »; a person acting by hand uses none. No
workbench route files a consultation, claims an effect, or writes a decision: every module that
opens a client is declared in `effects/direct_client_callers.py` (`NOT_A_CAPABILITY_READ`) with this
decision as its written reason. Send idempotency therefore lives in Redis, not in the effect ledger:
a submission key, claimed before the provider call (`idempotency.run_once`, family
`workbench:idem`), settled `done` or `unknown` — through a cancellation too — and a replay answers
the stored outcome (`already_submitted`) instead of sending twice. Calendar creates keep the
provider's own idempotency.

### 7. Freshness after a write

Every cached read of a Gmail mailbox lives under the mailbox's **generation** (`mail:generation`);
every write through the client's request door moves it, so the next read after a trash, a label or a
read-state change is fresh — for the assistant too. The workbench itself reads with `use_cache=False`.

### 8. What each screen promises

As decided on 2026-10-31. Phase 2 changed several of these promises (the files category, Outlook's
settings, whole series, shared drives): the dated amendments below hold.

- **Mail**: folders and labels, a listing by cursor, search, a reader (text, or the isolated
  original), read state, trash, labels, compose, reply, forward, drafts, Gmail's vacation and
  filters; attachments downloaded through the download door below.
- **Calendar**: agenda, week and month over the account's days; a window is at most
  `WORKBENCH_CALENDAR_WINDOW_MAX_DAYS` days, each calendar drained up to
  `WORKBENCH_CALENDAR_WINDOW_MAX_EVENTS`, a few calendars at a time, and each answers on its own (an
  error, a cut, events whose times could not be read). Times are a wall time and a zone id, never an
  offset; an all-day end is exclusive. An occurrence of a series is edited alone where the provider
  can; a series change is refused, and said. The guests come right under the title, each suggested
  from the account's contacts while it is typed, by the matcher a message's recipients use (owner
  requests 2026-10-31: the same field as « Send by e-mail »; the calendar publishes the shortest
  query searched).
- **Tasks**: lists and tasks by cursor, completion shown at once and rolled back on a refusal.
- **Contacts**: the account's contacts by cursor, a search, a group and Google's « other contacts »,
  each page saying when it may hold more, every listing sorted by family then given name and each
  contact drawn « Given Family » (owner request 2026-10-31): a cursor-paged listing is ordered
  where it is paged — Google (`sortOrder=LAST_NAME_ASCENDING`) and Graph (`$orderby=surname,
  givenName`) sort their pages, iCloud sorts the book it reads whole, and the workbench sorts what
  is answered in one go (a search; a group, read whole — at most
  `GOOGLE_CONTACT_GROUP_MAX_MEMBERS`, one batch — before it is paged), all by ONE key
  (`normalizers/contact_order.contact_order_key`); typed multi-valued editing. « See the relationship »
  asks `GET /relations/lookup/name` for an exact identity across all relationship records. The lookup
  applies `fold_name` and the person's declared merges before the overview's recency cap, including
  relationships whose only activity is SMS.
- **Files**: My Drive and its folders by cursor, a Drive-wide search by cursor, a breadcrumb walked
  up to My Drive under `WORKBENCH_DRIVE_BREADCRUMB_MAX_DEPTH`, a Google document exported (Docs to PDF
  or DOCX, Sheets to XLSX, Slides to PDF or PPTX), « Open in Drive » only on Google's own https hosts,
  the trash. Shared drives are not listed, and the root says so.
- **Lights**: rooms, lights and scenes, controls drawn from what each lamp declares, a brightness or
  colour committed on release. Rooms and lamps come in alphabetical order, in the reader's language
  (`inNameOrder`, applied once where the bridge is read, so the room opened by default follows it).
  A lamp's colour temperature and colour sit in one section folded until opened, its pill saying
  the current tone; the temperature comes before the colour, and the colour is the lamp's current
  colour alone — one swatch whose press opens the platform's choice panel (owner requests
  2026-10-31; the eight quick swatches and their « pressed » ring are gone).

### 9. Downloads

One download at a time per account (`workbench:download`, an owner-token claim that expires on
its own; our throttle never fails a download when Redis cannot answer), never past
`WORKBENCH_DOWNLOAD_MAX_BYTES` — refused before the body is read when the provider lists a size — and
served as a file the browser never renders: `Content-Disposition: attachment` with a sanitised name,
`Content-Security-Policy: default-src 'none'; sandbox`, `Cache-Control: no-store`, the declared type
served opaque when it is malformed (`downloads.py`, shared by mail and files).

### 10. The page

A header destination « Tools », right after « 3D » (the world); a row of the six tools ABOVE the open one at
every width — owner decision 2026-10-31: the validated vertical rail took a quarter of a laptop's
width from tools that need it, and a phone had to go back to a list screen to change tool — which
scrolls sideways on a phone and brings the open tool into view; the section opens on the first ready
tool at every width. One tool per screen; the open item rides the address (opening pushes, closing
replaces), and below `lg` it takes the list's place with the focus following it there and back.
Every screen is proven in light, dark and OLED at 1440 and 390 px.

On a large screen the person sizes the vertical panes by hand — owner request 2026-10-31: the mail's
folders and, beside a message, its list; the calendars and, from `xl`, an event's detail; the task
lists and a task's detail; the contact list; the file list (the lights are cards in a grid, not
panes). One window splitter for every hand-sized pane, the debug panel's included
(`components/ui/pane-separator.tsx`: dragged, the arrows, Home/End, Enter or a double-click to
restore), one declaration per pane (`lib/workbench/panes.ts`: its bounds and the share of its row it
may take, so the third pane of a row always keeps at least 30 % of it), and the width a preference of the
DEVICE (`workbenchPanesStore`, outside the purge registry like the dock's). A pane nobody sized keeps
its layout's own responsive widths; a kept width the row cannot hold is drawn clamped and comes back
on a wider window.

On a computer the section runs the whole window — owner decision 2026-11-04: every page stood on the
centred 1280 px rail, so a tool had 1216 px on any screen. From `lg` the page's frame is
`PAGE_FRAME_WINDOW` (`lib/dashboard-nav.ts`: no ceiling, a 16 px gutter); below `lg` it is the rail's,
and every other page keeps the rail. The dashboard layout decides it from the address the header's
active state already reads (`isActiveRoute`), so a new tool inherits it. The notice of a broken
connector takes the frame of the page under it. The header stays on the rail, as it does over the
world: following the page, its icons would move on every way in and out of the section. The panes'
responsive widths do not change, the free pane of each row takes what the window adds, and from `xl`
the lamps take as many columns as hold a 24 rem card (`auto-fill`, so that a lamp alone stays a card).
A 1280 px window gains its gutters alone, 32 px: the ceiling never applied there.

Amendment 2026-11-04 (owner): the rail itself opens, so that the interface breathes when the screen
allows it. Seen across the whole window, every screen looked stretched but the world and the tools,
which keep it; the other pages looked cramped on the rail. Its ceiling becomes half as wide again,
1920 px, and the header stands on that same rail on every page, where it had a width of its own: its
icons still never move, and its two ends line up with the page. The chat's thread and composer gain the
same half from `lg` (1536 and 1344 px), and the words of a rendered text keep a 1024 px reading width
that its tables, code and cards do not have, because the wider thread drew a long answer at 217
characters a line against 136. FAQ answers and plain-text documents take that width too. (Withdrawn for chat answers on 2026-11-24, owner: their words run the width of the bubble, « whoever finds a line too long narrows the window »; a composed answer's lead title lost its own 34 em ceiling the same day. FAQ answers and documents keep the reading width.) Each ceiling
is one theme token (`--container-*`, `styles/globals.css`), read by its `max-w-*` class and by the
stylesheets. None can act below `lg`, since the root rem never scales; a window of 1920 px or less is
filled by the rail, behind its 32 px gutter.

Amendment 2026-11-05 (phase 2, ergonomics): what a gesture may not do behind the person's back.
A drag sends a change at once, undone from its toast, except on an event with guests: its editor
opens on the new time with « tell the guests » in sight, and nothing leaves until the person saves,
so nobody is told by a slip of the mouse. Only an event living within one day drags, from `lg`; the
editor is the keyboard's way and the single-pointer one (WCAG 2.5.7). « Send » holds a message for
`WORKBENCH_SEND_UNDO_SECONDS` on the page, the server knowing nothing yet, so taking it back needs no
act of the provider; a screen going away meanwhile sends it, since the person pressed « Send », and
what then fails is said with a way to copy the words, which exist nowhere else. A subject never rides
an address on its way to another tool or to the chat: it is held in the page (`lib/workbench/handoff`)
or left as the person's draft (`seedInputDraft`), nothing sent. A page of a listing is never sorted
on the page: a folder's order is asked of the provider, and a list is headed by letter only where
the provider answered it in that order. The composer leaves what is behind it usable: `role="dialog"`
with `aria-modal="false"`, its focus given back.

Amendment 2026-11-05 (phase 2, reading a mail): an image the message carries is its own part, so
drawing it tells a sender nothing and asks no click. It is read apart, by the `cid:` names the page
found in the HTML, and reaches the frame as a `data:` address of an image type, under
`WORKBENCH_MAIL_INLINE_MAX_BYTES`; what is left out is counted and said. A one-click unsubscribe
(RFC 8058) is an act on a stranger's server: the message is read again rather than an address taken
from the page, the POST leaves through `pinned_stream` with the RFC's one line and nothing of the
person, and only a 2xx counts, a redirect being a new address nobody checked. An attachment is read
in the page as a drive's file is (« the owner's remarks », below).

Amendment 2026-11-05 (phase 2, sorting the mail): one contract on three shapes of a move
(`connectors/clients/mail_moves.py`). A place is a role or a folder of the person's own; Gmail moves
labels and keeps the id, Graph answers a new id, IMAP finds it by the `Message-ID` read before the
move, a header searched only when it is a plain `<…>`. Each message is answered, what became of its
id included, and a failure of the mailbox after one message moved leaves the rest unanswered rather
than hide what moved; `mark_read` now keeps that promise too. Three decisions follow from what was
measured or cannot be otherwise:

- A view (the starred, the sent, Gmail's all mail) is where a message is LISTED, not where it is:
  nothing is sent back to it, so a move from one offers no undo.
- Gmail deletes nothing for good: `messages.delete` needs `https://mail.google.com/`, which LIA does
  not hold. Asking for it would widen what every Gmail account grants for one gesture Gmail does by
  itself after 30 days; `PERMANENT_DELETE` is absent from its features and the screen says so.
- A folder holding anything is never deleted. Measured on outlook.com: `DELETE /me/mailFolders/{id}`
  answers 204 and what the folder held then reaches no folder the person can open, Deleted Items
  included. IMAP's DELETE destroys its messages too. A gesture that reads as tidying up must not be
  the one that loses mail.

The assistant gained `organize_emails_tool` and, on Outlook and iCloud, `manage_mail_folder_tool`,
each undone by one more call; deleting for good stays by hand (A2). The figures on the rail and the
pane are polled every two minutes while the page is seen, never the listings; a figure that grows
reads the listing again.

Amendment 2026-11-05 (phase 2, the calendar): an invitation is answered in three shapes
(`connectors/clients/calendar_answers.py`): Google writes the attendee it marks `self`, Graph has an
act per answer, CalDAV changes the person's own `PARTSTAT` and leaves the rest to the server (RFC
6638). `own_answer` is the ONE reading of what the person answered, the page's and the assistant's:
an organiser has no invitation, though Google lists them among the attendees. The answer leaves for
someone, so `respond_to_event_tool` DRAFTS it (`DraftType.EVENT_ANSWER`): no native tool asks through
a pre-execution card. The card names the event, the answer and who is told; « rather maybe » on it
changes the answer alone, and a word off the calendars' vocabulary leaves the card as it was.

What an event says beyond its time is one contract too (`calendar_options.EventOptions`, Google's
words the normalisers' vocabulary): a reminder, free or busy, private, each left out when nobody
said it, so a provider's own default is nobody's to overwrite by accident. The assistant reads the
same three through `agents/calendar/event_options.py`, whichever the door: a tool's arguments or a
card changed in words.

An event's zone is read where each provider keeps it, Windows' names translated on Graph; UTC is how
a provider keeps an instant, never a zone anybody chose. The form opens on that clock; a drop keeps
the account's, because it reads the view.

Dated tasks reach the calendar through one read of the server (`GET /tasks/due`), never one request
per list from the page: the lists are asked a few at a time, and what could not be read, or was read
in part, is said.

Moving an event and managing calendars are the person's own acts, by hand. Google moves an event by
name. Graph has no such act and CalDAV none its servers share: the event is copied, then the
original removed, last, so that an event is never lost. A copy would reach guests twice and break a
series, and on Graph lose attachments: those are refused before anything is sent, and a copy whose
original stayed is said to stand in both (`event_left_behind`), never left to be found. Measured on
outlook.com: a new id, the original gone, notes, place, reminder, free and private kept, the event's
own zone lost, its instants right. ONE door decides which calendars may be renamed or deleted,
whatever a request names (`manageable`, from the listing): the account's main calendar and those
shared with the person are touched by no request. A name a calendar answers to is refused for every
provider, because iCloud finds a calendar by its name.

Amendment 2026-11-05 (phase 2, the files): one contract, two drives, and three things only Graph
makes hard. `files` is a category like the others, exclusive, and `FilesClientProtocol` the one
contract: OneDrive speaks Drive's words at the client boundary (`onedrive_normalizer`), so the
screen and the assistant name no provider. `manage_files_tool` organises and `share_file_tool`
drafts; `drive_tools` resolves by category.

Graph answers a copy 202 and works on it alone, and `conflictBehavior` is documented unsupported on
OneDrive Consumer: a name a folder already holds would fail where nobody hears it. So a copy and an
upload read the target folder first (`_name_must_be_unused`), a PUT on a path otherwise replacing
what is there, and a copy is said as under way, never as done: nothing polls the monitor, and a
failure Graph finds later (a quota) stays unheard. What OneDrive refuses in a name is refused
before anything leaves (`name_refused`), from one constant the tool's wording reads too.

A view is what a drive keeps across its folders. It stands nowhere, like a search: nothing is
created or sent there, and the walk of a move starts at the top. Drive lists a shared drive as a
folder, so the screen opens one with nothing of its own; every Drive call says it can reach such
items (`supportsAllDrives`), or Drive answers 404. OneDrive offers no view: `sharedWithMe` and
`recent` are deprecated, its recycle bin cannot be listed, and SharePoint libraries need a scope and
a work account nobody here can prove them on. `restore` exists on OneDrive Personal alone, so
**Undo** is offered on both drives and a work account's refusal is said.

Deleting for good and emptying the trash stay the person's own, after a question (owner decision
A2): no tool does it, a guard says so. Sharing tells a third party, so the assistant drafts it
(`DraftType.FILE_SHARE`), and the page's own act runs once per submission. A link anyone can follow
and taking an access back stay on the page. A file sent by the assistant is one LIA holds under a
name the model can read, from the attachment hint or the generated-files lookup: no id is carried,
and its row is read on a session closed before anything leaves (ADR-304).

A preview takes the account's one transfer, now shared by what goes down and what goes up
(`one_transfer`), because a client holds the file in memory; what it serves is told under « the
owner's remarks », below.

A file of the drive leaves with a mail as a third source of `outgoing_files`' caller, read when the
message leaves and stopped the moment their total passes what the provider carries.

Amendment 2026-11-05 (phase 2, composing): one answer, measured on a real mailbox, and four things
a composer must not lose. Graph answers 202 to `forward` with `ccRecipients` beside `toRecipients`
and copies nobody, in silence: a copy rides on `message`, as attachments do. A reply's recipients
are read when the person answers (`GET /mail/reply-recipients`), never with the message, because
the mailbox's own address costs a call the reader has no use for; the rule is the clients' own
(`reply_recipients`), and from then on what leaves is what the person sees. Nothing read, the
provider computes them as it always has.

A file of the device is kept first (`keep_device_file`), as any upload and under its deadline, then
rides like the person's other files. The chat's door takes what a model reads; a message carries
anything, so its type is what its bytes say and only then what its form declares, and an SVG is
served as a download everywhere, being a page that runs scripts.

A draft holds files through one contract on three shapes: Gmail and iCloud edit the raw message
(`edit_draft_message`), Graph writes each on its own resource. They leave by name, the one handle
that lasts from one read to the next (ADR-296). A quiet composer saves by itself after
`WORKBENCH_DRAFT_AUTOSAVE_SECONDS` (`0` switches it off), so most new messages reach « Send » as a
draft: a send waits for the save on its way, and reads the fields and the last save as they stand
then, or a file already on the draft would join it twice. A draft reopened is edited as text:
changing it takes its formatting with it, never its files.

A signature belongs to the mailbox, in its connector's encrypted preferences, on the three
providers. `free_text_fields` declares it: it keeps its lines and quotes, which a preference that
reaches a prompt never may. One door reads it (`mail_signature`), from the database alone, for the
composer and the assistant, which adds it to the body its card shows (owner decision A3). The
delimiter lives there too: the page is given the block to append.

Formatted words are a stranger's HTML to the server: `html_body` REBUILDS them from an allowlist on
one pass of the standard library's parser, so a mark nobody thought of never passes, and what holds
code goes whole. `lxml_html_clean`, already a dependency, says itself it is not for hostile input.
No editor library: `contenteditable` keeps typing, undo, Ctrl+B and input methods the platform's,
and sixty packages for five gestures are not worth their surface. A paste arrives as words. A
formatted reply is the message's whole body on Graph, which refuses a comment beside it, so the
original is quoted there by the rule Gmail and iCloud use (`quoted_reply`, `forwarded_body`), as
words: what it holds is escaped, never run as a page.

An alias is Gmail's alone (`send_as`): it rewrites a `From` it does not know in silence, so the
address is read against `sendAs` first, and refused elsewhere rather than accepted and dropped. It
is stamped in the two doors every Gmail message goes through (`_send_message`, `_save_draft`), the
second because of the first paragraph above: a new message usually leaves as a draft.

The assistant gains what the screen gained: `file_names` and `drive_file_ids` on `send_email_tool`,
`reply_email_tool` and `forward_email_tool`, named on the card and read when the message leaves
(`email_files`), the copies of a reply, and a forward that works where it never did: it read a
Gmail tree Outlook and iCloud do not have.

Amendment 2026-11-05 (phase 2, conversations): what makes a conversation differs, what a reader
gets does not (`mail_conversation`): headers alone, oldest first, the newest kept, the cut said,
drafts left out, and no total. Gmail reads a thread. Graph needs the conversation's id and a sort,
and answers 400 to the pair unless the sorted field leads the filter (measured on a real mailbox):
a date bound that excludes nothing leads it, and `isDraft eq false` stays inside the query, where
a draft cannot take a place of `$top`. IMAP keeps none: `References` starts with the message that
opened the conversation, so that id names it (`conversation_opening`), and a search for it in the
message's folder, the inbox and the sent folder finds the rest. An id is read only if a search can
carry it: a stranger writes these headers, and IMAP's criteria leave in US-ASCII.

The band stands under the reader's toolbar, outside the message: it does not move the words, stays
while the next message loads, and keeps the focus on the link it was on, so every row is a link,
the open one included. It is read once the message landed, so the message never waits for it, and
kept while the person walks it (`conversationAnchor`). The list can draw a conversation as one line
under its newest message, by what is LOADED, so no line claims how many messages it holds. A
selection ticks lines and an act takes the messages they stand for; a star goes to the newest
message and comes off all of them. The plan said Gmail and Outlook alone. iCloud's listing reads
headers anyway, so nothing proved it impossible (D2), and no capability is needed.

`get_emails_tool` takes `whole_conversation` beside `message_id`, under the one bound that caps a
batch of ids, and the cut reaches the model beside the items. A message in the trash stays part of
what was said on Gmail and Graph, which hold it in the conversation; iCloud's search does not read
that folder.

Amendment 2026-11-05 (phase 2, tasks): To Do answers 200 to two requests that change nothing, so
a write is proven by reading back. A PATCH of `parentListId` moves no task, and `isReminderOn:
false` leaves the reminder on: `reminderDateTime: null` takes it off. `/move` answers 400: a task
goes to another list as a copy, its original removed last, so it is never lost, and one left in
both lists is said (`TaskLeftBehindError`, a status of its own in a selection's answer). A copy
keeps the importance, the categories, the body, the steps, the status and the completion date;
it takes another id, which the answer gives.

To Do alone keeps steps, an importance, a reminder and a repetition; Google alone keeps an order.
Each is a capability of the descriptor, refused unsent elsewhere, and Google's client refuses what
it would drop rather than drop it. A repetition is one word on the screen (`repeat_of`): a pattern
the word cannot say stays `custom` and is left as it is. It starts on the task's due day, and
taking that day away takes the repetition with it (measured).

Clearing what is done DELETES it on both providers: Google's `clear` only hides a task from a
listing, and the screen's completed listing asks for the hidden ones. A view gathers what every
list holds for one stretch of the account's days. Reordering is up and down in the detail, which
WCAG 2.5.7 asks for whichever way a drag would go. The assistant gains `rename_task_list_tool`
and `move_task_tool`, each undone by one more call, and writes To Do's details through its drafts;
on Google it is told so before any confirmation.

Amendment 2026-11-05 (phase 2, contacts): a contact's given and family names, job, website and
birthday go by one write contract on the three providers (`clients/contact_details`): left out a
field is kept, an empty text empties it, a birthday goes by a flag. A company and a job share one
Google entry and one vCard card: writing either keeps the other. Google derives its display forms
from the parts, so they never go back beside a changed part; Graph derives its display name too
(measured). A birthday with no year stands in 1604, as on Apple's and Microsoft's own, and is read
back as none on all three; the screen shows it, removes it, and writes none.

A contact leaves and arrives as a vCard through one door (`normalizers/contact_cards`). An export
reads up to `WORKBENCH_CONTACTS_EXPORT_MAX` a page at a time, its cut said in the file's name, the
only channel a download has. An import takes `WORKBENCH_CONTACTS_IMPORT_MAX_CARDS` cards, once per
submission, one at a time, as Google asks of mutations for one person, within one request a
proxy's timeout still answers; it answers card by card, and a card refused costs only itself.

Every picture is redrawn before it leaves (`contacts_photos`): one JPEG of at most
`WORKBENCH_CONTACT_PHOTO_MAX_SIDE` pixels. The metadata stays behind, so a phone's GPS reaches no
provider; a card stays a size iCloud takes; what is no image is refused here. A photo is read by the
server and reaches the page as a blob, believed only when its first bytes say so: a card's script
never leaves as an image, and an address a card names is never followed. Graph writes at
`photo/$value` and deletes at `photo`, where `$value` answers 405 (measured).

A group is one word on the three providers: a Google group, a Graph category, an iCloud group card.
Graph has no group a contact sits in several of, and deleting a contact folder deletes its
contacts, so a category it is: a free word is taken and `categories/any(...)` filters answer
(measured). Graph holds no empty group, so on every provider a group is made by adding someone to
a name. Past the bound of its scan, Graph's list claims no count. The assistant reads groups on the
three providers; only « other contacts » stay Google's, and a contact met in mail can be kept
(`copyOtherContactToMyContactsGroup`).

Amendment 2026-11-05 (phase 2, repeating events): a repeating event is the one recurrence of LIA
(`core/recurrence`), dictated to the assistant in the same words as a routine, and translated once
per provider (`clients/event_recurrence`): an RRULE for Google and iCloud, a `patternedRecurrence`
for Graph. A shape Graph cannot hold (the last day of a month, a fifth weekday, several days of a
month) is refused by name, never held differently: as a 31st it would skip every short month. A
series starts on the event's own day, and a rule that day does not belong to is refused before
anything leaves, because Google would keep the day as an extra occurrence and Graph would refuse.
An end date is the last local day, included: a day for an all-day series, the last second of that
day in UTC for a timed one, as RFC 5545 asks.

A whole series is asked for, never assumed (`scope`): this occurrence stays the default where a
provider can change one alone, and iCloud, which cannot, offers the series only. It reaches the
master (`recurringEventId`), keeps the series' first day and takes the new time of day and length,
since an occurrence's date is no date for the series; what was not asked is not sent, as a provider
may reset a series' exceptions on a new start. Measured on Graph: a master's change reaches every
occurrence, and a master's deletion removes them all.

Amendment 2026-11-05 (phase 2, search and lights): one search reads the four tools that can search,
at once, each its own request, and starts on Enter: a key press would read four providers. A tool
that fails is named beside what the others found, and a bug in one is logged by its type and named
the same way, so it never empties the others (ADR-292). What a search could not cover is said, not
guessed: a page cut at five, a calendar past the published bound, and a mailbox read from its inbox
alone, because « everything » is a place only Gmail has. Tasks are left out: no provider searches
them.

A zone is a room's shape whose children name lamps, not devices, so one reading of a group serves
both, and it stays out of « All off », its lamps going with their rooms. A lamp the bridge cannot
reach offers nothing: a bridge accepts what it cannot deliver, so the gesture would read as done.
Unknown is not lost: a lamp nobody reports on is drawn as usual. A group's tone offers a colour as
soon as one lamp takes it, and the temperatures all of them accept. A bridge without one of the
two new resources (404) reads as holding none, in the client, so the screen and the assistant keep
working; any other refusal stays a failure. Field names follow the public OpenHue description: no
bridge was available, and no lamp of the owner's was moved to prove them.

Amendment 2026-11-05 (phase 2, OneDrive everywhere else): the briefing, the assistant's Excel and
Word tools and the spaces' folders answer to the account's drive. `recent_files` is on the contract,
and on OneDrive it is built from the feed (`onedrive_recent`). Measured on a real personal drive of
30,960 items: a search refuses an empty query, ignores `$orderby` and stops at 200 items, a folder's
date does not follow what changes under it, `recent` answers one item, enumerating takes a minute;
each of these found none of the ten latest files. The window starts from the top of the drive and
is exact for whatever changed since. Office files read from their bytes under an archive budget
(`office_files`). A workbook is written through the Excel API on a work drive and refused before any
card on a personal one, where a rewrite would lose what `openpyxl` does not carry; a document is
rewritten whole on the `eTag` it was read at, Graph not documenting that header on this call. A
source names its drive (`rag_drive_sources.provider`), a folder of the other one is kept and waits,
its documents searchable. Graph's delta speaks Drive's feed so one drain serves both, a forgotten
token rebasing like a long feed; its subscription renews in place, one per resource. The reads, the
walk and the feed are measured on that drive; the Word write, the Excel API and the subscription
still follow Microsoft's documentation alone.

Amendment 2026-11-05 (phase 2, Outlook's settings): automatic replies and rules speak the one
vocabulary of Gmail's settings client, through `mailbox_settings_of`, so the screen and the four
assistant tools carry no branch per provider; the read tool is now `get_mailbox_settings_tool`. A
category tool names the providers that hold it (`served_by`), and leaves the catalogue of an iCloud
account. What Outlook cannot hold is refused before anything is sent: a reply has no subject, a
schedule has an end, a rule reads no Gmail search. They need `MailboxSettings.ReadWrite`, which an
existing connection lacks: Graph answers 403 (measured) and the refusal says to reconnect. The shapes
follow Microsoft's documentation: the test account does not hold the right, so nothing is measured.

Amendment 2026-11-05 (phase 2, Android shell): a file and a new window are the host's to take, and
Capacitor sets neither. A `DownloadListener` hands the file to the system's download manager with
the cookie of the host that set it; `setSupportMultipleWindows` makes a sandboxed frame's link
reach `onCreateWindow`, where only a gesture of the person opens anything, and only http, https
and mailto leave. The API on a sibling host stays in the WebView (`shouldOverrideLoad`), the one
place holding the session. The web asks the shell what it can do (`capabilities`): it moves with
the server and the shell with the store. Measured on the real debug APK against a stand-in
server. It reaches people with a store release, which is the owner's decision.

Amendment 2026-11-06 (the owner's remarks on a phone): a phone reads a line at a time, so a line says
what it holds. The actions of a tool leave the rail's row below `xl`, and on their own line the
search and **Refresh** start it and the act the tool leads with ends it. A detail draws its acts
as a message's reader does, at every width and a task's included: the way out, then icons at the
end of one bar (`DetailBar`), what is less common behind « … ». A tool declares what it offers and
in what order (`DetailAct`), the bar decides the drawing, so a « … » of one is never opened: its act
stands in the bar. An open event keeps all its acts there, « Ask LIA » included, and « Move to… »
opens the calendars it can go to under its own icon (`choices`), even for one: an icon names nothing
on a phone, and a press never moves an event to a place the person has not read. Five icons leave a
small phone little room: the tool's name gives way, and under larger text the icons take another
line, so an act is never cut. Whatever order a tool declares, every bar ends on the deletion, then
the question to LIA, « … » before them; a message's reader keeps that order, with archiving, moving
and reporting spam behind « … », and a file brings moving, sharing and mailing into its bar. A task's
« Save » stands outside its form and still submits it, through `form`.
A phone's native list is as narrow as it likes and cuts a label, so the mailbox's folders leave
`<select>` for the application's listbox, as wide as the pane, with what the column holds in its
order. A message's answers stand above its text as well, a pane being taller than the screen. Its
three views keep a place each on a phone's line, at the start, in the middle and at the end, and
stand together in the middle from `sm`. On a phone a task list's head stands in the middle of its
pane, and the calendar's toolbar starts on today, ends on the period, and gives its search all the
room the calendars leave. A large screen's reader always shows a message, the list's first while
none is asked (amendment 2026-11-27 below): nobody opened it, so it rides no address and stays
unread until the person opens it, since a tool does what is clicked and marking read writes to the
mailbox. A room or a lamp that is off stands apart from the page, under it in a
light theme and above it in a dark one, where it never outshines what is lit (`--color-unlit`). The
calendar stops printing the
account's zone at every width: the times were never in doubt, and a zone of its own is still said
on the event. The labels are the owner's; each keeps its long form for the ear where the short one
would lose it (« Open » tells which drive).

Amendment 2026-11-06 (the owner's remarks on forms): a form opens and ends one way, whichever
tool draws it. `ToolForm` holds that way: a head at the left at every width, acts that take a line
each and the whole width on a phone, the act first, a « Cancel » in « Delete »'s style on every
screen, confirmations included (`useToolConfirm`); `NativeSelect` draws a list as a field, keeping
the platform's picker. `toolForm.guard.test.ts` refuses a tool's own head, end, question or list.
In a confirmation the two buttons therefore look alike, and their words and places tell them
apart: the owner's rule, recorded so nobody restores the difference by reflex. An answer is kept
as a message is: `POST /mail/drafts` takes an `origin` at the first save, and the clients' reply and
forward drafts keep the thread, the quote and the files on the three providers, the person's own
recipients and files in the same act. The composer then closes, and an answer never saves itself: a
later save would write the person's words over the whole message, the quote with it. A row's « ⋮ »
says the act (`menuText`), its trigger having named the message. Two defects were the platform's,
fixed there. A menu in a modal dialog closed as it opened, the dialog's focus trap taking back the
focus the portal had received: inside one, a menu is modal itself, which is what let « Write with
LIA » open on an event. And `transition-duration: 0.01ms` on `*` under reduced motion made every
change of every element a transition, `transition-property` defaulting to `all`, painted for a
frame at its old value: a list at no width when its reader closed; the duration is zero, nothing
waiting for `transitionend`. A field under 16 px on a touch screen is one iOS zooms into and stays
zoomed on, buttons out of sight: `globals.css` holds the rule for every screen, outside any layer.

Amendment 2026-11-05 (phase 2, the owner's remarks): a document is read, not peeked at. One door
serves the mail and the files (`previews`) and answers the best a file can be read as; its type
names the viewer. A PDF travels whole and is read in the page by PDF.js: the page's policy admits no
frame of a PDF, and a WebView has no viewer, so one viewer serves every device. The library loads
when a PDF is first shown, its legacy build because a WebView can be older than the browsers its
main build asks for; its worker, character maps, standard fonts and decoders are copied from the
lockfile's version (`scripts/copy-pdf-runtime.mjs`), so a self-hosted install asks nobody for them.
Version 6.4 evaluates no code of any kind, measured in its source, which closes the road of
CVE-2024-4367. Forms and annotations are not drawn, so nothing in a file acts; a link in a PDF is
not followed.

A Word file nobody renders travels as itself, its archive held to the budget the parsers obey first,
and docx-preview lays it out on nodes nothing attaches. The library sanitises nothing, so what it
builds leaves as text for the frame a mail's HTML uses (`AuthoredHtmlFrame`): no script, no form, a
policy before the first byte, links disarmed. An alternative chunk and embedded fonts stay out. A
Markdown is laid out by React, its HTML left out, its pictures their captions: opening a file tells
nobody. A slide deck the provider does not render reads as its text, a workbook and a CSV as tables.
A Google document comes through its PDF export. On OneDrive a Word file or a slide deck comes as the
PDF Graph renders (a 302 to a pre-authenticated address, measured), its own bytes when that fails; a
workbook stays tables, and comes as that PDF when it reads as none, which a real one did. A type
that says nothing leaves it to the file's name (`core/document_types`): OneDrive declares
`application/octet-stream` for `.md`, `.csv` and `.log`, measured. What a page may offer is the
API's word (`previewable`, `editable`), never a second table in the browser, and a generated
document keeps its closed list.

A read a person is looking at waits its turn (`one_preview`, bounded by
`WORKBENCH_PREVIEW_WAIT_SECONDS`) and counts under the read window, because a read the page dropped
still runs on the server: measured on 2026-11-05, Strict Mode's first effect held the account's
claim and 35 reads of 66 answered 429. A save refused stays a click to repeat. The page starts a
read once it has settled on a document, and tells a failure, which can be tried again, from a
document with nothing to show. A Gmail part goes by its place in the message (`part_id`): its
attachment id changes at each read, and two parts of one name left a 409 at every click.

A plain text is changed by hand and by the assistant through one module (`drive_text`): read whole,
written back on its version, its byte order mark and line ends kept, bytes that are no UTF-8 refused
rather than guessed. OneDrive holds the condition (`If-Match`); Drive holds none, so its head
revision is read just before the write, and a change landing between the two calls is the one it
cannot refuse. An Office file or a Google document is changed where it lives, behind « Open in … ».
`documents_of` opens these texts beside the drive's documents, so the assistant reads and adds to
them with the tools it had, and its rewrite is a card of its own (`DOCUMENT_REPLACE`) showing every
word, on the version the card was built on, bounded by what a card can show.

A contact's exchanges (`contacts_history`) are the five latest messages each way and the five latest
meetings each organised, by address. They reuse what `relations` knows of each provider and leave
out its qualification, so no model runs. A calendar answers a window oldest first: the read walks
back from now by spans, stops once both lists are full, and says how far it looked. Each span is
read in every calendar the account owns, never the default alone (`calendar_lists`, ADR-185
amendment 2026-11-15): an invitation sits in the main calendar whichever one events are created
in, and a calendar left unread is said like a cut window. `organizer.self`
is Google's word; Graph's normaliser gives it, and iCloud's client reads it from the addresses the
server knows the account by. A meeting naming no organiser stands in a list of its own rather than
in a guessed one, and another person's meeting answers neither list. A failed source is said, never
read as empty. On Google the lists are measured, on Graph the searches and `self` only, and iCloud
follows its documentation.

Since 2026-11-07 a contact's NUMBERS are asked too (`contacts_lines`): the five latest calls LIA
placed to them and the five latest texts they sent, read on LIA's own records, each on a session of
its own. A number is stored encrypted (a call) or keyed by the digest of one spelling (a text), so it
is matched, never looked up: the latest records are read newest first under a stated bound and
matched by the rule each domain already owns (`same_line`, `sent_from_lines`). A source the contact
gives nothing to look under says `not_requested`, distinct from `disabled` (switched off, or no
record of that kind at all) and from `unavailable`; a contact with numbers alone has exchanges. The
answer names neither number nor sender, and is `no-store`.

The contact's stored name also resolves SMS through the same identity rules as Relations
(ADR-357, amendment 2026-11-18). Name and number matches feed a single list of the latest
messages. A contact with only a name can request this read.

Amendment 2026-11-06 (release review): three things an installation sees and a developer's machine
does not. A scope added to a connector is a scope every refresh of a grant then holds it to, and a
row that fails goes to ERROR: `MailboxSettings.ReadWrite` would have stopped every mailbox consented
before it, where the decision above says only its settings answer 403. `_OFFERED_ONLY`
(`connectors/oauth_bulk.py`) names the scopes a connector asks for and works without. A key minted
in the page cannot be `crypto.randomUUID()`: the plain-HTTP LAN install the installer offers has no
secure context, and the call took a screen down at render; `generateUUID()` serves both, and ESLint
refuses the other. What the manifests read imports nothing from the tool layer, or the catalogue
holds only because a boot happens to import the tools first: `read_recurrence` moved to
`tools/calendar_series`, and a fresh interpreter now loads the catalogue in a test.

## What is NOT recorded, and why

Nothing the person does in the workbench reaches the consultation register, the effect register,
the decision register, the token ledger, memory, habits, journals or open loops (D5): none of it is
LIA's. What remains is operational: `workbench_requests_total` by tool, operation and outcome
(downloads included), `workbench_provider_latency_seconds` by tool, and the idempotency replays and
unguarded submissions — counts and codes, never content.

## Consequences

- The assistant became more capable in the same lots (read state, all-day events, non-destructive
  contact edits, Drive search that works in full text), and safer (ids quoted, `q` values escaped).
- Graph and iCloud were proven through faithful doubles only: no write on a real account without
  its owner's agreement. Gmail, Google Calendar, People, Drive and Hue follow their providers'
  documented contracts, pinned by tests on recorded shapes.
- Phase 2 — « ask LIA » from the same screens as a prefilled draft — needs no change of shape:
  every response already names its provider and its bounds.

Amendment 2026-11-06 (owner): what a person does by hand still involves no model, and
`domains/workbench/` still holds none. What a click asks of LIA from these screens is decided in
[ADR-372](ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md): its own bounded context, a proposal the person finishes by hand, filed and billed
as an act of LIA.

Amendment 2026-11-07 (owner): the home's cards open their items here. Where the instance offers
the Tools, a click on an agenda, mail, task, document or birthday item opens it in its tool, on the
address that tool already reads, and the operator's switch keeps the chat. Each card's « More
actions » holds at most five acts, direct ones first: the Tools' own routes (mark read, archive,
done, postpone to tomorrow, download), a hand-over to another tool where that tool is connected
(a file to a new message, a sender to the contacts), a plain link (a map, a video call, a call), a
reminder — none involves a model or files a row (D5); LIA's acts follow, through the chat. What a
card names for this travels with its item (the calendar read, the list's real id, the contact), and
the two the screens must resolve are resolved there: the `primary` alias, and a task past the pages
read (`GET /workbench/tasks/task`). See [BRIEFING_DOMAIN.md](../technical/BRIEFING_DOMAIN.md).

Amendment 2026-11-07 (owner, measured): a task's due day, one door. Measured on Graph, To Do
keeps the instant of midnight in the zone it is GIVEN and answers it in UTC; given UTC, it keeps the
UTC date, so a day the Tools wrote as its UTC instant was the day before east of Greenwich, and the
home's card, the heartbeat and the radio read a To Do due as its UTC date. A day is now written to
To Do as its midnight on the account's wall with the zone named (`due_zone` on both clients; Google
keeps a date and takes none), and every reader of a task's day goes through `core/task_due`: a
Google due is the date it names in every zone, a To Do due its instant read in the account's zone —
the Tools, the home's card, the heartbeat (overdue once the day has passed, never on the day), the
radio and the assistant's told day. The assistant still writes a day as its UTC midnight (read
right east of Greenwich, a day early west of it), and the chat's task card reads its due itself:
both are left as they are, said.

Amendment 2026-11-11 (owner, measured): what a selection can become holds on one line. The
mail's selection bar drew nine buttons in words: measured with three messages ticked, 283px of
a 320px list (a message open beside it), 243px of a 384px one, 283px of a phone's — the list's
first screen. The three tools now declare their acts and one bar draws them
(`ToolSelectionBar`): the count, an icon out of the selection, the acts used most as icons,
the rest behind « … », the deletion last, solid red (ADR-207) — 63px at every width. The bar
is measured, not ruled by a breakpoint: whole while it fits, its quick icons in the list where
the room runs out. An act keeps the words and the icon its row and its reader use, since an
icon alone cannot mean two things: the bar's own short words (`bar_*`) are gone, and marking
read is the opened envelope everywhere. Nothing changes in what an act does, nor in D5.

Amendment 2026-11-25 (owner): a record keeps the mail it came from — the « Source » badge. An
event, a task or a reminder the person creates or changes from a mail (the inbox analysis'
gestures, the mail tool's bridges) keeps LIA's own provenance, never the provider's: Google
Tasks takes no link through its API, so a field of the provider would make the badge uneven
between providers. `record_sources` (`workbench/source_models.py`) names the account, the record
(its kind, its container, its id at its provider; a reminder's id is also a foreign key, so a
reminder deleted takes its sources with it), the act (created from the mail, or changed from
it) and the mail — its provider and the binding of the account that read it, its id there, its
`Message-ID` and when it arrived; who wrote it and its subject rest encrypted. It is recorded at
the SAVE, never at the proposal (a change offered then abandoned leaves nothing). The badge finds
the mail where it is NOW (`GET /workbench/record-sources/{id}/mail`): by its id, else by its
`Message-ID` once a move gave it another id (`find_by_message_id` on the three clients), in the
trash said as such; a mail gone, or in a mailbox LIA no longer reads, is said in plain words and
the badge stays — the record still came from it. A description no longer carries a link to the
mail. The rows are the person's: purged with the account, exported readable. Nothing of this is
a register row (D5): the person followed their own badge.

Technical reference: [WORKBENCH.md](../technical/WORKBENCH.md).

## Amendment 2026-11-25 — a Gmail text part is read as Gmail serves it

Read on production: three messages of twenty-five in one mailbox showed « the original
layout could not be loaded ». Each named `iso-8859-1`; Gmail served its text ALREADY
transcoded to UTF-8 (valid UTF-8, each accented letter two bytes) while `body.size` still
counted the bytes of the named charset. Held to that size the HTML was refused (a 502 of
our own making: 12 reads refused in seven days, beside 41 served), and read in the named charset the card's
text showed « Ã© » for « é ». `gmail_html_mixin.served_text` reads a text part as UTF-8
when its bytes are UTF-8, else in the charset it names; the size is no longer compared for
a text part (`decode_gmail_part_body(..., transcoded=True)`), and stays the proof of an
attachment's and an inline image's bytes. Not measured: an HTML body too large to travel
inline, read by its handle, keeps the size check. Guards: `test_message_html_parity.py`
(the served shape, the shown words, a part that is not base64 still refused).

## Amendment 2026-11-26 — a contact's groups are chosen in its form

Owner request: adding a contact to a group happens when the contact is created or changed, not
through doors of its own. `POST /contacts` and `PATCH /contacts` carry `groups` — the whole set;
`None` leaves it unchanged — and one door applies the difference on the three providers
(`connectors/clients/contact_group_membership.change_contact_groups`): a group is matched by its
folded name, a name nobody holds makes the group, a provider's own system group is never touched,
and each group the provider refused is answered in `groups_not_applied` (the contact itself is
saved: `SavedContact`). `POST /contacts/groups/join` and `/leave` are gone. The form's chooser is
the application's suggestion list with chips, as every chooser (`ContactGroupsPicker`). The
assistant names groups the same way: `create_contact_tool` takes `add_to_groups`, the update
`add_to_groups` and `remove_from_groups`, bounded by `CONTACT_GROUPS_PER_SAVE_MAX` (published in
the manifest), shown on the confirmation card, and a group refused is said in the result.

## Amendment 2026-11-26 — the calendar shows the place's weather

Owner request: the Day and Week views show, beside each day, a small weather glyph, the low and
the high and the chance of rain — discreet, auxiliary information that must disturb the main
content as little as possible, on a phone above all — while reusing the weather already read and
asking Google as little as possible.

The weather is not one of the person's services: it is the instance's (Google Weather, keyless,
ADR-307), read at the person's place and paid on the deployment's key. So the Tools open no weather
client and D5 stays true of every Tools route: the calendar reads `GET /briefing/weather/days`,
beside the weather page, through the page's own accounted act. Two ways were offered for the
registers; the owner chose the page's: each reading is billed to the person (`out_of_turn_spend`),
recorded as a read of the briefing's weather source and filed as an act (route `weather_days`). It
is the one reading on these screens that LIA makes, and the FAQ says so.

What it asks: one `days:lookup` at most, from the `weather:days` cache every account at the place
shares (the page, the home card and the assistant's tools read the same days), the place's name
from the geocoding cache alone (`connectors/geocoding.cached_city_name`, never a request), and no
current conditions, hours or warnings. The page reads it once a Day or Week view shows today or a
later day, then never again that day whatever the views, again on Refresh, never on an unasked
return (`hooks/useWeatherDays.ts`). A provider day is dated on the place's calendar and drawn on the
agenda day of the same date: no hour is converted.

How it looks (owner requests of the same day): one compact line ABOVE each day's name
(`components/weather/DayWeather.tsx`); while the reading has days, a day it has none for keeps the
line's room, so the names and numbers of the week stay aligned. A line wrapping in a phone's 92 px
column doubled the whole sticky band (measured on the first build), so in a narrow container it
tightens (a step smaller, no slash, no droplet, the rain keeping its ink as in the weather page's
list of days) and holds one line even for « -15° -10° 100% » (measured). A phone's Day
view, which draws no band (owner request 2026-11-24), puts it above the day's name in the toolbar,
ending where the name ends. Nothing is drawn or said when there is no weather.

Defect fixed in the same change: the weather page told a person with no place « share your position
or give your home address », but every weather reader opened the proactive cascade, which requires
a home. The weather's door (`briefing/weather_fetchers._open_weather`) now reads the person's place
(`UserLocationService.get_effective_location`, the weather alerts' rules: a fresh shared position
away from home, else home, no home required), for the card, the page, its warnings, a weather
routine's check and the calendar alike.

## Amendment 2026-11-27 — the mail screen after the owner's adjustments

- **A large screen's reader is never empty.** From `xl`, while no message is asked, it shows the
  list's first, in every folder and every search (`useFirstLook`); it keeps that message while its
  listing holds it — a re-read, a mail arriving above it or a sort does not take its place — and
  takes the new first once it leaves; another folder or search starts on its own first, even one
  that also holds the message shown. This supersedes « the inbox's newest, once per visit » (2026-11-06): the
  reader has no close there, Escape gives the shown message's row the keyboard, and a message
  the person opened closes back to the first, its own row keeping the focus. `lg` keeps its list
  alone until a message is asked, the folders in reach.
- **A row of the list** says what it carries (its conversation, its answer, its files, its star)
  before the sender, and tells when it arrived by its time, then its day unless today
  (`receivedWhen`). A row narrowed by the reader and a phone's row are drawn alike: the acts fold
  in a « ⋮ » centred on the first line, the delete kept beside it (`RowActions` `pinned`,
  ADR-208 amendment of the same day).
- **The reader of a large screen** (`lg`) lays out « Move to » and « Report spam » before « … »,
  which keeps them below `lg`; only the pressed control spins.
- **The inbox analysis** is headed « LIA »; its phone's cards are described in
  `docs/technical/MAIL_ANALYSIS.md`.

## Amendment 2026-12-02 — the task views: no horizon, and « Completed » everywhere

- **A view is a rule on the account's days, with no horizon (owner).** « Coming up » is every day
  after today, however far, and « All » (`timeline`) every task still to do, in time order and
  cut into stretches — late, today, coming up, then « No due date » —: the same tasks as « All
  tasks », drawn by time rather than as one list. Measured on the development account before the
  change: « Coming up » showed 0 of 2 open tasks due after today, both past the seven days
  `WORKBENCH_TASK_UPCOMING_DAYS` bounded it to, and « All » 1 of 3 open tasks; the constant is
  gone.
- **The « Completed » switch is the screen's one switch, in a list as in every view.** On, a view
  is read with `show_completed` and draws what is done in a stretch of its own, last: a done task
  is never late, today's or coming up. The server reads what is still to do alone, then every
  task in a second walk (`show_completed` and `show_hidden`); each walk keeps what it asked for,
  whatever a provider answers, and a task both read is the second's, done or reopened between
  them: a list holding more done tasks than the pages read never hides a task still to do, and
  each walk's cut and failures are said (ADR-185). The calendar's dated tasks never read the done
  ones.
- **A tick in a view shows at once, in its place**, and takes no second one while on its way,
  whether ticked in the view, in the list or in the detail (one in-flight guard); the view's next
  read moves the task among what is done, back, or out of a view that hides them, and the keyboard
  follows it (`useFocusKeeper`). Refused, it is taken back and said in the refusal's words.
- **The views list the lists through the one door** every other reader uses
  (`list_every_task_list`, within `TASK_LISTS_READ_MAX`, ADR-185 amendment 2026-11-15), page
  after page, instead of one request.
- **Defects fixed in the same change:** a re-read kept from an earlier key — an act still on its
  way when the screen moved on (a save in the detail, then another view) — read that key, took the
  generation from the screen's own read and left it loading. `useWorkbenchItem` and
  `useWorkbenchPage` now read what is on screen: the key committed last, and its re-read. And a
  re-read of an item that a newer one replaced ended while the screen still showed what came
  before both (its own answer dropped): two quick ticks drew the first one back undone for a
  read's length. A re-read of `useWorkbenchItem` now ends once the screen shows an answer read no
  earlier than it.

## Amendment 2026-12-02 — a mail says what was made from it

- **The other way round (owner).** An event, a task or a reminder created from a mail — through
  « Ask LIA » in the reader, or a gesture of the inbox analysis — marks that mail's row of the
  list, before its sender as its files and its star are: the tool's own glyph (the calendar, the
  checklist, the bell), ONE per kind whatever the number made, events then tasks then reminders,
  named for a screen reader and as the mouse's title. A row standing for a conversation shows
  what any of its messages gave.
- **Read from `record_sources`, never from a provider.** `POST /workbench/record-sources/mail-marks`
  takes the rows of a page (their ids, and their `Message-ID` when the listing read one) and
  answers the kinds CREATED from each — a record only changed from a mail was not made from it.
  The mailbox read now names the rows: another account's or provider's mail with the same id is
  never marked. A mail a move renamed (Graph, IMAP) is met by its `Message-ID`: a listing's rows
  now carry it (`MailSummary.rfc_id`, plain `<…>` only; Graph's listing selects
  `internetMessageId`). The page reads its marks apart from its listing, as its reply marks
  (ADR-379): a listing never waits, a read that fails marks nothing, and a source kept for a mail
  on screen asks that row again at once (`noteSourceKept`).
- **What a mark says.** That something was made from the mail: a reminder deleted, or rung and
  gone, takes its source and its mark with it (the foreign key); an event or a task deleted at its
  provider is not known here, and its mark stays, as the record's badge does.
- **The marks never take the sender's place.** The sender and the time keep a width together —
  beside two marks at most, the 40 px of a name a phone's row was measured to keep (2026-11-27),
  the gap and a stacked time; beside more, eight characters of a name — and marks that leave them
  less stand on a line of their own, before them (`MessageRow`, `marksBefore`). Such a row's
  delete and « ⋮ » then stand on the marks' line, its time on the line under. Measured before: a
  row holding the three marks, its files and its star drew no sender at all at 320 px, « Ca… » at
  390 px, and 19 px of it in the list folded beside the open message at 1280 px.
- **Defect fixed in the same change:** « Remind me » from the reader's « Ask LIA » created the
  reminder without its source, so neither its badge nor the mail's mark could ever show it. The
  Tools' assist host now keeps the mail it was set from (`useAssistHost`, handed the reminder by
  the dialog's `onCreated`), after the save and never in its way. The dialog keeps nothing of the
  Tools itself: the home opens it too, where the Tools may be switched off, and a record-sources
  request from there could only be refused (`capability-callers.guard.test.ts`, ADR-280).

Technical reference: [WORKBENCH.md](../technical/WORKBENCH.md).

## Amendment 2026-12-02 — the person's own records stand in the row as sections

Owner requests of 2026-12-01 (« move SMS into the Tools ») and 2026-12-02 (« the reminders in the
Tools, after the tasks »). The row held connector tools only; it now also holds **sections**.

- **A section is the person's own records in LIA, never a connector.** It is declared once in
  `apps/web/src/lib/workbench/sections.ts` with the tool whose place it follows — the SMS after the
  mailbox, the reminders after the tasks — and keeps that place whether or not the tool it follows
  is connected. `GET /workbench` knows nothing of it: its door is its own capability (the SMS
  switch; the reminders carry none of their own), read by the rail and the shell from the
  configuration the page already holds.
- **Its page is the record's own screen in the Tools' frame**: `components/workbench/sms/SmsTool.tsx`
  and `components/workbench/reminders/RemindersTool.tsx`, the latter mounting the same
  `components/reminders/RemindersBoard.tsx` as the settings, its leading act in the row's actions.
  What is done there by hand files no register row, like every gesture of the section.
- **One address per record, wherever the instance puts it.** `/dashboard/sms` leads to
  `/dashboard/tools/sms` with its query, and stays a page of its own only where the Tools are not
  offered; a handover proposing a reminder opens the Tools' page where the instance offers the
  Tools, the settings otherwise (`remindersHref`).

What changes for a person: the header loses its SMS door when the Tools are offered, and finds its
SMS and its reminders in the row it already uses for mail and tasks. Technical reference:
[WORKBENCH.md](../technical/WORKBENCH.md).

## Amendment 2026-12-03 — a file of the drive leaves for the chat and for Rédaction

- **`POST /workbench/files/to-chat` (owner request).** The chat's « + » attaches a COPY of a file
  of the person's drive (`workbench/files_to_chat.py`): the file is read whole by the Tools' own
  download (`download_file`: one transfer at a time, `download_max_bytes`, a Google document in
  its first export format, the drive's refusals in its words), and only then a session opens to
  file it as the person's upload in the discussion they write in (`AttachmentService.upload`,
  `resolve_conversation_source`): no transaction across the drive's answer (ADR-304). The upload
  door decides on the bytes (type, size: `415`, `413`), and the route answers the upload's own
  `AttachmentUploadResponse`. It carries the attachments' switch beside the Tools' own: what it
  makes is an upload (`capability_route_table.json`, ADR-280).
- **« Open in Writing » on a file of the drive.** The open file's downloads start with it where
  Writing opens the name (`writingOpens`: text, Markdown, Word where the instance offers it),
  never in the trash; it imports a copy through `POST /writing/from-drive` (the Tools' download
  again, Writing's switch AND the Tools') and opens the draft
  ([ADR-398](ADR-398-Writing-Proposals-Need-Revision-Authority.md) amendment 2026-12-03).
- **The acts of the mailbox tell the inbox analysis** what left the inbox and what came back
  ([ADR-399](ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md) amendment 2026-12-03): a mail
  deleted from the list leaves the analysed mails at once.

Guards: `tests/unit/domains/workbench/test_files_to_chat.py`, `test_mail_acts.py`
(`TestTheInboxIsTold`), on the web `FilesTool.test.tsx` (the Writing action, its place, its
absence) and `DriveFilePickerDialog.test.tsx`.

## Amendment 2026-12-05 — a phone's mail row reads as the inbox analysis, and the rows' acts stand where every tool's do

Owner requests of 2026-12-05:

1. **A phone draws its own mail row** (`MessagePhoneRow`, chosen by the list on `WORKBENCH_PHONE`,
   asked as a maximum so an unmeasured screen draws the common row): as the inbox analysis draws
   a mail, without the category's picture — the name over its address, the time over its day
   beside them, then the delete and the « ⋮ » centred on them, as the wider rows hold them: the
   delete stays one press away (« really useful for a quick cleanup »), every other act is in the
   « ⋮ ». Only the head shares its width with them: what the row says of itself opens the
   subject's line, and the subject and two lines of the mail read to the row's edge under them
   (the audit of 2026-11-06, which caught a first draft keeping the acts' column down the row). The unread dot stands in the row's margin, 10 px clear of the name (8 px on the
   wider rows' inline dot read as touching it). The common row's phone-only variants are gone.
2. **SMS**: « Refresh » and « Refresh names » are squares at the row's start, their words for the
   ear and, from `xl`, for the eye (`WORKBENCH_HEADER_WORDED_ICON`, `WORKBENCH_HEADER_WORDS`, the
   shape every tool's « Refresh » takes); « New SMS » ends the row, on a phone too
   (`WORKBENCH_HEADER_PRIMARY`).
3. **Reminders**: « New reminder » is as tall as the search before it (the header's size, not the
   list's small one) and ends the row, on a phone too.

Evidence: `MailTool.test.tsx`, `MessageRow.test.tsx`, `SmsWorkspace.test.tsx`; in the browser
`workbench-mail.spec.ts` (the phone's head with the delete before the « ⋮ », the subject to the
row's edge under them, the marks on the subject's line, the dot's 10 px), `sms-in-tools.spec.ts`, `reminders-in-tools.spec.ts`.

## Amendment 2026-12-05 (b) — a finger slides a row aside to delete it, and a task's row has its « ⋮ »

Owner requests of 2026-12-05 (evening): « mettre l'icone supprimer dans le menu "..." » on a phone's
mail row, « la suppression sur un swipe gauche et swipe droit », then « le mécanisme de swipe
gauche et droit pour suppression doit être implémenté sur tous les éléments de liste dans Outils,
sauf lumières », and « Outils - tâches sur téléphone : ajouter le menu d'actions "..." ».

1. **A phone's mail row holds its delete in its « ⋮ »**: item 1 of the morning's amendment kept it
   one press away beside the « ⋮ »; the slide is now that press, so the row draws the « ⋮ » alone
   (`RowActions` with no pinned act) and its head runs to the trigger.
2. **One slide, every list of the Tools but the lights** (`components/ui/swipe-row.tsx`): a finger
   (never a mouse: its clicks, text selection and drags stay its own) slides a row either way; past
   a third of its width (128 px at most) the act is armed and its mark grows, released there the
   row leaves the way it went and runs the act its « ⋮ » or its detail holds, asking first wherever
   that act asks. A vertical travel stays the page's scroll and a pinch its zoom (`touch-action:
   pan-y pinch-zoom`); the click a slide ends on opens nothing; the row stays out while its act is
   on its way and comes back if it is still there once it settled (refused, or declined). The
   slide is a shortcut, never the only way (WCAG 2.5.1): its mark is decorative, the act stays
   named in the row's « ⋮ » or its detail. The row clips what slides only while something slides:
   at rest a focus ring drawn past its edge (a link as wide as the row) is the keyboard's.
   - mail: a message to the trash, or in the trash for good, asked, where the provider deletes
     for good (`MessageRow`); a draft to the trash (`DraftsView`); a card of the inbox analysis
     (`AnalysisCards`);
   - calendar: an event of the agenda, of the phone's month and of a search, asked by the
     detail's question on the event read whole (its series, its guests); a dated task drawn there
     is no event of a calendar and does not slide;
   - contacts (a letter heading the rows stays put); files (to the trash, asked; for good in the
     trash, asked); tasks (a list's and a view's, a subtask alone); reminders; an SMS of the
     archive (erased, as its button does).
   - Not slid, on purpose: the lights (owner); the lists of a settings dialog whose act is no
     deletion or removes a rule (the mailbox's filters, the SMS blocked senders' « Unblock »);
     the lists that lead somewhere (folders, labels, calendars, task lists), whose delete removes
     a container with everything in it.
3. **A task's row has its « ⋮ » on a phone** (`TaskRowMenu`, `RowActions` `phoneOnly`): what its
   detail bar does — mark it done or reopen it, delete it (the detail's question), take it to LIA
   — without opening it, in a list and in a view. From `sm` up the row draws nothing: the detail
   is one press away and opens beside the list from `lg`. A view's task is deleted in its own
   list (`removeViewTask`), then the view is read again; deleting the task open closes it.

Evidence: `swipe-row.test.tsx`, `row-actions.test.tsx`, `MessageRow.test.tsx`,
`AnalysisCards.test.tsx`, `DraftsView.test.tsx`, `AgendaView.test.tsx`, `CalendarSearch.test.tsx`,
`CalendarTool.test.tsx`, `ContactsTool.test.tsx`, `FilesTool.test.tsx`, `TasksTool.test.tsx` (the
« ⋮ », both slides, a subtask alone, the open task closed, a refusal, a view's task in its own
list), `RemindersSettings.test.tsx`, `SmsMessageList.test.tsx`; in the browser, through real
touch points (`e2e/fixtures/touch.ts`): `workbench-mail.spec.ts`, `mail-analysis.spec.ts`,
`workbench-tasks.spec.ts`.

## Amendment 2026-12-05 (c) — a search asks on Enter, and a phone's rows of acts as squares

Owner requests of 2026-12-05 (evening), each touching an earlier choice:

1. **Every search of the Tools asks on Enter, with no button of its own** (« généraliser la
   recherche directe sur entrée validée et retirer le bouton de recherche »): the mailbox, the
   calendar, the contacts, the drive, the files a mail attaches and the search across the tools.
   Each field says `enterKeyHint="search"`, a phone's keyboard shows its search key. A form of
   one field submits on Enter in every engine; the drive's, whose full-text box is a second
   field, submits from its own Enter (`FileFinder`), an input method's composition excepted. The
   buttons' keys are gone from the six locales.
2. **A phone's calendar bar** (`CalendarToolbar`): the views stand right of the search, on its
   line (on their own line rather than leave the search under 5rem, at 320 px); the calendars
   are a square of the header row right of « Refresh » (`CalendarListMenu`, below `lg`, where
   their column is not drawn).
3. **The SMS page groups its archive from its header**: « By day » and « By sender » are two
   toggles right of « Refresh names » (`SmsArchiveViews`), squares on a phone whose words come
   from `xl`, as the re-reads beside them; the page holds the grouping (`SmsWorkspace`), the
   archive draws no chip beside its search when it is held, and a grouping asked from the header
   opens the archive and starts it from its first page.
4. **A phone's mail ends on the three answers as glyphs**, the same frame as above the message
   (`AnswerFoot`): the three lines of words of 2026-11-06 are gone.
5. **A contact's face is a rounded square, never a circle** (`RelationAvatar` in Relations,
   `ContactPortrait` and the list's initials in Tools › Contacts; the design guide's rule on
   avatars says so).

Evidence: `WorkbenchSearch.test.tsx` (Enter alone), `AttachablePicker.test.tsx`,
`FilesTool.test.tsx` (Enter from the words and from the full-text box), `CalendarTool.test.tsx`
(the calendars outside the view's bar, Enter), `SmsWorkspace.test.tsx` (the toggles right of
« Refresh names », pressed, the senders read, the archive opened, no chip beside the search),
`MailTool.test.tsx`; in the browser `workbench-calendar.spec.ts` (the square right of « Refresh »,
the views on the search's line from 360 px, no search button), `workbench-matrix.spec.ts`,
`workbench-mail.spec.ts` (the two answer bars as tall and as wide).

## Amendment 2026-12-05 (d) — the Day and Week views keep their hours, and open on today and now

Owner request: « vue jour et vue semaine : fixer les heures même en cas de scroll vertical et à
l'ouverture et ouverture sur jour courant et heure courante ». The hours stand in a column pinned
to the grid's left edge (with the corners above it), so a phone's week, wider than its screen,
never scrolls them away; the band of the days stays pinned on top. The grid opens on today's
column, first right of the hours, and on the hour before « now »; it comes back to both when the
view is brought to a range holding today (« Today », the arrows), and another range keeps the
hour the person scrolled to (`WeekView`, read in an effect event, never followed minute by
minute).

Evidence: `WeekView.test.tsx` (the hour opened on, kept on another week, back on today's; the
pinned column); in the browser `workbench-calendar.spec.ts` at 390 and 1280 px (today's column
and the line of « now » in sight at opening, the hours at the grid's left edge scrolled to the
far end both ways).

## Amendment 2026-12-05 (e) — a phone erases an SMS of the list by its slide

Owner request: « SMS : sur téléphone, retirer le bouton icone de suppression ». Below `sm`, a
message of the SMS page's lists (whose row slides to erase it, amendment (b)) no longer draws its
erase button: it leaves the eye only, never the keyboard nor a screen reader, and shows itself
where the keyboard reaches it (`SmsMessageCard.slides`). The slide is then a sighted finger's one
gesture for a single message on a phone — the deviation from « a slide is a shortcut, never the
only way » the owner chose, the button keeping the way for assistive technologies; the message a
notification opens, which does not slide, keeps its button.

Evidence: `SmsMessageList.test.tsx`; in the browser `sms-in-tools.spec.ts` (390 px, a touch
screen: the button a pixel wide yet named, a slide asking the erasure).

## Amendment 2026-12-09 — after an act, only the figures it may have changed are read again

Owner report (production, 2026-12-09): a few deletions in a row on the mail screen, then « une
latence importante qui semble bloquer toute nouvelle action », gone after a few seconds.

**Measured** (read-only, production, 10:29-10:34 UTC): 11 moves and 6 read states of one account
cost ~960 Gmail calls; 55 calls waited in the account's own limiter (`BaseOAuthClient._rate_limit`,
600 calls per 60 s per account and connector), up to 10 s each, the next deletion among them;
Google refused nothing. The acts themselves were 17 of those calls. Each move read every unread
figure again (Gmail answers one label per call: 43 calls for this account, 2.6 s), plus the inbox
analysis panel. Over the week, the figures alone were ~10,600 of 28,287 Gmail calls, and the
limiter made 190 calls wait and refused 12.

**Decision.** A message sent elsewhere reads again only the figures the move may have changed:
where the messages were, where they went and — on a mailbox of labels, where a message sits in
several places at once — every label they carry, the inbox and the spam, which a row never names
(`figuresMoved`, `lib/workbench/mail.ts`). `GET /mail/counts` takes the pane ids it is asked
(`folder`, repeated) and each client reads only those (`UnreadScope`): Gmail one label per call,
Outlook its well-known folders and the walk only when a folder of the person's own is asked,
iCloud a STATUS per folder asked. The page merges the answer into the figures on screen, one read
in flight at a time (`useMailCounts`): two quick acts would otherwise send two reads that may land
out of order, the older figure over the newer; what the acts name meanwhile is asked once, in the
next read, and a read of every figure asked meanwhile takes the place of the reads of a few. When
a move cannot say which figures it changed — a view of a mailbox of
folders lists messages of any folder, a message the listing does not show says nothing of where
it was, or more figures than the route names (`bounds.counts_folders_max`, published) — the page
reads every figure, as before. Nothing is estimated on the page: every figure is still the
provider's (ADR-185). The poll and the return to the page read them all, as before.

**What does not change.** The inbox analysis panel is still read again with its « answered »
marks after a move: reusing a reading by its age would hide, for that long, a reply the person
sent from another device (ADR-379). Making those marks cheap without that loss is the mailbox
change feed of the provider-call audit (2026-12-09).

Evidence: `test_mail_moves_parity.py` (the three clients read only what a scope names),
`test_mail_folders.py` (a place with no figure is never asked, a read naming none opens no
mailbox), `test_mail_router.py`, `test_availability.py` (the published bound is the route's),
`mail.test.ts` (`figuresMoved`), `useMailCounts.test.ts` (merge, one read in flight, the figures
named meanwhile asked once, a whole read taking their place, nothing after the screen is gone,
failure),
`MailTool.test.tsx` (a trash reads again the inbox, the spam and the label the message carried —
mutation checked); a folder of the person's own named like a role stays that folder
(`test_mail_folders.py`).

**A second cause, on the page.** Played in a browser against a hermetic API (2026-12-09), the
same streak showed a stall of its own: each deletion says itself in a notice with « Undo », five
seconds long, and the notices stood unfolded at the top of the screen, so three of them lay over
the fourth deletion's control at 390, 1024 and 1280 px (free at 1440 and 1920); the click met a
notice until it left. The notices now fold into a stack, the newest in front, unfolding under the
pointer or the keyboard (`components/ui/toaster.tsx`, every screen): each keeps its own action
and is announced as before; what is given up is reading several notices at a glance without
unfolding the stack. Merging a streak into one notice whose « Undo » would give every message back
was refused: it loses undoing the last deletion alone, the common mistake.

**Opening a message reads it once.** The page asks, at the same moment, the message, its HTML and
its unsubscribe offer: three readers of the same message, plus the message again only to learn
its conversation. The readers that meet now share one read, across workers, through one door for
both providers that keep a thread (`message_flight.read_once`, `run_shared_flight`): a reader
asking a fresh read never takes a copy answered before it began, and is never told « from the
cache » when it shared a read made for it. On Gmail that read is the `messages.get` (full) all
three already asked. On Outlook it asks the body and the internet headers with the rest: the HTML
reader takes the body Graph keeps as HTML (a body kept as text is still asked for as HTML,
apart), the ways out are read in the headers; and the mailbox now keeps a cache generation every
write moves, as Gmail's does (`mail_cache_generation`, one mechanism, each provider declaring the
paths it writes through), so no copy kept before a write is read after it. The conversation is
asked with the thread its row already names (`thread_id`), so neither provider reads the message
to learn it (iCloud keeps no thread: its walk from the headers is one session either way).
Opening a message: at most five calls before, two after, on Gmail and on Outlook (the message,
its conversation). Only the routes of that screen share, and they say so (`shared=True`): every
other reader of a message (a search's hits, the assistant) reads as before, a kept copy or the
provider, and a fresh one alone still bypasses the cache whole (the contract of 2026-09-30); none
of them waits on a claim. Without a cache each reader reads what it needs, as before.

Evidence: `test_gmail_message_reads.py` (concurrent readers, a fresh one first or a cached one
first: one read; a fresh reader never takes an older copy; no Redis, each reads alone; a reader
that shares nothing reads as before, a fresh one bypassing the cache whole and two cached ones
never waiting on each other — both directions checked by a mutation),
`test_google_gmail_client.py` (a search asked without the cache reads no hit from it and keeps
none in it),
`test_outlook_message_reads.py` (the three readers at once, whoever asks first: one read
carrying the body and the headers; a body kept as text asked apart; the HTML and the ways out
after the message cost nothing; a fresh reader never takes an older copy; a write retires every
copy; no Redis, each reads what it needs — the sharing, the freshness and the write each checked
by a mutation),
`test_shared_flight_liveness.py` (the polling cap), `test_mail_conversation_parity.py` (a named
thread spares the read on Gmail and Outlook; a Graph thread equal to the message's own id still
reads it; iCloud unchanged), `test_mail_router.py`, `test_mail_reading.py`, `MailTool.test.tsx`
(the conversation is asked with the thread of the message on screen), and the browser journeys of
`e2e/smoke/workbench-mail.spec.ts`: four deletions in a row while the first read of the figures is
held, every one done before it lands, then a single read for the three later ones, each read
naming only the inbox and the label touched, never two at once, the figure kept until read; and
at 390, 1024 and 1280 px every next deletion in reach of the hand.
