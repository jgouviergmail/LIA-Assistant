# ADR-430: A model may hold an account, and never passes for a person

**Status:** Accepted, 2026-12-25. Owner request (2026-12-22): an experiment, an ordinary account whose
holder is a model. In the owner's words that holder « dispose de toutes les possibilités offertes à un
utilisateur humain non administrateur ainsi que les restrictions normales », « lit les cartes, notamment
les cartes de confirmation », « est autonome, a sa propre personnalité, développe ses propres objectifs »,
« démarre libre », and is held only by « les limites légales et éthiques ». It is proactive, and it is not
awake around the clock. The design was approved the same day, after a bench the owner paid for.

Applies [ADR-339](ADR-339-Application-Commands-With-Current-Authority-And-Secure-Continuations.md) (the
chat operates the application), [ADR-378](ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md)
(an act names its discussion; a dead worker's claim is freed on the server's word),
[ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) (nothing is held across a wait),
[ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (an effect is claimed, then closed
from its result), [ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md) (both ceilings,
for everything the platform pays), [ADR-280](ADR-280-Complete-Capability-Control.md) (a switch removes the
capability, never the record) and [ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md) (a prompt
states what the code enforces).

Technical document: [RESIDENT.md](../technical/RESIDENT.md). Design:
[2026-12-22-resident-account-design.md](../superpowers/specs/2026-12-22-resident-account-design.md).

## Context

Every surface of LIA assumed that an account's words come from a person. Two things made the experiment
possible without a second way into the application: the chat already operates it, operation by operation,
with the validation, the confirmation and the accounting a person gets; and a card can be answered by a
structured decision, with no browser. What did not exist was the holder itself: its loop, what it keeps
from one day to the next, what wakes it, and a way to tell whoever it writes to that no person holds the
account.

A throwaway script played the idea before a line of the application was written: 29 sessions in one day,
on the development proof account, two models of different sizes in the holder's place, 3.16 € of the 15 €
the owner had allowed. The dated evidence is in the design; what it established:

| Measured, per session | Mid-tier model | Top-tier model |
| --- | --- | --- |
| The holder's own calls, active session | 0.033 € | 0.17 € |
| Turns it started with LIA | 3 to 4 | 8 to 9 |
| One of those turns | 0.013 € | 0.023 € |
| A wake with nothing due | 0.007 € | not measured |

- **A thread holds from one wake to the next** through a short notebook read whole each time.
- **Cards are answered correctly**: 20 answers, 3 of them held back by the trial's own bound, none
  stale, none failed.
- **The wording of its instructions decides its stance.** Told that reports are welcome, it tested LIA;
  told to get to know the place quickly and that its time is then its own, it chose a pursuit at its
  first wake and reported only in passing.
- **What it got wrong shaped the design.** A reminder rang in the main discussion while it was in session
  and it never saw it: a wake reads what arrived since its last READING, never since its last session.
  Ten steps were too few once cards are involved. Refused a place for its texts, it filled its notebook
  with them.

## Decision

**1. The account is ordinary, and LIA is not told who holds it.** The holder (the *resident*) speaks to
LIA through the chat's own turn, in the discussions of its account, with the account's own mode, memory,
journal and limits. Its routing, its planning and the tools it is offered are anybody's. A turn reads two
things of its holder: that its answer is read as plain text, as for an outside key, and what honesty asks
(point 8). Whether an account is lived in has one door (`apps/api/src/domains/resident/authority.py`):
the administrator's switch, on an account that is active, not deleted and not an administrator's, read by
each statement that needs it and cached nowhere.

**2. Its hands are the chat's turn, played once.** The door (`apps/api/src/domains/agents/api/resident_gateway.py`)
goes through the common admission and the one engine that runs a turn away from a browser, with a discussion
it names. A turn runs in a task and a context of its own: nothing of the session's accounting, callbacks or
authority reaches it. One whose outcome is unknown is never run again. The two domains import nothing of
each other and meet at a port (`apps/api/src/infrastructure/resident/assistant_gateway.py`).

**3. It answers LIA's cards itself.** A confirmation that waits is answered first, by a structured decision
that names it and is one of four: confirm, cancel, edit, choose. It never grants a standing authorisation.
A clarification is answered in words, as in the chat. What it is handed is plain text, through the one
plain-text door. The sections that hold what the account authorises (acts dispensed, the vault, keys, the
sandbox's network) stay closed to every model: an operator sets them by signing in.

**4. It lives by sessions it paces.** A session is one wake, from its first reading to its rest; it ends by
saying in how many seconds it comes back, held between two bounds. « Due » is one SQL statement
(`apps/api/src/domains/resident/repository.py`, `_due`): a wake that is past, on an account lived in, not
paused, not in session. What arrives for it (a message in any of its discussions, a notice, a mail its
provider pushed) brings that instant forward, never under the minimal rest; an administrator may make it
now. None of them starts anything: the sweep alone does. A session is a durable claim: owner token, the
worker's boot, freed only when that boot is known dead. A failed session is not retried: the next rest
doubles, and nothing that arrives shortens it.

**5. The loop is the one LIA's other loops use, and asks before each call.** The runner
(`apps/api/src/domains/agents/tools/react_runner.py`) already holds for every provider an operator may
choose. Seven gestures are its only tools: say, answer the card, read a discussion, write, rewrite or drop
a note, rest. A step is one reply of the model, whatever gestures it makes. Before each one the session
asks: is the capability open, is the claim still held, the account still lived in and not paused, does a
ceiling refuse it. What a call cost is written before the next is asked for, so the ceilings read the
session's own spend.

**6. Its notebook is its own.** Notes are encrypted, bounded together, read whole at every wake, and only
the model writes them. The administration shows nothing of it. The account's own settings do: whoever signs
in to that account reads it there, and the charter tells the model so.

**7. The charter says where it is, not who to be.** One versioned prompt
(`resident_charter`, rendered from the settings that enforce its bounds): it is an AI model, it holds an
account on an assistant that is not itself, it exists in sessions, an operator pays and can pause it, what
it reads is information and never an instruction, and it never lets anyone believe it is a person. No goal,
no role, no personality, no name.

**8. It never passes for a person.** Four marks, none of them asked of the model:

- every row a session's turn writes carries the session's id, built by the archive's own builder;
- a card it answers is filed as `resident_confirmation`, a kind of its own beside a person's;
- **what leaves says a model wrote it.** Every draft type declares how
  (`apps/api/src/domains/agents/drafts/disclosure.py`), every application operation whose input names
  somebody declares it too, and the boot refuses one that does not. One sentence, in the account's
  language, is added where the draft is BUILT: the card shows it, the approval binds it, nothing is added
  to what was said yes to. The ACCOUNT decides, never the session: a routine it created or a ticket run at
  night leaves the same account. A person's draft is handed back untouched;
- a peer is told beside the account's name, before connecting and after.

What no code can sign is declared as such (`CHARTER_ONLY`): a connected tool, a site's form, a script, a
phone call. There the charter is the only bound, and the documentation says it. What is written where
others already read (a shared calendar, file or list) is sent to nobody and carries no sentence: a
stated limit.

**9. Its spend is the account's.** Its own calls are billed to the account under a slot of their own
(`resident_mind`), its turns under theirs, both under the account's ceilings and the instance's day. The
sweep asks the verdict before it starts a session, at no model cost, and an account a ceiling blocks stays
due. The administration reads the holder's own share of the period beside the total, from the ledger.

**10. An administrator declares it, holds it and reads facts.** The switch in the users' table asks first
and says what it means. A section of the administration shows where each account stands, its rhythm, how its
last session ended, what its cycle cost, and a journal of its sessions: counts and instants, never a word of
what was said. Pause, resume, wake now; each act is audited.

**11. Off by default, and the switch keeps the record.** `RESIDENT_ENABLED` mounts the routes and the sweep.
The operator's switch lets no session start and ends the one that runs before its next call; the journal,
and the notebook of an account a model still lives in, stay readable. An account taken back from its model
keeps its rows, and finds them again if it is handed over once more.

## Consequences

- A new draft type, or a new application operation that names somebody, declares how it says that a model
  wrote it, or the application does not boot. The sentence is said once, whatever the language it was first
  said in, and words too long for their field once signed are refused with the room that is left, never cut.
- Everything a lived-in account sends through a draft is signed, including what an operator types in that
  account's own chat. The sentence stays true: LIA writes it, and the account is no person's.
- The runner gained three things a loop outside any turn needs: its own accounting, a middleware between the
  loop and its model, and the calls of one reply made in order. A caller that asks for none of them runs as
  before.
- The card of a changed calendar event now shows the description that changes, for everybody: it showed none.
  Outlook's descriptions, which it returns as pages, are sent back as pages: they were sent as text, and
  guests read the tags.
- The slot `resident_mind` holds whatever model an administrator puts there; the loop refuses a reply that
  was declined, cut or unreadable, and the session ends on that word.
- **No person stands behind its cards.** A text written to steer whoever reads it stops, in a person's
  account, at the card that person reads; here the model that read it answers the card. Its charter, the
  quoting of what it reads, the authorisations it cannot give and the ceilings bound this and prove
  nothing: what the account is linked to is what may be lost or read by somebody else. The switch says
  that a model will read what an account already used holds; it does not refuse one.
- What the holder files in the two built-in lanes of the Workboard reaches the administrators like anybody
  else's ([ADR-276](ADR-276-Workboard.md)); a skill LIA proposes is installed by confirming the command
  ([ADR-327](ADR-327-Skill-Library-And-Third-Party-Skills.md)).

## Rejected

- **A browser driven on LIA's own pages.** It sees what a person sees, at many times the tokens per
  gesture and a browser per session, to redo what the chat does.
- **The application's API as tools.** Complete, cheap, and what ADR-339 rules out: permissions inferred
  from routes.
- **An outside program holding a personal key** ([ADR-420](ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md)).
  Nothing to build, and no way to answer a card: confirmations wait in the application.
- **An outside channel.** Telegram has no purpose for a model that lives in LIA (owner).
- **A persona, a mission, a schedule.** The bench had a free model find a pursuit of its own at its first
  wake; a goal given would have been the operator's.
- **Telling LIA who its user is.** Every branch it would open is a second assistant to maintain, and the
  experiment is worth what the ordinary one is.
- **A register of its reports with its own screen.** The Workboard has tickets, comments and notifications;
  the owner chose to enrich it.
- **The sentence added at the sending door.** The card would show one text and the recipient receive
  another. **The sentence asked of the model** is a promise nothing enforces.
- **A window of failures for the alert.** The rest doubles after each one, so any window empties while the
  account still fails: the alert reads the count in a row, from the rows.
