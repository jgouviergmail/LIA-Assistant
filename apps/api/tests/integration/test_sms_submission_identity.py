"""An idempotency key belongs to the whole SMS act, including its recipient set."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import ResourceConflictError
from src.domains.sms.sending import send_sms
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.sending_schemas import SmsSendRequest, SmsSendResult
from tests.integration.test_sms_sending import (
    _Mailbox,
)
from tests.integration.test_sms_sending import (
    activated as activated,
)
from tests.integration.test_sms_sending import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_sending import (
    mailbox as mailbox,
)

pytestmark = pytest.mark.integration

_FIRST, _SECOND, _THIRD = "+33612345678", "+33698765432", "+33611223344"


@pytest.fixture(autouse=True)
def enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    """The scenario explicitly enables the sending capability, independently of the host."""
    monkeypatch.setattr(settings, "sms_enabled", True)
    monkeypatch.setattr(settings, "sms_sending_enabled", True)


@pytest.mark.parametrize("changed", [(_THIRD,), (_FIRST,), (_FIRST, _THIRD)])
async def test_reusing_a_submission_for_another_recipient_set_is_refused(
    committed_actor: UUID, mailbox: _Mailbox, activated: str, changed: tuple[str, ...]
) -> None:
    request = SmsSendRequest(
        recipients=(_FIRST, _SECOND), body="Meet at the library", idempotency_key=uuid4()
    )
    original = await send_sms(committed_actor, request, author="person")
    assert len(mailbox.sent) == 2

    with pytest.raises(ResourceConflictError) as error:
        await send_sms(
            committed_actor,
            request.model_copy(update={"recipients": changed}),
            author="person",
        )

    detail: object = error.value.detail
    assert detail == {"error_code": "SMS_SUBMISSION_REUSED"}
    assert len(mailbox.sent) == 2
    replay = await send_sms(committed_actor, request, author="person")
    assert replay == original


async def test_concurrent_recipient_changes_can_claim_the_key_only_once(
    committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    key = uuid4()
    results = await asyncio.gather(
        *(
            send_sms(
                committed_actor,
                SmsSendRequest(recipients=(line,), body="At the library", idempotency_key=key),
                author="person",
            )
            for line in (_FIRST, _SECOND)
        ),
        return_exceptions=True,
    )

    assert sum(isinstance(result, SmsSendResult) for result in results) == 1
    assert sum(isinstance(result, ResourceConflictError) for result in results) == 1
    assert len(mailbox.sent) == 1


async def test_a_legacy_random_group_id_replays_only_its_complete_recipient_set(
    async_engine: AsyncEngine, committed_actor: UUID, mailbox: _Mailbox, activated: str
) -> None:
    request = SmsSendRequest(
        recipients=(_FIRST, _SECOND), body="At the library", idempotency_key=uuid4()
    )
    original = await send_sms(committed_actor, request, author="person")
    # Existing rows had an independent group ID. Their recipient-derived keys
    # still resolve the entire recorded group, rather than a requested subset.
    legacy_group = uuid4()
    async with AsyncSession(async_engine) as db:
        await db.execute(
            update(SmsOutgoing)
            .where(
                SmsOutgoing.user_id == committed_actor,
                SmsOutgoing.submission_id == original.submission_id,
            )
            .values(submission_id=legacy_group)
        )
        await db.commit()

    with pytest.raises(ResourceConflictError):
        await send_sms(
            committed_actor, request.model_copy(update={"recipients": (_FIRST,)}), author="person"
        )
    replay = await send_sms(committed_actor, request, author="person")
    assert replay.submission_id == legacy_group
    assert replay.outcomes == original.outcomes
    assert len(mailbox.sent) == 2
