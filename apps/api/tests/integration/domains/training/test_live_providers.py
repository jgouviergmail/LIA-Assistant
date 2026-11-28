"""Real SQL ownership and native provider HTTP for the private OpenAI, ElevenLabs and Fish wires."""

import json
from copy import deepcopy
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import FISHAUDIO_OFFICIAL_AUTHOR_ID, LIVE_PORTAL_VOICE
from src.core.exceptions import BaseAPIException
from src.core.i18n_live import get_live_phrases
from src.core.security.utils import encrypt_data
from src.domains.connectors.models import Connector, ConnectorStatus, ConnectorType
from src.domains.live.errors import LiveRefusedError
from src.domains.live.providers import PROVIDERS
from src.domains.live.schemas import LiveOfferRequest
from src.domains.live.service import LiveService
from src.domains.live.session_store import LiveSessionStore
from src.domains.telephony.client import ElevenLabsAgentsClient
from src.domains.training.controls import TrainingControls
from src.domains.training.live_closing import close_connection, release_closed_cache
from src.domains.training.live_offer_exchange import exchange_private_offer
from src.domains.training.live_offers import read_voice_offer
from src.domains.training.live_runtime import open_connection
from src.domains.training.live_schemas import (
    TrainingLiveClose,
    TrainingLiveConnection,
    TrainingLiveStart,
)
from src.domains.training.models import TrainingAttempt
from src.domains.training.schemas import ControlCommand
from src.domains.users.models import User
from src.infrastructure.cache import pricing_cache
from src.infrastructure.cache.pricing_cache import CachedModelPrice, PricingCacheData
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor, default_config
from tests.helpers.language_sessions import install_card
from tests.helpers.refusals import refusal_code
from tests.integration.domains.training.test_live_ownership import live_attempt as live_attempt

pytestmark = pytest.mark.integration


async def _connector(
    db: AsyncSession, owner: UUID, provider: ConnectorType, model: str, voice: str
) -> User:
    """Use an actual encrypted personal credential and native connector settings."""
    db.add(
        Connector(
            user_id=owner,
            connector_type=provider,
            status=ConnectorStatus.ACTIVE,
            scopes=[],
            credentials_encrypted=encrypt_data(json.dumps({"api_key": "inert-private-key"})),
            connector_metadata={"model": model, "voice": voice},
        )
    )
    await db.commit()
    user = await db.get(User, owner)
    assert user is not None
    # HTTP authenticates through the detached streaming dependency, not this SQL session.
    db.expunge(user)
    return user


async def _close(db: AsyncSession, owner: UUID, session: UUID, generation: int) -> None:
    await close_connection(
        db,
        owner,
        session,
        TrainingLiveClose(
            command_id=uuid4(), generation=generation, action="pause", transport_joined=True
        ),
    )
    await db.commit()
    await release_closed_cache(owner, session)


async def test_openai_private_offer_is_pinned_single_use_and_never_caches_private_words(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, attempt = live_attempt
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        PricingCacheData(
            {"gpt-live-1": CachedModelPrice(0.05, 0, 0, pricing_unit="per_audio_minute")}, 0.9, 1
        ),
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.GPT_LIVE, "gpt-live-1", "bossa")
        offer = await read_voice_offer(db, owner, enabled=True)
        assert offer.available and offer.transport == "webrtc"
        await db.commit()
        request = TrainingLiveStart(command_id=uuid4(), revision=2)
        connection = await open_connection(LiveService(db), user, attempt, request, language="en")
        assert connection.audio_transport == "webrtc" and connection.connection == "offer"
        assert connection.tool_names == [] and connection.delegation_tool_name == ""
        store = LiveSessionStore(await get_redis_cache())
        record = await store.get(owner)
        assert record and record.nonce == connection.credential and record.training_setup_digest
        assert not record.setup_inputs and "Synthetic rehearsal" not in record.to_json()
        seen: list[httpx.Request] = []

        async def receive(request: httpx.Request) -> httpx.Response:
            assert not db.in_transaction()
            async with AsyncSession(async_engine) as observer:
                assert (
                    await observer.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND state='idle in transaction'"
                        )
                    )
                    == 0
                )
            seen.append(request)
            body = json.loads(request.content)
            assert "Synthetic rehearsal" in body["session"]["instructions"]
            assert "send_to_lia" not in json.dumps(body)
            assert body["session"]["delegation"] == {"type": "client"}
            return httpx.Response(200, json={"transport": {"sdp": "v=0 private answer"}})

        def client(*, timeout: float) -> httpx.AsyncClient:
            return httpx.AsyncClient(
                base_url="https://api.openai.com/v1",
                transport=httpx.MockTransport(receive),
                timeout=timeout,
            )

        monkeypatch.setattr("src.domains.live.providers.openai_live.http_client", client)
        payload = LiveOfferRequest(credential=connection.credential, sdp="v=0 " + "offer" * 10)
        with pytest.raises(BaseAPIException):
            await LiveService(db).exchange_offer(
                user, connection.session_id, payload, language="en"
            )
        assert not seen
        connector = await db.scalar(select(Connector).where(Connector.user_id == owner))
        assert connector is not None
        connector.connector_metadata = {**(connector.connector_metadata or {}), "voice": "quartz"}
        await db.commit()
        with pytest.raises(BaseAPIException):
            await exchange_private_offer(
                LiveService(db), user, request.command_id, payload, language="en"
            )
        assert not seen
        await db.refresh(connector)
        connector.connector_metadata = {**(connector.connector_metadata or {}), "voice": "bossa"}
        await db.commit()
        answer = await exchange_private_offer(
            LiveService(db), user, request.command_id, payload, language="en"
        )
        assert answer.sdp == "v=0 private answer"
        with pytest.raises(BaseAPIException):
            await exchange_private_offer(
                LiveService(db), user, request.command_id, payload, language="en"
            )
        assert len(seen) == 1
        await _close(db, owner, request.command_id, connection.generation)


@pytest.mark.parametrize("live_attempt", ["language"], indirect=True)
@pytest.mark.parametrize(("partner", "voice"), [(None, "halo"), ("male", "vesper")])
async def test_an_openai_language_session_opens_and_exchanges_in_a_voice_of_its_language(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    partner: str | None,
    voice: str,
) -> None:
    """Each voice of this vendor has a language: British English is spoken in a British voice,
    not in the person's Brazilian one — and in a man's when the card says its partner is one
    (heard 2026-11-25: a woman of the quarter in a man's voice). The delayed offer names the
    same voice, so the digest the opening recorded still holds."""
    owner, attempt = live_attempt
    monkeypatch.setattr(
        pricing_cache,
        "_local_cache",
        PricingCacheData(
            {"gpt-live-1": CachedModelPrice(0.05, 0, 0, pricing_unit="per_audio_minute")}, 0.9, 1
        ),
    )
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.GPT_LIVE, "gpt-live-1", "bossa")
        await install_card(db, attempt, partner_gender=partner)
        await db.commit()
        request = TrainingLiveStart(command_id=uuid4(), revision=2)
        connection = await open_connection(LiveService(db), user, attempt, request, language="fr")
        assert connection.partner_voice_native
        voices: list[str] = []

        async def receive(sent: httpx.Request) -> httpx.Response:
            voices.append(json.loads(sent.content)["session"]["audio"]["output"]["voice"])
            return httpx.Response(200, json={"transport": {"sdp": "v=0 private answer"}})

        def client(*, timeout: float) -> httpx.AsyncClient:
            return httpx.AsyncClient(
                base_url="https://api.openai.com/v1",
                transport=httpx.MockTransport(receive),
                timeout=timeout,
            )

        monkeypatch.setattr("src.domains.live.providers.openai_live.http_client", client)
        payload = LiveOfferRequest(credential=connection.credential, sdp="v=0 " + "offer" * 10)
        answer = await exchange_private_offer(
            LiveService(db), user, request.command_id, payload, language="fr"
        )
        assert answer.sdp == "v=0 private answer"
        assert voices == [voice]
        await _close(db, owner, request.command_id, connection.generation)


async def test_elevenlabs_reuses_a_separate_verified_agent_and_never_patches_the_ordinary_one(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, attempt = live_attempt
    source = {
        "conversation_config": {
            "agent": {
                "prompt": {
                    "prompt": "PRIVATE ORDINARY PROMPT",
                    "tool_ids": ["phone"],
                    "llm": "fixture-model",
                    "knowledge_base": [{"id": "ordinary-document"}],
                }
            },
            "tts": {"model_id": "eleven_flash_v2_5", "voice_id": "fixture-voice"},
        }
    }
    managed: dict[str, object] = {}
    requests: list[tuple[str, str]] = []
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.ELEVENLABS_LIVE, "agent_ordinary", "agent")

        async def receive(request: httpx.Request) -> httpx.Response:
            assert not db.in_transaction()
            path = request.url.path
            requests.append((request.method, path))
            assert not (request.method == "PATCH" and path.endswith("agent_ordinary"))
            if path.endswith("/agents/agent_ordinary"):
                return httpx.Response(200, json=source)
            if path.endswith("/agents/create") or request.method == "PATCH":
                body = json.loads(request.content)
                assert "PRIVATE ORDINARY PROMPT" not in str(
                    body
                ) and "ordinary-document" not in str(body)
                managed.clear()
                managed.update(deepcopy(body))
                return httpx.Response(200, json={"agent_id": "agent_private"})
            if path.endswith("/agents/agent_private"):
                return httpx.Response(200, json=managed)
            if path.endswith("/conversation/get-signed-url"):
                assert request.url.params["agent_id"] == "agent_private"
                return httpx.Response(200, json={"signed_url": "wss://fixture.invalid/private"})
            raise AssertionError(f"Unexpected provider request: {request.method} {path}")

        def client(key: str) -> ElevenLabsAgentsClient:
            assert key == "inert-private-key"
            return ElevenLabsAgentsClient(key, transport=httpx.MockTransport(receive))

        monkeypatch.setattr(PROVIDERS[ConnectorType.ELEVENLABS_LIVE], "_client", client)
        for generation in (1, 2):
            row = await db.get(TrainingAttempt, attempt, populate_existing=True)
            assert row is not None
            revision = row.revision
            if generation > 1:
                await TrainingControls(db).apply(
                    owner,
                    attempt,
                    ControlCommand(command_id=uuid4(), revision=revision, action="resume"),
                )
                await db.commit()
                revision += 1
            command = uuid4()
            result = await open_connection(
                LiveService(db),
                user,
                attempt,
                TrainingLiveStart(command_id=command, revision=revision),
                language="en",
            )
            assert result.generation == generation and result.tool_names == []
            assert "Synthetic rehearsal" in json.dumps(result.setup)
            await _close(db, owner, command, generation)
        assert sum(path.endswith("/agents/create") for _, path in requests) == 1
        assert sum(method == "PATCH" for method, _ in requests) == 1


async def test_fishaudio_rehearses_on_a_separate_published_agent_and_never_touches_the_persons(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fourth provider rehearses like every other: no list names it, in or out."""
    owner, attempt = live_attempt
    person = "p" * 32
    vendor = FishAudioVendor(api_key="inert-private-key")
    vendor.add_tool({"name": "private", "tool_type": "client"}, tool_id="tool-private")
    config = default_config()
    config["prompt"]["system_prompt"] = "PRIVATE ORDINARY PROMPT"
    config["tools"]["tool_ids"] = ["tool-private"]
    vendor.add_agent(person, name="My agent", config=config)
    untouched = json.dumps(vendor.agents[person], sort_keys=True)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.FISHAUDIO_LIVE, person, LIVE_PORTAL_VOICE)
        offer = await read_voice_offer(db, owner, enabled=True)
        assert offer.available and offer.provider == "fishaudio" and offer.transport == "webrtc"
        await db.commit()

        def client(key: str) -> FishAudioAgentsClient:
            assert key == "inert-private-key"
            return FishAudioAgentsClient(key, transport=httpx.MockTransport(vendor))

        monkeypatch.setattr(PROVIDERS[ConnectorType.FISHAUDIO_LIVE], "_client", client)
        for generation in (1, 2):
            row = await db.get(TrainingAttempt, attempt, populate_existing=True)
            assert row is not None
            revision = row.revision
            if generation > 1:
                await TrainingControls(db).apply(
                    owner,
                    attempt,
                    ControlCommand(command_id=uuid4(), revision=revision, action="resume"),
                )
                await db.commit()
                revision += 1
            command = uuid4()
            result = await open_connection(
                LiveService(db),
                user,
                attempt,
                TrainingLiveStart(command_id=command, revision=revision),
                language="en",
            )
            assert result.generation == generation and result.tool_names == []
            session = vendor.sessions[json.loads(result.credential)["session_id"]]
            assert session["agent_id"] != person
            assert "Synthetic rehearsal" in session["request"]["overrides"]["system_prompt"]
            await _close(db, owner, command, generation)
        created = [agent for agent in vendor.agents if agent != person]
        assert len(created) == 1
        assert json.dumps(vendor.agents[person], sort_keys=True) == untouched
        assert "tool-private" not in json.dumps(vendor.live_config(created[0]))


@pytest.mark.parametrize("live_attempt", ["language"], indirect=True)
@pytest.mark.parametrize("spoken", ["fr", "en"])
async def test_a_language_session_speaks_its_language_whatever_the_persons_agent_speaks(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    spoken: str,
) -> None:
    """Production 2026-11-20: a French agent refused every English session. The empty
    agent is LIA's own: it speaks the practised language, the person's untouched."""
    owner, attempt = live_attempt
    person = "p" * 32
    vendor = FishAudioVendor(api_key="inert-private-key")
    config = default_config()
    config["voice"]["speaking_language"] = spoken
    config["asr"] = {"model": "deepgram:nova-3", "strict_language": True}
    vendor.add_agent(person, name="My agent", config=config)
    untouched = json.dumps(vendor.agents[person], sort_keys=True)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.FISHAUDIO_LIVE, person, LIVE_PORTAL_VOICE)
        _on_fish_workspace(monkeypatch, vendor)
        result = await open_connection(
            LiveService(db),
            user,
            attempt,
            TrainingLiveStart(command_id=uuid4(), revision=2),
            language="fr",
        )
        assert result.generation == 1
        session = vendor.sessions[json.loads(result.credential)["session_id"]]
        assert session["agent_id"] != person
        live = vendor.live_config(session["agent_id"])
        assert live["voice"]["speaking_language"] == "en"
        # The vendor's switch travels as it is: it holds the hearing to the language spoken.
        assert live["asr"]["strict_language"] is True
        # « clara » is a voice of the vendor's English speech model: it is kept, and native.
        assert live["voice"]["voice_id"] == "clara" and result.partner_voice_native
        assert json.dumps(vendor.agents[person], sort_keys=True) == untouched


@pytest.mark.parametrize("live_attempt", ["language"], indirect=True)
@pytest.mark.parametrize("readable", [True, False])
async def test_a_language_session_speaks_in_a_voice_of_its_language_or_says_it_has_none(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    readable: bool,
) -> None:
    """Heard 2026-11-25: the person's French voice spoke the practised language with a French
    accent, and a woman of the quarter spoke in a man's voice. The empty agent takes the
    vendor's own voice of the variant AND of the gender the card gives its partner — not the
    most used one — at a neutral pace; a library that cannot be read refuses nothing, and
    the connection says the voice is not native."""
    owner, attempt = live_attempt
    french, british, british_man = "f" * 32, "b" * 32, "c" * 32
    vendor = FishAudioVendor(api_key="inert-private-key")
    config = default_config()
    config["voice"] = {**config["voice"], "voice_id": french, "speed": 1.2}
    vendor.add_agent(_PERSON_AGENT, name="My agent", config=config)
    vendor.add_voice(french, languages=("fr",), task_count=65_000)
    for voice_id, gender, uses in ((british, "female", 1_400), (british_man, "male", 300)):
        vendor.add_voice(
            voice_id,
            languages=("en",),
            tags=("conversational", gender, "en-gb"),
            author_id=FISHAUDIO_OFFICIAL_AUTHOR_ID,
            task_count=uses,
        )
    if not readable:
        vendor.refusals[("GET", f"/model/{french}")] = 500
    untouched = json.dumps(vendor.agents[_PERSON_AGENT], sort_keys=True)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(
            db, owner, ConnectorType.FISHAUDIO_LIVE, _PERSON_AGENT, LIVE_PORTAL_VOICE
        )
        _on_fish_workspace(monkeypatch, vendor)
        await install_card(db, attempt, partner_gender="male")
        await db.commit()
        command = uuid4()
        result = await open_connection(
            LiveService(db),
            user,
            attempt,
            TrainingLiveStart(command_id=command, revision=2),
            language="fr",
        )
        session = vendor.sessions[json.loads(result.credential)["session_id"]]
        sound = vendor.live_config(session["agent_id"])["voice"]
        assert sound["speaking_language"] == "en"
        if readable:
            assert (sound["voice_id"], sound["speed"]) == (british_man, 1.0)
            assert result.partner_voice_native
        else:
            assert (sound["voice_id"], sound["speed"]) == (french, 1.2)
            assert not result.partner_voice_native
        assert json.dumps(vendor.agents[_PERSON_AGENT], sort_keys=True) == untouched
        await _close(db, owner, command, result.generation)


@pytest.mark.parametrize("live_attempt", ["language"], indirect=True)
@pytest.mark.parametrize("kept", [True, False])
async def test_an_elevenlabs_language_session_opens_only_on_an_agent_proven_in_its_language(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    kept: bool,
) -> None:
    """The empty agent is written in the practised language and read back before any
    credential: a workspace that did not keep it refuses the start, nothing is minted.
    It speaks in a voice of the person's library the vendor declares for that language."""
    owner, attempt = live_attempt
    source: dict[str, Any] = {
        "conversation_config": {
            "agent": {
                "language": "fr",
                "prompt": {"prompt": "PRIVATE ORDINARY PROMPT", "llm": "fixture-model"},
            },
            "tts": {"model_id": "eleven_v4_turbo", "voice_id": "fixture-voice", "speed": 1.15},
        }
    }
    library: list[dict[str, Any]] = [
        {"voice_id": "fixture-voice", "name": "Own", "labels": {"language": "fr"}},
        {
            "voice_id": "voice-british",
            "name": "British",
            "labels": {"language": "en"},
            "verified_languages": [{"language": "en", "locale": "en-GB"}],
        },
    ]
    managed: dict[str, Any] = {}
    signed: list[str] = []
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.ELEVENLABS_LIVE, "agent_ordinary", "agent")

        async def receive(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            assert not (request.method == "PATCH" and path.endswith("agent_ordinary"))
            if path.endswith("/agents/agent_ordinary"):
                return httpx.Response(200, json=source)
            if path.endswith("/agents/create"):
                body = json.loads(request.content)
                if not kept:
                    body["conversation_config"]["agent"]["language"] = "fr"
                managed.update(body)
                return httpx.Response(200, json={"agent_id": "agent_private"})
            if path.endswith("/agents/agent_private"):
                return httpx.Response(200, json=managed)
            if path.endswith("/conversation/get-signed-url"):
                signed.append(request.url.params["agent_id"])
                return httpx.Response(200, json={"signed_url": "wss://fixture.invalid/private"})
            raise AssertionError(f"Unexpected provider request: {request.method} {path}")

        def client(key: str) -> ElevenLabsAgentsClient:
            return ElevenLabsAgentsClient(key, transport=httpx.MockTransport(receive))

        async def voices(key: str) -> list[dict[str, Any]]:
            assert key == "inert-private-key"
            return library

        provider = PROVIDERS[ConnectorType.ELEVENLABS_LIVE]
        monkeypatch.setattr(provider, "_client", client)
        monkeypatch.setattr(provider, "_library_voices", voices)
        command = uuid4()
        start = open_connection(
            LiveService(db),
            user,
            attempt,
            TrainingLiveStart(command_id=command, revision=2),
            language="fr",
        )
        if kept:
            result = await start
            assert signed == ["agent_private"]
            assert managed["conversation_config"]["agent"]["language"] == "en"
            # The person's French voice gives way to the library's British one, at a
            # neutral pace; the connection says the voice is one of the language.
            spoken = managed["conversation_config"]["tts"]
            assert (spoken["voice_id"], spoken["speed"]) == ("voice-british", 1.0)
            assert result.partner_voice_native
            await _close(db, owner, command, result.generation)
        else:
            assert await refusal_code(start) == "language_live_agent_language"
            assert signed == []
        assert source["conversation_config"]["agent"]["language"] == "fr"


_PERSON_AGENT = "p" * 32


def _fish_workspace() -> FishAudioVendor:
    """A workspace holding the person's own agent, with what a rehearsal must never reach."""
    vendor = FishAudioVendor(api_key="inert-private-key")
    vendor.add_tool({"name": "private", "tool_type": "client"}, tool_id="tool-private")
    config = default_config()
    config["prompt"]["system_prompt"] = "PRIVATE ORDINARY PROMPT"
    config["tools"]["tool_ids"] = ["tool-private"]
    vendor.add_agent(_PERSON_AGENT, name="My agent", config=config)
    return vendor


def _on_fish_workspace(monkeypatch: pytest.MonkeyPatch, vendor: FishAudioVendor) -> None:
    """Run the registered provider's real client against the in-memory workspace."""

    def client(key: str) -> FishAudioAgentsClient:
        assert key == "inert-private-key"
        return FishAudioAgentsClient(key, transport=httpx.MockTransport(vendor))

    provider = PROVIDERS[ConnectorType.FISHAUDIO_LIVE]
    monkeypatch.setattr(provider, "_client", client)
    # The voice library lives on the same host: no request may leave for the real one.
    monkeypatch.setattr(provider, "_voice_library_transport", lambda: httpx.MockTransport(vendor))


async def _voice_start(
    db: AsyncSession, owner: UUID, user: User, attempt: UUID
) -> tuple[UUID, TrainingLiveConnection]:
    """Open the rehearsal's voice as the browser does, resuming a paused rehearsal first."""
    row = await db.get(TrainingAttempt, attempt, populate_existing=True)
    assert row is not None
    revision = row.revision
    if row.phase == "paused":
        await TrainingControls(db).apply(
            owner, attempt, ControlCommand(command_id=uuid4(), revision=revision, action="resume")
        )
        await db.commit()
        revision += 1
    command = uuid4()
    connection = await open_connection(
        LiveService(db),
        user,
        attempt,
        TrainingLiveStart(command_id=command, revision=revision),
        language="en",
    )
    return command, connection


async def _recorded_agent(db: AsyncSession, owner: UUID) -> dict[str, object]:
    """What the connector records of its rehearsal agent, read back from the database."""
    connector = await db.scalar(
        select(Connector)
        .where(Connector.user_id == owner)
        .execution_options(populate_existing=True)
    )
    assert connector is not None
    state = (connector.connector_metadata or {}).get("training_live_agent")
    assert isinstance(state, dict)
    return state


async def test_fishaudio_rebuilds_the_rehearsal_agent_the_workspace_no_longer_holds(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production 2026-11-18: the agent LIA had built was deleted on the portal, every start died."""
    owner, attempt = live_attempt
    vendor = _fish_workspace()
    untouched = json.dumps(vendor.agents[_PERSON_AGENT], sort_keys=True)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(
            db, owner, ConnectorType.FISHAUDIO_LIVE, _PERSON_AGENT, LIVE_PORTAL_VOICE
        )
        _on_fish_workspace(monkeypatch, vendor)
        command, first = await _voice_start(db, owner, user, attempt)
        await _close(db, owner, command, first.generation)
        built = str((await _recorded_agent(db, owner))["agent_id"])
        assert built in vendor.agents

        del vendor.agents[built]

        command, second = await _voice_start(db, owner, user, attempt)
        rebuilt = vendor.sessions[json.loads(second.credential)["session_id"]]["agent_id"]
        assert rebuilt not in {built, _PERSON_AGENT}
        assert "Synthetic rehearsal" in (
            vendor.sessions[json.loads(second.credential)["session_id"]]["request"]["overrides"][
                "system_prompt"
            ]
        )
        # The agent built in its place is as empty as the first, and the record names it.
        assert "tool-private" not in json.dumps(vendor.live_config(rebuilt))
        # On the portal it says what it is, in the person's language; theirs says nothing of LIA's.
        assert vendor.agents[rebuilt]["description"] == (
            get_live_phrases("en")["rehearsal_agent_description"]
        )
        assert vendor.agents[_PERSON_AGENT]["description"] == ""
        assert await _recorded_agent(db, owner) == {
            "status": "ready",
            "agent_id": rebuilt,
            "marker": vendor.agents[rebuilt]["name"].removeprefix("LIA rehearsal "),
        }
        await _close(db, owner, command, second.generation)

        # The next start runs on that agent: one absence builds one agent, not one per start.
        command, third = await _voice_start(db, owner, user, attempt)
        assert vendor.sessions[json.loads(third.credential)["session_id"]]["agent_id"] == rebuilt
        await _close(db, owner, command, third.generation)
        assert [agent for agent in vendor.agents if agent != _PERSON_AGENT] == [rebuilt]
        assert json.dumps(vendor.agents[_PERSON_AGENT], sort_keys=True) == untouched


@pytest.mark.parametrize("status", [500, 429])
async def test_a_vendor_failure_while_preparing_the_agent_is_a_refusal_the_person_reads(
    async_engine: AsyncEngine,
    live_attempt: tuple[UUID, UUID],
    monkeypatch: pytest.MonkeyPatch,
    status: int,
) -> None:
    """A vendor that fails says nothing of the agent: nothing is rebuilt, and no 500 leaves."""
    owner, attempt = live_attempt
    vendor = _fish_workspace()
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(
            db, owner, ConnectorType.FISHAUDIO_LIVE, _PERSON_AGENT, LIVE_PORTAL_VOICE
        )
        _on_fish_workspace(monkeypatch, vendor)
        command, first = await _voice_start(db, owner, user, attempt)
        await _close(db, owner, command, first.generation)
        recorded = await _recorded_agent(db, owner)

        vendor.refusals[("GET", "/versions")] = status
        with pytest.raises(LiveRefusedError) as refusal:
            await _voice_start(db, owner, user, attempt)
        assert refusal.value.code == "provider_refused"
        assert refusal.value.status_code == 422
        # The vendor's own words never reach the person: the failure's type alone does.
        assert "refused by the test" not in json.dumps(refusal.value.detail)
        await db.rollback()

        assert await _recorded_agent(db, owner) == recorded
        assert [agent for agent in vendor.agents if agent != _PERSON_AGENT] == [
            recorded["agent_id"]
        ]
        # The rehearsal is not spent: once the vendor answers again, the same agent serves.
        command, again = await _voice_start(db, owner, user, attempt)
        session = vendor.sessions[json.loads(again.credential)["session_id"]]
        assert session["agent_id"] == recorded["agent_id"]
        await _close(db, owner, command, again.generation)


async def test_the_persons_own_agent_unpublished_is_said_in_its_own_words(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Theirs to publish on the portal: the start says so, never a generic refusal."""
    owner, attempt = live_attempt
    vendor = FishAudioVendor(api_key="inert-private-key")
    vendor.add_agent(_PERSON_AGENT, name="My agent", published=False)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(
            db, owner, ConnectorType.FISHAUDIO_LIVE, _PERSON_AGENT, LIVE_PORTAL_VOICE
        )
        _on_fish_workspace(monkeypatch, vendor)
        with pytest.raises(LiveRefusedError) as refusal:
            await _voice_start(db, owner, user, attempt)
        assert refusal.value.code == "agent_unpublished"
        await db.rollback()
        # Nothing was created, and the refusal leaves a later start free to build.
        assert list(vendor.agents) == [_PERSON_AGENT]
        assert (await _recorded_agent(db, owner))["status"] == "refused"


async def test_elevenlabs_rebuilds_the_rehearsal_agent_the_workspace_no_longer_holds(
    async_engine: AsyncEngine, live_attempt: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same absence on the other agent-bound provider: one rule, no provider named."""
    owner, attempt = live_attempt
    source = {
        "conversation_config": {
            "agent": {"prompt": {"prompt": "PRIVATE ORDINARY PROMPT", "llm": "fixture-model"}},
            "tts": {"model_id": "eleven_flash_v2_5", "voice_id": "fixture-voice"},
        }
    }
    managed: dict[str, dict[str, object]] = {}
    created: list[str] = []
    connected: list[str] = []
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        user = await _connector(db, owner, ConnectorType.ELEVENLABS_LIVE, "agent_ordinary", "agent")

        async def receive(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            assert not (request.method == "PATCH" and path.endswith("agent_ordinary"))
            if path.endswith("/agents/agent_ordinary"):
                return httpx.Response(200, json=source)
            if path.endswith("/agents/create"):
                created.append(f"agent_private_{len(created) + 1}")
                managed[created[-1]] = deepcopy(json.loads(request.content))
                return httpx.Response(200, json={"agent_id": created[-1]})
            if path.endswith("/conversation/get-signed-url"):
                connected.append(request.url.params["agent_id"])
                return httpx.Response(200, json={"signed_url": "wss://fixture.invalid/private"})
            agent_id = path.rsplit("/", 1)[-1]
            if agent_id not in managed:
                return httpx.Response(404, json={"detail": {"status": "not_found"}})
            if request.method == "PATCH":
                managed[agent_id] = deepcopy(json.loads(request.content))
            return httpx.Response(200, json=managed[agent_id])

        def client(key: str) -> ElevenLabsAgentsClient:
            return ElevenLabsAgentsClient(key, transport=httpx.MockTransport(receive))

        monkeypatch.setattr(PROVIDERS[ConnectorType.ELEVENLABS_LIVE], "_client", client)
        command, first = await _voice_start(db, owner, user, attempt)
        await _close(db, owner, command, first.generation)
        assert (await _recorded_agent(db, owner))["agent_id"] == "agent_private_1"

        del managed["agent_private_1"]

        command, second = await _voice_start(db, owner, user, attempt)
        await _close(db, owner, command, second.generation)
        assert created == ["agent_private_1", "agent_private_2"]
        assert connected == ["agent_private_1", "agent_private_2"]
        assert (await _recorded_agent(db, owner))["agent_id"] == "agent_private_2"
        assert "PRIVATE ORDINARY PROMPT" not in json.dumps(managed["agent_private_2"])
        # This vendor's agent carries a name only: no field its API was not measured to take.
        assert "description" not in managed["agent_private_2"]
