"""The cards of the connection operations: invitations, answers, shares, removals, blocks (ADR-410).

A connection is named by the person and the hint of their address. What is
shared is said in the connections screen's own words (« Calendrier —
disponibilités »); what no row shows is said: an invitation that crosses theirs,
what stops when a connection goes, what a block hides, a copy an image leaves.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.engine import choice_words, enumerated
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_any,
    said_when_false,
    said_when_it_is,
    said_when_set,
)
from src.domains.agents.display.icons import Icons

__all__ = ["PEER_VIEWS", "share_level_words", "shares_words"]

_FAMILY: Final = "peer"

_REQUEST: Final = "peer_request"
_RESPONSE: Final = "peer_response"
_SHARE: Final = "peer_share"
_REMOVAL: Final = "peer_removal"
_BLOCK: Final = "peer_block"
_IMAGE: Final = "peer_image"

_SAID_BELOW: Final = "said by the sentences below"
#: A share level nobody chose: the screen's « Non partagé ».
_NOT_SHARED: Final = "none"

_TICKETS_RETURN: Final = "card.note.shared_tickets_return"


def shares_words(value: object, context: CardContext) -> str:
    """What one side shares, as the screen's badges (« Calendrier — disponibilités »)."""
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError("Shares that are not a list of shares")
    return enumerated(
        (
            choice_words("peers.share", f"{share.get('domain')}_{share.get('level')}", context)
            for share in value
        ),
        context,
    )


def share_level_words(value: object, context: CardContext) -> str:
    """A share's level in the words its domain's selector offers (« Non partagé » when none)."""
    if not isinstance(value, Mapping) or value.get("domain") not in ("calendar", "task"):
        raise ValueError("A share of no known domain")
    level = value.get("level")
    return choice_words(f"peers.{value['domain']}_level", level or _NOT_SHARED, context)


def _person(root: str, show: Show = Show.ALWAYS) -> tuple[Fact, ...]:
    """Who a connection is with: their name, and the hint of their address."""
    return (
        Fact(f"{root}.display_name", "card.label.person", show=show, icon=Icons.PERSON),
        Fact(f"{root}.email_hint", "card.label.email", show=show, icon=Icons.EMAIL),
    )


PEER_VIEWS: Final[Mapping[str, View]] = {
    "peer_connection.request": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(*_person(_REQUEST), Fact(f"{_REQUEST}.note", "card.label.note", Kind.BLOCK)),
        hidden={
            f"{_REQUEST}.status": "the invitation itself — or one crossing theirs, said below",
        },
        consequences=(
            Consequence(
                "card.note.crossed_invitation",
                f"{_REQUEST}.status",
                said_when_it_is("accepted"),
                changed_only=True,
            ),
            Consequence("card.note.request_already_pending", f"{_REQUEST}.no_op"),
        ),
    ),
    "peer_connection.respond": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            *_person(_RESPONSE),
            Fact(f"{_RESPONSE}.note", "card.label.their_note", Kind.BLOCK),
            Fact(f"{_RESPONSE}.status", "card.label.answer", Kind.CHOICE, choices="peers.response"),
        ),
        consequences=(
            Consequence(
                "card.note.accept_shares_nothing",
                f"{_RESPONSE}.status",
                said_when_it_is("accepted"),
            ),
        ),
    ),
    "peer_share.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_person(_SHARE),
            Fact(
                f"{_SHARE}.domain",
                "card.label.shared_domain",
                Kind.CHOICE,
                Show.ALWAYS,
                choices="peers.domain",
            ),
            Fact(
                _SHARE,
                "card.label.share_level",
                Kind.OWN,
                Show.CHANGED,
                words=share_level_words,
                reads=("level",),
            ),
        ),
        consequences=(Consequence("card.note.share_read_later", f"{_SHARE}.level", said_when_set),),
    ),
    "peer_connection.remove": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=(
            *_person(_REMOVAL),
            Fact(f"{_REMOVAL}.my_shares", "card.label.my_shares", Kind.OWN, words=shares_words),
            Fact(
                f"{_REMOVAL}.their_shares",
                "card.label.their_shares",
                Kind.OWN,
                words=shares_words,
            ),
        ),
        consequences=(
            Consequence("card.note.shares_stop_both_ways", f"{_REMOVAL}.my_shares", said_when_any),
            Consequence(
                "card.note.shares_stop_both_ways", f"{_REMOVAL}.their_shares", said_when_any
            ),
            # The return is attempted at every removal: the envelope cannot know
            # whether a ticket is shared.
            Consequence(_TICKETS_RETURN),
            Consequence("card.note.both_told"),
        ),
    ),
    "peer_block.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(*_person(_BLOCK), Fact(f"{_BLOCK}.blocked", "card.label.blocked", show=Show.ALWAYS)),
        hidden={
            f"{_BLOCK}.connection_status": _SAID_BELOW,
            f"{_BLOCK}.my_shares": _SAID_BELOW,
            f"{_BLOCK}.their_shares": _SAID_BELOW,
            f"{_BLOCK}.shared_work_release": _SAID_BELOW,
        },
        consequences=(
            Consequence("card.note.block_unseen", f"{_BLOCK}.blocked", changed_only=True),
            Consequence(
                "card.note.connection_and_shares_stop",
                f"{_BLOCK}.connection_status",
                said_when_it_is("removed"),
                changed_only=True,
            ),
            Consequence(
                _TICKETS_RETURN,
                f"{_BLOCK}.shared_work_release",
                said_when_it_is("source_attempted"),
                changed_only=True,
            ),
            Consequence(
                "card.note.unblock_restores_nothing",
                f"{_BLOCK}.blocked",
                said_when_false,
                changed_only=True,
            ),
        ),
    ),
    "peer_image.share": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            *_person(_IMAGE),
            Fact(f"{_IMAGE}.title", "card.label.image", icon=Icons.IMAGE),
            Fact(f"{_IMAGE}.comment", "card.label.comment", Kind.BLOCK),
        ),
        hidden={
            f"{_IMAGE}.copy_to_recipient_gallery": _SAID_BELOW,
            f"{_IMAGE}.notification": "a notice after the copy, whose failure never undoes it",
        },
        consequences=(
            Consequence("card.note.image_copied_to_gallery", f"{_IMAGE}.copy_to_recipient_gallery"),
        ),
    ),
}
