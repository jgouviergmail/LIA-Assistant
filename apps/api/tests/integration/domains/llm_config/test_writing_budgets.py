"""Writing's overrides round-trip through PostgreSQL and the runtime config cache."""

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import WRITING_ASSIST_SLOT
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.llm_config.schemas import LLMTypeConfigUpdate
from src.domains.llm_config.service import LLMConfigService
from src.domains.users.models import User
from src.infrastructure.cache import invalidation

pytestmark = pytest.mark.integration


async def test_writing_overrides_reach_runtime_and_reset_restores_deployment_defaults(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "writing_assist_input_tokens", 40_000)
    monkeypatch.setattr(settings, "writing_assist_output_tokens", 5_000)
    monkeypatch.setattr(settings, "writing_assist_framing_tokens", 1_500)
    monkeypatch.setattr(LLMConfigOverrideCache, "_overrides", {})
    monkeypatch.setattr(LLMConfigOverrideCache, "_provider_keys", {})
    monkeypatch.setattr(LLMConfigOverrideCache, "_loaded", False)
    publish = AsyncMock()
    monkeypatch.setattr(invalidation, "publish_cache_invalidation", publish)
    admin_id = uuid4()
    async_session.add(
        User(
            id=admin_id,
            email=f"admin-{admin_id}@example.test",
            full_name="Writing budget administrator",
            is_active=True,
            is_verified=True,
            is_superuser=True,
        )
    )
    await async_session.flush()
    request = Request({"type": "http", "method": "PUT", "path": "/", "headers": []})
    service = LLMConfigService(async_session)
    inherited = await service.get_config(WRITING_ASSIST_SLOT)
    assert inherited.effective.writing_input_tokens == 40_000
    assert inherited.effective.max_tokens == 5_000
    assert inherited.effective.writing_framing_tokens == 1_500

    saved = await service.update_config(
        WRITING_ASSIST_SLOT,
        LLMTypeConfigUpdate(
            writing_input_tokens=64_000, max_tokens=6_000, writing_framing_tokens=2000
        ),
        admin_id,
        request,
    )
    assert saved.defaults == inherited.defaults
    assert saved.overrides == {
        "writing_input_tokens": 64_000,
        "max_tokens": 6_000,
        "writing_framing_tokens": 2000,
    }
    assert get_llm_config_for_agent(settings, WRITING_ASSIST_SLOT) == saved.effective

    cleared = await service.reset_config(WRITING_ASSIST_SLOT, admin_id, request)
    assert not cleared.overrides
    assert get_llm_config_for_agent(settings, WRITING_ASSIST_SLOT) == inherited.effective
    assert publish.await_count == 2
