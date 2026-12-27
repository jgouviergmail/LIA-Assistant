"""What a turn consumed, as the last line of an e-mail LIA sends (spec 2026-12-23, §7).

The figures are the run's cost row — the one the chat's bubble reads, restricted to the
account — written in the account's language. A figure is exact or absent: no row, or a
run in which no model was called, gives no footer.

An e-mail that leaves BEFORE its accounts are closed says so: the figures are then what
had been consumed by then, with the reason the final total may be higher (owner decision,
2026-12-23). A question reads them on the run's row, written when the question left
(:func:`footer_of_run`); a tool reads them inside its turn, on the row the run already
committed plus what its accounting still holds (:func:`footer_at_send`) — the chat's own
consolidation of a slice (``TokenSummaryDTO``); a notification its chain delivers before
it bills is handed the figures its chain holds (``proactive/notification_email``).

Which sentence states them is a closed vocabulary, chosen by whoever sends
(:class:`UsageSentence`): an answer is not a message nobody asked for, and a total is
not a figure at the sending.
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from src.core.context import current_tracker
from src.core.field_names import FIELD_COST_EUR, FIELD_TOKENS_IN, FIELD_TOKENS_OUT
from src.core.i18n_lia_mailbox import lia_mailbox_sentence, written_cost, written_count
from src.core.llm_usage import LLMUsage
from src.domains.bookmarks.answer_cost import answer_usage_of
from src.domains.chat.repository import ChatRepository
from src.domains.chat.schemas import TokenSummaryDTO
from src.infrastructure.database.session import get_db_context

__all__ = ["UsageSentence", "footer_at_send", "footer_of_run", "usage_footer"]


class UsageSentence(StrEnum):
    """How an e-mail states what was consumed: what it is, and whether the count was closed.

    Each value is a key of ``LIA_MAILBOX_SENTENCES``.
    """

    #: An answer, its turn over: the run's total.
    ANSWER = "usage_of_turn"
    #: A question, or an e-mail a tool sends: the turn was not over when it left.
    TURN_AT_SEND = "usage_at_send"
    #: A notification, the accounts of its run closed: the run's total.
    MESSAGE = "usage_of_message"
    #: A notification delivered before its run was billed: the figures held at the sending.
    MESSAGE_AT_SEND = "usage_of_message_at_send"


def usage_footer(
    usage: LLMUsage | None, *, language: str | None, sentence: UsageSentence
) -> str | None:
    """The sentence that states a consumption.

    Args:
        usage: What was consumed; None when nothing is known of it.
        language: The account's language; None for the one declared for the run.
        sentence: What the e-mail is and whether its count was closed when it left.

    Returns:
        The sentence, or None when nothing was consumed or nothing is known.
    """
    if usage is None or not (usage.tokens_in or usage.tokens_out or usage.cost_eur):
        return None
    return lia_mailbox_sentence(
        sentence.value,
        language,
        tokens_in=written_count(usage.tokens_in, language),
        tokens_out=written_count(usage.tokens_out, language),
        cost=written_cost(usage.cost_eur, language),
    )


async def footer_of_run(
    user_id: UUID, run_id: str, *, language: str, sentence: UsageSentence
) -> str | None:
    """The footer of an e-mail that belongs to a run, from the run's own cost row.

    Args:
        user_id: The account: another account's run is never read.
        run_id: The run.
        language: The account's language.
        sentence: How the figures are said: an answer's or a notification's total, or a
            question's figures while its turn waits for the answer.

    Returns:
        The footer, or None when the run left no cost row.
    """
    async with get_db_context() as db:
        rows = await ChatRepository(db).get_token_summaries_by_run_ids([run_id], user_id=user_id)
    return usage_footer(answer_usage_of(rows.get(run_id)), language=language, sentence=sentence)


async def footer_at_send(user_id: UUID, *, language: str | None = None) -> str | None:
    """The footer of an e-mail a tool sends INSIDE its turn: what the turn consumed by then.

    The part the run already committed (a turn resumed after a question has a cost row)
    plus what its accounting still holds — the figures the chat's meter would show at
    that instant, in the sentence that says the turn was not over.

    Args:
        user_id: The account: another account's row is never read.
        language: The account's language; None for the one declared for the run.

    Returns:
        The footer; None outside a tracked turn, or when nothing was consumed yet.
    """
    tracker = current_tracker.get()
    if tracker is None:
        return None
    held = TokenSummaryDTO.from_tracker(tracker).to_metadata()
    async with get_db_context() as db:
        rows = await ChatRepository(db).get_token_summaries_by_run_ids(
            [tracker.run_id], user_id=user_id
        )
    committed = answer_usage_of(rows.get(tracker.run_id)) or LLMUsage()
    consumed = LLMUsage(
        tokens_in=committed.tokens_in + int(held[FIELD_TOKENS_IN]),
        tokens_out=committed.tokens_out + int(held[FIELD_TOKENS_OUT]),
        cost_eur=committed.cost_eur + float(held[FIELD_COST_EUR]),
    )
    return usage_footer(consumed, language=language, sentence=UsageSentence.TURN_AT_SEND)
