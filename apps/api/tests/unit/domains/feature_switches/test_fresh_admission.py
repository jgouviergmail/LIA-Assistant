"""Fresh admission owns a bounded transaction and refuses unavailable authority."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.feature_switches import admission
from src.domains.feature_switches.errors import CapabilityAdmissionError
from src.domains.feature_switches.registry import CAPABILITY_SPECS, PlatformCapability
from src.domains.system_settings.models import SystemSetting

pytestmark = pytest.mark.unit
_CAPABILITY = PlatformCapability.SKILLS


@pytest.mark.parametrize(
    "raw,allowed", [(None, True), ("true", True), ("false", False), ("bad", False)]
)
async def test_sql_truth_never_uses_stale_positive_cache(
    monkeypatch: pytest.MonkeyPatch, raw: str | None, allowed: bool
) -> None:
    """The actual decoder judges the stored value; the general cache is untouched."""
    db = AsyncSession()
    row = (
        SystemSetting(key=CAPABILITY_SPECS[_CAPABILITY].setting_key, value=raw, revision=7)
        if raw is not None
        else None
    )
    scalar = AsyncMock(return_value=row)
    monkeypatch.setattr(db, "scalar", scalar)
    lock = AsyncMock()
    monkeypatch.setattr(admission, "lock_setting", lock)
    monkeypatch.setattr(settings, "skills_enabled", True)
    cache = AsyncMock(return_value=True)
    monkeypatch.setattr("src.domains.feature_switches.registry.read_setting", cache)
    events: list[str] = []

    @asynccontextmanager
    async def owned() -> AsyncIterator[AsyncSession]:
        events.append("open")
        try:
            yield db
            events.append("commit")
        finally:
            events.append("close")
            await db.close()

    monkeypatch.setattr(admission, "get_db_context", owned)
    if allowed:
        revisions = await admission.require_capabilities_fresh_owned([_CAPABILITY])
        assert revisions == {_CAPABILITY.value: 7 if row is not None else 0}
        assert events == ["open", "commit", "close"]
    else:
        with pytest.raises(CapabilityAdmissionError) as denied:
            await admission.require_capabilities_fresh_owned([_CAPABILITY])
        assert denied.value.reason == "CAPABILITY_DISABLED"
        assert denied.value.capability is _CAPABILITY
        assert events == ["open", "close"]
    lock.assert_awaited_once_with(db, CAPABILITY_SPECS[_CAPABILITY].setting_key, shared=True)
    scalar.assert_awaited_once()
    cache.assert_not_awaited()


@pytest.mark.parametrize("stage", ["entry", "fence", "read", "commit"])
@pytest.mark.parametrize("error_kind", ["sql", "transport", "timeout", "cancel"])
async def test_unavailable_authority_never_becomes_permission(
    monkeypatch: pytest.MonkeyPatch, stage: str, error_kind: str
) -> None:
    """All waits fail closed, while cancellation keeps its exact identity."""
    error: BaseException
    if error_kind == "sql":
        error = OperationalError("private SQL", {}, Exception("private provider text"))
    elif error_kind == "transport":
        error = OSError("private endpoint")
    elif error_kind == "timeout":
        error = TimeoutError("private wait")
    else:
        error = asyncio.CancelledError()
    monkeypatch.setattr(settings, "skills_enabled", True)
    db = AsyncSession()
    monkeypatch.setattr(
        db, "scalar", AsyncMock(return_value=None, side_effect=error if stage == "read" else None)
    )
    monkeypatch.setattr(
        admission, "lock_setting", AsyncMock(side_effect=error if stage == "fence" else None)
    )
    closed: list[bool] = []

    @asynccontextmanager
    async def owned() -> AsyncIterator[AsyncSession]:
        try:
            if stage == "entry":
                raise error
            yield db
            if stage == "commit":
                raise error
        finally:
            closed.append(True)
            await db.close()

    monkeypatch.setattr(admission, "get_db_context", owned)
    if error_kind == "cancel":
        with pytest.raises(asyncio.CancelledError) as cancelled:
            await admission.require_capabilities_fresh_owned([_CAPABILITY])
        assert cancelled.value is error
    else:
        with pytest.raises(CapabilityAdmissionError) as denied:
            await admission.require_capabilities_fresh_owned([_CAPABILITY])
        assert denied.value.reason == "SERVICE_UNAVAILABLE"
        assert denied.value.capability is None
        assert "private" not in str(denied.value.detail)
    assert closed == [True]


async def test_no_owner_and_deployment_off_never_open_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cheap paths do not depend on external authority to answer their known verdict."""

    def forbidden() -> None:
        pytest.fail("No transaction should be opened")

    monkeypatch.setattr(admission, "get_db_context", forbidden)
    await admission.require_capabilities_fresh_owned([])
    monkeypatch.setattr(settings, "skills_enabled", False)
    with pytest.raises(CapabilityAdmissionError, match="CAPABILITY_DISABLED"):
        await admission.require_capabilities_fresh_owned([_CAPABILITY])


async def test_overlapping_owners_are_deduplicated_and_fenced_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opposite input order cannot create opposite lock ordering between invocations."""
    owners = [PlatformCapability.SKILL_LIBRARY, _CAPABILITY, PlatformCapability.SKILL_LIBRARY]
    for cap in owners:
        monkeypatch.setattr(settings, CAPABILITY_SPECS[cap].env_flag, True)
    db = AsyncSession()
    monkeypatch.setattr(db, "scalar", AsyncMock(return_value=None))
    lock = AsyncMock()
    monkeypatch.setattr(admission, "lock_setting", lock)

    @asynccontextmanager
    async def owned() -> AsyncIterator[AsyncSession]:
        async with db:
            yield db

    monkeypatch.setattr(admission, "get_db_context", owned)
    await admission.require_capabilities_fresh_owned(owners)
    seen = [call.args[1] for call in lock.await_args_list]
    assert seen == sorted(
        {CAPABILITY_SPECS[cap].setting_key for cap in owners}, key=lambda key: key.value
    )
