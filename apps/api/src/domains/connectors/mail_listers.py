"""Every module that lists a mailbox DECLARES whether it tells where a message stands (ADR-379).

A message read alone cannot say whether it was answered: the reply is another message
of the same conversation. Until 2026-11-11 every surface listed mail on its own — the
chat tool, the heartbeat, the briefing, the relationship views, the Tools — and none
asked the mailbox what happened next, so the assistant offered to answer mail the
person had already answered. Found one surface at a time, the next one forgets again.

So the family is a DECLARATION over a COMPLETE list (the ``direct_client_callers``
doctrine). The guard (``tests/unit/domains/connectors/test_mail_listers_guard.py``)
walks every module outside the client layer that lists a mailbox (``search_emails``, or a
search of ``readable_mail``, which lists for its caller) and refuses one that
declares nothing here, one declared that no longer lists, and one whose declaration is not
what it does: each standing names the part of the door (``mail_reply_states``) the module
goes through, and no other.

- ``SITUATED`` — what the module lists is judged by a model or shown to the person as
  mail to deal with: each message carries its reply state, read from its conversation.
- ``MARKED`` — the module tells what the mailbox ITSELF marks of each message, read
  with the message, and nothing a conversation read would add: an answer that left no
  mark is not seen. The reason no conversation is read is written beside the entry.
- ``NOT_SITUATED`` — the module tells no reply state: one would say nothing useful
  there. The reason is written beside the entry, and it is a reason one can check.

Every lister also says how it tells which messages the PERSON wrote (ADR-412): a mailbox
holds both sides, and a model reading « From: X » guessed that X wrote to the person —
on 2026-12-08 a proactive discussion told the owner a friend had sent them what THEY had
sent. ``ANNOTATED`` — each message goes through ``mail_authorship.attach_mail_authorship``;
``OWN_PROJECTION`` — a projection of its own names the person's role, the reason says
which; ``SENT_ONLY`` / ``BY_QUERY`` — its query decides the side and says it;
``SHOWN`` — no model reads it.

Every lister also says what it does with LIA's own SMS command e-mails (spec 2026-11-18,
§ 5.5): ``DROPPED`` — they never reach what it tells (their subject is the sending code; a
model, a writing style or a journal must not read them), by the one predicate of
``shared/sms_command_mail`` or the rule below, which asks it too; ``SHOWN`` — the person's
own mail client shows the mailbox as it is, and no model reads it (the reason written
beside).

Every lister also says what it does with what LIA exchanged with the person by e-mail
(spec 2026-12-23, § 10): the e-mails LIA sends from its own mailbox land in the mailbox it
reads for them, and what the person wrote to that mailbox sits in their Sent folder.
``DROPPED`` — none reaches what the module tells, by the one rule of
``shared/lia_own_mail`` (which sets the SMS command e-mails aside too): LIA never notifies
its own notification, nor judges its own answer as mail to deal with; ``SHOWN`` — a view of
the person's own, which no model reads, shows the mailbox as it is (the reason written
beside). Nothing names a message « from LIA »: its sender is a header nothing there proves.

``BY_QUERY``, for both — the query leaves them out and the module reads ids alone, never a
message (the reason written beside): nothing of one could reach what it tells.

A lister that sets mail aside asks ``connectors/readable_mail`` for the number it wants, and
never filters a page it listed itself: LIA's e-mails, the latest to arrive, took the place of
the person's own (2026-12-25: « my last 3 e-mails » answered one). Nor does a view that turns
the pages, over minutes, hand a client the token of an earlier one: it may count places, and
what left the list since hides as many messages (``search_shown_mail``). A module that pages
the mailbox itself all the same says why (``own_pages``), and how nothing is lost there.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final


class Standing(str, Enum):
    """Whether a lister tells where each message stands in its conversation."""

    SITUATED = "situated"
    MARKED = "marked"
    NOT_SITUATED = "not_situated"


class Authorship(str, Enum):
    """How a lister tells which messages the person wrote (ADR-412)."""

    ANNOTATED = "annotated"
    OWN_PROJECTION = "own_projection"
    SENT_ONLY = "sent_only"
    BY_QUERY = "by_query"
    SHOWN = "shown"


class CommandMail(str, Enum):
    """What a lister does with LIA's SMS command e-mails."""

    DROPPED = "dropped"
    SHOWN = "shown"
    BY_QUERY = "by_query"


class OwnMail(str, Enum):
    """What a lister does with what LIA exchanged with the person by e-mail."""

    DROPPED = "dropped"
    SHOWN = "shown"
    BY_QUERY = "by_query"


@dataclass(frozen=True, slots=True)
class MailLister:
    """What one module that lists a mailbox does about reply states, and why."""

    standing: Standing
    reason: str
    command_mail: CommandMail = CommandMail.DROPPED
    command_mail_reason: str = ""
    authorship: Authorship = Authorship.ANNOTATED
    authorship_reason: str = ""
    own_mail: OwnMail = OwnMail.DROPPED
    own_mail_reason: str = ""
    #: Why a lister that sets mail aside pages the mailbox itself, rather than through
    #: ``readable_mail``; empty for every lister that goes through it, or sets nothing aside.
    own_pages: str = ""


#: Module path under ``src/`` → its declaration. Every lister outside the client
#: layer, and nothing else: the guard refuses an omission AND a stale entry.
MAIL_LISTERS: Final[dict[str, MailLister]] = {
    "domains/agents/tools/emails_tools.py": MailLister(
        Standing.SITUATED,
        "the chat's mail tool, by search and by ids, in both execution modes: what a model "
        "reads and what the card draws both say whether the person answered",
    ),
    "domains/briefing/fetchers.py": MailLister(
        Standing.SITUATED,
        "the unread mail of the Today briefing: the card marks a mail already answered, the "
        "greeting, the synthesis and the radio's journal read the same state",
    ),
    "domains/briefing/awaited_mail.py": MailLister(
        Standing.NOT_SITUATED,
        "a routine's mail condition, which matches subjects and senders: a watch is told "
        "that a mail ARRIVED, and whether it was answered since changes nothing to that",
        authorship=Authorship.BY_QUERY,
        authorship_reason="it searches the inbox, then what the person received wherever it "
        "is filed (received_by), and tells the subjects alone, as mail that arrived",
    ),
    "domains/connectors/discussion_sources.py": MailLister(
        Standing.MARKED,
        "a proactive discussion's evidence is versioned by its content, and every proof is "
        "read again at its version before any use (ADR-358): what it tells must come WITH "
        "the message, the same at every read — the mailbox's own mark, part of the fact. "
        "One conversation read per listed message does not fit the physical-call allowance "
        "of a read (DISCUSSION_READ_CALL_LIMIT) on a mailbox that reads one thread per call, "
        "and read fail-open it would move a version between two reads and stop the run as a "
        "changed fact. Gmail keeps no mark: its search covers sent mail, so the person's "
        "reply is itself evidence in the window",
        own_pages="a read may make DISCUSSION_READ_CALL_LIMIT physical calls, which hold one "
        "listing and one read per hit, never a second page: a page LIA's e-mails emptied is "
        "said cut (truncated) and hands its cursor, which the research may follow",
    ),
    "domains/mail_analysis/inbox.py": MailLister(
        Standing.SITUATED,
        "the inbox analysis lists the inbox's ids to keep its rows, then reads each new mail's "
        "reply state through the door: a mail the person answered is never sent to a model, "
        "and LIA's own command e-mails are set aside wordless before anything reads them",
        authorship=Authorship.OWN_PROJECTION,
        authorship_reason="the analysis names the reader's role in each mail it sends a model "
        "(mail_analysis/sender.identify: a sender of the mailbox's own address is the reader; "
        "rules.addressing: recipient, copy, how many others), never an address",
        own_pages="it lists every id of the inbox to keep one row per message, LIA's own among "
        "them, wordless: what one read leaves (more_to_read) the next one takes up, so nothing "
        "set aside takes the place of a mail",
    ),
    "domains/heartbeat/mail_context.py": MailLister(
        Standing.SITUATED,
        "the unread mail a heartbeat tick or wake is told: mail the person already answered "
        "is left out before the cap, and an answer drafted but never sent is said on its line",
    ),
    "domains/agents/emails/writing_style.py": MailLister(
        Standing.NOT_SITUATED,
        "reads the person's own SENT e-mails to learn how they write (ADR-383): only their "
        "words are read, nothing is listed or answered, and a reply state says nothing of a voice",
        authorship=Authorship.SENT_ONLY,
        authorship_reason="its one query is the Sent folder (in:sent): every message it reads is "
        "one the person wrote, and its prompt learns their voice from exactly that",
    ),
    "domains/radio/readers/sent_mail.py": MailLister(
        Standing.NOT_SITUATED,
        "the journal's « done » part tells what the listener SENT today: the sending is the "
        "fact told, whether an answer came since is not, and nothing there is mail to answer",
        authorship=Authorship.SENT_ONLY,
        authorship_reason="it reads the Sent folder alone and tells each item as something the "
        "listener sent today: the side is the very fact the journal states",
    ),
    "domains/relations/overview/fallback.py": MailLister(
        Standing.SITUATED,
        "the mail found by NAME for a person with no address, read by the overview's model: "
        "one already answered is never told as awaiting an answer",
    ),
    "domains/relations/providers/emails.py": MailLister(
        Standing.SITUATED,
        "the mail exchanged with one person, for their 360° view, their overview and their "
        "debrief: a mail of theirs the owner answered, a mail sent that got a reply",
        authorship=Authorship.BY_QUERY,
        authorship_reason="each search finds one direction (from:{address} received, in:sent "
        "to:/cc: sent) and every row carries the direction its search found (ExchangedEmail)",
    ),
    "domains/tool_assists/contact_card.py": MailLister(
        Standing.NOT_SITUATED,
        "reads a contact's latest messages for what their signature says (a number, an "
        "organisation) to complete the card: no message is told there as mail to deal with",
        authorship=Authorship.BY_QUERY,
        authorship_reason="it searches from:{the contact's address} alone, so every signature it "
        "reads is the contact's, never the person's own",
    ),
    "domains/workbench/contacts_history.py": MailLister(
        Standing.SITUATED,
        "the latest mail exchanged with a contact, in the Tools: each row shown marks an "
        "answer given or a reply received",
        authorship=Authorship.BY_QUERY,
        authorship_reason="it runs the relations' directional searches and shows received and "
        "sent apart, each row under the direction its search found",
        own_mail=OwnMail.SHOWN,
        own_mail_reason="the person looks at what their mailbox holds with one address, and no "
        "model reads it: a contact filed for LIA's mailbox shows what was exchanged with it",
    ),
    "domains/workbench/mail_reading.py": MailLister(
        Standing.SITUATED,
        "the mailbox as the person lists it in the Tools: a page of the listing is one search, "
        "and the marks of the rows shown are read apart (read_reply_marks), so it never waits",
        CommandMail.SHOWN,
        "the person's own mail client shows the mailbox as it is (ADR-369) and no model reads "
        "the listing; the Tools' assists refuse a command e-mail when asked about one",
        authorship=Authorship.SHOWN,
        authorship_reason="the person's own mail client shows the mailbox as it is and no model "
        "reads the listing; an assist reading one mail annotates it itself (tool_assists/mail.py)",
        own_mail=OwnMail.SHOWN,
        own_mail_reason="the person's own mail client shows the mailbox as it is, LIA's e-mails "
        "under the sender each one states, and no model reads the listing",
    ),
    # LIA's OWN mailbox (spec 2026-12-23), never the person's: the sweep's fallback when
    # the mailbox no longer keeps its history position.
    "domains/lia_mailbox/mailbox.py": MailLister(
        Standing.NOT_SITUATED,
        "lists the ids that arrived in LIA's own mailbox since its sweep last read it: each "
        "is then judged by who wrote it, and an e-mail of the person's is answered by its own "
        "turn — a reply state says nothing there",
        CommandMail.SHOWN,
        "LIA's own mailbox is not the person's: their SMS command e-mails never reach it, and "
        "the listing reads ids alone, which no model reads",
        authorship=Authorship.OWN_PROJECTION,
        authorship_reason="who wrote each arrival is what its sweep decides, from the verdict "
        "Google wrote in the message's leading block (lia_mailbox.authorship.judge_author)",
        own_mail=OwnMail.SHOWN,
        own_mail_reason="this IS LIA's own mailbox: what arrives there is what its sweep exists "
        "to read, and each arrival is judged by who wrote it before any turn",
    ),
    "infrastructure/scheduler/heartbeat_wake_sweep.py": MailLister(
        Standing.NOT_SITUATED,
        "asks the inbox of an account a model lives in whether one mail arrived since it last "
        "woke: one id comes back, and no message is read, shown or told as mail to deal with",
        CommandMail.BY_QUERY,
        "the query leaves out whatever the account's own address sent, a command e-mail included",
        authorship=Authorship.BY_QUERY,
        authorship_reason="the query leaves out the account's own address and LIA's: whatever it "
        "finds, somebody else wrote it to the account",
        own_mail=OwnMail.BY_QUERY,
        own_mail_reason="the query leaves out every address LIA writes to the account from, so "
        "an answer or a notice of LIA's wakes nobody",
    ),
}

__all__ = ["MAIL_LISTERS", "Authorship", "CommandMail", "MailLister", "OwnMail", "Standing"]
