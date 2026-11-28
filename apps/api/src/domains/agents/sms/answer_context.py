"""What an answer to a received SMS is written from (spec 2026-11-18, § 5.8, § 5.9).

The assistant's ``reply_sms_tool`` and the « Suggest a reply » assist hand the ONE writer
(``writing.draft_sms_body``) the same facts for the same message — the answered SMS, the
thread's latest messages oldest first, whom the answer addresses — so the same instruction
gets the same words on both surfaces. It is read through the SMS read gate as the assistant,
which needs the person's SMS assistant consent (ADR-357), on a session closed before any model
is reached (ADR-304).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from src.core.constants import SMS_WRITER_THREAD_MESSAGES
from src.domains.agents.sms.writing import ConversationLine
from src.domains.sms.facade import SmsFacade
from src.domains.sms.read_schemas import SmsQuery, SmsView
from src.infrastructure.database.session import get_db_context


@dataclass(frozen=True, slots=True)
class AnswerContext:
    """The answered SMS and its thread, as the writer reads them.

    Attributes:
        answered: The received SMS being answered.
        thread: The thread's latest messages, oldest first, each saying who wrote it.
    """

    answered: SmsView
    thread: tuple[ConversationLine, ...]

    @property
    def addressee(self) -> str:
        """Whom the answer addresses, as the person sees them in the archive."""
        return self.answered.display_name


async def read_answer_context(owner: UUID, message_id: UUID) -> AnswerContext:
    """Read what an answer to one SMS is written from, as the assistant.

    Args:
        owner: The account.
        message_id: The SMS answered.

    Returns:
        The answered SMS and its thread's latest messages (``SMS_WRITER_THREAD_MESSAGES``),
        oldest first.

    Raises:
        AuthorizationError: The person's SMS assistant consent is not given (or SMS is off).
        ResourceNotFoundError: Not one of the person's SMS.
    """
    async with get_db_context() as db:
        facade = SmsFacade(db)
        answered = await facade.get(owner, message_id, assistant=True, direction="conversation")
        page = await facade.list(
            owner,
            SmsQuery(sender_id=message_id, limit=SMS_WRITER_THREAD_MESSAGES),
            assistant=True,
            direction="conversation",
        )
    thread = tuple(
        ConversationLine(mine=item.direction == "out", at=item.received_at, text=item.body)
        for item in reversed(page.items)
    )
    return AnswerContext(answered=answered, thread=thread)


__all__ = ["AnswerContext", "read_answer_context"]
