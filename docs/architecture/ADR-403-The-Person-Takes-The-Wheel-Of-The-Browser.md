# ADR-403: The person takes the wheel of the browser

**Status:** Accepted, 2026-12-07 — owner decision Q5 (b) of the browser-control audit
(2026-12-06), with the options the plan recommended and the owner confirmed: Chromium's own
screencast over an authenticated WebSocket; « what you type is never logged, stored or shown to
a model, and the view is never recorded »; a sign-in kept per site, loaded only when a task goes
to that site. Journal: [the browser-control plan](../superpowers/plans/2026-12-06-browser-control-audit-and-plan.md).

## Context

The browser agent ([ADR-059](ADR-059-Browser-Control.md)) stops at what belongs to the person:
a sign-in, a human check (a CAPTCHA). Until now it could only say so. The task ended on the
login wall, and the person had no way to sign in on LIA's page: their own browser holds other
cookies, and LIA's browser runs on the server. Q5 (b) asked for the person to take the wheel —
a live view, LIA never seeing the password, a session kept per person and per site, revocable,
purged with the account.

## Decisions

1. **The agent hands over and stops.** `browser_request_takeover_tool(reason)` (`sign_in` or
   `human_check`) records a request in Redis — whose page, which site (never the address: a
   path can carry a token), why, until when (`BROWSER_TAKEOVER_SECONDS`) — queues a card under
   the answer through the one door of dedicated cards (`card_delivery`), and pins the page for
   the person (`await_person`). A run nobody typed, or an instance with
   `BROWSER_TAKEOVER_ENABLED=false`, hands nothing over and says the step needs the person.
   The answer is told what the card is for (`response_directive_handed_over`, emitted by the
   response's one honesty seam only in the run that queued a card, read under the run's own
   runtime): it is the only way on, and no password or code is asked for in the chat. Told
   nothing, the model invented one (« or allow me to try the password another way »).
2. **The card opens a live view; a ticket is ONE connection.** `POST
   /browser/takeovers/{id}/ticket` answers the request's owner alone — another account's, an
   ended one, a switched-off instance or a rate-limited ask is « not found » — with a ticket
   valid a minute and spent on use. `WS /browser/takeovers/live?ticket=` closes before opening
   on anything else (4001). Whichever worker the socket reaches acquires the session and adopts
   the page ([ADR-059 amendment (i)](ADR-059-Browser-Control.md)).
3. **The view is Chromium's own; the hands are Playwright's**
   (`infrastructure/browser/takeover.py`). CDP `Page.startScreencast` (JPEG, quality
   `BROWSER_TAKEOVER_FRAME_QUALITY`, at most `BROWSER_TAKEOVER_FRAME_MAX_WIDTH` pixels wide); a
   frame is acknowledged when taken, so a slow client slows the screencast and never piles
   frames up. A tap is a position within the frame (0..1) clicked through `page.mouse`; words
   go through `keyboard.insert_text` (`BROWSER_TAKEOVER_TEXT_MAX_CHARS`); keys are the agent's
   whitelist; a scroll is bounded; a dialog the page opens is shown and answered by the person.
   A tab the page opens while they drive (a sign-in window) is theirs: the session adopts it
   instead of closing it as an unrequested popup, it becomes the one shown, and once it closes
   the view shows the page left behind; when they let go, the agent goes on with the page they
   last saw. The page is laid out for the box they see it in (`fit`, within
   `BROWSER_TAKEOVER_VIEWPORT_MIN_PIXELS` and `BROWSER_TAKEOVER_VIEWPORT_MAX_HEIGHT`): on a
   phone, the page a phone gets, legible and with fields a finger can tap, not a desktop page
   shrunk to a third; each page gets its own viewport back when they let go. Every command is
   validated on the server whatever the client sends, at most
   `BROWSER_TAKEOVER_COMMANDS_PER_SECOND`.
4. **While the person drives, the post net is theirs** (`PostNet.give_wheel`): a form they send
   is their own act and passes; the network guard still judges every address; when they let
   go, the net is the agent's again ([ADR-059 amendment (g)](ADR-059-Browser-Control.md)).
   The session's task lock is held: no browser task acts under their hands, and a page a task
   is driving is not handed over (`busy`).
5. **The promise is held by the code.** What the person types reaches the page only: it is
   never logged (a view's end is logged by its outcome and its number of commands), never
   stored, never shown to a model; a frame lives in the process only to be sent, never
   recorded. The agent's next view of the page is its ordinary one, which never reads a secret
   field. The browser side holds it too: the field they type in is outside the selection assist
   (`data-selection-assist="off"`: no dictation, no AI act on what they select), and a phone's
   keyboard neither corrects, capitalises nor spell-checks it, which would also alter a
   password.
6. **The person's « go on » is a message of their own.** « I'm done » ends the view; the
   composer is prefilled with « Done on *site*, you can go on »; they send it, and a new turn
   goes on with the page as they left it — a commitment it meets then is held and carded as any
   other. A confirmed card cannot carry this: a draft executor runs no task and hands up no new
   card, so the continuation is a turn, never an executor.
7. **A sign-in is kept per site, on the person's word.** « Keep me signed in » stores the
   cookies of the page's registrable domain — the scope mark of amendment (i) never among them —
   encrypted (`encrypt_data`) in `browser_site_sessions`, one row per account and site, for
   `BROWSER_SITE_SESSION_DAYS`. A later task loads them only when the agent navigates to THAT
   site and its context holds no cookie of the site (a fresher one is never overwritten); an
   expired one never. The settings list them (« Sites where LIA stays signed in ») and forget
   any at once; the account purge deletes them (an account is soft-deleted: no cascade fires);
   they are never exported (`user_data_map`: credentials). The list stays readable when the
   takeover switch is off ([ADR-280](ADR-280-Complete-Capability-Control.md)); loading is the
   capability and stops with it.

## Consequences

- A dropped connection leaves the page waiting for its person while the request lasts: they open
  the card again. A view that ended (done, cancelled, expired) ends the request.
- On a phone the view takes the whole screen. A keyboard user drives with the field and the keys
  (Tab moves through the page), never with positions.
- A kept sign-in lives as long as the site's cookies do; a site binding its session to an
  address or a device asks again, and the person takes the wheel again.
- The continuation costs one tap (send): the words that restart the task are the person's.
- The socket is the API origin's, which the strict CSP already allows for every deployment.
- A site is its registrable domain read from the host, two labels (ADR-059 (g)): a hosting
  domain shared by tenants (`herokuapp.com`) is one « site » for the list and for loading. The
  browser still sends each cookie to its own host only, so a tenant never receives another's.
- The large sign-in pages, measured through the product's own path (2026-12-07): Google's and
  Microsoft's open (Google's only since ADR-059 amendment (j)), the browser says it is an
  ordinary Chrome (`navigator.webdriver` false), and an address the person types through the
  live view gets each provider's ordinary answer (« account not found »), no automation
  refusal. The password step was not measured (no account may be used for it): a provider
  refusing a browser it judges automated would be said on the page, and the person sees it.

## Proven

- `test_takeover_real_browser.py` (a real Chromium): a JPEG frame of the viewport; the person's
  tap, words, Tab, password and Enter sign in — the form's POST passes while they drive — and
  nothing they typed reaches a log line; a dialog shown and answered; nine commands out of their
  bounds refused; the page laid out for a 364 × 600 box (a tap and words land on it) and its own
  viewport back after, a box out of bounds brought within them; a tab they open adopted, laid
  out and shown, its own size back after and the agent's page; once it closes, their tap acts on
  the page left behind; once they let go, the agent's act is held again; a site's cookies read
  without the mark, restored, never over a fresher one.
- `test_takeover_relay_real_browser.py`: frames sent; a wrong command refused and the view goes
  on; « done » keeps the sign-in and leaves the page waiting for the « go on »; « cancel » keeps
  nothing; a dropped connection leaves the page waiting; a page a task drives is not handed over.
- `test_takeover.py`, `test_takeover_router.py`: the request names the site and never the
  address; its ticket opens once; the card rides archived and live; a run nobody typed hands
  nothing over; the four « not found » and the closing of a socket without a valid ticket.
- `e2e/smoke/chat-browser-takeover.spec.ts` (hermetic, a production build, a routed fake relay):
  the card's named button; the view's frame and a typing field outside every assist; the box's
  size sent first, then the tap, the words, a key and « I'm done », which prefills the composer;
  « Cancel » and a refused ticket leave a card offering nothing; the card opens from the keyboard,
  Escape gives the focus back, axe finds nothing in the view; on a phone the page is laid out
  taller than wide.
- `test_handed_over_directive.py`: the run that queued a card tells its answer what it is for,
  a run that queued none says nothing of it, another run's card is never read, and reading it
  leaves it queued for the answer that carries it.
- `test_site_sessions_pg.py` (real PostgreSQL): encrypted, one per site, replaced in place;
  loaded while it lasts and never over the site's own; listed and forgotten by its owner alone;
  taken by the account purge.
- The web: `browser-takeover.test.ts`, `useLiveView.test.ts`, `BrowserTakeoverCards.test.tsx`,
  `BrowserLiveView.test.tsx` (the field refused by the selection assist's own capture, its
  witness served once the opt-out is removed; the box's size sent once it settles, again when
  the socket opens), `BrowserSignInsSettings.test.tsx`, and the chat reducer's.
- On the development stack, end to end (2026-12-07, a proof account, Pipeline mode): asked to sign
  in on `the-internet.herokuapp.com/login` and read the secure area, the agent reached the page,
  handed it over and said so; its card rode the answer; a scripted person opened the live view
  (67 frames), tapped the fields, typed the name and the password and pressed Enter through the
  socket — the page went to `/secure` — and let go keeping the sign-in (one row, `herokuapp.com`).
  Their « go on » was a new turn on the same page: the answer quoted « You logged into a secure
  area! ». The settings listed the site and forgot it (204).

## Amendment 2026-12-10 — a takeover is a pause of its task

**Decided** (owner decision of 2026-12-09, with [ADR-059 amendment (k)](ADR-059-Browser-Control.md)):
a journey that needs the person's own hands goes on once they gave the page back, with no
message to type. Decisions 1 and 6 are amended; the others stand.

**What changes.**

- **The agent hands over and its task PAUSES** (decision 1). The request is no longer a card
  queued under an answer: the browsing task hands it up as ONE `BROWSER_TAKEOVER` draft
  (`tools/browser_handover.py`) whose content is the request's card — the site, why, until
  when, never the address — and states its call's record. The turn pauses on that card, as on
  any question a call asks. The dedicated-card queue, `response_directive_handed_over` and its
  test are gone: no answer is written while the page waits, so nothing has to explain a card
  under it. The question itself is told who acts (`hitl_draft_critique_prompt`), and its
  fallback without a model says so too (`browser_takeover_question`, six languages).
- **« I'm done » answers the card for the person** (decision 6). The live view that ends
  « done » sends the card's decision; the SAME call is invoked again, told the person held the
  page and gave it back (`browser_journey_lines`, the `_hands` lines), and reports from the
  page as they left it. Decision 6 said « a draft executor runs no task »: it still does not —
  the executor ends the request and releases the page, and the call that asked goes on
  (`tools/call_resume.py`). A view the person cancelled, a page past its time or gone answers
  « cancel »: nothing more runs, and the task's result says what it had found and that this
  part needs an action of their own. A dropped connection answers nothing: the page still
  waits and the card opens it again.
- **No act of LIA's, so no effect.** The draft is declared a person's own act
  (`drafts.models.PERSONS_OWN_ACTS`): the effect gate is not installed on its executor
  (`UNGATED_EXECUTORS`, closed and asserted) and the register holds no row for it.
- **The answer is an ACT the server attests, never a word.** A « yes » typed or spoken beside
  the card was read as « I gave the page back »: the call resumed, told the person had acted
  when they had not. Only the live view that ends « done » gives a page back: the socket's
  handler writes it on the request's record before the client hears of it
  (`takeover.mark_given_back`; the record then opens no ticket and is kept until the answer
  is settled, a minute at least). ONE door reads it, fail-closed (`drafts/own_acts.person_acted`
  → `takeover.given_back`): where the answer is admitted — an unattested « confirm » leaves the
  card in place and says how it is answered (`hitl_dispatch_node._answerable`,
  `browser_takeover_still_waits`) — and where it is executed — success rests on the
  attestation, and an answer nothing backs ends as « not taken ».
- **What the server saw, it says to the page.** A page that forgot the hand-back — reloaded
  after an answer that did not leave, or whose view never heard its end — asked a ticket, read
  « not found » as a page that waits for nobody, and DECLINED for the person who had just
  signed in. The ticket route now tells the page's owner, and no other account, that the page
  was given back (409 `GIVEN_BACK`, read through `takeover.given_back(…, by=)`; the record
  outlives the switch, ADR-280, and saying it opens nothing); the live view reads it as a view
  that ended « done » (`useLiveView`), and the card answers. The server stays the judge: a
  « confirm » nothing attests still leaves the card in place.
- **One question per part.** A page whose act already awaits the person's confirmation is not
  handed over too (`CONFLICT`), a handed page is acted on no more by the task
  (`HANDED_OVER`, refused by the session itself — it was only asked of the model), and a page
  handed twice opens one request.
- **Only a result asks.** A task that answered nothing, raised or was cancelled hands no card
  up: the page it handed waits for nobody (`browser_tools._nothing_asked`), where it stayed
  kept until `BROWSER_TAKEOVER_SECONDS`. Ending a request is best effort at its one door
  (`takeover.close_request`): the record has its own deadline, and a store that cannot end it
  now never fails what the person answered or did.
- **The card.** In the chat it is the approval card (`HitlTakeoverBody.tsx`): titled by what
  the site needs, « Take the wheel », and one button that declines. An answer archived before
  this amendment keeps its card (`BrowserTakeoverCards.tsx`), which names the site and why and
  opens nothing: a page waited for minutes, an archive lasts.

**Consequences, replaced.** The continuation costs no tap and no words: the person's last
gesture is « I'm done ». A resumed part that still meets a sign-in may hand the page over
again: every round waits for the person, who can decline, so nothing loops without them.

**Limits, written.** The live view is the web chat's. A turn whose cards are never drawn — a
messaging channel — hands no page over: the tool refuses and tells the agent that the step
waits for the person in the web chat (`_nobody_to_hand_the_page_to`, by
`run_origin.chat_cards_reach_the_person`, the rule ADR-327 wrote for every tool that can only
act through its card). Until 2026-12-10 the page was handed over there all the same: the
channel asked « take the wheel from the card » where no card is drawn, under a keyboard whose
« Confirm » could give no page back. A page handed over in the chat and answered from a
channel afterwards stays safe: « yes » there gives no page back, and the question is asked
again. A hand-back whose answer did not
leave (a transport error) is said again from the card (« I'm done »), never by reopening a
page that waits no more; past a reload the card offers the wheel again, and taking it answers
at once from the server's word. The attestation lasts what was left of the page's wait, a
minute at least: an answer given later finds a card that says the page waits no more.

**Proven.** `test_browser_handover.py` (the task asks one draft that is the card, the page
waits under its run, a run that ended without an answer shows no card and leaves no wait, the
real door claims nothing for a page given back or declined, the card offers what makes sense,
the fallback question says who acts); `test_takeover.py` (the request is left on the session,
a page whose act already awaits is not handed over); the real graph and the real plan executor
(`test_react_call_resume.py`, `test_plan_resume.py`); a real Chromium
(`test_journey_real_browser.py`: handed over, acted on no more, driven through the live view,
given back, the task acting again); the web (`HitlTakeoverBody.test.tsx`,
`HitlActionCard.test.tsx`, `BrowserTakeoverCards.test.tsx`) and its hermetic journey
(`e2e/smoke/chat-browser-takeover.spec.ts`, rewritten on a pending approval card: nine
journeys, with the hand-back said again from the card and the one a reloaded page forgot);
the route (`test_takeover_router.py`: « given back » said to the owner alone, whatever the
switch, a waiting page never asking it). On the
development stack, both engines (2026-12-10, a proof account): asked to sign in on
`the-internet.herokuapp.com/login`, the turn paused on the card in 17 to 19 s; a scripted
person opened the live view, signed in by hand and gave the page back; the same call went on
and the answer quoted « You logged into a secure area! », 8 to 11 s later; the register holds
the task's two parts and no row for the takeover; declined, the answer says the sign-in was
not done and what the task had reached. A « yes » TYPED beside the card got the same card back
in 0.2 s under « the page still waits for you… », and the wheel taken afterwards resumed the
task (26.9 s to the answer).

## Amendment 2026-12-11 — a login the person kept is signed in by the server

**Decided** (owner decision of 2026-12-10: « the user must be able to fill in their credentials
in the vault, naming site / login / password »; built by
[ADR-419](ADR-419-The-Persons-Vault.md), decisions 10-15): a sign-in whose site has a login in
the person's vault is no longer handed over. Decision 1 is amended for that case alone.

- On a sign-in page the agent calls `browser_sign_in_tool` first. When the person kept a login
  for that very site, the task hands up ONE `BROWSER_SIGN_IN` card (the site and the
  identifier); confirmed, or answered by a grant
  ([ADR-418](ADR-418-The-Person-Dispenses-LIA-From-Asking-Act-By-Act-And-Target-By-Target.md)),
  LIA's server types the identifier and the password, and the task goes on from the page
  reached.
- The takeover stays the way for a human check, for a site with no kept login, for a login that
  no longer opens, and for a second factor (authenticator codes are not built).
- One question per part holds across both: a takeover is refused while a sign-in waits, and a
  sign-in while the page is handed over.

## Amendment 2026-12-26 — the takeover is offered only where a page can be handed over

**Measured** in production on 2026-12-26: the browsing task of an account lived in by a model
([ADR-430](ADR-430-A-Model-May-Hold-An-Account-And-Never-Passes-For-A-Person.md)) met a sign-in,
was told by its prompt to hand the page over, called `browser_request_takeover_tool`, and was
refused: that surface draws no card, so nobody could take the page. The tool refused by design;
the defect was offering it, and promising it in the prompt, to a run that could never use it
([ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md)).

**Decision** (`tools/browser_handover_policy.py`).

- **One decision per browsing task, before its loop starts**: a page can be handed over when the
  capability is on, the run was typed by a person, it has a root runtime for the card, and its
  surface draws cards (`handover_refusal`; `chat_cards_reach_the_person`,
  [ADR-327](ADR-327-Skill-Library-And-Third-Party-Skills.md)).
- **The one decision reaches what the loop is offered and what it reads**: the takeover tool is
  bound only then (`browser_page_tools.page_tools_for`), the prompt's five handover passages come
  from `browser_handover_lines.txt` in their « offered » or « withheld » version, and the sign-in
  tool's answers name the takeover only where it is bound. In the chat the prompt is the text it
  always read, byte for byte.
- The tool keeps its own refusal, for a page that closed meanwhile.

**Guards.** `tests/unit/domains/agents/tools/test_browser_handover_policy.py` (who can take the
page, on real run contexts and surfaces; what is bound and told), `test_browser_prompt_contract.py`
(the prompt documents exactly the tools bound, in both cases),
`test_one_decision_says_whether_the_task_binds_the_takeover_and_its_prompt_names_it`
(`test_browser_task_output.py`), and the sign-in cases of `test_browser_sign_in.py`.
