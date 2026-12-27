"""A received SMS reaches LIA's own mailbox as one more destination of its durable outbox.

The outbox never repeats what may have left: the mailbox's one send door already claims
each e-mail and never sends it twice, so its verdict is final here — an e-mail that left is
delivered, one that did not is closed and never tried again (spec 2026-12-23).
"""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.ingestion.delivery_types import EMAIL_DESTINATION_KEY, DeliveryDisposition
from src.infrastructure.scheduler import ingestion_transport
from src.infrastructure.scheduler.ingestion_delivery import DeliveryEnvelope
from src.infrastructure.scheduler.ingestion_transport import IngestionTransport

pytestmark = pytest.mark.unit


def _envelope() -> DeliveryEnvelope:
    return DeliveryEnvelope(
        user_id=uuid4(),
        message_id=uuid4(),
        occurrence=uuid4(),
        destination_key=EMAIL_DESTINATION_KEY,
        device_id=None,
        title="Nouveau SMS",
        body="Un message est arrivé.",
        language="fr",
    )


async def test_it_carries_the_notice_under_its_title_in_the_person_s_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    door = AsyncMock(return_value=True)
    monkeypatch.setattr(ingestion_transport, "deliver_notification_email", door)
    envelope = _envelope()

    result = await IngestionTransport().send(envelope)

    assert result.disposition is DeliveryDisposition.ACCEPTED
    # The notice the push shows, never the message itself; no run wrote it: no cost stated.
    door.assert_awaited_once_with(
        envelope.user_id,
        title="Nouveau SMS",
        body="Un message est arrivé.",
        run_id=None,
        language="fr",
    )


async def test_an_email_that_did_not_leave_is_closed_and_never_tried_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ingestion_transport, "deliver_notification_email", AsyncMock(return_value=False)
    )

    result = await IngestionTransport().send(_envelope())

    # Refused, lost on the way or broken: what is known is that the mailbox did not
    # confirm it — never « not sent », which a lost answer cannot say.
    assert (result.disposition, result.error_code) == (
        DeliveryDisposition.PERMANENT,
        "EMAIL_NOT_CONFIRMED",
    )
