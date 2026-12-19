"""The Live door on PostgreSQL and the disposable Redis, the vendor simulated (spec 2026-12-15).

The real door drives the real Live service: the SQL reservation, the Redis record and its claim,
the supersession of one session by another. What is simulated is the vendor alone (a token
connection on one WebRTC wire, holding direct tools, billing nothing), the setup's rendering and
the closing's books, which their own suites prove.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.conversations.reservation_repository import ConversationReservationRepository
from src.domains.external_access import keys, live_router
from src.domains.external_access.vocabulary import AccessLevel
from src.domains.live.errors import LiveRefusedError
from src.domains.live.model_settings import BUDGET_KEY
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import PROVIDERS, LiveCredential, LiveSetupInputs
from src.domains.live.providers.protocol import LiveModelCapabilities
from src.domains.live.schemas import LiveEndRequest
from src.domains.live.service import LiveService
from src.domains.live.session_store import LiveSessionRecord, LiveSessionStore
from src.domains.users.models import User
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.infrastructure.cache.redis import get_redis_cache
from tests.fixtures.learning_sources import Sources
from tests.fixtures.learning_sources import sources as sources

pytestmark = pytest.mark.integration


class _Vendor:
    """A provider a device can join from the start's answer alone, simulated."""

    provider_id = "gemini"
    connector_type = ConnectorType.GEMINI_LIVE
    connection = "token"
    delegation_wire = "tool"
    default_model = "fixture-live"
    billing = "vendor"
    audio_transports = ("webrtc",)
    wires = MappingProxyType({"webrtc": "gemini-live"})
    voice_language = "bound"

    def __init__(self) -> None:
        self.minted = 0
        self.holders: list[str] = []

    def capabilities_of(self, model: str) -> LiveModelCapabilities:
        return LiveModelCapabilities(
            async_delegation=False,
            delivery_scheduling=False,
            reports_idle=False,
            cancels_on_interruption=False,
            configurable_vad=False,
            resumes=False,
            thinking=False,
            direct_tools=True,
            vendor_billed=True,
        )

    async def expression_dialect(self, api_key: str, model: str) -> CueDialect:
        return NO_CUES

    def build_setup(self, inputs: LiveSetupInputs) -> dict[str, object]:
        return {"model": inputs.model}

    async def mint(
        self,
        api_key: str,
        inputs: LiveSetupInputs,
        *,
        expires_at: datetime,
        connect_deadline_at: datetime,
        holder: str = "page",
    ) -> LiveCredential:
        self.minted += 1
        self.holders.append(holder)
        return LiveCredential(f"room-token-{self.minted}", expires_at, connect_deadline_at)


_SETUP = LiveSetupInputs(
    model="fixture-live",
    voice="-",
    thinking_level=None,
    system_instruction="Synthetic direct mandate",
    tool_declaration=None,
    preferences=LivePreferences(),
    trigger_tokens=100,
    target_tokens=50,
    direct_tools=({"name": "get_events_tool"},),
)


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch) -> _Vendor:
    """The simulated vendor, the deployment's switches open, the colour of the setup quiet."""
    simulated = _Vendor()
    monkeypatch.setitem(PROVIDERS, ConnectorType.GEMINI_LIVE, simulated)
    monkeypatch.setattr(settings, "external_access_enabled", True)
    monkeypatch.setattr(settings, "live_enabled", True)
    monkeypatch.setattr(
        "src.domains.feature_switches.guard.is_capability_enabled", AsyncMock(return_value=True)
    )
    monkeypatch.setattr(
        "src.domains.external_access.authentication.is_capability_enabled",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        "src.domains.live.agent_overlap.render_setup_inputs", AsyncMock(return_value=_SETUP)
    )
    monkeypatch.setattr(LiveService, "_personality_of", AsyncMock(return_value=""))
    monkeypatch.setattr(LiveService, "_inner_state_of", AsyncMock(return_value=""))
    monkeypatch.setattr(
        "src.domains.live.session_end.close_voice_session",
        AsyncMock(
            return_value=SimpleNamespace(
                summary_message_id=None, delegations=0, voice_turns=1, relay="scheduled", usage=None
            )
        ),
    )
    return simulated


@pytest.fixture
async def device(async_engine: AsyncEngine, sources: Sources) -> AsyncIterator[httpx.AsyncClient]:
    """The account's live connector, and the Live door served over HTTP."""
    async with AsyncSession(async_engine) as db:
        db.add(
            Connector(
                id=uuid4(),
                user_id=sources.main.owner_id,
                connector_type=ConnectorType.GEMINI_LIVE,
                status=ConnectorStatus.ACTIVE,
                credentials_encrypted=encrypt_data(
                    APIKeyCredentials(api_key="synthetic-key").model_dump_json()
                ),
                scopes=[],
                connector_metadata={"model": "fixture-live", BUDGET_KEY: 1.5},
            )
        )
        await db.commit()
    app = FastAPI()
    app.include_router(live_router.router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://device.test"
    ) as client:
        yield client


async def _audio_key(async_engine: AsyncEngine, owner: UUID, label: str = "Companion") -> str:
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        return (await keys.issue_audio_key(db, owner, label=label)).secret


def _as(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


async def _record(owner: UUID) -> LiveSessionRecord:
    """The account's Live session record, which the test expects to be there."""
    record = await LiveSessionStore(await get_redis_cache()).get(owner)
    assert record is not None
    return record


async def test_a_device_opens_drives_and_closes_its_own_session(
    async_engine: AsyncEngine, sources: Sources, vendor: _Vendor, device: httpx.AsyncClient
) -> None:
    owner = sources.main.owner_id
    secret = await _audio_key(async_engine, owner)

    opened = await device.post(
        "/assistant/live/sessions",
        json={"provider": "gemini", "discussion": str(sources.annex.id)},
        headers=_as(secret),
    )

    assert opened.status_code == 201, opened.text
    body = opened.json()
    session_id = body["session_id"]
    assert (body["connection"], body["audio_transport"]) == ("token", "webrtc")
    assert body["wire"] == "gemini-live"
    assert body["credential"] == "room-token-1" and body["expires_in_seconds"] > 0
    # The person's meter (design 2026-12-17 § 3.6): a vendor-billed model has no tariff to price
    # with, and the connector's ceiling reaches the device as it reaches the page.
    assert body["rates"] is None and body["session_budget_eur"] == 1.5
    record = await _record(owner)
    assert record.session_id == session_id and record.mode == "direct"
    async with AsyncSession(async_engine) as db:
        admission = await ConversationReservationRepository(db).active_admission(owner)
    assert admission is not None and admission.target.id == sources.annex.id

    turn = await device.post(
        f"/assistant/live/sessions/{session_id}/turns",
        json={"user_text": "What's on tomorrow?", "assistant_text": "Two events."},
        headers=_as(secret),
    )
    assert turn.status_code == 204, turn.text
    store = LiveSessionStore(await get_redis_cache())
    assert await store.turns(await _record(owner)) == [
        ("user", "What's on tomorrow?"),
        ("assistant", "Two events."),
    ]

    extended = await device.post(
        f"/assistant/live/sessions/{session_id}/extend", headers=_as(secret)
    )
    assert extended.status_code == 200, extended.text
    assert extended.json()["credential"] is None
    assert (await _record(owner)).extensions == 1

    # A reconnection is handed a fresh credential on the session's own setup (design 2026-12-17).
    renewed = await device.post(
        f"/assistant/live/sessions/{session_id}/credential", headers=_as(secret)
    )
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()["credential"] == "room-token-2"
    assert renewed.json()["connect_within_seconds"] > 0
    # Every credential of a key's session is a device's, the reconnection's too (§ 3.5).
    assert vendor.holders == ["device", "device"]

    ended = await device.post(
        f"/assistant/live/sessions/{session_id}/end",
        json={"outcome": "ended"},
        headers=_as(secret),
    )
    assert ended.status_code == 200, ended.text
    assert ended.json()["relay"] == "scheduled"
    # The wire named no vendor conversation: there is no bill to read, and none is invented.
    assert ended.json()["vendor_bill"] is None

    again = await device.post(
        "/assistant/live/sessions", json={"provider": "gemini"}, headers=_as(secret)
    )
    assert again.status_code == 201, again.text
    await device.post(
        f"/assistant/live/sessions/{again.json()['session_id']}/end",
        json={"outcome": "ended"},
        headers=_as(secret),
    )


async def test_a_device_declaring_its_wires_opens_the_accounts_choice_or_is_refused(
    async_engine: AsyncEngine, sources: Sources, vendor: _Vendor, device: httpx.AsyncClient
) -> None:
    # Design 2026-12-17: no provider named, the account's Live choice decides and the device's
    # list the wire; a list the chosen model runs on none of is refused before any vendor call.
    owner = sources.main.owner_id
    secret = await _audio_key(async_engine, owner)

    refused = await device.post(
        "/assistant/live/sessions", json={"wires": ["fishaudio-agent"]}, headers=_as(secret)
    )
    assert refused.status_code == 409, refused.text
    assert refused.headers["x-lia-error"] == "device_wire_unsupported"
    assert vendor.minted == 0

    opened = await device.post(
        "/assistant/live/sessions",
        json={"wires": ["fishaudio-agent", "gemini-live"]},
        headers=_as(secret),
    )
    assert opened.status_code == 201, opened.text
    body = opened.json()
    assert (body["provider"], body["wire"], body["audio_transport"]) == (
        "gemini",
        "gemini-live",
        "webrtc",
    )
    assert vendor.minted == 1
    # A device holds the credential: no page origin may bind it (design 2026-12-17 § 3.5).
    assert vendor.holders == ["device"]
    await device.post(
        f"/assistant/live/sessions/{body['session_id']}/end",
        json={"outcome": "ended"},
        headers=_as(secret),
    )


async def test_a_session_answers_to_the_key_that_opened_it_alone(
    async_engine: AsyncEngine, sources: Sources, vendor: _Vendor, device: httpx.AsyncClient
) -> None:
    owner = sources.main.owner_id
    first, second = await _audio_key(async_engine, owner), await _audio_key(async_engine, owner)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        api_secret = (
            await keys.issue_key(
                db, owner, label="Phone", level=AccessLevel.FULL, concise_answers=False
            )
        ).secret
    opened = await device.post(
        "/assistant/live/sessions", json={"provider": "gemini"}, headers=_as(first)
    )
    session_id = opened.json()["session_id"]

    by_another_key = await device.post(
        f"/assistant/live/sessions/{session_id}/turns",
        json={"user_text": "hello"},
        headers=_as(second),
    )
    by_the_api_key = await device.post(
        f"/assistant/live/sessions/{session_id}/extend", headers=_as(api_secret)
    )

    assert (by_another_key.status_code, by_another_key.headers["x-lia-error"]) == (
        404,
        "session_not_found",
    )
    assert (by_the_api_key.status_code, by_the_api_key.headers["x-lia-error"]) == (
        401,
        "external_access_key_refused",
    )
    assert (await _record(owner)).session_id == session_id
    await device.post(
        f"/assistant/live/sessions/{session_id}/end", json={"outcome": "ended"}, headers=_as(first)
    )


async def test_a_browser_start_is_refused_beside_the_devices_session_and_the_reverse(
    async_engine: AsyncEngine, sources: Sources, vendor: _Vendor, device: httpx.AsyncClient
) -> None:
    """One voice session at a time (owner rule 2026-12-16): nothing starts beside an awake
    session; the person ends it on their word, and its door learns it at its next request."""
    owner = sources.main.owner_id
    secret = await _audio_key(async_engine, owner)
    opened = await device.post(
        "/assistant/live/sessions", json={"provider": "gemini"}, headers=_as(secret)
    )
    device_session = opened.json()["session_id"]

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await db.get(User, owner)
        assert user is not None
        with pytest.raises(LiveRefusedError) as refused:
            await LiveService(db).start(
                user, language="en", timezone="UTC", display_name="Alex", mode="direct"
            )
    assert refused.value.code == "session_in_progress"
    still = await device.post(
        f"/assistant/live/sessions/{device_session}/turns",
        json={"user_text": "still there?"},
        headers=_as(secret),
    )
    assert still.status_code == 204, still.text  # the device's session runs on, untouched

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await db.get(User, owner)
        assert user is not None
        await LiveService(db).end_current(user, language="en")  # « end this session »
    ended = await device.post(
        f"/assistant/live/sessions/{device_session}/turns",
        json={"user_text": "still there?"},
        headers=_as(secret),
    )
    assert (ended.status_code, ended.headers["x-lia-error"]) == (404, "session_not_found")

    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await db.get(User, owner)
        assert user is not None
        browser = await LiveService(db).start(
            user, language="en", timezone="UTC", display_name="Alex", mode="direct"
        )
    assert (await _record(owner)).external_grant_id is None
    refused_device = await device.post(
        "/assistant/live/sessions", json={"provider": "gemini"}, headers=_as(secret)
    )
    assert (refused_device.status_code, refused_device.headers["x-lia-error"]) == (
        409,
        "session_in_progress",
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await db.get(User, owner)
        assert user is not None
        await LiveService(db).end(
            user, browser.session_id, LiveEndRequest(outcome="ended"), language="en"
        )


async def test_a_revoked_key_is_refused_at_its_next_request(
    async_engine: AsyncEngine, sources: Sources, vendor: _Vendor, device: httpx.AsyncClient
) -> None:
    owner = sources.main.owner_id
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        issued = await keys.issue_audio_key(db, owner, label="Companion")
    opened = await device.post(
        "/assistant/live/sessions", json={"provider": "gemini"}, headers=_as(issued.secret)
    )
    session_id = opened.json()["session_id"]
    async with AsyncSession(async_engine) as db:
        await keys.revoke_audio_key(db, owner, issued.key.id)

    refused = await device.post(
        f"/assistant/live/sessions/{session_id}/end",
        json={"outcome": "ended"},
        headers=_as(issued.secret),
    )

    assert (refused.status_code, refused.headers["x-lia-error"]) == (
        401,
        "external_access_key_refused",
    )
    assert (await _record(owner)).session_id == session_id
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await db.get(User, owner)
        assert user is not None
        await LiveService(db).end(user, session_id, LiveEndRequest(outcome="ended"), language="en")
