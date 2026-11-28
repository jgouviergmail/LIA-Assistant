"""Where command e-mails go, on real PostgreSQL, with the person's mailbox as the only double.

Spec 2026-11-18, § 5.2 (amended 2026-11-19): the person may send their iPhone's commands to
another address than the mailbox's own — one whose mail reaches the iPhone at once. The address
is proven theirs first, by a short code the mailbox e-mails to it and the person types back; it
then serves only once the person confirms their Shortcut follows, like any other change of
where commands come from or go. A code is bounded in time, in wrong attempts and in how often it
is sent again; the sending code never travels in it, and neither address nor code reaches a log.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
import structlog
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import (
    ConnectorAPIError,
    ResourceConflictError,
    StructuredValidationError,
)
from src.core.i18n_sms import SMS_DESTINATION_CODE_SUBJECT
from src.domains.shared.sms_command_mail import is_code_shaped
from src.domains.sms.sending import send_sms
from src.domains.sms.sending_models import SmsSendingSettings
from src.domains.sms.sending_settings import (
    cancel_destination_change,
    confirm_destination,
    read_sending_status,
    request_destination,
    reset_destination,
    verify_destination,
)
from tests.integration.test_application_memory_independent_transactions import (
    committed_actor as committed_actor,
)
from tests.integration.test_sms_sending import (
    _ADDRESS,
    _ALICE,
    _detail,
    _Mailbox,
    _request,
    _said,
)
from tests.integration.test_sms_sending import activated as activated
from tests.integration.test_sms_sending import mailbox as mailbox

pytestmark = pytest.mark.integration

_PHONE_MAILBOX = "Jeanne.Phone@Outlook.example"


def _mailed_code(box: _Mailbox) -> str:
    """The code the last verification e-mail carried."""
    _, _, body = box.sent[-1]
    found = re.search(rf"\b\d{{{settings.sms_destination_code_length}}}\b", body)
    assert found is not None
    return found.group(0)


def _another(code: str) -> str:
    """A code of the same shape that is not this one."""
    return f"{(int(code) + 1) % 10**len(code):0{len(code)}d}"


async def _age_pending(engine: AsyncEngine, owner: UUID, seconds: int) -> None:
    """Move the code's departure back in time, as if that many seconds had passed."""
    async with AsyncSession(engine) as db:
        await db.execute(
            update(SmsSendingSettings)
            .where(SmsSendingSettings.user_id == owner)
            .values(pending_sent_at=datetime.now(UTC) - timedelta(seconds=seconds))
        )
        await db.commit()


async def test_a_chosen_address_is_proven_by_a_code_then_serves_once_the_shortcut_follows(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    with structlog.testing.capture_logs() as logs:
        pending = await request_destination(committed_actor, _PHONE_MAILBOX)
    to, subject, body = mailbox.sent[-1]
    code = _mailed_code(mailbox)
    # The code goes to the address to prove, from the person's own mailbox, in their language,
    # and nothing the iPhone obeys travels with it.
    assert to == _PHONE_MAILBOX
    assert subject in SMS_DESTINATION_CODE_SUBJECT.values() and not is_code_shaped(subject)
    assert activated not in body and activated not in subject
    assert pending.destination_pending == _PHONE_MAILBOX
    assert pending.destination == _ADDRESS and not pending.destination_custom
    assert pending.destination_pending_until is not None
    assert pending.destination_code_length == settings.sms_destination_code_length

    # Until proven, commands still go to the mailbox's own address.
    await send_sms(committed_actor, _request(_ALICE), author="person")
    assert mailbox.sent[-1][0] == _ADDRESS

    with structlog.testing.capture_logs() as more:
        proven = await verify_destination(committed_actor, code)
    logs.extend(more)
    assert proven.destination == _PHONE_MAILBOX and proven.destination_custom
    assert proven.destination_pending is None
    # Where commands go changed: sending waits for the person's word that the Shortcut follows.
    assert proven.destination_changed
    with pytest.raises(ResourceConflictError) as paused:
        await send_sms(committed_actor, _request(_ALICE), author="person")
    assert _said(paused.value, "error_code") == "DESTINATION_CHANGED"

    confirmed = await confirm_destination(committed_actor)
    assert not confirmed.destination_changed
    await send_sms(committed_actor, _request(_ALICE, body="Bien arrivée"), author="person")
    assert mailbox.sent[-1] == (_PHONE_MAILBOX, activated, f"{_ALICE}\nBien arrivée")
    # Neither the address nor the code ever reached a log line.
    for entry in logs:
        written = " ".join(str(value) for value in entry.values()).casefold()
        assert _PHONE_MAILBOX.casefold() not in written and code not in written


async def test_wrong_codes_count_down_and_the_last_one_voids_the_change(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    await request_destination(committed_actor, _PHONE_MAILBOX)
    code = _mailed_code(mailbox)
    for _ in range(settings.sms_destination_max_attempts - 1):
        with pytest.raises(ResourceConflictError) as wrong:
            await verify_destination(committed_actor, _another(code))
        assert _said(wrong.value, "error_code") == "SMS_DESTINATION_CODE_WRONG"
    with pytest.raises(ResourceConflictError) as void:
        await verify_destination(committed_actor, _another(code))
    assert _said(void.value, "error_code") == "SMS_DESTINATION_CODE_EXPIRED"
    # The right code no longer proves anything: the change in flight is gone.
    with pytest.raises(ResourceConflictError) as gone:
        await verify_destination(committed_actor, code)
    assert _said(gone.value, "error_code") == "SMS_DESTINATION_CODE_EXPIRED"
    status = await read_sending_status(committed_actor)
    assert status.destination_pending is None and status.destination == _ADDRESS


async def test_an_expired_code_proves_nothing_and_is_no_longer_shown(
    mailbox: _Mailbox, activated: str, committed_actor: UUID, async_engine: AsyncEngine
) -> None:
    await request_destination(committed_actor, _PHONE_MAILBOX)
    code = _mailed_code(mailbox)
    await _age_pending(async_engine, committed_actor, settings.sms_destination_code_ttl_seconds + 1)
    assert (await read_sending_status(committed_actor)).destination_pending is None
    with pytest.raises(ResourceConflictError) as expired:
        await verify_destination(committed_actor, code)
    assert _said(expired.value, "error_code") == "SMS_DESTINATION_CODE_EXPIRED"
    assert (await read_sending_status(committed_actor)).destination == _ADDRESS


async def test_a_new_code_waits_its_bound_and_retires_the_previous_one(
    mailbox: _Mailbox, activated: str, committed_actor: UUID, async_engine: AsyncEngine
) -> None:
    await request_destination(committed_actor, _PHONE_MAILBOX)
    first = _mailed_code(mailbox)
    sent = len(mailbox.sent)
    with pytest.raises(ResourceConflictError) as soon:
        await request_destination(committed_actor, _PHONE_MAILBOX)
    assert _said(soon.value, "error_code") == "SMS_DESTINATION_CODE_TOO_SOON"
    retry_after = _said(soon.value, "retry_after")
    assert (
        isinstance(retry_after, int) and 0 < retry_after <= settings.sms_destination_resend_seconds
    )
    assert len(mailbox.sent) == sent

    await _age_pending(async_engine, committed_actor, settings.sms_destination_resend_seconds)
    await request_destination(committed_actor, _PHONE_MAILBOX)
    second = _mailed_code(mailbox)
    if second != first:
        with pytest.raises(ResourceConflictError) as retired:
            await verify_destination(committed_actor, first)
        assert _said(retired.value, "error_code") == "SMS_DESTINATION_CODE_WRONG"
    assert (await verify_destination(committed_actor, second)).destination == _PHONE_MAILBOX


async def test_the_mailbox_own_address_needs_no_code_and_takes_the_chosen_one_back(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    await request_destination(committed_actor, _PHONE_MAILBOX)
    await verify_destination(committed_actor, _mailed_code(mailbox))
    sent = len(mailbox.sent)
    back = await request_destination(committed_actor, f"  {_ADDRESS.upper()} ")
    assert len(mailbox.sent) == sent
    assert back.destination == _ADDRESS and not back.destination_custom


async def test_back_to_the_mailbox_address_and_a_change_called_off(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    await request_destination(committed_actor, _PHONE_MAILBOX)
    await verify_destination(committed_actor, _mailed_code(mailbox))
    await request_destination(committed_actor, "jeanne@icloud.example")
    # Calling off the change in flight keeps the address already proven.
    called_off = await cancel_destination_change(committed_actor)
    assert called_off.destination_pending is None
    assert called_off.destination == _PHONE_MAILBOX and called_off.destination_custom
    reset = await reset_destination(committed_actor)
    assert reset.destination == _ADDRESS and not reset.destination_custom
    assert reset.destination_pending is None


@pytest.mark.parametrize("typed", ["not an address", "jeanne@outlook", "a@b.example, c@d.example"])
async def test_what_is_not_one_address_is_refused_before_anything_leaves(
    mailbox: _Mailbox, activated: str, committed_actor: UUID, typed: str
) -> None:
    sent = len(mailbox.sent)
    with pytest.raises(StructuredValidationError) as refused:
        await request_destination(committed_actor, typed)
    assert _said(refused.value, "type") == "sms_destination_invalid"
    assert typed not in str(_detail(refused.value))
    assert len(mailbox.sent) == sent


async def test_without_a_mailbox_that_says_its_address_no_code_leaves(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    mailbox.address = None
    with pytest.raises(ResourceConflictError) as refused:
        await request_destination(committed_actor, _PHONE_MAILBOX)
    assert _said(refused.value, "error_code") == "MAIL_CONNECTOR_NO_ADDRESS"
    assert mailbox.sent == []


async def test_a_code_the_provider_refused_leaves_nothing_waiting(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    mailbox.failures = [
        ConnectorAPIError(connector_type="google_gmail", status_code=400, detail="refused")
    ]
    with pytest.raises(ResourceConflictError) as refused:
        await request_destination(committed_actor, _PHONE_MAILBOX)
    assert _said(refused.value, "error_code") == "SMS_DESTINATION_MAIL_FAILED"
    assert (await read_sending_status(committed_actor)).destination_pending is None
    # Nothing waits, so the person may ask again at once.
    await request_destination(committed_actor, _PHONE_MAILBOX)
    assert len(mailbox.sent) == 2


async def test_a_code_whose_answer_was_lost_may_have_arrived_and_stays_typable(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    request = httpx.Request("POST", "https://provider.example/send")
    mailbox.failures = [httpx.ReadTimeout("lost", request=request)]
    status = await request_destination(committed_actor, _PHONE_MAILBOX)
    assert status.destination_pending == _PHONE_MAILBOX
    assert (await verify_destination(committed_actor, _mailed_code(mailbox))).destination_custom


async def test_a_changed_mailbox_pauses_a_chosen_destination_too(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    await request_destination(committed_actor, _PHONE_MAILBOX)
    await verify_destination(committed_actor, _mailed_code(mailbox))
    await confirm_destination(committed_actor)
    # The Shortcut checks the SENDER too: another mailbox sending is another command source.
    mailbox.address = "jeanne@work.example"
    status = await read_sending_status(committed_actor)
    assert status.destination_changed and status.destination == _PHONE_MAILBOX
    with pytest.raises(ResourceConflictError) as paused:
        await send_sms(committed_actor, _request(_ALICE), author="person")
    assert _said(paused.value, "error_code") == "DESTINATION_CHANGED"


async def test_without_a_change_in_flight_there_is_nothing_to_prove(
    mailbox: _Mailbox, activated: str, committed_actor: UUID
) -> None:
    with pytest.raises(ResourceConflictError) as nothing:
        await verify_destination(committed_actor, "0" * settings.sms_destination_code_length)
    assert _said(nothing.value, "error_code") == "SMS_DESTINATION_CODE_EXPIRED"
