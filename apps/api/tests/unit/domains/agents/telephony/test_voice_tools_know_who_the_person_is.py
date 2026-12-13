"""A tool run by voice knows who the person is, as one run in the chat does (ADR-412).

The live session's direct tools and the phone's lookups run outside any graph, on a
runtime built by hand. Built without the identity, the mail tool told the voice every
message as received: the person's own mail, read aloud as a stranger's.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.domains.agents.context.runtime_context import tool_owner_identity
from src.domains.agents.telephony import live_tools
from src.domains.agents.telephony.live_tools import VoiceToolHost
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

pytestmark = pytest.mark.unit


async def test_a_voice_tool_runs_knowing_who_the_person_is(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_owner_identity(monkeypatch, live_tools, FICTIONAL_OWNER)
    monkeypatch.setattr(live_tools, "get_tool_context_store", AsyncMock(return_value=MagicMock()))

    runtime = await live_tools._synthetic_runtime(
        user_id=uuid4(),
        language="en",
        timezone="Pacific/Auckland",
        display_name="Robin",
        host=VoiceToolHost.phone_call(uuid4()),
        deps=MagicMock(),
        callbacks=[],
    )

    assert tool_owner_identity(runtime) == FICTIONAL_OWNER
