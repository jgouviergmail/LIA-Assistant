"""Administrative off/on transitions cannot revive an earlier permission snapshot."""

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from starlette.requests import Request

from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.service import write_setting

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("initial", [None, "true"])
async def test_off_on_advances_revision_even_when_final_value_matches(initial: str | None) -> None:
    """A caller's old generation is distinguishable after both administrative writes."""
    row = SystemSetting(key=SystemSettingKey.CAPABILITY_PEERS_ENABLED, value=initial or "true")
    row.revision = 7
    result = MagicMock()
    result.scalar_one_or_none.return_value = row if initial is not None else None
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
    admin = uuid4()
    with patch(
        "src.domains.system_settings.service.invalidate_setting_cache", new_callable=AsyncMock
    ):
        off = await write_setting(
            db,
            row.key,
            False,
            action="test_setting_changed",
            admin_user_id=admin,
            request=request,
            change_reason=None,
        )
        first_revision = getattr(off, "revision", None)
        assert first_revision == (8 if initial is not None else 1)
        result.scalar_one_or_none.return_value = off
        on = await write_setting(
            db,
            row.key,
            True,
            action="test_setting_changed",
            admin_user_id=admin,
            request=request,
            change_reason=None,
        )
    assert on.value == "true"
    assert on.revision == first_revision + 1


async def test_reaffirming_the_same_value_does_not_revoke_work() -> None:
    """An audit-only re-save preserves the current permission generation."""
    row = SystemSetting(key=SystemSettingKey.CAPABILITY_PEERS_ENABLED, value="true")
    row.revision = 12
    result = MagicMock()
    result.scalar_one_or_none.return_value = row
    db = MagicMock(
        execute=AsyncMock(return_value=result),
        flush=AsyncMock(),
        commit=AsyncMock(),
        refresh=AsyncMock(),
    )
    request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
    with patch(
        "src.domains.system_settings.service.invalidate_setting_cache", new_callable=AsyncMock
    ):
        saved = await write_setting(
            db,
            row.key,
            True,
            action="test_setting_changed",
            admin_user_id=uuid4(),
            request=request,
            change_reason="Same value",
        )
    assert saved.revision == 12
