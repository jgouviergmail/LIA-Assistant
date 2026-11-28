"""Unit tests for the telephony webhook handler (P4.1) — auth + reconcile."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

import src.domains.telephony.webhook_handler as wh
from src.core.security import encrypt_data
from src.domains.connectors.models import ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.telephony.elevenlabs_vendor import ElevenLabsTelephony, verify_signature
from src.domains.telephony.webhook_handler import (
    WebhookOutcome,
    authenticate_and_reconcile,
    extract_agent_id,
    extract_call_id,
)

_SECRET = "whsec_test"
_TOLERANCE = 1800


def _sign(body: bytes, secret: str = _SECRET, ts: int | None = None) -> str:
    timestamp = ts if ts is not None else int(datetime.now(UTC).timestamp())
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v0={digest}"


def _payload(call_id, agent_id: str = "ag_1") -> dict:
    return {
        "type": "post_call_transcription",
        "data": {
            "agent_id": agent_id,
            "conversation_id": "conv_1",
            "conversation_initiation_client_data": {"dynamic_variables": {"call_id": str(call_id)}},
        },
    }


# --------------------------------------------------------------------------- #
# Signature verification
# --------------------------------------------------------------------------- #


@pytest.mark.unit
def test_verify_signature_valid() -> None:
    body = b'{"hello":"world"}'
    assert verify_signature(body, _sign(body), _SECRET, _TOLERANCE) is True


@pytest.mark.unit
def test_verify_signature_wrong_secret() -> None:
    body = b'{"hello":"world"}'
    assert verify_signature(body, _sign(body), "other_secret", _TOLERANCE) is False


@pytest.mark.unit
def test_verify_signature_tampered_body() -> None:
    header = _sign(b'{"hello":"world"}')
    assert verify_signature(b'{"hello":"evil"}', header, _SECRET, _TOLERANCE) is False


@pytest.mark.unit
def test_verify_signature_expired_timestamp() -> None:
    body = b"{}"
    old = int(datetime.now(UTC).timestamp()) - 10_000
    assert verify_signature(body, _sign(body, ts=old), _SECRET, _TOLERANCE) is False


@pytest.mark.unit
@pytest.mark.parametrize("header", ["", "garbage", "t=123", "v0=abc", "t=notint,v0=abc"])
def test_verify_signature_malformed_header(header: str) -> None:
    assert verify_signature(b"{}", header, _SECRET, _TOLERANCE) is False


# --------------------------------------------------------------------------- #
# Field extraction
# --------------------------------------------------------------------------- #


@pytest.mark.unit
def test_extractors() -> None:
    cid = uuid4()
    payload = _payload(cid, agent_id="ag_9")
    assert extract_call_id(payload) == str(cid)
    assert extract_agent_id(payload) == "ag_9"
    assert extract_call_id({"data": {}}) is None
    assert extract_agent_id({}) is None


# --------------------------------------------------------------------------- #
# authenticate_and_reconcile
# --------------------------------------------------------------------------- #


def _install(monkeypatch, *, call, connector) -> list[ConnectorType]:
    """Wire the handler's readers; returns the connector types it asked about.

    The connector service offers the ROW alone: the secret is read off the row's
    own stored credentials, and a handler asking the active-only credential
    door would fail here on a door that does not exist.
    """
    asked: list[ConnectorType] = []

    class _FakeRepo:
        def __init__(self, db) -> None:  # noqa: ANN001
            pass

        async def get_by_call_id(self, _cid):
            return call

    async def _get_conn(_user_id, ctype):
        asked.append(ctype)
        return connector

    class _FakeConnectorService:
        def __init__(self, db) -> None:  # noqa: ANN001
            self.repository = SimpleNamespace(get_by_user_and_type=_get_conn)

    monkeypatch.setattr(wh, "TelephonyRepository", _FakeRepo)
    monkeypatch.setattr(wh, "ConnectorService", _FakeConnectorService)
    return asked


def _call() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), user_id=uuid4())


def _connector(
    agent_id: str = "ag_1",
    *,
    secret: str = _SECRET,
    status: ConnectorStatus = ConnectorStatus.ACTIVE,
    stored: str | None = None,
) -> SimpleNamespace:
    """A connector row holding REALLY encrypted credentials (or ``stored``, verbatim)."""
    credentials = APIKeyCredentials(api_key="key-of-the-person", api_secret=secret)
    return SimpleNamespace(
        id=uuid4(),
        status=status,
        connector_metadata={"agent_id": agent_id},
        credentials_encrypted=(
            encrypt_data(credentials.model_dump_json()) if stored is None else stored
        ),
    )


async def _auth(body: bytes, sig: str, *, vendor: ElevenLabsTelephony | None = None) -> object:
    return await authenticate_and_reconcile(
        body,
        sig,
        db=object(),
        vendor=vendor or ElevenLabsTelephony(),
        tolerance_seconds=_TOLERANCE,
    )


@pytest.mark.unit
async def test_reconcile_ok(monkeypatch) -> None:
    call = _call()
    payload = _payload(call.id, agent_id="ag_1")
    body = json.dumps(payload).encode()
    asked = _install(monkeypatch, call=call, connector=_connector("ag_1"))
    result = await _auth(body, _sign(body))
    assert result.outcome is WebhookOutcome.OK
    assert result.call is call
    assert result.payload == payload
    # The agent and the secret are those of the connector of the vendor whose
    # route received the event — never another vendor's — read off ONE row.
    assert asked == [ConnectorType.ELEVENLABS_TELEPHONY]


@pytest.mark.unit
@pytest.mark.parametrize(
    "status", [ConnectorStatus.INACTIVE, ConnectorStatus.REVOKED, ConnectorStatus.ERROR]
)
async def test_a_call_placed_before_its_vendor_was_switched_off_still_reports_its_end(
    monkeypatch, status: ConnectorStatus
) -> None:
    """A switch removes the capability, never the record (ADR-280): the vendor
    delivers a call's end ONCE, and the connector it was placed through may have
    been switched off meanwhile — another vendor activated, a key revoked. The
    signature is verified with the secret the row still STORES; a reader that
    answers only for an active connector would refuse the event as a forgery,
    and the call's transcript and account would be lost."""
    call = _call()
    payload = _payload(call.id, agent_id="ag_1")
    body = json.dumps(payload).encode()
    _install(monkeypatch, call=call, connector=_connector("ag_1", status=status))

    result = await _auth(body, _sign(body))

    assert result.outcome is WebhookOutcome.OK
    assert result.payload == payload


@pytest.mark.unit
async def test_a_stored_secret_nobody_can_read_verifies_nothing(monkeypatch) -> None:
    # No secret, no proof: the event is a forgery until shown otherwise.
    call = _call()
    body = json.dumps(_payload(call.id, agent_id="ag_1")).encode()
    _install(monkeypatch, call=call, connector=_connector("ag_1", stored="not-an-encrypted-value"))

    result = await _auth(body, _sign(body))

    assert result.outcome is WebhookOutcome.BAD_SIGNATURE


@pytest.mark.unit
async def test_a_call_whose_connector_is_gone_is_ignored(monkeypatch) -> None:
    # The person unlinked telephony mid-call: no agent to match, nothing to verify with.
    call = _call()
    body = json.dumps(_payload(call.id, agent_id="ag_1")).encode()
    _install(monkeypatch, call=call, connector=None)

    result = await _auth(body, _sign(body))

    assert result.outcome is WebhookOutcome.IGNORED_AGENT_MISMATCH


@pytest.mark.unit
async def test_an_event_that_reports_no_calls_end_is_dropped_before_anything_is_read(
    monkeypatch,
) -> None:
    """A vendor that sends several events per call hands back no record for the
    intermediate ones: nothing is resolved, nothing is looked up, and the
    signature is not even judged."""

    class _SeveralEvents(ElevenLabsTelephony):
        def call_record(self, payload):  # noqa: ANN001, ANN201
            return None

    call = _call()
    body = json.dumps(_payload(call.id, agent_id="ag_1")).encode()
    asked = _install(monkeypatch, call=call, connector=_connector("ag_1"))
    result = await _auth(body, "t=1,v0=forged", vendor=_SeveralEvents())
    assert result.outcome is WebhookOutcome.IGNORED_EVENT
    assert result.call is None
    assert asked == []


@pytest.mark.unit
async def test_reconcile_unknown_call(monkeypatch) -> None:
    payload = _payload(uuid4())
    body = json.dumps(payload).encode()
    _install(monkeypatch, call=None, connector=_connector())
    result = await _auth(body, _sign(body))
    assert result.outcome is WebhookOutcome.IGNORED_UNKNOWN


@pytest.mark.unit
async def test_reconcile_agent_mismatch(monkeypatch) -> None:
    call = _call()
    payload = _payload(call.id, agent_id="ag_INTRUDER")
    body = json.dumps(payload).encode()
    _install(monkeypatch, call=call, connector=_connector("ag_1"))
    result = await _auth(body, _sign(body))
    assert result.outcome is WebhookOutcome.IGNORED_AGENT_MISMATCH


@pytest.mark.unit
async def test_reconcile_bad_signature(monkeypatch) -> None:
    call = _call()
    payload = _payload(call.id, agent_id="ag_1")
    body = json.dumps(payload).encode()
    _install(monkeypatch, call=call, connector=_connector("ag_1", secret="real_secret"))
    result = await _auth(body, _sign(body, secret="forged_secret"))
    assert result.outcome is WebhookOutcome.BAD_SIGNATURE
    assert result.call is call  # known call, forged signature → surfaced as 4xx


@pytest.mark.unit
async def test_reconcile_malformed_body(monkeypatch) -> None:
    _install(monkeypatch, call=_call(), connector=_connector())
    result = await _auth(b"not-json", "t=1,v0=x")
    assert result.outcome is WebhookOutcome.IGNORED_MALFORMED


@pytest.mark.unit
async def test_reconcile_missing_call_id(monkeypatch) -> None:
    _install(monkeypatch, call=_call(), connector=_connector())
    result = await _auth(b'{"data":{"agent_id":"ag_1"}}', "t=1,v0=x")
    assert result.outcome is WebhookOutcome.IGNORED_MALFORMED


# --------------------------------------------------------------------------- #
# The second vendor's events, through the same handler (ADR-393)
# --------------------------------------------------------------------------- #


def _fish_sign(body: bytes, *, secret: str = _SECRET, version: str = "v1") -> str:
    stamp = int(datetime.now(UTC).timestamp())
    digest = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={stamp},{version}={digest}"


def _fish_event(
    call_id, *, event: str = "call.analyzed", agent_id: str = "ag_1"
) -> bytes:  # noqa: ANN001
    return json.dumps(
        {
            "event": event,
            "event_id": "evt_1",
            "session": {
                "id": "sess_1",
                "agent_id": agent_id,
                "status": "completed",
                "duration_seconds": 42,
                "metadata": {"call_id": str(call_id)},
            },
            "analysis": {"status": "completed", "summary": "Booked.", "data": []},
            "items": [{"type": "message", "role": "user", "content": "Allô ?"}],
        }
    ).encode()


async def _fish_auth(body: bytes, signature: str) -> object:
    from src.domains.telephony.fishaudio_vendor import FishAudioTelephony

    return await authenticate_and_reconcile(
        body, signature, db=object(), vendor=FishAudioTelephony(), tolerance_seconds=_TOLERANCE
    )


@pytest.mark.unit
async def test_a_signed_analyzed_event_closes_its_call_with_the_record_every_reader_reads(
    monkeypatch,
) -> None:
    from src.domains.telephony.payload import extract_call_seconds, extract_transcript_summary

    call = _call()
    body = _fish_event(call.id)
    asked = _install(monkeypatch, call=call, connector=_connector("ag_1"))

    result = await _fish_auth(body, _fish_sign(body))

    assert result.outcome is WebhookOutcome.OK
    assert result.call is call
    # What is persisted and synthesised is the RECORD, not the vendor's own shape.
    assert extract_call_id(result.payload) == str(call.id)
    assert extract_transcript_summary(result.payload) == "Booked."
    assert extract_call_seconds(result.payload) == 42
    # The agent and the secret are the Fish Audio connector's, never another vendor's.
    assert asked == [ConnectorType.FISHAUDIO_TELEPHONY]


@pytest.mark.unit
@pytest.mark.parametrize("event", ["call.ended", "phone_call.dial_finished"])
async def test_the_events_that_precede_the_record_are_dropped_unread(
    monkeypatch, event
) -> None:  # noqa: ANN001
    call = _call()
    payload = json.loads(_fish_event(call.id, event=event))
    payload["dial_status"] = "answered"
    body = json.dumps(payload).encode()
    asked = _install(monkeypatch, call=call, connector=_connector("ag_1"))

    result = await _fish_auth(body, _fish_sign(body))

    assert result.outcome is WebhookOutcome.IGNORED_EVENT
    assert asked == []


@pytest.mark.unit
async def test_a_fish_audio_event_signed_under_another_scheme_or_secret_is_a_forgery(
    monkeypatch,
) -> None:
    call = _call()
    body = _fish_event(call.id)
    _install(monkeypatch, call=call, connector=_connector("ag_1"))

    for forged in (_fish_sign(body, version="v0"), _fish_sign(body, secret="another"), _sign(body)):
        result = await _fish_auth(body, forged)
        assert result.outcome is WebhookOutcome.BAD_SIGNATURE
        assert result.call is call


@pytest.mark.unit
async def test_a_fish_audio_event_of_another_agent_is_ignored_before_its_signature(
    monkeypatch,
) -> None:
    call = _call()
    body = _fish_event(call.id, agent_id="ag_INTRUDER")
    _install(monkeypatch, call=call, connector=_connector("ag_1"))

    result = await _fish_auth(body, "t=1,v1=forged")

    assert result.outcome is WebhookOutcome.IGNORED_AGENT_MISMATCH
