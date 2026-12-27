"""The words an application operation carries to somebody say a model wrote them (spec 2026-12-22).

Some operations hand words to another account's holder, or to whoever a mail is sent to
(``OPERATION_DISCLOSURES``, ``drafts/disclosure.py``). Each signs them where its proposal is
PREPARED: the card shows the sentence, the approval binds it, and nothing is added to what
somebody said yes to. An edited proposal is prepared again, and words already signed come back
as they are.
"""

from __future__ import annotations

from src.core.i18n import resolve_language
from src.domains.agents.api.resident_scope import a_model_speaks
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.authority.disclosure import room_for_words, with_disclosure


class OutwardWordsTooLong(CommandRejected):
    """The words leave no room for the sentence: the model reads how many characters it has."""

    def __init__(self, room: int) -> None:
        """Name the refusal.

        Args:
            room: How many characters the words themselves may have.
        """
        super().__init__("CONSTRAINT_VIOLATION")
        self.model_message = (
            f"The text sent with it is too long: at most {room} characters, because a sentence "
            "saying that an artificial intelligence wrote it is added. Shorten it."
        )


def outward_words[Words: (str, str | None)](text: Words, limit: int) -> Words:
    """What somebody will read of an operation's words, signed when a model holds the account.

    Args:
        text: The words; None when the operation is asked for without any.
        limit: How many characters the field they are sent in may have.

    Returns:
        A person's words as they are. A model's, followed once by the sentence in the
        account's language — alone when there are none.

    Raises:
        OutwardWordsTooLong: The signed text does not fit; nothing is shortened in its place.
    """
    if not a_model_speaks():
        return text
    language = resolve_language()
    signed = with_disclosure(text, language)
    if len(signed) > limit:
        raise OutwardWordsTooLong(room_for_words(limit, language))
    return signed
