"""Whether a page can be handed to the person, decided once per browsing task (ADR-403, ADR-284).

Production, 2026-12-26: the browsing task of an account lived in by a model was offered
``browser_request_takeover_tool`` and told by its prompt to hand the page over at a sign-in; it
called the tool, which refused: that surface draws no card, so nobody could take the page.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.tools import browser_handover_policy as policy
from src.domains.agents.tools.browser_page_tools import BROWSER_PAGE_TOOLS, page_tools_for

pytestmark = pytest.mark.unit

TAKEOVER = "browser_request_takeover_tool"


def _chat_context() -> LiaRuntimeContext:
    """A turn the person typed in the chat, with its root runtime."""
    return LiaRuntimeContext(
        user_id=uuid4(),
        thread_id="thread-1",
        conversation_id="conversation-1",
        runtime_id=uuid4(),
    )


@contextmanager
def _answering_on(surface: AnswerSurface) -> Iterator[None]:
    token = answer_surface_ctx.set(surface)
    try:
        yield
    finally:
        answer_surface_ctx.reset(token)


class TestWhoCanTakeThePage:
    def test_a_turn_typed_in_the_chat_can_hand_its_page_over(self) -> None:
        assert policy.handover_refusal(_chat_context()) is None

    @pytest.mark.parametrize(
        "surface",
        [AnswerSurface.RESIDENT, AnswerSurface.TELEGRAM, AnswerSurface.EMAIL],
        ids=lambda surface: surface.value,
    )
    def test_a_surface_that_draws_no_card_cannot(self, surface: AnswerSurface) -> None:
        with _answering_on(surface):
            assert policy.handover_refusal(_chat_context()) == (
                policy.NO_LIVE_VIEW_WHERE_THEY_WRITE
            )

    def test_a_run_nobody_typed_cannot(self) -> None:
        context = replace(_chat_context(), is_automated_source=True)
        assert policy.handover_refusal(context) == policy.NO_PERSON_IN_THIS_RUN

    def test_a_run_with_no_root_runtime_has_no_card_to_open(self) -> None:
        context = replace(_chat_context(), runtime_id=None)
        assert policy.handover_refusal(context) == policy.NO_PERSON_IN_THIS_RUN

    def test_outside_a_run_nobody_can(self) -> None:
        assert policy.handover_refusal(None) == policy.NO_PERSON_IN_THIS_RUN

    def test_the_switch_off_removes_the_capability(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(settings, "browser_takeover_enabled", False)
        assert policy.handover_refusal(_chat_context()) == policy.NO_PERSON_IN_THIS_RUN


class TestWhatTheLoopIsOfferedAndTold:
    def test_the_takeover_is_bound_only_where_a_page_can_be_handed_over(self) -> None:
        offered = {tool.name for tool in page_tools_for(handover_offered=True)}
        withheld = {tool.name for tool in page_tools_for(handover_offered=False)}
        assert offered == {tool.name for tool in BROWSER_PAGE_TOOLS}
        assert offered - withheld == {TAKEOVER}

    def test_where_none_can_no_passage_names_the_takeover(self) -> None:
        words = policy.handover_prompt_vars(offered=False)
        assert words["handover_tool"] == "" and words["handover_report"] == ""
        assert not any(TAKEOVER in value for value in words.values())
        assert not any("hand the page" in value.lower() for value in words.values())

    def test_where_one_can_each_list_entry_takes_a_line_of_its_own(self) -> None:
        words = policy.handover_prompt_vars(offered=True)
        assert words["handover_tool"].startswith(f"\n- `{TAKEOVER}(reason: string)`:")
        assert words["handover_report"].startswith("\n   - Handed to the Person:")
        assert TAKEOVER in words["handover_boundary"]

    @pytest.mark.parametrize("offered", [True, False])
    def test_every_passage_has_its_words_in_both_versions(self, offered: bool) -> None:
        words = policy.handover_prompt_vars(offered=offered)
        assert set(words) == {
            "handover_boundary",
            "handover_after_sign_in",
            "handover_tool",
            "handover_security",
            "handover_report",
        }
        assert words["handover_boundary"] and words["handover_security"]
