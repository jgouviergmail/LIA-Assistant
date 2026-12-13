"""SMS notifications point at the protected locale route and contain no SMS text."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.core.i18n import language_scope
from src.infrastructure.scheduler.ingestion_delivery import DeliveryEnvelope
from src.infrastructure.scheduler.ingestion_transport import IngestionTransport

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("language,url_language", [("fr", "fr"), ("en", "en"), ("zh-CN", "zh")])
async def test_sms_sse_destination_is_localized_protected_and_content_free(
    monkeypatch, language, url_language
):
    owner, message, occurrence = uuid4(), uuid4(), uuid4()
    redis = AsyncMock()
    monkeypatch.setattr(
        "src.infrastructure.scheduler.ingestion_transport.get_redis_cache",
        AsyncMock(return_value=redis),
    )
    result = await IngestionTransport().send(
        DeliveryEnvelope(
            user_id=owner,
            message_id=message,
            occurrence=occurrence,
            destination_key="sse",
            device_id=None,
            title="Generic",
            body="Generic",
            language=language,
        )
    )
    data = json.loads(redis.publish.await_args.args[1])
    assert data["url"] == f"/{url_language}/dashboard/sms?message={message}"
    assert data["user_id"] == str(owner) and data["occurrence_id"] == str(occurrence)
    # Content-free: the toast is the person's switch (ADR-406), never a word of the SMS.
    assert set(data) == {"type", "url", "user_id", "occurrence_id", "message_id", "toast"}
    assert data["toast"] is True
    assert result.disposition.value == "accepted"


async def test_an_absent_transport_language_uses_the_declared_language(monkeypatch):
    redis = AsyncMock()
    monkeypatch.setattr(
        "src.infrastructure.scheduler.ingestion_transport.get_redis_cache",
        AsyncMock(return_value=redis),
    )
    envelope = DeliveryEnvelope(
        user_id=uuid4(),
        message_id=uuid4(),
        occurrence=uuid4(),
        destination_key="sse",
        device_id=None,
        title="Generic",
        body="Generic",
    )
    with language_scope("de"):
        await IngestionTransport().send(envelope)
    assert json.loads(redis.publish.await_args.args[1])["url"].startswith("/de/dashboard/sms?")


@pytest.mark.parametrize(
    ("language", "url_language", "reply", "delete"),
    [
        ("fr", "fr", "Répondre", "Supprimer"),
        ("en", "en", "Reply", "Delete"),
        ("zh-CN", "zh", "回复", "删除"),
    ],
)
async def test_a_device_notice_offers_reply_and_delete_in_the_reader_s_language(
    monkeypatch, language, url_language, reply, delete
):
    """Open is the notification's click; Reply and Delete are its two buttons (Task 12)."""
    from src.core.config import settings
    from src.infrastructure.scheduler import ingestion_transport

    sent: dict[str, object] = {}

    class Service:
        def __init__(self, db: object) -> None:
            self.db = db

        async def send_to_device(self, **fields: object) -> object:
            sent.update(fields)
            return type("Result", (), {"success": True})()

    monkeypatch.setattr(ingestion_transport, "FCMNotificationService", Service)
    message = uuid4()
    result = await IngestionTransport().send(
        DeliveryEnvelope(
            user_id=uuid4(),
            message_id=message,
            occurrence=uuid4(),
            destination_key="device:1",
            device_id=uuid4(),
            title="Generic",
            body="Generic",
            token="fcm-token",
            language=language,
        )
    )
    data = sent["data"]
    assert isinstance(data, dict)
    assert data["url"] == f"/{url_language}/dashboard/sms?message={message}"
    assert data["reply_url"] == f"/{url_language}/dashboard/sms?message={message}&reply=1"
    assert (data["reply_label"], data["delete_label"]) == (reply, delete)
    base = f"{settings.api_url.rstrip('/')}{settings.api_prefix}"
    assert data["sms_commands_url"] == f"{base}/sms/commands"
    # Still no word of the SMS on the wire (ADR-357).
    assert (sent["title"], sent["body"]) == ("Generic", "Generic")
    assert result.disposition.value == "accepted"
