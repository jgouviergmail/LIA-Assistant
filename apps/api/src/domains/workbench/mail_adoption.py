"""Imported rehearsal words cross retention only at the person's native Save click."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from src.domains.shared.training_mail import MailAdoptionOutcome, training_mail
from src.domains.workbench.errors import OUTCOME_UNKNOWN, refusal_for
from src.domains.workbench.schemas.mail_compose import MailDraft
from src.infrastructure.async_utils import write_through_cancellation


async def adopt_training_mail(
    owner: UUID, identity: UUID, submission: UUID, save: Callable[[], Awaitable[MailDraft]]
) -> MailDraft:
    """Keep native retry classification and survive cancellation without another provider call."""
    port = training_mail()
    token = await port.claim(owner, identity, submission)
    try:
        result = await save()
    except BaseException as error:
        outcome: MailAdoptionOutcome = (
            "unknown"
            if isinstance(error, asyncio.CancelledError)
            or refusal_for(error, act=True)[0] == OUTCOME_UNKNOWN
            else "refused"
        )
        await write_through_cancellation(
            lambda: port.settle(owner, identity, token, outcome),
            attempts=3,
            label="training_mail_adoption_failure",
        )
        raise
    cancelled = await write_through_cancellation(
        lambda: port.settle(owner, identity, token, "saved", result.id),
        attempts=3,
        label="training_mail_adoption_success",
    )
    if cancelled:
        raise asyncio.CancelledError
    return result
