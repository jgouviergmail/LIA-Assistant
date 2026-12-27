"""How each draft of a lived-in account says that a model wrote it (spec 2026-12-22).

An account may be lived in by a model: it writes to people through the same drafts as
anybody, and nobody it writes to may take it for a person. Every draft type declares how
what leaves says so, or why nothing needs saying, and the boot refuses one that does not
(``drafts/disclosure_check.py``). The key is the draft type and not the act: a peer message,
a file's sharing or an invitation's answer reach people and are no dispensable act.

The sentence (``authority/disclosure.py``) is added where the draft is BUILT
(:func:`disclosed`, called by the one factory every draft comes from): the card shows it,
the approval binds it, and nothing is added to what somebody said yes to. A person's draft is
handed back as it is, the same object.

An application draft is one type for every operation: its operation decides, and signs its
own words where it is prepared (``application/outward_words.py``). An operation nobody
declared addresses nobody — a claim the boot holds against the operations themselves: one
whose input names somebody and that declares nothing is refused.

What no code can sign is said to be so (``CHARTER_ONLY``): a call of a connected tool, a
site's form, a script, a phone call spoken by a voice agent. There the only bound is what
the model is told of its limits, and the documentation says it rather than promise more.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final

from src.domains.agents.api.resident_scope import a_model_speaks
from src.domains.agents.authority.disclosure import with_disclosure, without_disclosure
from src.domains.agents.drafts.models import DraftType


class Disclosure(StrEnum):
    """How what a draft sends says a model holds the account."""

    #: A sentence is added to the text that leaves, where the draft is built.
    SENTENCE = "sentence"
    #: Nothing is sent: the act stays in the account's own space. Whoever that space is
    #: already shared with reads it there, with no sentence (a limit the documentation says).
    OWN_SPACE = "own_space"
    #: Somebody is reached, by no word of the account's holder.
    NO_WORDS = "no_words"
    #: The application draft: its operation decides (:data:`OPERATION_DISCLOSURES`).
    BY_OPERATION = "by_operation"
    #: Somebody may be reached and no code can add a sentence: the model's charter is the
    #: only bound.
    CHARTER_ONLY = "charter_only"


_RECORD: Final = "A record kept in the account's own space, sent to nobody."
_DELETION: Final = "It takes something of the account's own away and says nothing to anyone."
_DOCUMENT: Final = "It writes in a file and sends nothing; sharing a file is another draft."

#: Every draft type, how it says a model holds the account, and why. Asserted at boot.
DRAFT_DISCLOSURES: Mapping[DraftType, tuple[Disclosure, str]] = MappingProxyType(
    {
        DraftType.EMAIL: (Disclosure.SENTENCE, "A mail its recipients read."),
        DraftType.EMAIL_REPLY: (Disclosure.SENTENCE, "A mail its recipients read."),
        DraftType.EMAIL_FORWARD: (Disclosure.SENTENCE, "A mail its recipients read."),
        DraftType.MAILBOX_DRAFT_SEND: (Disclosure.SENTENCE, "A mail its recipients read."),
        DraftType.SMS: (Disclosure.SENTENCE, "A message its recipients read."),
        DraftType.VACATION_RESPONDER: (
            Disclosure.SENTENCE,
            "A mail answered to whoever writes while it is on.",
        ),
        DraftType.PEER_MESSAGE: (
            Disclosure.SENTENCE,
            "Words relayed to another account's holder.",
        ),
        DraftType.EVENT: (
            Disclosure.SENTENCE,
            "Its guests read the invitation; with none, it stays in the account's calendar.",
        ),
        DraftType.EVENT_UPDATE: (
            Disclosure.SENTENCE,
            "Its guests read the change; with none, it stays in the account's calendar.",
        ),
        DraftType.EVENT_ANSWER: (Disclosure.SENTENCE, "Its organiser reads the answer."),
        DraftType.FILE_SHARE: (Disclosure.SENTENCE, "Whoever it is shared with is told by mail."),
        DraftType.EVENT_DELETE: (
            Disclosure.NO_WORDS,
            "Its guests are told it is cancelled by their calendar, in no words of the account.",
        ),
        DraftType.DEVOPS_TASK: (
            Disclosure.NO_WORDS,
            "Commands on a host, for an administrator, which a lived-in account never is.",
        ),
        DraftType.BROWSER_TAKEOVER: (
            Disclosure.NO_WORDS,
            "A person's own hands on a page: a model has none, and LIA writes nothing there.",
        ),
        DraftType.BROWSER_SIGN_IN: (
            Disclosure.NO_WORDS,
            "A site receives a kept login and no sentence.",
        ),
        DraftType.APPLICATION_ACTION: (Disclosure.BY_OPERATION, "Its operation decides."),
        DraftType.TOOL_CALL: (
            Disclosure.CHARTER_ONLY,
            "A connected tool may reach anybody, in a shape its server alone knows.",
        ),
        DraftType.BROWSER_COMMITMENT: (
            Disclosure.CHARTER_ONLY,
            "A site's form takes the fields it has, and no field is ours to add.",
        ),
        DraftType.SANDBOX_EGRESS: (
            Disclosure.CHARTER_ONLY,
            "A script sends what it was written to send to the hosts it is allowed.",
        ),
        DraftType.PHONE_CALL: (
            Disclosure.CHARTER_ONLY,
            "The call is spoken by LIA's voice agent, whose sentences no code writes.",
        ),
        DraftType.CONTACT: (Disclosure.OWN_SPACE, _RECORD),
        DraftType.CONTACT_UPDATE: (Disclosure.OWN_SPACE, _RECORD),
        DraftType.TASK: (Disclosure.OWN_SPACE, _RECORD),
        DraftType.TASK_UPDATE: (Disclosure.OWN_SPACE, _RECORD),
        DraftType.EMAIL_FILTER: (Disclosure.OWN_SPACE, "It sorts the mail the account receives."),
        DraftType.SCHEDULED_ACTION: (
            Disclosure.OWN_SPACE,
            "What the routine later sends is a draft of its own run.",
        ),
        DraftType.SPREADSHEET_WRITE: (Disclosure.OWN_SPACE, _DOCUMENT),
        DraftType.DOCUMENT_APPEND: (Disclosure.OWN_SPACE, _DOCUMENT),
        DraftType.DOCUMENT_REPLACE: (Disclosure.OWN_SPACE, _DOCUMENT),
        DraftType.EMAIL_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.CONTACT_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.TASK_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.FILE_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.LABEL_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.REMINDER_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.EMAIL_FILTER_DELETE: (Disclosure.OWN_SPACE, _DELETION),
        DraftType.TICKET_DELETE: (Disclosure.OWN_SPACE, _DELETION),
    }
)

#: The application operations whose input names somebody, and how each says it. Any other
#: stays in the account's own space (:func:`undeclared_outward_operations` holds the list).
OPERATION_DISCLOSURES: Mapping[str, Disclosure] = MappingProxyType(
    {
        # A file, or an answer, sent by mail under the holder's words.
        "email_share.send": Disclosure.SENTENCE,
        # A connection asked for, with a note the other account's holder reads.
        "peer_connection.request": Disclosure.SENTENCE,
        # An image put in a peer's gallery, with a comment.
        "peer_image.share": Disclosure.SENTENCE,
        # A ticket a peer may hold: they read its text and its comments.
        "workboard_ticket.create": Disclosure.SENTENCE,
        "workboard_ticket.update": Disclosure.SENTENCE,
        "workboard_ticket.comment": Disclosure.SENTENCE,
        # Yes or no, a level, a refusal: no word of the holder's goes with them.
        "peer_connection.respond": Disclosure.NO_WORDS,
        "peer_connection.remove": Disclosure.NO_WORDS,
        "peer_block.update": Disclosure.NO_WORDS,
        "peer_share.update": Disclosure.NO_WORDS,
        # The meeting's report, mailed to the account's own verified address.
        "meeting_report.email": Disclosure.OWN_SPACE,
    }
)

#: Where a draft that carries the sentence holds the words its recipients read. A peer
#: message has none here: it is relayed, and its relay signs the words it delivers.
WORDS_FIELDS: Mapping[DraftType, str] = MappingProxyType(
    {
        DraftType.EMAIL: "body",
        DraftType.EMAIL_REPLY: "body",
        DraftType.EMAIL_FORWARD: "body",
        DraftType.MAILBOX_DRAFT_SEND: "body",
        DraftType.SMS: "body",
        DraftType.VACATION_RESPONDER: "body",
        DraftType.EVENT: "description",
        DraftType.EVENT_UPDATE: "description",
        # An answer and a sharing carry no words of a person's: theirs is the sentence alone.
        DraftType.EVENT_ANSWER: "comment",
        DraftType.FILE_SHARE: "message",
    }
)


def _reaches_guests(content: Mapping[str, Any]) -> bool:
    """Whether an event has guests: those the draft names, or those it already had."""
    if content.get("attendees"):
        return True
    current = content.get("current_event")
    return isinstance(current, Mapping) and bool(current.get("attendees"))


def _stays_home(kind: DraftType, content: Mapping[str, Any]) -> bool:
    """Whether a draft that may reach somebody reaches nobody, as this one stands."""
    if kind in (DraftType.EVENT, DraftType.EVENT_UPDATE):
        return not _reaches_guests(content)
    # Turning the automatic answer off answers nobody.
    return kind is DraftType.VACATION_RESPONDER and content.get("enable") is False


def disclosure_for(draft_type: str, content: Mapping[str, Any]) -> Disclosure:
    """How what one draft sends says a model holds the account.

    Args:
        draft_type: The draft's type, as the card carries it.
        content: What the card shows.

    Returns:
        The declaration of its type — of its operation for an application draft, and the
        account's own space for an event nobody is invited to or an automatic answer turned
        off.
    """
    kind = DraftType(draft_type)
    declared, _reason = DRAFT_DISCLOSURES[kind]
    if declared is Disclosure.BY_OPERATION:
        operation = str(content.get("operation_id") or "")
        return OPERATION_DISCLOSURES.get(operation, Disclosure.OWN_SPACE)
    return Disclosure.OWN_SPACE if _stays_home(kind, content) else declared


def _words_that_leave(kind: DraftType, field: str, content: Mapping[str, Any]) -> str | None:
    """The words a draft sends — of an event nobody rewrote, those it already holds.

    An update replaces the event's description whole: signed on nothing, it would erase
    what the event says.
    """
    words = content.get(field)
    if words is None and kind is DraftType.EVENT_UPDATE:
        current = content.get("current_event")
        words = current.get(field) if isinstance(current, Mapping) else None
    return words


def disclosed(
    draft_type: str, content: dict[str, Any], language: str, *, held: bool = False
) -> dict[str, Any]:
    """What a draft holds once it says, where it must, that a model wrote it.

    Args:
        draft_type: The draft's type.
        content: What the draft holds.
        language: The account's language.
        held: True for a draft a model wrote whatever this turn says of the account: an edit
            of a card that was signed stays signed.

    Returns:
        The same object when a person holds the account or nobody is reached by its words;
        otherwise a new one whose words say it, once.
    """
    if not (held or a_model_speaks()):
        return content
    kind = DraftType(draft_type)
    field = WORDS_FIELDS.get(kind)
    if field is None or disclosure_for(draft_type, content) is not Disclosure.SENTENCE:
        return content
    words = _words_that_leave(kind, field, content)
    signed = with_disclosure(words, language, html=bool(content.get("is_html")))
    return {**content, field: signed}


def undisclosed(draft_type: str, content: dict[str, Any]) -> dict[str, Any]:
    """What a draft holds without the sentence: what a model that rewrites it is shown.

    Args:
        draft_type: The draft's type.
        content: What the draft holds.

    Returns:
        The same object when it says nothing of a model; otherwise a new one whose words are
        alone — None where the sentence stood alone.
    """
    field = WORDS_FIELDS.get(DraftType(draft_type))
    words = content.get(field) if field is not None else None
    if field is None or not isinstance(words, str):
        return content
    bare = without_disclosure(words)
    return content if bare == words else {**content, field: bare or None}
