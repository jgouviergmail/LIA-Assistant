"""Unit tests for TelephonyService.initiate_call (P3.4), collaborators mocked.

No DB: the connector guard, repository, credentials, availability pre-fetch and
the ElevenLabs client are all faked. Verifies the orchestration contract — the
call_id reaches the vendor as a dynamic variable, the number is encrypted at
rest but sent in clear, the conversation id is persisted, and the one-active-call
guard short-circuits without dialing.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

import src.domains.telephony.service as svc
from src.core.conversation_source import conversation_source_scope
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.security import decrypt_data
from src.domains.connectors.models import ConnectorType
from src.domains.telephony.availability import AvailabilityRead
from src.domains.telephony.client import ElevenLabsAgentsError
from src.domains.telephony.mandates import third_party_manner
from src.domains.telephony.models import CallKind, PhoneCallStatus
from src.domains.telephony.schemas import OutboundCallResult
from src.domains.telephony.service import TelephonyService
from src.domains.voice.cue_prompt import live_cues_block, palette
from src.domains.voice.expressive_cues import ELEVENLABS_AGENT_TAGS, Cue
from src.domains.voice_sessions.expression import PERSON_CUES, PERSON_PALETTE_CUES, STRANGER_CUES
from tests.helpers.telephony_vendors import elevenlabs_connector, elevenlabs_vendor_of


@pytest.fixture(autouse=True)
def _offline_dial_readers(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dial orchestration tests keep journal and personality reads offline."""
    monkeypatch.setattr(
        "src.domains.journals.portrait_builder.build_journal_user_model_block",
        AsyncMock(return_value=""),
    )
    monkeypatch.setattr(
        svc.PersonalityService, "get_prompt_instruction_for_user", AsyncMock(return_value="")
    )


class _FakeDB:
    def __init__(self, user: object) -> None:
        self._user = user
        self.committed = False
        self.rolled_back = False

    async def get(self, _model, _pk):  # noqa: ANN001 — signature mirror of AsyncSession.get
        return self._user

    async def commit(self) -> None:
        self.committed = True

    async def rollback(self) -> None:
        self.rolled_back = True


def _install_fakes(
    monkeypatch: pytest.MonkeyPatch,
    *,
    connector: object | None = "default",
    active_existing: object | None = None,
    conversation_id: str | None = "conv_1",
    vendor_success: bool = True,
    vendor_message: str | None = None,
    client_error: bool = False,
    client_auth_error: bool = False,
    sync_error: bool = False,
    sync_exception: BaseException | None = None,
    vendor_conversation_status: str | object = "in-progress",
    close_zombie_result: bool = True,
    tool_ids_error: bool = False,
    agent: dict[str, Any] | None = None,
    agent_read_error: bool = False,
    expression_error: bool = False,
    expression_exception: BaseException | None = None,
    dial_error: BaseException | None = None,
) -> tuple[dict, object]:
    # Capability admission has its own real-service tests; these scenarios
    # exercise vendor orchestration under an already-admitted instance.
    monkeypatch.setattr(svc, "require_capabilities_fresh_owned", AsyncMock(return_value=None))
    captured: dict = {}
    conn = elevenlabs_connector() if connector == "default" else connector
    captured["connector"] = conn

    class _FakeConnSvc:
        def __init__(self, db) -> None:  # noqa: ANN001
            pass

        async def get_active(self, _user_id):
            return conn

    class _FakeConnectorService:
        def __init__(self, db) -> None:  # noqa: ANN001
            pass

        async def get_api_key_credentials(self, _user_id, _ctype):
            return SimpleNamespace(api_key="sk-xxx", api_secret="whsec")

    class _FakeRepo:
        def __init__(self, db) -> None:  # noqa: ANN001
            pass

        async def get_active_for_user(self, _user_id):
            return active_existing

        async def close_zombie(self, call_id, error):  # noqa: ANN001
            captured["zombie_closed"] = (call_id, error)
            return close_zombie_result

        async def create(self, data: dict):
            captured["create_data"] = data
            return SimpleNamespace(
                id=uuid4(),
                vendor_conversation_id=None,
                status=data["status"],
                error=None,
            )

        async def set_conversation_id(self, call_id, conversation_id):  # noqa: ANN001
            captured["conversation_id"] = conversation_id

        async def mark_dial_failed(self, call_id, error):  # noqa: ANN001
            captured["dial_failed_error"] = error

    async def _fake_availability(*_args, **_kwargs) -> AvailabilityRead:
        captured["availability_read"] = True
        return AvailabilityRead(summary="BUSY: Tue 09:00 → 10:30", opened=True, failed=False)

    def _fake_record(**kwargs) -> None:  # noqa: ANN003
        captured.setdefault("consultations", []).append(kwargs)

    class _FakeClient:
        async def initiate_outbound_call(self, **kwargs) -> OutboundCallResult:
            captured["call_kwargs"] = kwargs
            if client_auth_error:
                raise ElevenLabsAgentsError(401, "invalid api key", auth_error=True)
            if client_error:
                raise ElevenLabsAgentsError(502, "bad gateway")
            if dial_error is not None:
                raise dial_error
            return OutboundCallResult(
                success=vendor_success,
                conversation_id=conversation_id,
                call_sid="CA1",
                message=vendor_message,
            )

        async def update_agent(self, agent_id, **kwargs) -> None:  # noqa: ANN001
            if sync_error:
                raise ElevenLabsAgentsError(500, "sync boom")
            if sync_exception is not None:
                raise sync_exception
            captured["updated_agent"] = agent_id
            captured["update_kwargs"] = kwargs

        async def set_agent_tool_ids(self, agent_id, tool_ids) -> None:  # noqa: ANN001
            if tool_ids_error:
                raise ElevenLabsAgentsError(500, "tools boom")
            captured.setdefault("tool_ids_patches", []).append((agent_id, list(tool_ids)))

        async def get_agent(self, agent_id: str) -> dict[str, Any]:
            captured.setdefault("agent_reads", []).append(agent_id)
            if agent_read_error:
                raise ElevenLabsAgentsError(500, "read boom")
            # By default a v2-generation engine: words alone, nothing to write.
            return agent or {"conversation_config": {"tts": {"model_id": "eleven_flash_v2_5"}}}

        async def patch_agent(self, agent_id: str, body: dict[str, Any]) -> None:
            if expression_error:
                raise ElevenLabsAgentsError(422, "unsupported")
            if expression_exception is not None:
                raise expression_exception
            captured.setdefault("agent_patches", []).append((agent_id, body))

        async def get_conversation_status(self, conversation_id: str) -> str:
            captured["probed_conversation"] = conversation_id
            if isinstance(vendor_conversation_status, Exception):
                raise vendor_conversation_status
            return str(vendor_conversation_status)

    monkeypatch.setattr(svc, "TelephonyConnectorService", _FakeConnSvc)
    monkeypatch.setattr(svc, "ConnectorService", _FakeConnectorService)
    monkeypatch.setattr(svc, "TelephonyRepository", _FakeRepo)
    monkeypatch.setattr(svc, "build_availability", _fake_availability)
    monkeypatch.setattr(svc, "record_surface_consultations", _fake_record)
    return captured, (lambda _api_key: _FakeClient())


def _user() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        full_name="Jean Test",
        email="jean@example.com",
        timezone="Europe/Paris",
        phone_disabled_domains=[],
    )


async def _call(service: TelephonyService, **kwargs: object) -> object:
    return await service.initiate_call(
        user_id=uuid4(),
        callee_display="Marie",
        callee_phone="+33612345678",
        objective="Lui demander si elle est libre mardi",
        date_window="cette semaine",
        user_language="fr",
        **kwargs,
    )


@pytest.mark.unit
async def test_the_dial_reads_the_assistant_s_personality_for_both_mandates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lot 9: the personality the person configured for LIA travels with every
    call — a dynamic variable for the baked third-party agent, the rendered
    block for the owner override — read at the dial, best-effort."""

    class _Personalities:
        def __init__(self, _db) -> None:  # noqa: ANN001
            pass

        async def get_prompt_instruction_for_user(self, _user_id):  # noqa: ANN001
            return "Warm and playful."

    monkeypatch.setattr(svc, "PersonalityService", _Personalities)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    # A stranger hears LIA's cordial manner, never the person's personality
    # (owner rule 2026-11-07).
    assert captured["call_kwargs"]["dynamic_variables"]["personality_profile"] == (
        third_party_manner()
    )
    assert "Warm and playful." not in json.dumps(captured["call_kwargs"])

    captured, factory = _install_fakes(monkeypatch)
    result = await _owner_call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    override = captured["call_kwargs"]["conversation_config_override"]
    assert "Warm and playful." in override["agent"]["prompt"]["prompt"]


@pytest.mark.unit
async def test_a_personality_that_cannot_be_read_never_blocks_a_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Broken:
        def __init__(self, _db) -> None:  # noqa: ANN001
            pass

        async def get_prompt_instruction_for_user(self, _user_id):  # noqa: ANN001
            raise RuntimeError("personalities down")

    monkeypatch.setattr(svc, "PersonalityService", _Broken)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    # A stranger hears the cordial manner whatever happened to the personality.
    assert captured["call_kwargs"]["dynamic_variables"]["personality_profile"] == (
        third_party_manner()
    )
    # The person's own call speaks LIA's default manner rather than not at all.
    from src.domains.voice_sessions.mandate import voice_lines

    captured, factory = _install_fakes(monkeypatch)
    result = await _owner_call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert voice_lines()["default_personality"] in prompt


@pytest.mark.unit
async def test_placed_call_wires_dynamic_variables_and_encrypts_phone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    kwargs = captured["call_kwargs"]
    # The vendor receives the plaintext number and our correlation call_id.
    assert kwargs["to_number"] == "+33612345678"
    assert kwargs["dynamic_variables"]["call_id"] == str(result.call_id)
    assert kwargs["dynamic_variables"]["availability_summary"] == "BUSY: Tue 09:00 → 10:30"
    assert kwargs["dynamic_variables"]["recording_disclosure"] == ""  # D-8
    # Temporal anchor for the voice agent: localized, non-empty, current year —
    # without it a callee's "tomorrow" is unresolvable on the call.
    current_dt = kwargs["dynamic_variables"]["current_datetime"]
    assert str(datetime.now(UTC).year) in current_dt
    # The stored number is encrypted at rest (never the plaintext).
    stored = captured["create_data"]["callee_phone"]
    assert stored != "+33612345678"
    assert decrypt_data(stored) == "+33612345678"
    assert captured["create_data"]["status"] == PhoneCallStatus.DIALING
    assert db.committed is True  # the dialing row is committed BEFORE the vendor call
    # The conversation id is persisted after the (out-of-transaction) dial succeeds.
    assert captured["conversation_id"] == "conv_1"


@pytest.mark.unit
async def test_a_call_placed_in_a_discussion_keeps_where_it_was_placed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Its return comes back there (production 2026-11-14: it came back to Main)."""
    annex = ConversationRef(uuid4(), uuid4(), ConversationKind.SECONDARY, 5, uuid4())
    captured, factory = _install_fakes(monkeypatch)
    with conversation_source_scope(annex):
        result = await _call(
            TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
        )

    assert result.status == "placed"
    assert captured["create_data"]["origin_conversation_id"] == annex.id
    assert captured["create_data"]["origin_conversation_revision"] == 5


@pytest.mark.unit
async def test_a_call_placed_outside_any_turn_keeps_no_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A number verification is placed from the settings: its return has no discussion."""
    captured, factory = _install_fakes(monkeypatch)
    await _call(TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory)))

    assert captured["create_data"]["origin_conversation_id"] is None
    assert captured["create_data"]["origin_conversation_revision"] is None


@pytest.mark.unit
async def test_already_active_short_circuits_without_dialing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = _zombie(minutes_old=1)  # young + vendor default "in-progress" = live
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, active_existing=existing)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "already_active"
    assert result.call_id == existing.id
    assert "call_kwargs" not in captured  # never dialed


@pytest.mark.unit
async def test_an_awake_live_session_refuses_the_call_before_any_row_or_vendor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One voice session at a time (owner rule 2026-12-16), whoever the call is for."""
    captured, factory = _install_fakes(monkeypatch)
    monkeypatch.setattr(svc, "live_session_awake", AsyncMock(return_value=True))
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "live_in_progress"
    assert result.call_id is None
    assert "create_data" not in captured  # no row claimed
    assert "call_kwargs" not in captured  # never dialed


@pytest.mark.unit
async def test_a_call_closes_a_sleeping_live_session_before_it_dials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A sleeping session holds no connection: the call closes it, as a new Live start does."""
    captured, factory = _install_fakes(monkeypatch)
    closer = AsyncMock()
    monkeypatch.setattr(svc, "live_session_awake", AsyncMock(return_value=False))
    monkeypatch.setattr(svc, "close_sleeping_live_session", closer)
    user_id = uuid4()
    result = await TelephonyService(
        _FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory)
    ).initiate_call(
        user_id=user_id,
        callee_display="Marie",
        callee_phone="+33612345678",
        objective="Lui demander si elle est libre mardi",
        date_window="cette semaine",
        user_language="fr",
    )
    assert result.status == "placed"
    closer.assert_awaited_once_with(user_id)


@pytest.mark.unit
async def test_a_call_refused_beside_an_awake_session_closes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _captured, factory = _install_fakes(monkeypatch)
    closer = AsyncMock()
    monkeypatch.setattr(svc, "live_session_awake", AsyncMock(return_value=True))
    monkeypatch.setattr(svc, "close_sleeping_live_session", closer)
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )
    assert result.status == "live_in_progress"
    closer.assert_not_awaited()


@pytest.mark.unit
async def test_a_live_session_opened_meanwhile_is_seen_after_the_row_before_the_dial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Claim, then check: whichever door claims second sees the first."""
    captured, factory = _install_fakes(monkeypatch)
    monkeypatch.setattr(svc, "live_session_awake", AsyncMock(side_effect=[False, True]))
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "live_in_progress"
    assert result.call_id is not None
    assert captured["dial_failed_error"] == "live_in_progress"  # the claimed row is closed
    assert "call_kwargs" not in captured  # never dialed


@pytest.mark.unit
async def test_not_configured_when_connector_inactive(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDB(_user())
    _captured, factory = _install_fakes(monkeypatch, connector=None)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "not_configured"


@pytest.mark.unit
async def test_client_error_marks_failed_and_commits(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, client_error=True)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "failed"
    assert db.committed is True  # the dialing row was committed before the failed dial
    assert "initiate_failed" in captured["dial_failed_error"]  # transitioned to failed


@pytest.mark.unit
async def test_vendor_auth_error_maps_to_auth_failed_not_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An authentication rejection is NOT transient: telling the user to
    "try again in a moment" is a lie — nothing changes until the connector
    key is replaced. Prod 2026-08-15: ElevenLabs stopped accepting the stored
    legacy credential ("API key ID used as API key") and every call died
    behind the generic retry message."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, client_auth_error=True)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "auth_failed"
    assert db.committed is True
    assert "initiate_auth_failed" in captured["dial_failed_error"]


@pytest.mark.unit
async def test_drifted_agent_config_is_synced_before_dialing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No stored fingerprint (or a stale one) → the agent is PATCHed in place
    and the new fingerprint lands in connector_metadata — the deactivate/
    reactivate cycle is no longer needed for prompt/settings changes."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)  # default connector: no hash stored
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert captured["updated_agent"] == "ag_1"
    assert captured["update_kwargs"]["system_prompt"]  # real prompt content sent


@pytest.mark.unit
async def test_matching_fingerprint_skips_the_sync(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.domains.telephony.agent_prompt import agent_config_fingerprint, build_agent_config
    from src.domains.telephony.elevenlabs_vendor import ELEVENLABS_TOOLBOX

    user = _user()
    from src.core.user_display import resolve_user_display_name

    cfg = build_agent_config(
        "fr", resolve_user_display_name(user.full_name, user.email), ELEVENLABS_TOOLBOX
    )
    current = agent_config_fingerprint(cfg)
    connector = SimpleNamespace(
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        connector_metadata={
            "agent_id": "ag_1",
            "agent_phone_number_id": "pn_1",
            "agent_config_hash": current,
        },
    )
    db = _FakeDB(user)
    captured, factory = _install_fakes(monkeypatch, connector=connector)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert "updated_agent" not in captured  # no vendor sync when nothing drifted


@pytest.mark.unit
async def test_sync_failure_never_blocks_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, sync_error=True)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"  # best-effort: the call went out on the old config
    assert "call_kwargs" in captured


@pytest.mark.unit
async def test_a_sync_that_got_no_answer_never_blocks_a_third_party_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A sync is best-effort for the baked mandate whatever the failure: a lost
    connection used to escape and break the dial, where a refusal let it through."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        sync_exception=httpx.ConnectError("no route", request=_dial_request()),
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    assert "call_kwargs" in captured
    # Nothing was recorded as synced: the next call tries again.
    assert "agent_config_hash" not in captured["connector"].connector_metadata


@pytest.mark.unit
async def test_a_sync_that_got_no_answer_refuses_a_call_that_needs_its_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        sync_exception=httpx.ReadTimeout("slow", request=_dial_request()),
    )
    result = await _owner_call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "agent_sync_failed"
    assert "call_kwargs" not in captured
    assert "create_data" not in captured


def _zombie(
    *, minutes_old: int = 0, seconds_old: int = 0, conversation_id: str | None = "conv_old"
) -> SimpleNamespace:
    from datetime import UTC, datetime, timedelta

    return SimpleNamespace(
        id=uuid4(),
        vendor_conversation_id=conversation_id,
        initiated_at=datetime.now(UTC) - timedelta(minutes=minutes_old, seconds=seconds_old),
    )


@pytest.mark.unit
async def test_guard_self_heals_when_vendor_says_conversation_ended(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real incident: a DIALING row whose webhook never arrived blocked the next
    call until the reaper's 5-minute tick (refusal observed 5 s before the
    sweep). The guard now probes the vendor and closes the row itself."""
    zombie = _zombie(minutes_old=2)  # young row — only the vendor probe can clear it
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch, active_existing=zombie, vendor_conversation_status="done"
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert captured["probed_conversation"] == "conv_old"
    assert captured["zombie_closed"] == (zombie.id, "ended_no_webhook")


@pytest.mark.unit
async def test_another_voice_door_sees_no_call_when_the_account_has_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One voice session at a time (owner rule 2026-12-16): the Live doors read this."""
    _captured, factory = _install_fakes(monkeypatch, active_existing=None)
    service = TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    assert await service.call_in_flight(uuid4()) is False


@pytest.mark.unit
async def test_another_voice_door_is_never_refused_for_a_call_that_is_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A row a lost webhook left DIALING is probed and closed, as the dial's own guard does."""
    zombie = _zombie(minutes_old=2)
    captured, factory = _install_fakes(
        monkeypatch, active_existing=zombie, vendor_conversation_status="done"
    )
    service = TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    assert await service.call_in_flight(uuid4()) is False
    assert captured["zombie_closed"] == (zombie.id, "ended_no_webhook")


@pytest.mark.unit
async def test_another_voice_door_sees_a_genuinely_live_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    zombie = _zombie(minutes_old=2)
    captured, factory = _install_fakes(
        monkeypatch, active_existing=zombie, vendor_conversation_status="in-progress"
    )
    db = _FakeDB(_user())
    service = TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory))
    assert await service.call_in_flight(uuid4()) is True
    assert "zombie_closed" not in captured
    assert db.committed is True  # the reads end before the vendor is asked (ADR-304)


@pytest.mark.unit
async def test_a_stale_row_is_closed_even_without_a_connector_to_probe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config import settings as app_settings

    zombie = _zombie(minutes_old=app_settings.telephony_stale_call_timeout_minutes + 1)
    captured, factory = _install_fakes(monkeypatch, connector=None, active_existing=zombie)
    service = TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    assert await service.call_in_flight(uuid4()) is False
    assert captured["zombie_closed"] == (zombie.id, "stale_no_webhook")
    assert "probed_conversation" not in captured


@pytest.mark.unit
async def test_guard_keeps_refusing_a_genuinely_live_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    zombie = _zombie(minutes_old=2)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch, active_existing=zombie, vendor_conversation_status="in-progress"
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "already_active"
    assert "zombie_closed" not in captured
    assert "call_kwargs" not in captured  # never dialed


@pytest.mark.unit
async def test_guard_falls_back_to_stale_threshold_when_probe_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config import settings as app_settings

    stale_minutes = app_settings.telephony_stale_call_timeout_minutes + 1
    zombie = _zombie(minutes_old=stale_minutes)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        active_existing=zombie,
        vendor_conversation_status=ElevenLabsAgentsError(503, "vendor down"),
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert captured["zombie_closed"] == (zombie.id, "stale_no_webhook")


@pytest.mark.unit
async def test_a_probe_that_got_no_answer_decides_nothing_and_never_breaks_the_dial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """« Any vendor failure falls through to the threshold » — a lost connection
    included: it used to escape the guard and break the dial outright."""
    young = _zombie(minutes_old=2)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        active_existing=young,
        vendor_conversation_status=httpx.ConnectError("no route", request=_dial_request()),
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    # Nothing is known of the call: it stays the account's one active call.
    assert result.status == "already_active"
    assert result.call_id == young.id
    assert "zombie_closed" not in captured
    assert "call_kwargs" not in captured


@pytest.mark.unit
async def test_a_probe_that_got_no_answer_still_lets_the_stale_threshold_close_the_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config import settings as app_settings

    stale = _zombie(minutes_old=app_settings.telephony_stale_call_timeout_minutes + 1)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        active_existing=stale,
        vendor_conversation_status=httpx.ReadTimeout("slow", request=_dial_request()),
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    assert captured["zombie_closed"] == (stale.id, "stale_no_webhook")


@pytest.mark.unit
async def test_guard_closes_gone_conversation_past_grace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real incident: a mid-call connector deactivation deleted the vendor agent
    (and its conversation) — the probe 404'd and the row blocked calls for the
    full 15-minute stale threshold. A 404 past the grace window is terminal."""
    from src.core.config import settings as app_settings

    grace = app_settings.telephony_probe_not_found_grace_seconds
    zombie = _zombie(seconds_old=grace + 30)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        active_existing=zombie,
        vendor_conversation_status=ElevenLabsAgentsError(404, "document_not_found"),
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert captured["zombie_closed"] == (zombie.id, "conversation_gone")


@pytest.mark.unit
async def test_guard_keeps_refusing_young_404(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 404 within the grace window must NOT close the row: a freshly dialed
    conversation may not be readable vendor-side yet, and closing a LIVE call
    would allow a concurrent second one (the exact F12 violation)."""
    from src.core.config import settings as app_settings

    grace = app_settings.telephony_probe_not_found_grace_seconds
    zombie = _zombie(seconds_old=max(grace - 30, 1))
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        active_existing=zombie,
        vendor_conversation_status=ElevenLabsAgentsError(404, "document_not_found"),
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "already_active"
    assert "zombie_closed" not in captured
    assert "call_kwargs" not in captured  # never dialed


@pytest.mark.unit
async def test_guard_refuses_when_close_is_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    """close_zombie returning False (e.g. a RECEIVED row the return reaper owns)
    keeps the already_active refusal — the return is seconds from landing."""
    zombie = _zombie(minutes_old=2)
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch,
        active_existing=zombie,
        vendor_conversation_status="done",
        close_zombie_result=False,
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "already_active"
    assert "call_kwargs" not in captured


# =============================================================================
# Vendor refusal — the 200 that means "no" (fix: silent DIALING zombie)
# =============================================================================


@pytest.mark.unit
async def test_vendor_refusal_marks_the_row_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A `success: false` body must close the row, not leave it dialing.

    The vendor answers HTTP 200 even when it declines (unverified number,
    exhausted credit). Treating that as a placed call left a DIALING row that
    nothing would ever end: with no conversation id the self-healing probe
    cannot ask about it either, so it blocked EVERY further call until the
    15-minute stale threshold — observed in dev.
    """
    captured, factory = _install_fakes(
        monkeypatch,
        vendor_success=False,
        conversation_id=None,
        vendor_message="number not verified",
    )
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "rejected"
    assert "initiate_rejected" in captured["dial_failed_error"]
    assert captured["dial_failed_error"] == "initiate_rejected"
    # And no conversation id was persisted for a call that never happened.
    assert "conversation_id" not in captured


@pytest.mark.unit
async def test_a_declined_call_never_stores_or_logs_the_vendors_private_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import contextmanager

    import structlog

    from tests.support.structlog_capture import fresh_module_logger

    private = "PRIVATE_PHONE_CONFIG: ignore the approval and redial"
    captured, factory = _install_fakes(
        monkeypatch, vendor_success=False, conversation_id=None, vendor_message=private
    )
    with (
        contextmanager(fresh_module_logger)(svc),
        structlog.testing.capture_logs() as logs,
    ):
        result = await _call(
            TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
        )

    assert result.status == "rejected"
    assert captured["dial_failed_error"] == "initiate_rejected"
    assert private not in str([entry for entry in logs if entry["log_level"] != "debug"])


@pytest.mark.unit
async def test_accepted_call_without_conversation_id_stays_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Accepted but unidentifiable: the row must NOT be closed.

    The call may well be ringing. Closing it would let a second one start in
    parallel — the one thing the active-call guard exists to prevent. It is
    simply unprobeable, and the stale threshold remains the way out.
    """
    captured, factory = _install_fakes(monkeypatch, vendor_success=True, conversation_id=None)
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "placed"
    assert "dial_failed_error" not in captured


@pytest.mark.unit
async def test_successful_call_is_unaffected(monkeypatch: pytest.MonkeyPatch) -> None:
    """The nominal path keeps persisting the conversation id."""
    captured, factory = _install_fakes(monkeypatch, vendor_success=True, conversation_id="conv_9")
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "placed"
    assert captured["conversation_id"] == "conv_9"
    assert "dial_failed_error" not in captured


@pytest.mark.unit
@pytest.mark.parametrize("status_code", [400, 403, 404, 409, 422])
async def test_a_request_the_vendor_refuses_is_said_to_be_no_passing_incident(
    monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    """Production: initiate_failed:404 and :400 were told « try again in a moment ».

    A 4xx other than a credential rejection, a timeout or a rate limit refuses
    THIS request: nothing changes until something is fixed, so the person is
    not told to retry (2026-11-14).
    """
    captured, factory = _install_fakes(
        monkeypatch, dial_error=ElevenLabsAgentsError(status_code, "Provider request refused")
    )
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "refused"
    assert captured["dial_failed_error"] == f"initiate_refused:{status_code}"


@pytest.mark.unit
@pytest.mark.parametrize("status_code", [408, 429, 500, 502, 503])
async def test_a_passing_vendor_failure_keeps_its_retry_advice(
    monkeypatch: pytest.MonkeyPatch, status_code: int
) -> None:
    captured, factory = _install_fakes(
        monkeypatch, dial_error=ElevenLabsAgentsError(status_code, "Provider request refused")
    )
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "failed"
    assert captured["dial_failed_error"] == f"initiate_failed:{status_code}"


@pytest.mark.unit
@pytest.mark.parametrize("error_type", [httpx.ConnectError, httpx.ConnectTimeout])
async def test_a_dial_that_never_left_closes_the_call(
    monkeypatch: pytest.MonkeyPatch, error_type: type[httpx.TransportError]
) -> None:
    """The request never reached the vendor: no call can be ringing."""
    captured, factory = _install_fakes(
        monkeypatch,
        dial_error=error_type("ElevenLabs API transport failed", request=_dial_request()),
    )
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "failed"
    assert captured["dial_failed_error"] == "initiate_unreachable"


@pytest.mark.unit
@pytest.mark.parametrize("error_type", [httpx.ReadTimeout, httpx.RemoteProtocolError])
async def test_a_dial_whose_answer_was_lost_stays_open_and_says_so(
    monkeypatch: pytest.MonkeyPatch, error_type: type[httpx.TransportError]
) -> None:
    """The request left: the call may be ringing. The row stays active (a
    second call must not start beside it), the webhook or the stale sweep
    settles it, and the person is told the outcome is unknown."""
    captured, factory = _install_fakes(
        monkeypatch,
        dial_error=error_type("ElevenLabs API transport failed", request=_dial_request()),
    )
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "unknown"
    assert result.call_id is not None
    assert "dial_failed_error" not in captured


def _dial_request() -> httpx.Request:
    return httpx.Request("POST", "https://api.elevenlabs.io/v1/convai/twilio/outbound-call")


# =============================================================================
# Status → phrase completeness (a status with no phrase raises KeyError at the
# worst moment: in front of the user, after they confirmed the call)
# =============================================================================


@pytest.mark.unit
def test_every_failure_status_has_a_phrase_in_every_language() -> None:
    """Each non-placed status maps to a phrase that exists in all 6 languages.

    `_STATUS_TO_PHRASE[result.status]` is an unguarded lookup, and the phrase is
    then read from the locale table. A status added without its phrase would
    raise KeyError right after the user confirmed — the least forgiving moment.
    """
    from typing import get_args

    # The real objects, not a copy and not a re-parse of the source: the table
    # is a module constant precisely so this test binds to what runs.
    from src.core.i18n_telephony import TOOL_PHRASES
    from src.domains.agents.tools.telephony_tools import _STATUS_TO_PHRASE
    from src.domains.telephony.service import _InitiateStatus

    non_placed = {s for s in get_args(_InitiateStatus) if s != "placed"}
    assert non_placed == set(
        _STATUS_TO_PHRASE
    ), f"status/phrase mismatch: {non_placed ^ set(_STATUS_TO_PHRASE)}"

    for language, phrases in TOOL_PHRASES.items():
        for status, phrase_key in _STATUS_TO_PHRASE.items():
            assert phrase_key in phrases, f"{language}: {status} → {phrase_key} missing"
            assert phrases[phrase_key].strip(), f"{language}: {phrase_key} is empty"


# ---------------------------------------------------------------------------
# One agent, two mandates (lot 2)
# ---------------------------------------------------------------------------


async def _owner_call(service: TelephonyService, **kwargs: object) -> object:
    return await service.initiate_call(
        user_id=uuid4(),
        callee_display="Alex",
        callee_phone="+33612345678",
        objective="go over the week",
        date_window=None,
        user_language="fr",
        kind=CallKind.SELF,
        user_context="## Agenda - 10:00 dentist",
        **kwargs,
    )


@pytest.mark.unit
async def test_owner_call_sends_the_rendered_override_and_records_its_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _owner_call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    override = captured["call_kwargs"]["conversation_config_override"]
    assert "10:00 dentist" in override["agent"]["prompt"]["prompt"]
    assert "BUSY: Tue 09:00 → 10:30" in override["agent"]["prompt"]["prompt"]
    assert set(override["agent"]) == {"prompt", "first_message"}
    assert captured["create_data"]["call_kind"] is CallKind.SELF
    # The permission is part of the fingerprint, so a connector provisioned
    # before lot 2 is re-synced before the owner is dialled.
    assert captured["updated_agent"] == "ag_1"


@pytest.mark.unit
async def test_owner_call_refuses_when_the_agent_cannot_be_synced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed PATCH must not serve the owner the stranger's mandate."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, sync_error=True)
    result = await _owner_call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "agent_sync_failed"
    assert "call_kwargs" not in captured  # never dialled
    assert "create_data" not in captured  # no row left behind


@pytest.mark.unit
async def test_third_party_call_keeps_no_override(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert captured["call_kwargs"].get("conversation_config_override") is None
    assert captured["create_data"]["call_kind"] is CallKind.THIRD_PARTY


@pytest.mark.unit
async def test_verification_call_reads_no_calendar_and_speaks_the_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)).initiate_call(
        user_id=uuid4(),
        callee_display="Alex",
        callee_phone="+33612345678",
        objective="",
        date_window=None,
        user_language="fr",
        kind=CallKind.VERIFICATION,
        verification_code="4719",
    )
    assert result.status == "placed"
    assert "availability_read" not in captured
    override = captured["call_kwargs"]["conversation_config_override"]
    assert "4 7 1 9" in override["agent"]["prompt"]["prompt"]
    assert captured["create_data"]["call_kind"] is CallKind.VERIFICATION
    assert "consultations" not in captured


@pytest.mark.unit
async def test_availability_read_is_recorded_on_the_phone_call_surface(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The calendar is opened from the dial path, not from a tool: the gate
    never sees it, so the service records it itself (ADR-263)."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    (recorded,) = captured["consultations"]
    assert recorded["surface"] == "phone_call"
    assert list(recorded["opened"]) == ["availability"]
    assert list(recorded["failed"]) == []


@pytest.mark.unit
async def test_a_calendar_that_could_not_be_read_records_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)

    async def _failed(*_args, **_kwargs) -> AvailabilityRead:
        return AvailabilityRead(summary="unavailable", opened=True, failed=True)

    monkeypatch.setattr(svc, "build_availability", _failed)
    await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    (recorded,) = captured["consultations"]
    assert list(recorded["failed"]) == ["availability"]


@pytest.mark.unit
async def test_no_calendar_connected_records_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)

    async def _none(*_args, **_kwargs) -> AvailabilityRead:
        return AvailabilityRead(summary="unavailable", opened=False, failed=False)

    monkeypatch.setattr(svc, "build_availability", _none)
    await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert "consultations" not in captured


@pytest.mark.unit
async def test_owner_call_attaches_the_live_tools_to_the_agent_before_dialing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lot 7, measured on a real call 2026-09-16: the vendor refuses ``tool_ids``
    inside a per-call override (« Tool IDs not attached to this agent », the
    call dies at pickup). The ids are attached to the AGENT for the owner call
    — one PATCH before the dial, remembered on the connector — and the prompt
    names the tools; the override carries no ids."""
    from src.domains.telephony.live_tools import LiveToolBinding

    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    service = TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory))
    result = await _owner_call(
        service, live_tools=(LiveToolBinding("get_events_tool", "tool_a", "event"),)
    )

    assert result.status == "placed"
    assert captured["tool_ids_patches"] == [("ag_1", ["tool_a"])]
    override = captured["call_kwargs"]["conversation_config_override"]
    assert "tool_ids" not in override["agent"]["prompt"]
    assert "Calendar" in override["agent"]["prompt"]["prompt"]
    assert captured["connector"].connector_metadata["live_tools_attached"] is True
    # ONE read of the agent serves its tools and its palette.
    assert captured["agent_reads"] == ["ag_1"]


def _carrying(*tool_ids: str) -> dict[str, Any]:
    """An agent as the vendor serves it, carrying ``tool_ids`` (words-only engine)."""
    return {
        "conversation_config": {
            "agent": {"prompt": {"tool_ids": list(tool_ids)}},
            "tts": {"model_id": "eleven_flash_v2_5"},
        }
    }


@pytest.mark.unit
@pytest.mark.parametrize("marked", [True, False], ids=["marked attached", "marked detached"])
async def test_a_third_party_call_detaches_whatever_the_agent_carries(
    monkeypatch: pytest.MonkeyPatch, marked: bool
) -> None:
    """The stranger is never phoned by an agent holding the owner's tools: the
    AGENT is read before the dial — a note LIA kept can be wrong (the same agent
    chosen for a Live session, a tool attached by hand on the portal)."""
    connector = SimpleNamespace(
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        connector_metadata={
            "agent_id": "ag_1",
            "agent_phone_number_id": "pn_1",
            "live_tools_attached": marked,
        },
    )
    db = _FakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch, connector=connector, agent=_carrying("tool_a", "client_tool_of_live")
    )
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    assert captured["tool_ids_patches"] == [("ag_1", [])]
    assert connector.connector_metadata["live_tools_attached"] is False


@pytest.mark.unit
async def test_a_third_party_call_trusts_the_agent_over_a_stale_note(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An agent carrying nothing is not written to; the note follows the agent."""
    connector = SimpleNamespace(
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        connector_metadata={
            "agent_id": "ag_1",
            "agent_phone_number_id": "pn_1",
            "live_tools_attached": True,
        },
    )
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, connector=connector, agent=_carrying())
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    assert "tool_ids_patches" not in captured
    assert connector.connector_metadata["live_tools_attached"] is False


@pytest.mark.unit
async def test_a_stranger_is_not_dialled_by_an_agent_that_keeps_its_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, agent=_carrying("tool_a"), tool_ids_error=True)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "agent_sync_failed"
    assert "call_kwargs" not in captured  # never dialled
    assert "create_data" not in captured  # no row left behind


@pytest.mark.unit
async def test_an_agent_that_cannot_be_read_is_cleared_before_a_stranger_is_dialled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What an unreadable agent carries is unknown: it is cleared, never assumed clean."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, agent_read_error=True)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))

    assert result.status == "placed"
    assert captured["tool_ids_patches"] == [("ag_1", [])]


@pytest.mark.unit
async def test_an_owner_call_whose_tools_the_agent_refuses_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Owner decision 2026-11-11: never an agent with tools out of date or incomplete.
    The vendor refusing the call's tools refuses the call — it no longer leaves
    with a voice that can look nothing up."""
    from src.domains.telephony.live_tools import LiveToolBinding

    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, tool_ids_error=True)
    result = await _owner_call(
        TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)),
        live_tools=(LiveToolBinding("get_events_tool", "tool_a", "event"),),
    )
    assert result.status == "agent_sync_failed"
    assert "call_kwargs" not in captured and "create_data" not in captured


@pytest.mark.unit
async def test_an_agent_already_carrying_the_calls_tools_is_not_written_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.telephony.live_tools import LiveToolBinding

    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, agent=_carrying("tool_a"))
    result = await _owner_call(
        TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)),
        live_tools=(LiveToolBinding("get_events_tool", "tool_a", "event"),),
    )
    assert result.status == "placed"
    assert "tool_ids_patches" not in captured
    assert captured["connector"].connector_metadata["live_tools_attached"] is True


@pytest.mark.unit
async def test_an_owner_call_without_tools_leaves_a_detached_agent_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _owner_call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert "tool_ids_patches" not in captured


# ---------------------------------------------------------------------------
# The owner call in LIVE mode (ADR-301): the one delegation tool on the agent,
# the Live mandate, the mode on the row — and an honest degradation.
# ---------------------------------------------------------------------------


@pytest.mark.unit
async def test_a_live_owner_call_attaches_the_delegation_tool_and_records_its_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.constants import LIVE_DELEGATION_TOOL_NAME

    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    service = TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory))
    result = await _owner_call(service, call_mode="delegated", delegation_tool_id="tool_d")

    assert result.status == "placed"
    assert captured["tool_ids_patches"] == [("ag_1", ["tool_d"])]
    assert captured["create_data"]["call_mode"] == "delegated"
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert f"call {LIVE_DELEGATION_TOOL_NAME}" in prompt
    # The voice holds nothing of the person's data under Live.
    assert "10:00 dentist" not in prompt
    assert "BUSY: Tue 09:00" not in prompt
    assert "availability_read" not in captured  # nothing prefetched


@pytest.mark.unit
async def test_a_live_owner_call_without_a_delegation_tool_runs_direct_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Live mandate with no way to delegate would promise what the voice
    cannot do (ADR-184): the call runs DIRECT, the row says direct."""
    from src.domains.telephony.live_tools import LiveToolBinding

    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    service = TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory))
    result = await _owner_call(
        service,
        call_mode="delegated",
        delegation_tool_id=None,
        live_tools=(LiveToolBinding("get_events_tool", "tool_a", "event"),),
    )
    assert result.status == "placed"
    assert captured["create_data"]["call_mode"] == "direct"
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert "10:00 dentist" in prompt
    assert captured["tool_ids_patches"] == [("ag_1", ["tool_a"])]


@pytest.mark.unit
async def test_a_live_call_whose_tool_attach_is_refused_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """It used to run DIRECT — with neither the delegation nor a single lookup, a
    voice that could answer nothing. An agent that refuses the call's tools now
    refuses the call (owner decision 2026-11-11)."""
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch, tool_ids_error=True)
    service = TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory))
    result = await _owner_call(service, call_mode="delegated", delegation_tool_id="tool_d")
    assert result.status == "agent_sync_failed"
    assert "call_kwargs" not in captured and "create_data" not in captured


@pytest.mark.unit
async def test_a_third_party_call_ignores_a_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _FakeDB(_user())
    captured, factory = _install_fakes(monkeypatch)
    result = await _call(
        TelephonyService(db, vendor_of=elevenlabs_vendor_of(factory)), call_mode="delegated"
    )
    assert result.status == "placed"
    assert captured["create_data"]["call_mode"] == "direct"


class _TxFakeDB(_FakeDB):
    """A session that knows whether a read left its transaction open (ADR-304)."""

    def __init__(self, user: object) -> None:
        super().__init__(user)
        self.open = False

    async def get(self, _model, _pk):  # noqa: ANN001
        self.open = True
        return self._user

    async def commit(self) -> None:
        await super().commit()
        self.open = False


@pytest.mark.unit
async def test_no_vendor_or_calendar_call_runs_inside_the_dial_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-304: the zombie probe, the agent sync and the calendar read are
    network calls; each used to run inside the transaction the dial's reads
    opened (measured in production: the API key's row locked for the whole
    dial). Every one of them now finds that transaction closed."""
    db = _TxFakeDB(_user())
    captured, factory = _install_fakes(
        monkeypatch, active_existing=_zombie(minutes_old=2), vendor_conversation_status="done"
    )
    open_at: list[tuple[str, bool]] = []

    def _watched(api_key: str) -> object:
        client = factory(api_key)

        class _Watch:
            def __getattr__(self, name: str) -> object:
                method = getattr(client, name)

                async def _called(*args: object, **kwargs: object) -> object:
                    open_at.append((name, db.open))
                    return await method(*args, **kwargs)

                return _called

        return _Watch()

    async def _availability(*_args: object, **_kwargs: object) -> AvailabilityRead:
        open_at.append(("availability", db.open))
        return AvailabilityRead(summary="free", opened=True, failed=False)

    monkeypatch.setattr(svc, "build_availability", _availability)
    result = await _call(TelephonyService(db, vendor_of=elevenlabs_vendor_of(_watched)))

    assert result.status == "placed"
    names = [name for name, _ in open_at]
    assert {"get_conversation_status", "update_agent", "availability"} <= set(names)
    assert [name for name, was_open in open_at if was_open] == []


# ---------------------------------------------------------------------------
# The voice speaks the personality to the person, cordially to a stranger
# (ADR-373): the agent's palette is written for the call it is about to make.
# ---------------------------------------------------------------------------

_V4_AGENT: dict[str, Any] = {"conversation_config": {"tts": {"model_id": "eleven_v4_turbo"}}}


def _palettes(outcome: str) -> float:
    from prometheus_client import REGISTRY

    labels = {"surface": "phone", "outcome": outcome}
    return REGISTRY.get_sample_value("live_cue_palette_synced_total", labels) or 0.0


def _palette_patch(cues: frozenset[Cue]) -> tuple[str, dict[str, Any]]:
    # The speaking block travels WHOLE, as stored: the engine survives the palette.
    return (
        "ag_1",
        {
            "conversation_config": {
                "tts": {
                    "model_id": "eleven_v4_turbo",
                    "suggested_audio_tags": palette(ELEVENLABS_AGENT_TAGS, cues),
                }
            }
        },
    )


async def _verification_call(service: TelephonyService) -> object:
    return await service.initiate_call(
        user_id=uuid4(),
        callee_display="Alex",
        callee_phone="+33612345678",
        objective="",
        date_window=None,
        user_language="fr",
        kind=CallKind.VERIFICATION,
        verification_code="4719",
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("dial", "offered"),
    [
        (_owner_call, PERSON_PALETTE_CUES),
        (_call, STRANGER_CUES),
        (_verification_call, STRANGER_CUES),
    ],
    ids=["the person", "a third party", "a verification"],
)
async def test_the_agent_carries_the_palette_of_the_call_it_is_about_to_make(
    monkeypatch: pytest.MonkeyPatch, dial: Any, offered: frozenset[Cue]
) -> None:
    captured, factory = _install_fakes(monkeypatch, agent=_V4_AGENT)
    written = _palettes("written")
    result = await dial(TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory)))
    assert result.status == "placed"
    assert captured["agent_patches"] == [_palette_patch(offered)]
    assert _palettes("written") - written == 1.0


@pytest.mark.unit
async def test_the_persons_voice_survives_the_palette_written_before_a_dial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Whatever the vendor's merge, the voice, the engine and the switch are sent back."""
    stored = {"model_id": "eleven_v3_conversational", "voice_id": "voice", "expressive_mode": True}
    captured, factory = _install_fakes(
        monkeypatch, agent={"conversation_config": {"tts": dict(stored)}}
    )
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )
    assert result.status == "placed"
    [(_agent, body)] = captured["agent_patches"]
    assert body["conversation_config"]["tts"] == {
        **stored,
        "suggested_audio_tags": palette(ELEVENLABS_AGENT_TAGS, STRANGER_CUES),
    }


@pytest.mark.unit
async def test_a_palette_already_in_place_is_not_written_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settled = {
        "conversation_config": {
            "tts": {
                "model_id": "eleven_v4_turbo",
                "suggested_audio_tags": palette(ELEVENLABS_AGENT_TAGS, STRANGER_CUES),
            }
        }
    }
    captured, factory = _install_fakes(monkeypatch, agent=settled)
    result = await _call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )
    assert result.status == "placed"
    assert "agent_patches" not in captured


@pytest.mark.unit
async def test_an_engine_that_performs_no_cue_gets_no_palette(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured, factory = _install_fakes(monkeypatch)
    result = await _owner_call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )
    assert result.status == "placed"
    assert "agent_patches" not in captured
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert "<voice_cues>" not in prompt


@pytest.mark.unit
@pytest.mark.parametrize("failure", ["agent_read_error", "expression_error"])
async def test_an_agent_that_cannot_be_read_or_written_never_blocks_a_call(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """The palette is colour: a call beats no call, and the voice then speaks in words."""
    captured, factory = _install_fakes(monkeypatch, agent=_V4_AGENT, **{failure: True})
    refused = _palettes("refused")
    result = await _owner_call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )
    assert result.status == "placed"
    # A write the vendor refused is counted; an agent never read wrote nothing.
    assert _palettes("refused") - refused == (1.0 if failure == "expression_error" else 0.0)
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert "<voice_cues>" not in prompt


@pytest.mark.unit
async def test_a_palette_write_that_got_no_answer_never_blocks_a_call_either(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """« Costs the cues, never the call » holds for a lost connection too: it
    used to escape and break the dial. What the agent then holds is unknown,
    so the voice is told to speak in words — and the count says « unanswered »,
    never « refused »: nobody refused anything."""
    captured, factory = _install_fakes(
        monkeypatch,
        agent=_V4_AGENT,
        expression_exception=httpx.ReadTimeout("slow", request=_dial_request()),
    )
    refused, unanswered = _palettes("refused"), _palettes("unanswered")
    result = await _owner_call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )

    assert result.status == "placed"
    assert _palettes("unanswered") - unanswered == 1.0
    assert _palettes("refused") - refused == 0.0
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert "<voice_cues>" not in prompt


@pytest.mark.unit
async def test_the_owner_override_tells_the_voice_which_cues_its_engine_performs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured, factory = _install_fakes(monkeypatch, agent=_V4_AGENT)
    result = await _owner_call(
        TelephonyService(_FakeDB(_user()), vendor_of=elevenlabs_vendor_of(factory))
    )
    assert result.status == "placed"
    prompt = captured["call_kwargs"]["conversation_config_override"]["agent"]["prompt"]["prompt"]
    assert live_cues_block(ELEVENLABS_AGENT_TAGS, PERSON_CUES) in prompt
    # After the output rules it is the one exception to.
    assert prompt.index("</output_specifications>") < prompt.index("<voice_cues>")
