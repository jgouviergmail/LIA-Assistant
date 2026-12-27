# The workbench — « Tools »

The person's own door to their connected services: mail, calendar, tasks, contacts, files
(Google Drive or OneDrive) and Hue lights, consulted and acted on **by hand, with no model in the path**. The decisions are
[ADR-369](../architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md); this page is
the map of the code. What a click asks of LIA from these screens is another door, in another bounded
context: [TOOL_ASSISTS.md](TOOL_ASSISTS.md).

## Opening a record from an assistant card

Decision record: [ADR-376](../architecture/ADR-376-A-Card-Opens-Its-Record-In-The-Tools-On-A-Signed-Proof-Of-Its-Source.md).

The native email, event, calendar, contact, task, file and Hue cards open their record
in Tools. The address is produced from the received provider identifier and its
received scope, never from a provider URL, a registry-id suffix or the current default
calendar/task list. An event needs its calendar; a task needs its list. A mail's
provider handle remains intact, including Apple's folder and UIDVALIDITY scope. A
file declares whether it is a folder. A Hue lamp's owner-device id is not a room id.

`agents/display/card_navigation.py` stamps the actual answering client/provider at
the common connector-tool boundary. Its signed envelope lives in `RegistryItemMeta.display`
and in the card's `data-card-target` attribute, outside model-facing payloads. The
signature binds the complete destination to the LIA account and the instance secret.
`core/content_source.py` supplies the existing credential-source fingerprint: OAuth
grant, Apple principal, or a known Hue bridge id. A bridge without that identity has
no guessed replacement from its IP address, token or lamp name.

The authenticated, capability-gated and read-rate-limited `POST /workbench/card-target`
revalidates the signature and freshly resolves the active provider/source at the
click. It fetches no record content and grants no mutation. A matching source returns
only the typed native address (`card_targets.py`); a missing or invalid proof, changed
source or unavailable connection returns an explicit refusal. Network errors and
timeouts do not open a third-party site as a fallback. The browser keeps the same
proof in the destination's `card_source` parameter. At request time,
`lib/workbench/card-source.ts` forwards it only from the current Tools page to that
same family's API routes: `apiClient` and XHR uploads use `X-LIA-Card-Source`, while
`apiEndpointUrl` adds the query proof for direct file/attachment downloads, contact
exports and multipart upload URLs. No third-party link receives it. CORS allows the
header only for the application's already allowed web origins.

The request-local `card_source.py` dependency accepts either transport; two present
proofs must be identical. It checks the signature against the authenticated account,
then `open_tool_client` checks the expected provider and source fingerprint on the
client actually acquired, before that client can read or act. A replacement source
returns HTTP409 `card_source_changed`, including a switch between admission and the
actual request. The two strict download query variants in `schemas/card_queries.py`
remove the transport proof before passing the unchanged business models to services.

This is a source constraint, not an item permission or a session-wide lock. It applies
only to the proof's family; auxiliary reads of another family keep their ordinary
provider resolution. The native tool still owns authentication, provider grants,
missing-item states and action validation. Requests without a proof remain ordinary
Tools navigation, including the explicit unscoped-tool fallback; nothing stores the
constraint globally after the source-bound page is left.

Archived cards keep their original proof. Older archives without one remain readable
but cannot target a record by guessing the current account; the interface explains
that limit and may offer the tool itself. Reconnection to another OAuth grant,
changing provider/Apple principal/Hue bridge cannot silently retarget the historical
record. A different LIA account UUID or signing secret invalidates the proof; cloning
both is not a separate identity boundary. Switching Tools off removes source actions
and leaves source titles/previews noninteractive, while preserving their content.
Unknown frontend availability offers no opening either. The API capability guard
remains authoritative, and withdrawing the capability cancels a pending browser open.

Source titles, file previews and explicit source actions use the same navigation
door. Contextual links (meeting attendance, directions, telephone, email addresses,
attachments and cited web sources) retain their separate meaning.

Source identity also applies before publication: Google Contacts record caches are
namespaced by the answering credential binding, and Apple's full contact book by its
principal. Old unscoped entries are cache misses, never proof of the currently
connected source; missing identity disables those record caches. Existing TTLs,
registered cache families and user invalidation remain in force. Gmail already scopes
its message cache by the OAuth grant; Apple's message cache and handles retain their
principal/folder/generation scope.

## Where it lives

| Layer | Path |
|---|---|
| Bounded context (REST, no LangGraph) | `apps/api/src/domains/workbench/` |
| Settings | `apps/api/src/core/config/workbench.py` (`WORKBENCH_*` in the env templates) |
| Constants (bounds published to the page) | `apps/api/src/core/constants.py` (`WORKBENCH_*`) |
| Metrics | `apps/api/src/infrastructure/observability/metrics_workbench.py`, panels on dashboard `10-oauth-connectors-mcp.json` |
| Capability switch | `PlatformCapability.WORKBENCH` (`domains/feature_switches/registry.py`) |
| Page | `apps/web/src/app/[lng]/dashboard/tools/` and `apps/web/src/components/workbench/` |
| Page model and types | `apps/web/src/lib/workbench/` |
| Hooks | `apps/web/src/hooks/useWorkbench*.ts` |
| Hermetic journeys | `apps/web/e2e/smoke/workbench-*.spec.ts` |

## The pieces every tool shares

On narrow screens, Calendar keeps **New event** at the right of the same row as
search and **Refresh**. On desktop it stays in the calendar sidebar, with its icon
and label left-aligned. The existing calendar selection, permissions and creation
form remain the same.

| Module | Role |
|---|---|
| `availability.py` | `GET /workbench`: per tool `ready`, `not_connected`, `reconnect_required` or `unavailable`, the active provider, its features and bounds, and the section's `limits`. |
| `features.py` | The descriptor: per connector type, the gestures its client accepts (`WorkbenchFeature`) and the bounds it imposes (`PROVIDER_BOUNDS`); boot completeness assert. |
| `clients.py` | `open_tool_client`: the category door (`open_active_client`, which also reads the owner's default container when `container` names one), files included, or `open_client_by_type` for the Hue bridge; no session held while a provider answers. |
| `calls.py` | `provider_call`: times one provider call, turns its failure into one refusal (by type and status, act-aware), counts it. |
| `errors.py` | The refusal vocabulary and `refuse()`. |
| `ids.py` | The shapes an id, a cursor or a name may take on the way in. |
| `rate_limits.py` | Per-account windows: read (a preview included), write, send, bulk, download; `charge_selection` charges a selection of several as a bulk act. |
| `idempotency.py` | `run_once`: a submission key claimed in Redis before the provider call, settled `done` or `unknown`; a replay answers the stored outcome. |
| `downloads.py` | One transfer at a time per account (a preview waits its turn, `one_preview`), and the response a browser saves and never renders. |
| `previews.py` | The best a document can be read as, for the mail and the files: its type names the page's viewer. |
| `selection_acts.py` | An act on a selection, item by item, a few at a time, each answered (`ActOutcome`). |
| `task_dates.py` | A task's due is a DAY: written as Google's date or To Do's local midnight with its zone named (`due_zone`), read back through `core/task_due`, the door every reader of a task's day shares. |

Every form of the Tools opens and ends through `components/workbench/ToolForm.tsx`: a head at the
left, acts that stack the whole width on a phone, one neutral outlined « Cancel » and one way of asking
(`useToolConfirm`); a list is `components/ui/native-select.tsx`. `toolForm.guard.test.ts` refuses a
tool's own.

On the web side, the frame is `WorkbenchShell` (the availability read once, the row of tools
above the open one) and every vertical pane a person sizes by hand on a large screen is declared
once in `lib/workbench/panes.ts` (its bounds and the share of its row it may take), drawn through
`useWorkbenchPane` and moved by the shared window splitter `components/ui/pane-separator.tsx`; the
widths are a preference of the device (`stores/workbenchPanesStore.ts`). On a computer the section
runs the whole window: the dashboard layout gives it `PAGE_FRAME_WINDOW` (`lib/dashboard-nav.ts`)
from `lg`, and every other page keeps the rail.

Beside the connector tools, the row holds **sections**: pages of the person's own records in
LIA, each declared once in `lib/workbench/sections.ts` with the tool it follows — the SMS after
the mailbox (behind the SMS switch), the reminders after the tasks (no switch of their own). A
section is no connector: `GET /workbench` knows nothing of it, its door is its own capability,
and it keeps its place in the row whether or not the tool it follows is connected. Its page is
the record's own screen in the Tools' frame (`components/workbench/sms/SmsTool.tsx`,
`components/workbench/reminders/RemindersTool.tsx`): the reminders' page mounts the same
`components/reminders/RemindersBoard.tsx` as the settings' section, with its leading act in the
row's actions. A handover that proposes a reminder is received on that page where the instance
offers the Tools, in the settings otherwise (`remindersHref`); done by hand there, it files no
register row, like every gesture of the section.

The tool's name is said by the open pill of the rail, which also names the vendor
(`providerVendor`); the page's `h1` is for the outline and the ear, and the tool's actions follow
the rail through a portal (`WorkbenchActionsSlot`), so a tool starts right under them: on the
rail's own row from `xl`, on a line of their own below it, the search and **Refresh** at its start
and the act the tool leads with at its end (`WORKBENCH_HEADER_PRIMARY`). Its square buttons share
one size (`WORKBENCH_HEADER_ICON`). They hold
**Refresh** (`WorkbenchToolHeader`, `useToolRefresh`): the screen re-reads what it shows, and
coming back to the page after `WORKBENCH_RETURN_REREAD_MIN_MS` does it unasked. An unasked re-read takes nothing away (`useWorkbenchPage`, `useWorkbenchItem`): it
leaves alone a listing of several pages, a read still on its way and a failed one, and it keeps
what is on screen when it fails.

A tool's keys go through `useToolShortcuts`, declared with the header: never in a field or a
dialog, never with Ctrl, Cmd or Alt, switched off per device (`ShortcutsHelp`, WCAG 2.1.4). One tool
hands another what it starts through `lib/workbench/handoff`, held in an account-owned, expiring observable store and taken once through `useHandoff`, since
a subject has no place in an address a server logs; `useToolBridges` offers a way out only where its
tool is ready, and `seedInputDraft` leaves words for the chat the same way, unsent. A task handed
over opens the Tasks tool's « New task » form (`NewTaskDialog`), every value it carries shown, its
list and, with To Do, its importance, reminder and repetition; the quick add stays for a title typed
by hand. A message handed with `assisted` opens the composer on « Write from an instruction ». A
contact handed with a `phone` (the home's SMS sender) opens the new-contact form on that number,
and nothing empty is added beside it. Pending proposals never overwrite an open editor;
a notice names the wait, and closing that editor presents the proposal. Logout/account
change clears the handoff and native editor state. The same handoff serves application-wide
selection actions, including the memory settings form; see [Tool assists](TOOL_ASSISTS.md).
`useListSelection` is the selection every list shares: it belongs to one listing, and Shift ticks a
range.
What a selection can become is drawn by `components/workbench/ToolSelectionBar.tsx` (owner,
2026-11-11), on one line: a tool declares its acts (`SelectionAct`) and the bar draws the count,
an icon out of the selection, the acts used most as icons (`quick`), the rest behind « … » and
the deletion last. It measures itself (`scrollWidth` past `clientWidth`, nothing in a compact
`SelectionBar` shrinks): whole while it fits, its quick icons in the list where the room runs
out, back with the room, and measured again when the count or the acts change. A « … » of one
is never opened; a label or another list is a place, listed under its own line. The mail
declares marking read and the folder's own way out (archive, restore, not spam) as quick, the
tasks « done », the files the move. In the mail and the files a selection past
`limits.bulk_max_items` holds every act and says so under the bar; the tasks hold theirs while one
is on its way.

The home opens its items here (owner, 2026-11-07, `docs/technical/BRIEFING_DOMAIN.md`), on the
addresses the tools already read. Two of them name something the screen must find first: an event
in the account's own calendar may come as `cal=primary`, the connector's alias, which
`useOwnCalendarAlias` names again by that calendar's real id once the calendars are read; a task
may sit past the pages the list read, so `useKeptTask` reads it alone and keeps it at the head of
the list (`WorkbenchPageState.keepItem`), where every act reaches it, its own page putting it back
in its place.

The tasks screen opens on « All tasks » when the address names nothing (`useTaskPlaces`): the
default list is where a new task goes, not where the screen starts. A task another tool hands
over therefore arrives on every list's tasks: its form still names the list it goes in, the view
is read again once it exists, and a toast says where it went.

The tasks of every list stand together in the views across the lists (owner, 2026-11-10). A view
is a rule on the account's days with no horizon (owner, 2026-12-02): « Today », « Overdue » (every
day before today) and « Coming up » (every day after today, however far); « All »
(`?view=timeline`) holds every task still to do in time order, one titled stretch each — late,
today, coming up, then « No due date » —, and « All tasks » (`?view=all`) holds the same tasks as
one list, the undated last: a view like the others on the wire, which the pane draws at the head
of the LISTS since that is what it is to the person. The « Completed » switch is the screen's one
switch, in a list's head as in every view (`CompletedSwitch`): on, a view is read with
`show_completed=true` and draws what is done in a stretch of its own, last — a done task is never
late, today's or coming up —, ticked so as to reopen it. The server reads what is still to do
alone, then every task in a second walk (a task both read is the second's), each walk's cut
stated: a list holding more done tasks than the pages read never hides one still to do. A tick
in a view shows at once in its place (`useViewCompletion`, sharing the screen's one in-flight
guard with the list and the detail) and stays so until the view shows an answer read after it
(`useWorkbenchItem` ends a replaced re-read with the newer one); that read moves the task among
what is done, back, or out, and the keyboard follows it (`useFocusKeeper`). Every row names its list in a badge
(`TaskListBadge`, which the home's tasks card shares) and its day against the account's today
(`TaskDueChip`, a list's own chip). The lists are listed page after page through the one door
(`list_every_task_list`, within `TASK_LISTS_READ_MAX`) and read through
`connectors/clients/task_lists.py::read_task_lists`, which the home's card reads too: a few lists
at a time (`TASK_LISTS_READ_CONCURRENCY`), a failed list named and a cut one stated. Every other
reader of a person's tasks goes through the same walk (`read_every_task_list`): the assistant's
`get_tasks_tool` (every list unless the model names one, each task carrying `tasklist_id` and
`taskListName`), the heartbeat (`heartbeat/tasks_context.py`) and the radio's journal
(`radio/readers/tasks.py`). The list the connector's settings name as the default is where a new
task goes when the chat names none, and nothing else (ADR-369 §4, amendment 2026-11-10). A task opened
from a view opens BESIDE it: the address keeps the view and names the task's own list
(`?view=all&list=…&task=…`), which is read under the view for the detail's sake; closing comes
back to the view, the focus to the task's row, or to the view's title when the task left it. What
the detail changes of a row (a title, a day, a completion, a move, a subtask) reads the view
again; what no row shows does not.

A document is read through `useShownDocument`, which starts a read once the page has settled, and
`ShownReading` (`components/workbench/ShownDocument.tsx`), which draws the wait, the refusal with
its second try, or the viewer the answer's type names. `viewers/PdfViewer.tsx` draws a PDF with
PDF.js (`lib/workbench/pdf-document.ts`, its runtime copied by `scripts/copy-pdf-runtime.mjs`), page
by page as they come near, `viewers/WordViewer.tsx` hands docx-preview's output
(`lib/workbench/word-html.ts`) to `AuthoredHtmlFrame`, and `viewers/MarkdownViewer.tsx` lets React
draw a Markdown. `DetailClose` is the way out of a detail: a cross beside the list, the tool's name
where the detail takes the screen. `DetailBar` holds it and what can be done, a task's detail
included: a tool declares its acts (`DetailAct`), the bar draws them as icons at its end at every
width, what is less common behind « … », never opened for one act. An act that must be told where
(`choices`, the calendar's « Move to… ») opens its own list under its icon, even for one place.
Where the room runs out, larger text on a small phone, the tool's name gives way, then the icons
take another line: an act is never cut. Whatever order a tool declares, every bar ends on the
deletion, then the question to LIA (`askAct`), « … » before them; the mail's reader, which draws its
own toolbar, keeps that order.

From `xl` the mailbox opens on the inbox's newest message (`useFirstLook`), the reader standing
beside a list it would replace below. Nobody opened it, so it rides no address, `useReadAfterLook`
leaves it unread and a message arriving does not take its place; closing it, opening a message or
leaving the inbox lets go of it for the visit.

A text is drawn through `components/ui/linked-text.tsx`: `lib/text-links.ts` reads it in one pass
(ADR-326), turns the API's `[link](address)` into the host's name, keeps an address a person wrote
as written, follows `http`, `https`, `mailto` and `tel` alone, and never one carrying credentials.

## Routes

All under `/api/v1/workbench`, behind the capability guard and the session cookie.

| Tool | Method and path | What it does |
|---|---|---|
| — | `GET /workbench` | The tools the account can use, and the bounds they enforce |
| — | `GET /search` | Words looked for in mail, calendars, contacts and files at once: the first of each, what was cut, and the tools that could not answer |
| Mail | `GET /mail/folders` | The folder pane: system places, then the person's own folders, by path (`truncated` when Graph's walk stopped at its bound) |
| | `GET /mail/messages` | One page of a folder, narrowed by the person's words and chips; the next one goes on below the last row shown, whatever was filed away meanwhile (`readable_mail.search_shown_mail`, ADR-427): one listing, or two then three for words on Outlook |
| | `GET /mail/message` · `GET /mail/message/html` | One message (reading marks nothing read) · its HTML for the isolated frame |
| | `GET /mail/conversation` | What was said around a message: headers alone, oldest first, drafts left out, one page of the newest (`truncated` states the cut); the page names the thread its row knows (`thread_id`), so Gmail and Outlook never read the message to learn it ([ADR-369 amendment 2026-12-09](../architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)) |
| | `POST /mail/reply-marks` | Where the rows of a page stand in their conversations, read APART from the listing (a read that posts: a page of ids fits no address): the marks to draw — answered, an answer drafted, a reply received — offered as the `reply_marks` feature while the capability is on, and nothing when the mailbox cannot tell ([reply state](./MAIL_REPLY_STATE.md)) |
| | `GET /mail/message/images` | The images a message's HTML names, as `data:` addresses, under `WORKBENCH_MAIL_INLINE_MAX_BYTES` (what is left out is counted) |
| | `GET /mail/message/unsubscribe` · `POST /mail/unsubscribe` | How a message says it can be left · its one-click POST (RFC 8058), by the message alone, through `pinned_stream` |
| | `GET /mail/counts` | What the mailbox leaves unread, keyed as the pane names each folder (`truncated` when one was left out); after an act, only the figures it may have changed (`folder`, repeated, at most `counts_folders_max`, published) — Gmail answers one label per call ([ADR-369 amendment 2026-12-09](../architecture/ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)) |
| | `POST /mail/read-state` · `POST /mail/star` | Read state, star — each message answered |
| | `POST /mail/move` | A selection sent to a place, as the pane names it (`to`, `origin`): each message answered, with what it is called from now on (`moved`) |
| | `POST /mail/delete-forever` · `POST /mail/empty-trash` | Deleting for good, messages of the trash alone (`permanent_delete`: Outlook and iCloud) · the trash, within `WORKBENCH_MAIL_EMPTY_TRASH_MAX`, saying what remains |
| | `POST` `PATCH` `DELETE /mail/labels` · `POST /mail/labels/apply` | Gmail's labels; Outlook's and iCloud's folders on the same routes (`folder_management`), a folder holding anything refused |
| | `GET /mail/attachment` | One attachment, served as a file |
| | `GET /mail/attachment/preview` | The best one attachment can be read as, through `previews` (under the read window) |
| | `POST /mail/send` · `/mail/reply` · `/mail/forward` | Once per submission; words, files, an alias, formatted words (`html`, rebuilt by `infrastructure/email/html_body`) |
| | `GET /mail/reply-recipients` | Who a reply would reach, by the clients' own rule, read when the person answers |
| | `POST /mail/files` | A file of the device kept for a message, as an upload under the same deadline (`PlatformCapability.ATTACHMENTS`) |
| | `GET` `POST /mail/drafts` · `GET /mail/draft` · `POST /mail/drafts/send` · `/mail/drafts/trash` | Drafts, against their revision; files join and leave by name, and a quiet composer saves by itself (`draft_autosave_seconds`). A first save may name an `origin`: a reply or a forward kept in its thread, the provider's own reply or forward draft, saved once and never by itself |
| | `GET /mail/recipients` · `GET /mail/attachable` | Contact suggestions for an address being typed — a message's recipients AND an event's guests (`lib/workbench/recipients.ts`) · the person's own files a message may carry |
| | `GET` `PUT /mail/vacation` · `GET` `POST` `DELETE /mail/filters` | The vacation responder and the filters: Gmail's, and Outlook's automatic replies and rules |
| | `GET` `PUT /mail/signature` | What the active mailbox signs with, on every provider, from LIA's own records (`connectors/preferences/mail_signature`) |
| | `GET /mail/send-as` | The addresses a Gmail message may leave from (`send_as`) |
| Calendar | `GET /calendar/calendars` | The account's calendars, the settings' default named |
| | `GET /calendar/events` · `GET /calendar/event` | A window over the account's days · one event |
| | `POST` `PATCH` `DELETE /calendar/events` | Create (provider idempotency), change or delete — an occurrence alone |
| | `GET /calendar/search` | Words looked for in the calendars shown, a year on each side of today (`failed`, `truncated`) |
| | `POST /calendar/events/answer` | The person's answer to an invitation, the organiser told |
| | `POST /calendar/events/move` | An event to another calendar (`event_move`; with guests `event_move_with_guests`, Google alone) |
| | `POST` `PATCH` `DELETE /calendar/calendars` | The person's own calendars (`calendar_management`), `manageable` deciding whichever a request names |
| Calendar | `POST /calendar/events` (`recurrence`) · `PATCH` `DELETE /calendar/events` (`scope=series`) | A repeating event; a whole series, its first day kept |
| Contacts | `GET /contacts/export` · `POST /contacts/import` | A contact or the book as a vCard file (cut said in the name); a file, card by card, once per submission |
| | `GET` `PUT` `DELETE /contacts/photo` | A contact's photo: read as an image nothing can run, redrawn before it leaves |
| | `GET /contacts/member-of` · `PATCH` `DELETE /contacts/groups` | A contact's groups; they are chosen in its form: `POST` and `PATCH /contacts` carry `groups`, the whole set (a name nobody holds makes the group; one the provider refused comes back in `groups_not_applied`, 2026-11-26) |
| | `POST /contacts/other/save` | Keeps a contact met in mail (`other_contacts`, Google) |
| Tasks | `GET` `POST` `PATCH` `DELETE /tasks/lists` | Lists, the settings' default named |
| | `GET /tasks/view` | What every list holds: for today, every day before it or every day after it, every task in time order (`timeline`) or as one list (`all`), the done ones too with `show_completed` (`failed`, `truncated`) |
| | `POST /tasks/selection/completed` · `/delete` · `/move` | An act on ticked tasks, each answered; a move says what each is called from now on |
| | `POST /tasks/clear-completed` | Deletes what a list holds as done, within `WORKBENCH_TASKS_CLEAR_MAX` (`remaining`) |
| | `POST /tasks/place` | A task after a sibling, or first (`task_order`, Google) |
| | `POST` `PATCH` `DELETE /tasks/steps` | A task's steps (`task_steps`, To Do) |
| | `GET` `POST` `PATCH` `DELETE /tasks` | Tasks |
| | `GET /tasks/task` | One task, whole: the home opens one past the pages read (`item_gone` when gone) |
| | `GET /tasks/due` | The open tasks due over the days a calendar shows, every list read a few at a time (`failed`, `truncated`) |
| Contacts | `GET` `POST` `PATCH` `DELETE /contacts` · `GET /contacts/contact` | Contacts (a list sent replaces that list) |
| | `GET /contacts/groups` · `GET /contacts/other` | The account's groups, on the three providers · Google's « other contacts » (listed and searched; an act on one is refused unsent, the screen shows its row) |
| | `GET /contacts/history` | Supply an `address` for mail and meetings, a `phone` for calls, or a `name` or `phone` for SMS. SMS matches the same identity as Relations, combines it with number matches and bounds the newest unique previews. Each source reports its status. Responses use `no-store`. |
| Files | `GET /files` · `GET /files/file` | A folder, a view (`file_views`) or a drive-wide search, by cursor, in the `order` asked (refused beside a search or a view) · one item and its breadcrumb |
| | `GET /files/download` · `GET /files/preview` | A file, a Google document exported · the best it can be read as (`previews`, under the read window) |
| | `POST /files/to-chat` | A file read whole by the download, then filed as the person's upload in the discussion they write in (the attachments' switch too; ADR-369 amendment 2026-12-03) |
| | `GET` `PUT /files/text` | A plain text read whole with its version, written back on it (`editable`) |
| | `GET /files/quota` | What the account uses of its drive |
| | `POST /files/upload` · `POST /files/from-mail` | A file sent to a folder, under `WORKBENCH_UPLOAD_MAX_BYTES` · a mail's attachment kept there, each once per submission |
| | `POST /files/folders` · `PATCH /files/file` · `POST /files/move` · `POST /files/copy` | A new folder · a rename · a move, each answered · a copy, under way on Graph |
| | `PATCH /files/star` | A star (`file_views`) |
| | `POST /files/trash` · `POST /files/restore` | The trash and the way back, each answered |
| | `POST /files/delete` · `POST /files/trash/empty` | Deleting for good (`file_views`), by hand alone |
| | `GET` `POST /files/sharing` · `POST /files/sharing/link` · `POST /files/sharing/remove` | Who reaches an item, a person told by the drive · a link anyone can follow · an access taken back |
| Lights | `GET /lights` · `POST /lights/light` · `/lights/room` · `/lights/scene` | The bridge (rooms and zones, each lamp's reach), a lamp, a room or zone with its tone, a scene as it stands (its motion is asked of the assistant, `activate_hue_scene_tool`) |

« See the relationship » on a contact uses `GET /relations/lookup/name`. Relations matches the
contact's name after folding and applying the person's declared merges. The lookup reaches
relationships with only SMS activity, even when their activity is too old for the overview page.

## The inbox analysis and the « Source » badge

Above the mailbox, a collapsible bar opens the panel of the inbox analysis: every mail of the
inbox qualified once — urgent, action, important, information, billing, noise —, summarised,
with the gestures worth making (reply, create what it brings, change the record it moves,
unsubscribe, trash, remove, correct). The analysis runs on the instance's models for the person
who turned it on; its gestures go through this section's own doors and file no register row.
Where it covers the inbox, the list's sort chip reads its categories (`GET /mail-analysis/marks`)
instead of asking a model. See [MAIL_ANALYSIS.md](MAIL_ANALYSIS.md) and
[ADR-399](../architecture/ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md).

An event, a task or a reminder created or changed from a mail keeps the mail it came from
(`record_sources`, recorded at the save): a « Source » badge on the record finds the mail where
it is now — by its id, else by its `Message-ID` after a move, in the trash said as such — and
opens it here; a mail gone is said in plain words (`POST`/`GET /workbench/record-sources`,
`GET /workbench/record-sources/{id}/mail`; ADR-369 amendment 2026-11-25).

The other way round (owner, 2026-12-02), a mail's row says what was CREATED from it — an event,
a task, a reminder, through « Ask LIA » in the reader or a gesture of the analysis — by its tool's
glyph before its sender, one per kind whatever the number made, a conversation's row for any of
its messages. The page asks its rows apart from its listing (`useMailRecordMarks`,
`POST /workbench/record-sources/mail-marks`), each with its `Message-ID` (`MailSummary.rfc_id`) so
a mail a move renamed is still met, in the mailbox read now only; LIA's own record answers, no
provider is read, a failure marks nothing, and a source kept for a mail on screen asks its row
again. Marks that would leave the sender and the time less than their width together (wider
beside more than two marks) stand on a line of their own, before them: a name is never squeezed
out (`MessageRow`, `marksBefore`).
« Remind me » from the reader keeps the mail it was set from, through the Tools' assist host: the
dialog, opened from the home too, keeps nothing of the Tools itself (ADR-369 amendment 2026-12-02).

## Original mail layout

`AuthoredHtmlFrame` parses the received markup under its own CSP, rewrites every link
(including SVG, `noscript` and template content), removes sender bases and refresh
directives, then renders the document in a sandbox whose only permissions are
`allow-popups allow-popups-to-escape-sandbox`: no script, no form, no same origin.
A link survives only as an `http`, `https` or `mailto` address with no credentials,
rewritten to `target="_blank"` with `rel="noopener noreferrer"`, whatever its sender
wrote; any other keeps its words and loses its address. A base target is only a
default: a sender's explicit target would otherwise override it. Embedded images
always show; remote ones load only once the reader asks, for that message, the
policy of the frame then adding `img-src https:`. A dark theme turns the whole page
down with one filter, whatever colours its author wrote, and turns its pictures back:
a fully saturated colour comes back a little paler, and the sender's own colours are
one click away. The DOM-dependent reader is loaded without SSR; template fragments are
walked iteratively. Styles, tables and readable text remain in the original layout.
An Android shell older than its `frameLinks` capability opens no tab from a sandboxed frame, and
a download lands nowhere ([measured](../guides/GUIDE_MOBILE_ANDROID.md)): the reader asks the shell
and says the links open from the text only to one that cannot.

The frame, its notes and its images are one view, `mail/OriginalLayout.tsx`, read by the reader
and, since 2026-11-14, by a mail card of the chat, which reads the layout under the card's signed
source (`useWorkbenchItem(path, params, cardSource)` sends `X-LIA-Card-Source`;
[HTML_CARDS.md](./HTML_CARDS.md#a-mail-in-its-original-layout-2026-11-14)).

## Refusals

Every refusal is a `detail.code` with a sentence in six languages on the page
(`workbench.errors.*`): `not_connected`, `reconnect_required`, `provider_rate_limited` (with
`retry_after`), `provider_unavailable`, `provider_refused`, `item_gone`, `card_source_changed`, `stale_handle`, `conflict`,
`name_taken`, `name_refused`, `folder_not_empty`, `file_locked`, `too_large` (with `max_bytes`),
`too_many_cards`, `not_a_contacts_file`, `not_an_image`, `invalid_recipient`, `invalid_request`,
`event_left_behind`, `task_left_behind`, `event_start_outside_series`, `already_submitted` (with the
outcome), `outcome_unknown`, `not_supported_by_provider` (with the bound and field when a list is
too long). The six `assist_*` codes share this vocabulary: [TOOL_ASSISTS.md](TOOL_ASSISTS.md).

## Adding a gesture or a provider

Contact listings follow `connectors/clients/normalizers/contact_order.py`: family
name, then given name, with the shared name fold. A name without a family part
uses its displayed value; an unnamed contact comes last. Google and Graph sort
at the provider before cursor pagination; iCloud sorts its complete result before
paging. Searches and groups returned as one result use the same key in the service.

1. Give the CLIENT the contract, on every provider of the category (parity), with its tests.
2. Make the assistant's tool reach it in the same change when it is not display-only (ADR-369 §4).
3. Declare it in `features.py` (and its bound in `PROVIDER_BOUNDS` when it has one); the page reads
   the descriptor and offers nothing else.
4. Call it through `open_tool_client` and `provider_call`; a module that imports a connector client
   is declared in `effects/direct_client_callers.py` (`NOT_A_CAPABILITY_READ`, D5).
5. Add its words in six languages and prove the screen in light, dark and OLED at 1440 and 390 px.

## What it records

Counts and codes only (`workbench_requests_total`, `workbench_provider_latency_seconds`,
`workbench_idempotency_replays_total`, `workbench_idempotency_unguarded_total`). Nothing reaches a
register, the token ledger, memory, habits, journals or open loops: an act the person does by hand
is not LIA's. The calendar's weather is the one reading on these screens that LIA makes, through
the weather's own door, and it is accounted there (below).

## The calendar's weather (2026-11-26)

The Day and Week views draw, above each day's name from today on, one compact line: the
condition's glyph, the low and the high, and the chance of rain when there is one
(`components/weather/DayWeather.tsx`, owner requests of 2026-11-26). While the reading has days, a
day it has none for keeps the line's room, so every day's name and number stand at the same height;
in a narrow column (a phone's week, about 92 px) the line tightens to stay one line, since a wrapped
line would make the whole band taller. A phone's Day view has no day band, so the line stands above
the day's name in the toolbar, ending where the name ends, outside the heading's live region.
The place and the provider's words are in the tooltip; nothing is drawn, said or hinted when there
is no weather (no place, no weather on the instance, a past day, a day beyond the provider's).

The weather is the instance's, not one of the person's services, so no Tools route opens its client
(D5 holds): the calendar reads `GET /briefing/weather/days`, the weather page's door, billed,
recorded and filed as the page's reading is (route `weather_days`, the owner's choice). It asks as
little as it can: `hooks/useWeatherDays.ts` reads once a Day or Week view shows today or a later
day, then never again that day whatever the views (the request is latched), again on **Refresh**,
never on an unasked return; the route reads one `days:lookup` from the cache every account at the
place shares, and the place's name from the geocoding cache alone. A provider day, dated on the
place's calendar, is drawn on the agenda day of the same date: no hour is converted. Oracles:
`calendar/__tests__/CalendarTool.test.tsx` (« the weather beside the days ») and
`e2e/smoke/workbench-calendar.spec.ts` (the band grows by one line at most, every day's name at
one height, the line above the day and inside its column, the phone's toolbar one line taller at
most, one read per visit).

## Screen notes of 2026-11-25 (owner requests)

- **Mail, a phone's folder list**: closed, it names the open folder across its whole width, on
  one line, and a nested folder by its whole name (the tree reads its last part at its place);
  `FolderPane.tsx` carries both names, the closed list's sheet draws one.
- **Mail, the inbox analysis**: its switches are the application settings' alone (the panel's
  settings dialog is gone); on a phone its bills and unneeded mails fold as the table's sections
  do (`SectionHead`, one head for both layouts); its foot is never squeezed by the panel's
  ceiling, so the stop button stands whole.
- **Contacts**: a contact's groups stand on the portrait's row, at the right of « Remove the
  photo » (`ContactPortrait` takes them as `aside`), and fall under where the row is narrow.
  They are chosen in the contact's own form, at its creation or its change, with the suggestion
  list every chooser of the application uses (`ContactGroupsPicker`): an existing group, or a new
  one typed (2026-11-26).
- **Lights**: on a room's card the scenes stand above the tone set by hand.

## A mail row keeps its sender (2026-11-29)

Measured with a fixed clock: an earlier day's label (« 11:07 PM yesterday », the longest English
one) at the end of a row's first line, beside its delete and its « ⋮ », left the sender no room
at 320 px and reduced it to an ellipsis in the list folded beside the open message at 1280 px.

- On a phone and beside the open message, that label stands in two lines of 12 px, the time over
  the day (`When`, `MessageRow.tsx`): together the sender's 24-px line, so the row keeps its
  height and its acts stay centred on it. Today's label is its time alone, on the line.
- A compact line needs a list that stands alone: on a phone and beside the open message (always,
  from `xl`) every row is drawn in full, whatever density was chosen (`useShownDensity`,
  `MailTool.tsx`; a 160-px sender column did not fit the 132-px link of the folded list), and the
  density toggle is offered from `sm` to `xl` only.
- Proven in `e2e/smoke/workbench-mail.spec.ts` at 1280, 390 and 320 px on a fixed night, so the
  journey no longer depends on the hour it runs at (CI read « yesterday » at 00:07 in Paris).

## A finger slides a row aside to delete it (2026-12-05)

On a touch screen every list of the Tools but the lights deletes a row slid either way past a
third of its width (`components/ui/swipe-row.tsx`, ADR-369 amendment 2026-12-05 (b)): the act its
« ⋮ » or its detail holds, asking first wherever that act asks (a mail and a draft go to the trash
at once, as their delete does). A mouse never slides a row; a vertical travel stays the scroll.

| List | What the slide runs |
|---|---|
| Mail: messages, drafts, the inbox analysis | to the trash; in the trash, for good, asked, where the provider deletes for good |
| Calendar: agenda, a phone's month, search | the event's delete question, on the event read whole; a dated task does not slide |
| Contacts | the delete question |
| Files | to the trash, asked; for good in the trash, asked |
| Tasks: a list's, a view's | the delete question; a view's task is deleted in its own list |
| Reminders | the delete question |
| SMS archive | the message erased, as its button does |

A phone's mail row keeps its delete in its « ⋮ » now that the slide is the quick gesture, and a
task's row gained its « ⋮ » (`TaskRowMenu`: done or reopened, deleted, taken to LIA), drawn on a
phone alone (`RowActions` `phoneOnly`). Proven through real touch points in
`e2e/smoke/workbench-mail.spec.ts`, `mail-analysis.spec.ts` and `workbench-tasks.spec.ts`.

## A search asks on Enter, and a phone's bars (2026-12-05, evening)

- Every search of the Tools asks on Enter, with no button of its own: the mailbox, the calendar,
  the contacts, the drive, the files a mail attaches and the search across the tools (each field
  says `enterKeyHint="search"`; the drive's form, which holds its full-text box, submits from its
  own Enter, never during an input method's composition).
- A phone's calendar: the views stand right of the search, on its line from 360 px; the calendars
  are a square of the header row right of « Refresh ».
- The SMS page: « By day » and « By sender » are toggles of the header row right of « Refresh
  names », squares on a phone; the archive draws no chip beside its search.
- A phone's mail ends on the three answers as glyphs, in the frame the bar above the message has.
- A contact's face, in Tools › Contacts and in Relations, is a rounded square.

ADR-369 amendment 2026-12-05 (c).

## The Day and Week views keep their hours (2026-12-05)

The hours never leave the view, whichever way the grid scrolls (a phone's week is wider than its
screen), and the grid opens on today's column and the hour of « now », coming back to them when
the view returns to today; another week keeps the hour scrolled to. ADR-369 amendment (d).

On a phone the SMS lists draw no erase button any more: the slide erases a message, the button
staying for the keyboard and a screen reader (ADR-369 amendment (e)).
