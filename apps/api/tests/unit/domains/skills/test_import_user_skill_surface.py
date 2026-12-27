"""How a proposed skill is installed, by the surface the run answers on (ADR-327, 2026-12-24).

``import_user_skill`` proposes and never installs. In the chat a card under the
answer carries the Install button. A messaging channel, a person's own device or
an e-mail draws no card: there the proposal waits all the same, and the model is
told the person installs it by asking — the confirmed command of
``agents/application/skill_proposal_install``. A run whose rows stay out of the
chat (a ticket) has no conversation the person could ask in: nothing is proposed.

The proposal service is mocked (``test_proposal_service.py`` holds it); what is
under test is what the tool tells the model and what its result carries.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.api.run_origin import (
    AnswerSurface,
    RunOrigin,
    answer_surface_ctx,
    out_of_turn_origin_ctx,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.skills.catalogue_manifests import import_user_skill_catalogue_manifest
from src.domains.skills.proposals import SkillProposal
from src.domains.skills.tools import import_user_skill
from tests.helpers.runtime_context import make_tool_runtime
from tests.unit.domains.skills.test_import_tool import _RUNTIME, _VALID_SKILL_MD, _proposal

pytestmark = pytest.mark.unit

FILES = {"SKILL.md": _VALID_SKILL_MD}


@pytest.fixture
def on_surface() -> Iterator[None]:
    """Leave the run's surface and origin as the test found them."""
    surface = answer_surface_ctx.set(None)
    origin = out_of_turn_origin_ctx.set(None)
    yield
    out_of_turn_origin_ctx.reset(origin)
    answer_surface_ctx.reset(surface)


async def _propose(proposal: SkillProposal | None = None) -> tuple[UnifiedToolOutput, AsyncMock]:
    """Run the tool on the current surface; the proposal service keeps ``proposal``.

    Each call is another account's: the tool is rate-limited per account, and a
    shared one would make these tests refuse each other (and their neighbours).
    """
    propose = AsyncMock(return_value=(proposal or _proposal(), 0))
    runtime = make_tool_runtime(
        user_id=uuid4(),
        thread_id="thread-123",
        conversation_id="thread-123",
        runtime_id=_RUNTIME,
        conversation_revision=3,
        store=MagicMock(),
    )
    with (
        patch(
            "src.core.config.get_settings",
            return_value=MagicMock(skills_chat_import_enabled=True),
        ),
        patch("src.domains.skills.proposal_service.propose", propose),
    ):
        result = await import_user_skill.coroutine(files=FILES, runtime=runtime)
    return result, propose


def _proposed_once_for_this_conversation(propose: AsyncMock) -> bool:
    """Whether the package was handed to the proposal service once, bound to the runtime."""
    (call,) = propose.await_args_list
    return call.args == (FILES,) and call.kwargs["runtime_id"] == _RUNTIME


@pytest.mark.usefixtures("on_surface")
class TestWhereTheProposalIsInstalledFrom:
    async def test_in_the_chat_the_message_points_to_the_card(self) -> None:
        result, propose = await _propose()

        assert result.success
        assert "card" in result.message and "Install button" in result.message
        assert "NOTHING is installed" in result.message
        assert _proposed_once_for_this_conversation(propose)

    @pytest.mark.parametrize("surface", list(AnswerSurface))
    async def test_on_a_plain_surface_the_message_says_how_to_install(
        self, surface: AnswerSurface
    ) -> None:
        """No card is drawn there: the model must not announce one, nor a button to click."""
        answer_surface_ctx.set(surface)

        result, propose = await _propose()

        said = result.message.lower()
        assert result.success
        assert "card" not in said and "button" not in said and "click" not in said
        assert "asks you to install it" in said and "their confirmation" in said
        assert "NOTHING is installed" in result.message
        assert "never say the skill is installed" in result.message
        assert _proposed_once_for_this_conversation(propose)

    async def test_a_replacement_is_described_where_the_person_will_read_it(self) -> None:
        replacing = replace(_proposal(), replaces="f" * 64)

        in_the_chat, _ = await _propose(replacing)
        answer_surface_ctx.set(AnswerSurface.TELEGRAM)
        on_a_channel, _ = await _propose(replacing)

        assert "the card lists what the replacement adds" in in_the_chat.message
        assert "replaces the user's existing skill 'chat-skill'" in on_a_channel.message
        assert "their confirmation lists what the replacement adds" in on_a_channel.message
        assert "card" not in on_a_channel.message.lower()

    async def test_a_run_whose_rows_stay_out_of_the_chat_proposes_nothing(self) -> None:
        """A ticket run: no conversation shows the proposal, none lets the person ask for it."""
        out_of_turn_origin_ctx.set(RunOrigin(kind="workboard", ticket_id="t-1", run_id="r-1"))

        result, propose = await _propose()

        assert not result.success and result.error_code == "CONFIGURATION_ERROR"
        assert "nothing was proposed" in result.message and "chat" in result.message
        propose.assert_not_awaited()

    async def test_a_visible_out_of_turn_run_proposes_as_the_chat_does(self) -> None:
        """A relayed call's rows are in the chat: its card is drawn there like any other."""
        out_of_turn_origin_ctx.set(
            RunOrigin(kind="phone", ticket_id="c-1", run_id="r-1", hidden=False)
        )

        result, propose = await _propose()

        assert result.success and "Install button" in result.message
        propose.assert_awaited_once()


@pytest.mark.usefixtures("on_surface")
class TestWhatTheResultCarries:
    async def test_the_proposal_is_named_for_whoever_installs_it_and_no_file_text_travels(
        self,
    ) -> None:
        result, _ = await _propose()

        assert result.structured_data == {
            "skill_name": "chat-skill",
            "proposal_id": "c" * 32,
            "replaces": False,
            "file_count": 1,
        }
        assert "Do the thing" not in f"{result.message}{result.structured_data}{result.metadata}"

    async def test_the_catalogue_declares_exactly_what_the_result_carries(self) -> None:
        """A planner chains ``proposal_id`` into the install: it reads the manifest, not the tool."""
        result, _ = await _propose()

        declared = {output.path for output in import_user_skill_catalogue_manifest.outputs}

        assert declared == {"message", *result.structured_data}
        assert "asking" in import_user_skill_catalogue_manifest.description
