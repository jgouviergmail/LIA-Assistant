"""The inbox analysis tool is offered where the person turned the analysis on (L10b).

Off, the analysis holds nothing to say: offered anyway, the tool would answer « off » to a
question the mail tools answer as they did before it (the list's sort chip reasons the same
way, L10a). What must hold: withheld while off, offered once on, the person's switch read only
when the tool is on offer, and nothing else of the turn touched.
"""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from src.domains.agents.emails import inbox_analysis_availability
from src.domains.agents.emails.inbox_analysis_availability import without_unanalysed_inbox
from src.domains.agents.emails.inbox_analysis_manifest import (
    INBOX_ANALYSIS_TOOL_NAME,
    get_inbox_analysis_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest

pytestmark = pytest.mark.unit


def _manifests(*names: str) -> list[ToolManifest]:
    """Real manifests: the tool's own, and copies of it under the other names."""
    return [replace(get_inbox_analysis_catalogue_manifest, name=name) for name in names]


async def _offered(names: tuple[str, ...], *, on: bool | Exception) -> tuple[list[str], AsyncMock]:
    switched = (
        AsyncMock(side_effect=on) if isinstance(on, Exception) else AsyncMock(return_value=on)
    )
    with patch.object(inbox_analysis_availability, "switched_on_by", switched):
        kept = await without_unanalysed_inbox(_manifests(*names), uuid4())
    return [manifest.name for manifest in kept], switched


class TestOfferedWhereTheAnalysisIsOn:
    async def test_withheld_while_the_person_s_analysis_is_off(self) -> None:
        kept, _switched = await _offered(("get_emails_tool", INBOX_ANALYSIS_TOOL_NAME), on=False)

        assert kept == ["get_emails_tool"]

    async def test_offered_once_it_is_on(self) -> None:
        kept, _switched = await _offered(("get_emails_tool", INBOX_ANALYSIS_TOOL_NAME), on=True)

        assert kept == ["get_emails_tool", INBOX_ANALYSIS_TOOL_NAME]

    async def test_the_switch_is_read_only_when_the_tool_is_on_offer(self) -> None:
        kept, switched = await _offered(("get_emails_tool", "send_email_tool"), on=False)

        assert kept == ["get_emails_tool", "send_email_tool"]
        switched.assert_not_awaited()

    async def test_a_switch_that_cannot_be_read_withholds_it(self) -> None:
        kept, _switched = await _offered(
            ("get_emails_tool", INBOX_ANALYSIS_TOOL_NAME), on=OperationalError("", {}, OSError())
        )

        # Fail closed: the mail tools still answer, as they did before the analysis.
        assert kept == ["get_emails_tool"]
