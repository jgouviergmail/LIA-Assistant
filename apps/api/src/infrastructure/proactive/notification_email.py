"""A notification, sent as an e-mail from LIA's own mailbox (spec 2026-12-23).

The fourth channel of the notification grid (ADR-406), and ONE door for every delivery
chain that reaches it: the notification's words leave as an e-mail a mail client renders
— read as every surface that draws no card reads them (``answer_markdown``): the cards
stay in the app —, under its title, with what its run cost when it belongs to one. A
chain adds one line (:func:`email_if_switched`); a notification with no title of its own
is named by its first words (:func:`subject_from`).

What the run cost is read on the run's own cost row, the chat bubble's figures — when the
row is written. A proactive notification is DELIVERED before its run is billed (the
runner stamps the figures on the message it archives, then dispatches, then bills): read
at that instant the row is not there, and the e-mail would state no cost at all. Its
chain hands the figures its message states (:func:`usage_stamped_on`), and the e-mail
says they are the figures at the sending, the final total being the app's.

Who receives it is not this door's to say: the mailbox's one send door reads the
account's verified address itself (``lia_mailbox.sending.send_to_owner``), claims the send
before it leaves and settles it from its result, under the account's daily ceiling.

A channel never costs a notification its other channels: this door does not raise. An
e-mail that did not leave — refused, lost, or broken on the way — is said (``False``) and
logged by its code, and whoever called goes on.

Lives here, beside the chains, and not in ``lia_mailbox``: it reads the agents' door of
card-less surfaces, which that domain must not import.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Final
from uuid import UUID

import structlog

from src.core.constants import ASSISTANT_NAME, LIA_MAILBOX_NOTIFICATION_SUBJECT_MAX_CHARS
from src.core.field_names import FIELD_COST_EUR, FIELD_TOKENS_IN, FIELD_TOKENS_OUT
from src.core.llm_usage import LLMUsage
from src.domains.agents.display.answer_text import answer_markdown, answer_plain_text
from src.domains.channels.message_words import quote_cut
from src.domains.lia_mailbox.models import SentKind
from src.domains.lia_mailbox.sending import SentMail, send_to_owner
from src.domains.lia_mailbox.usage_footer import UsageSentence, footer_of_run, usage_footer
from src.infrastructure.proactive.channel_decisions import NotificationChannels

__all__ = [
    "deliver_notification_email",
    "email_if_switched",
    "subject_from",
    "usage_stamped_on",
]

logger = structlog.get_logger(__name__)

#: The figures a proactive message states of its own production (``runner._stamp_cost_metadata``).
_STAMPED: Final = (FIELD_TOKENS_IN, FIELD_TOKENS_OUT, FIELD_COST_EUR)


def _count(value: object) -> int | None:
    """A stamped token count: a whole number that is no flag; None for anything else."""
    if value is None:
        return 0
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _cost(value: object) -> float | None:
    """A stamped cost: a finite amount that is no flag; None for anything else."""
    if value is None:
        return 0.0
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    cost = float(value)
    return cost if math.isfinite(cost) and cost >= 0 else None


def usage_stamped_on(metadata: Mapping[str, object]) -> LLMUsage | None:
    """What producing a notification consumed, as the message it archives states it.

    Args:
        metadata: The metadata of the notification's archived message.

    Returns:
        The figures it states; None when it states none, or one that cannot be read — a
        figure is exact or absent, and the run's own row is then read instead.
    """
    if all(metadata.get(name) is None for name in _STAMPED):
        return None
    tokens_in = _count(metadata.get(FIELD_TOKENS_IN))
    tokens_out = _count(metadata.get(FIELD_TOKENS_OUT))
    cost = _cost(metadata.get(FIELD_COST_EUR))
    if tokens_in is None or tokens_out is None or cost is None:
        return None
    return LLMUsage(tokens_in=tokens_in, tokens_out=tokens_out, cost_eur=cost)


def subject_from(body: str) -> str:
    """A subject for a notification that has no title of its own: its first words.

    Args:
        body: What the notification says, as the chat shows it.

    Returns:
        Its words on one line, with no mark and none of its cards, cut where a mail
        client stops showing a subject; the assistant's name when it says nothing.
    """
    # Read as a device that renders nothing reads it, then put on one line.
    words = " ".join(answer_plain_text(body).split())
    if not words:
        return ASSISTANT_NAME
    return quote_cut(words, LIA_MAILBOX_NOTIFICATION_SUBJECT_MAX_CHARS)


async def email_if_switched(
    channels: NotificationChannels,
    user_id: UUID,
    *,
    title: str,
    body: str,
    run_id: str | None,
    language: str,
) -> bool:
    """Send a notification by e-mail when the person switched its event to it.

    The one line a delivery chain adds for the fourth channel: the decision it already
    holds says whether the e-mail leaves.

    Args:
        channels: The channels the chain decided for this notification.
        user_id: The account notified.
        title: The notification's title: the e-mail's subject.
        body: What it says, as the chat shows it.
        run_id: The run it belongs to, when it has one.
        language: The account's language.

    Returns:
        True when the e-mail left; False when the channel is off, or it did not leave.
    """
    if not channels.email_allowed:
        return False
    return await deliver_notification_email(
        user_id, title=title, body=body, run_id=run_id, language=language
    )


async def _cost_line(
    user_id: UUID, run_id: str | None, usage_at_send: LLMUsage | None, language: str
) -> str | None:
    """The e-mail's last line: what its run cost, or the figures held when it leaves."""
    if usage_at_send is not None:
        # Delivered before its run is billed: the row is not there to read.
        return usage_footer(
            usage_at_send, language=language, sentence=UsageSentence.MESSAGE_AT_SEND
        )
    if run_id:
        return await footer_of_run(
            user_id, run_id, language=language, sentence=UsageSentence.MESSAGE
        )
    return None


async def deliver_notification_email(
    user_id: UUID,
    *,
    title: str,
    body: str,
    run_id: str | None,
    language: str,
    usage_at_send: LLMUsage | None = None,
) -> bool:
    """Send one notification to the account as an e-mail from LIA's own mailbox.

    Args:
        user_id: The account notified.
        title: The notification's title: the e-mail's subject.
        body: What it says, as the chat shows it (its cards are left out).
        run_id: The run it belongs to, whose cost its last line states; None for none.
        language: The account's language, for that line.
        usage_at_send: The figures its chain holds when it delivers BEFORE billing its
            run (:func:`usage_stamped_on`); None when the run's accounts are closed, and
            its own cost row is read.

    Returns:
        True when the e-mail left; False when it did not, whatever the reason.
    """
    try:
        words = answer_markdown(body).strip()
        if not words:
            # Only cards: nothing a mail client would show.
            logger.info(
                "notification_email_not_sent", user_id=str(user_id), refusal="nothing_to_say"
            )
            return False
        footer = await _cost_line(user_id, run_id, usage_at_send, language)
        sent = await send_to_owner(
            user_id,
            kind=SentKind.NOTIFICATION,
            subject=title,
            markdown=words,
            footer=footer,
            run_id=run_id,
        )
    # A channel never costs the notification its others: said undelivered, and logged.
    except Exception as exc:  # noqa: BLE001
        logger.exception(
            "notification_email_failed", user_id=str(user_id), error_type=type(exc).__name__
        )
        return False
    if isinstance(sent, SentMail):
        return True
    logger.info("notification_email_not_sent", user_id=str(user_id), refusal=sent.value)
    return False
