"""Every native dial, including an old confirmed draft, needs live admission."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import AuthorizationError
from src.domains.agents.tools.telephony_tools import execute_phone_call_draft
from src.domains.feature_switches import admission
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.telephony.identity import PhoneIdentity, TelephonyIdentityService
from src.domains.telephony.models import CallKind
from src.domains.telephony.service import InitiateCallResult, TelephonyService
from src.domains.telephony.verification import TelephonyVerificationService

pytestmark = pytest.mark.unit


def _stored(raw: str | None) -> SystemSetting | None:
    """Model the exact row returned by the admission's value/generation projection."""
    return (
        SystemSetting(key=SystemSettingKey.CAPABILITY_TELEPHONY_ENABLED, value=raw, revision=1)
        if raw is not None
        else None
    )


@dataclass
class _Authority:
    """A controlled database boundary, retaining the real admission and SQL readers."""

    session: AsyncMock = field(default_factory=lambda: AsyncMock(spec=AsyncSession))
    events: list[str] = field(default_factory=list)

    @asynccontextmanager
    async def context(self) -> AsyncIterator[AsyncSession]:
        self.events.append("open")
        try:
            yield self.session
        except BaseException:
            self.events.append("rollback")
            raise
        else:
            self.events.append("commit")
        finally:
            self.events.append("closed")


@pytest.fixture
def authority(monkeypatch: pytest.MonkeyPatch) -> _Authority:
    boundary = _Authority()
    monkeypatch.setattr(admission, "get_db_context", boundary.context)
    monkeypatch.setattr(settings, "telephony_enabled", True)
    return boundary


async def _call(service: TelephonyService, kind: CallKind) -> InitiateCallResult:
    return await service.initiate_call(
        user_id=uuid4(),
        callee_display="Synthetic recipient",
        callee_phone="+12025550123",
        objective="Synthetic request",
        date_window=None,
        user_language="en",
        kind=kind,
    )


@pytest.mark.parametrize("kind", list(CallKind))
async def test_deployment_withdrawal_refuses_every_call_kind_before_connector_read(
    monkeypatch: pytest.MonkeyPatch, kind: CallKind
) -> None:
    """An already-created service cannot dial after the deployment ceiling closes."""
    session = AsyncMock(spec=AsyncSession)
    connector = AsyncMock(return_value=None)
    service = TelephonyService(session)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)
    monkeypatch.setattr(settings, "telephony_enabled", False)

    with pytest.raises(AuthorizationError) as refusal:
        await _call(service, kind)

    detail: object = refusal.value.detail
    assert detail == {"error_code": "CAPABILITY_DISABLED", "capability": "telephony"}
    connector.assert_not_awaited()
    session.get.assert_not_awaited()
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("kind", list(CallKind))
@pytest.mark.parametrize("raw", ["false", "malformed"])
async def test_operator_withdrawal_refuses_every_call_kind_despite_a_cached_allow(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority, kind: CallKind, raw: str
) -> None:
    authority.session.scalar.return_value = _stored(raw)
    cached = AsyncMock(return_value=True)
    connector = AsyncMock(return_value=None)
    session = AsyncMock(spec=AsyncSession)
    monkeypatch.setattr("src.domains.feature_switches.registry.read_setting", cached)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)

    with pytest.raises(CapabilityAdmissionError) as refusal:
        await _call(TelephonyService(session), kind)

    assert refusal.value.reason == "CAPABILITY_DISABLED"
    assert refusal.value.status_code == 403
    connector.assert_not_awaited()
    cached.assert_not_awaited()
    authority.session.scalar.assert_awaited_once()
    assert authority.events == ["open", "rollback", "closed"]
    session.commit.assert_not_awaited()


@pytest.mark.parametrize("raw", [None, "true"])
async def test_absent_or_enabled_setting_releases_authority_before_connector_read(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority, raw: str | None
) -> None:
    authority.session.scalar.return_value = _stored(raw)

    async def connector_boundary(_user_id: object) -> None:
        assert authority.events == ["open", "commit", "closed"]

    connector = AsyncMock(side_effect=connector_boundary)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)
    result = await _call(TelephonyService(AsyncMock(spec=AsyncSession)), CallKind.SELF)

    assert result.status == "not_configured"
    connector.assert_awaited_once()


async def test_same_service_rechecks_operator_policy_on_each_call(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority
) -> None:
    authority.session.scalar.side_effect = [_stored(raw) for raw in ("true", "false", "true")]
    connector = AsyncMock(return_value=None)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)
    service = TelephonyService(AsyncMock(spec=AsyncSession))

    assert (await _call(service, CallKind.SELF)).status == "not_configured"
    with pytest.raises(CapabilityAdmissionError):
        await _call(service, CallKind.SELF)
    assert (await _call(service, CallKind.SELF)).status == "not_configured"

    assert connector.await_count == 2
    assert authority.session.scalar.await_count == 3


async def test_authority_failure_reaches_draft_without_claiming_a_disabled_capability(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority
) -> None:
    authority.session.scalar.side_effect = SQLAlchemyError("Private SQL must never leave")
    session = AsyncMock(spec=AsyncSession)
    connector = AsyncMock(return_value=None)

    @asynccontextmanager
    async def database_boundary() -> AsyncIterator[AsyncSession]:
        yield session

    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", database_boundary)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)

    with pytest.raises(CapabilityAdmissionError) as refusal:
        await execute_phone_call_draft(
            {"callee_name": "Synthetic recipient", "callee_phone": "+12025550123"},
            uuid4(),
            None,
        )

    assert refusal.value.reason == "SERVICE_UNAVAILABLE"
    detail: object = refusal.value.detail
    assert detail == {"error_code": "SERVICE_UNAVAILABLE"}
    assert authority.events == ["open", "rollback", "closed"]
    connector.assert_not_awaited()


async def test_cancelled_authority_read_stays_cancelled_and_releases_the_session(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority
) -> None:
    cancelled = asyncio.CancelledError()
    authority.session.scalar.side_effect = cancelled
    connector = AsyncMock(return_value=None)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)

    with pytest.raises(asyncio.CancelledError) as raised:
        await _call(TelephonyService(AsyncMock(spec=AsyncSession)), CallKind.VERIFICATION)

    assert raised.value is cancelled
    connector.assert_not_awaited()
    assert authority.events == ["open", "rollback", "closed"]


@pytest.mark.parametrize("deployed, raw", [(False, "true"), (True, "false")])
async def test_confirmed_phone_draft_refuses_withdrawal_in_the_actual_service(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority, deployed: bool, raw: str
) -> None:
    """The real old-draft executor must reach the same service admission door."""
    session = AsyncMock(spec=AsyncSession)
    connector = AsyncMock(return_value=None)

    @asynccontextmanager
    async def database_boundary() -> AsyncIterator[AsyncSession]:
        yield session

    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", database_boundary)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)
    monkeypatch.setattr(settings, "telephony_enabled", deployed)
    authority.session.scalar.return_value = _stored(raw)

    with pytest.raises(AuthorizationError) as refusal:
        await execute_phone_call_draft(
            {
                "callee_name": "Synthetic recipient",
                "callee_phone": "+12025550123",
                "objective": "Synthetic request",
                "user_language": "en",
            },
            uuid4(),
            None,
        )

    detail: object = refusal.value.detail
    assert detail == {"error_code": "CAPABILITY_DISABLED", "capability": "telephony"}
    connector.assert_not_awaited()
    session.get.assert_not_awaited()


async def test_verification_refusal_keeps_the_previously_spoken_code(
    monkeypatch: pytest.MonkeyPatch, authority: _Authority
) -> None:
    """The real verification workflow may not erase/replace a code when no call leaves."""
    authority.session.scalar.return_value = _stored("false")
    session = AsyncMock(spec=AsyncSession)
    redis = AsyncMock(spec=Redis)
    identity = AsyncMock(spec=TelephonyIdentityService)
    identity.get_identity.return_value = PhoneIdentity(
        phone_number="+12025550123", verified=False, verified_at=None, rich_context_enabled=True
    )
    connector = AsyncMock(return_value=None)
    monkeypatch.setattr(TelephonyService, "_active_connector", connector)
    monkeypatch.setattr(TelephonyVerificationService, "_admit_start", AsyncMock(return_value=None))
    verification = TelephonyVerificationService(session, redis=redis, identity=identity)

    with pytest.raises(CapabilityAdmissionError):
        await verification.start(uuid4(), language="en", display_name="Synthetic recipient")

    connector.assert_not_awaited()
    redis.set.assert_not_called()
    redis.delete.assert_not_called()
