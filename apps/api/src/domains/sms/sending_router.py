"""Session routes of SMS sending: the settings fold, the destination, the send, the retry, the
suggestions.

Spec 2026-11-18, § 5.2, § 5.4, § 5.6. Every route reads the account through the door that holds
no request session (``get_current_active_session_for_stream``): the mailbox is asked over the
network, and nothing is held while it answers (ADR-304). The ``sms`` switch guards the router;
the ``sms_sending`` switch guards every route that IS the ability — reading the fold, turning
sending off and revealing the code stay open, since a switch removes the capability, never the
record (ADR-280). Every answer is ``no-store`` and no refusal reflects what was typed — the
code, an address — because the router's route class says so for all of them
(``PrivateApplicationInputRoute``). Mounted before the archive's ``/sms/{message_id}``.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.core.constants import EMAIL_SHARE_RECIPIENT_QUERY_MAX_CHARS
from src.core.i18n import resolve_language
from src.core.i18n_sms import SMS_TEST_TEXT
from src.core.private_input_route import PrivateApplicationInputRoute
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.sms.rate_limits import (
    rate_limit_sms_read,
    rate_limit_sms_send,
    rate_limit_sms_suggestions,
    rate_limit_sms_write,
)
from src.domains.sms.recipients import suggest_lines
from src.domains.sms.sending import retry_sms, send_sms
from src.domains.sms.sending_schemas import (
    SmsDestinationRequest,
    SmsDestinationVerification,
    SmsRecipientOutcome,
    SmsRecipientSuggestions,
    SmsSendingCode,
    SmsSendingStatus,
    SmsSendRequest,
    SmsSendResult,
    SmsTestRequest,
)
from src.domains.sms.sending_settings import (
    activate_sending,
    cancel_destination_change,
    confirm_destination,
    deactivate_sending,
    read_sending_status,
    regenerate_code,
    request_destination,
    reset_destination,
    reveal_code,
    verify_destination,
)
from src.domains.users.models import User

router = APIRouter(
    prefix="/sms",
    tags=["SMS"],
    dependencies=capability_dependencies(PlatformCapability.SMS),
    route_class=PrivateApplicationInputRoute,
)

_Account = Annotated[User, Depends(get_current_active_session_for_stream)]
#: The routes that ARE sending: closed with the ``sms_sending`` switch.
_SENDING = capability_dependencies(PlatformCapability.SMS_SENDING)


@router.get(
    "/sending",
    response_model=SmsSendingStatus,
    summary="The sending fold of Settings › SMS, read live",
    dependencies=[Depends(rate_limit_sms_read)],
)
async def sending_status(user: _Account) -> SmsSendingStatus:
    """Whether sending is offered and activated, the mailbox it goes through, the day's counts."""
    return await read_sending_status(user.id)


@router.post(
    "/sending/activate",
    response_model=SmsSendingStatus,
    summary="Turn sending on (the code is minted once)",
    dependencies=[*_SENDING, Depends(rate_limit_sms_write)],
)
async def sending_activate(user: _Account) -> SmsSendingStatus:
    """The person's explicit activation: the code minted once, the route the Shortcut follows."""
    return await activate_sending(user.id)


@router.post(
    "/sending/deactivate",
    response_model=SmsSendingStatus,
    summary="Turn sending off at once (the code is kept)",
    dependencies=[Depends(rate_limit_sms_write)],
)
async def sending_deactivate(user: _Account) -> SmsSendingStatus:
    """Stop every send at once; open even while sending is switched off."""
    return await deactivate_sending(user.id)


@router.get(
    "/sending/code",
    response_model=SmsSendingCode,
    summary="The code the iPhone's Shortcut checks, to the person's session alone",
    dependencies=[Depends(rate_limit_sms_read)],
)
async def sending_code(user: _Account) -> SmsSendingCode:
    """Reveal the code: never cached, never logged."""
    return await reveal_code(user.id)


@router.post(
    "/sending/code/regenerate",
    response_model=SmsSendingCode,
    summary="A new code at once (the Shortcut must be updated)",
    dependencies=[*_SENDING, Depends(rate_limit_sms_write)],
)
async def sending_code_regenerate(user: _Account) -> SmsSendingCode:
    """Replace the code; e-mails carrying the old one are no longer obeyed."""
    return await regenerate_code(user.id)


@router.post(
    "/sending/destination/confirm",
    response_model=SmsSendingStatus,
    summary="The Shortcut follows where commands now come from and go",
    dependencies=[*_SENDING, Depends(rate_limit_sms_write)],
)
async def sending_destination_confirm(user: _Account) -> SmsSendingStatus:
    """Accept the current sender and destination after either changed."""
    return await confirm_destination(user.id)


@router.post(
    "/sending/destination",
    response_model=SmsSendingStatus,
    summary="Send the commands to another address, once a mailed code proves it the person's",
    dependencies=[*_SENDING, Depends(rate_limit_sms_send)],
)
async def sending_destination_request(
    request: SmsDestinationRequest, user: _Account
) -> SmsSendingStatus:
    """E-mail a code to the typed address; the mailbox's own takes a chosen one back at once."""
    return await request_destination(user.id, request.address)


@router.post(
    "/sending/destination/verify",
    response_model=SmsSendingStatus,
    summary="The code received at the address being proven",
    dependencies=[*_SENDING, Depends(rate_limit_sms_write)],
)
async def sending_destination_verify(
    request: SmsDestinationVerification, user: _Account
) -> SmsSendingStatus:
    """Prove the address; it serves once the person confirms their Shortcut follows."""
    return await verify_destination(user.id, request.code)


@router.delete(
    "/sending/destination/pending",
    response_model=SmsSendingStatus,
    summary="Call off the address change in flight",
    dependencies=[*_SENDING, Depends(rate_limit_sms_write)],
)
async def sending_destination_cancel(user: _Account) -> SmsSendingStatus:
    """Forget the change in flight; an address already proven keeps serving."""
    return await cancel_destination_change(user.id)


@router.delete(
    "/sending/destination",
    response_model=SmsSendingStatus,
    summary="Send the commands to the mailbox's own address again",
    dependencies=[*_SENDING, Depends(rate_limit_sms_write)],
)
async def sending_destination_reset(user: _Account) -> SmsSendingStatus:
    """Back to the mailbox's own address; a change in flight is called off too."""
    return await reset_destination(user.id)


@router.post(
    "/sending/test",
    response_model=SmsSendResult,
    summary="Send a fixed test SMS to a typed number",
    dependencies=[*_SENDING, Depends(rate_limit_sms_send)],
)
async def sending_test(request: SmsTestRequest, user: _Account) -> SmsSendResult:
    """Hand the fixed, localised test text to the iPhone, like any SMS (and kept like one)."""
    test = SmsSendRequest(
        recipients=(request.recipient,),
        body=SMS_TEST_TEXT[resolve_language()],
        idempotency_key=request.idempotency_key,
    )
    return await send_sms(user.id, test, author="person")


@router.post(
    "/send",
    response_model=SmsSendResult,
    summary="Send an SMS to one or more recipients, one e-mail each",
    dependencies=[*_SENDING, Depends(rate_limit_sms_send)],
)
async def send(request: SmsSendRequest, user: _Account) -> SmsSendResult:
    """Claim the submission whole, then hand each recipient over; the page re-reads states."""
    return await send_sms(user.id, request, author="person")


@router.post(
    "/{message_id}/retry",
    response_model=SmsRecipientOutcome,
    summary="Hand a sent SMS over again, when it certainly never left",
    dependencies=[*_SENDING, Depends(rate_limit_sms_send)],
)
async def retry(message_id: UUID, user: _Account) -> SmsRecipientOutcome:
    """Retry a hand-off that failed or was never attempted; one that may have left is refused."""
    return await retry_sms(user.id, message_id)


@router.get(
    "/recipients",
    response_model=SmsRecipientSuggestions,
    summary="Mobile lines of the person's contacts for what is being typed",
    dependencies=[*_SENDING, Depends(rate_limit_sms_suggestions)],
)
async def recipients(
    user: _Account,
    q: str = Query(
        ..., max_length=EMAIL_SHARE_RECIPIENT_QUERY_MAX_CHARS, description="One recipient typed."
    ),
) -> SmsRecipientSuggestions:
    """Suggest lines by name or digits; a typed number is read as what it is."""
    return await suggest_lines(user.id, q)
