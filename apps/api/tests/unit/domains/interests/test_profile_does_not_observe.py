"""The initiative's existing interest read must never run an extraction observer."""

from unittest.mock import Mock
from uuid import uuid4

import pytest

from src.domains.agents.services import jev_extraction_observer
from src.domains.interests.services import extraction_service

pytestmark = pytest.mark.unit


async def test_profile_read_keeps_its_own_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extraction_service.settings, "interest_extraction_enabled", False)
    observer = Mock(side_effect=AssertionError("Profile read opened an extraction observer"))
    monkeypatch.setattr(jev_extraction_observer, "observe_extraction", observer)
    assert await extraction_service.get_user_interest_profile(str(uuid4())) == {
        "enabled": False,
        "interests": [],
        "total_count": 0,
        "active_count": 0,
    }
    observer.assert_not_called()
