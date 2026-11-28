"""The transport behind the sending door: the person's own mailbox, to where the iPhone listens.

An SMS reaches the person's iPhone as a command e-mail the ACTIVE mail connector sends to the
address the iPhone receives (§ 5.1, § 5.2): the address the connector states for itself
(``get_own_address``), or another the person proved theirs. The subject is the sending code,
the body the recipient's line then the text (``shared/sms_command_mail``). This module is the
only place that opens the mailbox for sending and hands an e-mail over — the commands and the
one e-mail proving another address; the settings and the sending door decide when. Another
transport (a native shell, say) would replace this module and change no reader, no screen and
no tool.

What a hand-off answers is classified by the providers' act contract
(``connectors/act_refusals.classify_provider_failure(error, act=True)``), the one the workbench
reads too: an answered refusal or a request that never left is ``failed``; a request that left
and whose answer was lost is ``unknown`` and is never sent again (ADR-221).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Final, Literal
from uuid import UUID

import structlog

from src.core.exceptions import ResourceConflictError
from src.domains.connectors.act_refusals import OUTCOME_UNKNOWN, classify_provider_failure
from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.connectors.models import ConnectorType
from src.domains.shared.sms_command_mail import command_body

logger = structlog.get_logger(__name__)

MailboxReadiness = Literal["ready", "none", "no_address"]
MailProvider = Literal["google", "microsoft", "apple"]
HandOffState = Literal["emailed", "failed", "unknown"]

#: Which provider sends, by the active mail connector.
_PROVIDERS: Final[dict[ConnectorType, MailProvider]] = {
    ConnectorType.GOOGLE_GMAIL: "google",
    ConnectorType.MICROSOFT_OUTLOOK: "microsoft",
    ConnectorType.APPLE_EMAIL: "apple",
}
#: The longest refusal code a hand-off stores (``sms_outgoing.error_code``).
_ERROR_CODE_CHARS: Final = 48


@dataclass(frozen=True, slots=True)
class Mailbox:
    """The active mail connector, opened: whether it can carry a command e-mail, and where to.

    Attributes:
        readiness: ``ready``, or why not: no active mail connector, or one stating no address.
        provider: Which provider answered, when one did.
        address: The address the connector states for itself, when it does.
        client: The open client, live for the length of the ``async with``.
    """

    readiness: MailboxReadiness
    provider: MailProvider | None = None
    address: str | None = None
    client: Any = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class HandOff:
    """What one command e-mail became: accepted, certainly not handed over, or unknown."""

    state: HandOffState
    error_code: str | None = None


@asynccontextmanager
async def open_mailbox(owner: UUID) -> AsyncIterator[Mailbox]:
    """Open the account's active mail connector, read the address it states, always close it.

    The active source is re-read (``fresh``): a person who just switched mailboxes is never
    served through the previous one. No database session is open while the caller uses it.

    Args:
        owner: Whose mailbox.

    Yields:
        The mailbox, ready or saying why not.
    """
    async with open_active_client("email", owner, fresh=True) as opened:
        if not isinstance(opened, ActiveClient):
            yield Mailbox("none")
            return
        provider = _PROVIDERS.get(opened.connector_type)
        address = await opened.client.get_own_address()
        if not address:
            yield Mailbox("no_address", provider)
            return
        yield Mailbox("ready", provider, address, opened.client)


def require_ready(mailbox: Mailbox) -> str:
    """The address a ready mailbox sends to, or the reason sending cannot start.

    Raises:
        ResourceConflictError: ``MAIL_CONNECTOR_NONE`` or ``MAIL_CONNECTOR_NO_ADDRESS``.
    """
    if mailbox.readiness != "ready" or mailbox.address is None:
        raise ResourceConflictError(
            "sms_sending", detail={"error_code": f"MAIL_CONNECTOR_{mailbox.readiness.upper()}"}
        )
    return mailbox.address


async def hand_off(mailbox: Mailbox, destination: str, line: str, text: str, code: str) -> HandOff:
    """Send ONE command e-mail, once, and say what it became.

    A cancellation is not an outcome: it propagates, and the door that claimed the attempt
    settles it.

    Args:
        mailbox: A ready mailbox (``require_ready``): the sender.
        destination: Where the iPhone receives commands: the mailbox's own address, or the one
            the person proved theirs.
        line: The recipient's E.164 line.
        text: The SMS text (``sms_text``).
        code: The account's sending code: the subject, exactly.

    Returns:
        ``emailed`` when the provider accepted it; ``failed`` or ``unknown`` with the refusal.

    Raises:
        ResourceConflictError: The mailbox cannot send.
    """
    require_ready(mailbox)
    return await _send_once(
        mailbox, destination, code, command_body(line, text), failed_event="sms_hand_off_failed"
    )


async def send_destination_code(mailbox: Mailbox, address: str, subject: str, body: str) -> HandOff:
    """Send the ONE e-mail proving an address, once, and say what it became.

    Args:
        mailbox: A ready mailbox: the sender, as for the commands.
        address: The address to prove.
        subject: The localized subject (never code-shaped).
        body: The localized body carrying the proving code.

    Returns:
        ``emailed`` when the provider accepted it; ``failed`` or ``unknown`` with the refusal.

    Raises:
        ResourceConflictError: The mailbox cannot send.
    """
    require_ready(mailbox)
    return await _send_once(
        mailbox, address, subject, body, failed_event="sms_destination_code_failed"
    )


async def _send_once(
    mailbox: Mailbox, to: str, subject: str, body: str, *, failed_event: str
) -> HandOff:
    """One plain e-mail, one attempt, classified by the act contract (never the address)."""
    try:
        await mailbox.client.send_email(to, subject, body, is_html=False, single_attempt=True)
    except Exception as error:  # noqa: BLE001 — every failure is classified by the act contract
        refusal, _ = classify_provider_failure(error, act=True)
        state: HandOffState = "unknown" if refusal == OUTCOME_UNKNOWN else "failed"
        logger.warning(
            failed_event,
            outcome=state,
            error_code=refusal,
            error_type=type(error).__name__,
        )
        return HandOff(state, refusal[:_ERROR_CODE_CHARS])
    return HandOff("emailed")
