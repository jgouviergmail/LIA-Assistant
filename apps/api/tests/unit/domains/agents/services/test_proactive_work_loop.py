"""A proactive work: every reading tool, no act, and a reading that never lies (2026-12-26).

The loop's provider is scripted (``_loop`` or the runner replaced); everything around it is
the real module: what is offered, how the end is read, what is billed and by whom.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import ToolMessage

from src.domains.agents.services import proactive_work
from src.domains.agents.services.proactive_work import run_proactive_work
from src.domains.agents.tools.react_runner import ReactSubAgentResult, SubAgentOutcome
from src.domains.shared.proactive_work import WorkOutcome, WorkRequest

pytestmark = pytest.mark.unit

_MODULE = "src.domains.agents.services.proactive_work"


def _request(**overrides: Any) -> WorkRequest:
    fields: dict[str, Any] = {
        "user_id": uuid.uuid4(),
        "language": "fr",
        "timezone": "Europe/Paris",
        "slot": "heartbeat_message",
        "prompt_name": "heartbeat_work_prompt",
        "prompt_values": {"personality_instruction": "p"},
        "task": "the subject",
        "reminder": "RULES AGAIN",
        "max_rounds": 4,
        "bound_seconds": 5.0,
        "spend_task_type": "heartbeat",
    }
    fields.update(overrides)
    return WorkRequest(**fields)


class _Capture:
    """The capture's four counts and records, as the real one exposes them."""

    def __init__(self, *_args: Any) -> None:
        self.tokens_in = 120
        self.tokens_out = 30
        self.tokens_cache = 10
        self.tokens_cache_write = 5
        self.records = ("record",)

    def get_billing_records(self, _model: str) -> tuple[Any, ...]:
        return self.records


@pytest.fixture
def billed() -> Iterator[list[str]]:
    """What the capture billed itself: the name of each failure that escaped the loop."""
    escaped: list[str] = []

    @asynccontextmanager
    async def _capture_spend_on_failure(*_args: Any, **_kwargs: Any) -> AsyncIterator[None]:
        try:
            yield
        except BaseException as exc:
            escaped.append(type(exc).__name__)
            raise

    with (
        patch(f"{_MODULE}.capture_spend_on_failure", new=_capture_spend_on_failure),
        patch(f"{_MODULE}.TokenCaptureHandler", new=_Capture),
    ):
        yield escaped


def _finished(text: str = "", **overrides: Any) -> ReactSubAgentResult:
    fields: dict[str, Any] = {
        "final_message": text,
        "messages": [],
        "outcome": SubAgentOutcome.ANSWERED if text else SubAgentOutcome.EMPTY,
        "iteration_count": 2,
    }
    fields.update(overrides)
    return ReactSubAgentResult(**fields)


async def _run_with(result: ReactSubAgentResult, **request: Any) -> Any:
    with patch(f"{_MODULE}._loop", new=AsyncMock(return_value=result)):
        return await run_proactive_work(_request(**request))


class TestTheReading:
    async def test_a_finished_message_is_the_message_with_what_it_cost(
        self, billed: list[str]
    ) -> None:
        reading = await _run_with(_finished("Voilà ce que j'ai trouvé."))

        assert reading.outcome is WorkOutcome.MESSAGE
        assert reading.message == "Voilà ce que j'ai trouvé."
        assert (reading.tokens_in, reading.tokens_out, reading.rounds) == (120, 30, 2)
        assert (reading.tokens_cache, reading.tokens_cache_write) == (10, 5)
        assert reading.billing_records == ("record",)
        assert billed == []

    async def test_the_declaration_alone_is_nothing_worth_telling(self, billed: list[str]) -> None:
        reading = await _run_with(_finished("<lia_nothing_new/>"))

        assert reading.outcome is WorkOutcome.NOTHING
        assert reading.message == ""
        assert reading.tokens_in == 120

    async def test_a_declaration_after_words_still_decides_silence(self, billed: list[str]) -> None:
        reading = await _run_with(_finished("Rien d'utile ici.\n<lia_nothing_new/>"))

        assert reading.outcome is WorkOutcome.NOTHING

    async def test_a_declaration_cut_short_declares_nothing(self, billed: list[str]) -> None:
        reading = await _run_with(_finished("Le message.\n<lia_nothing_new"))

        assert reading.outcome is WorkOutcome.MESSAGE
        assert "lia_nothing_new" not in reading.message

    @pytest.mark.parametrize(
        ("result", "failure"),
        [
            (_finished(outcome=SubAgentOutcome.ERROR, failure_kind="rate_limit"), "rate_limit"),
            (_finished("partial", refusal="refusal"), "refused"),
            (_finished("cut mid", truncated=True), "truncated"),
            (_finished(""), "empty"),
        ],
    )
    async def test_a_loop_without_a_usable_message_is_a_failure_with_its_spend(
        self, billed: list[str], result: ReactSubAgentResult, failure: str
    ) -> None:
        reading = await _run_with(result)

        assert reading.outcome is WorkOutcome.FAILED
        assert reading.failure == failure
        assert reading.message == ""
        assert reading.tokens_in == 120  # handed back: the caller bills it
        assert billed == []

    async def test_a_work_that_outlives_its_clock_is_a_failure_it_billed_itself(
        self, billed: list[str]
    ) -> None:
        async def _slow(*_args: Any) -> ReactSubAgentResult:
            await asyncio.sleep(5)
            raise AssertionError("never reached")

        with patch(f"{_MODULE}._loop", new=_slow):
            reading = await run_proactive_work(_request(bound_seconds=0.05))

        assert (reading.outcome, reading.failure) == (WorkOutcome.FAILED, "timeout")
        assert reading.tokens_in == 0  # billed where it escaped, never twice
        assert billed == ["TimeoutError"]

    async def test_a_work_that_cannot_start_is_a_failure(self, billed: list[str]) -> None:
        with patch(f"{_MODULE}._loop", new=AsyncMock(side_effect=RuntimeError("db down"))):
            reading = await run_proactive_work(_request())

        assert (reading.outcome, reading.failure) == (WorkOutcome.FAILED, "setup")
        assert billed == ["RuntimeError"]

    async def test_a_cancelled_work_bills_and_propagates(self, billed: list[str]) -> None:
        with (
            patch(f"{_MODULE}._loop", new=AsyncMock(side_effect=asyncio.CancelledError())),
            pytest.raises(asyncio.CancelledError),
        ):
            await run_proactive_work(_request())

        assert billed == ["CancelledError"]


class TestTheGuards:
    async def test_a_ceiling_reached_ends_the_loop_without_a_call(self) -> None:
        watch = proactive_work._SpendWatch(uuid.uuid4())
        handler = AsyncMock()

        with patch(f"{_MODULE}.spend_blocked", new=AsyncMock(return_value=True)):
            response = await watch.awrap_model_call(MagicMock(), handler)

        handler.assert_not_awaited()
        assert watch.stopped
        assert response.result[0].content == ""

    async def test_a_ceiling_reached_is_read_as_a_failure(self) -> None:
        watch = proactive_work._SpendWatch(uuid.uuid4())
        watch.stopped = True

        reading = proactive_work._reading(_finished(""), watch, _Capture(), "m")

        assert (reading.outcome, reading.failure) == (WorkOutcome.FAILED, "spend_blocked")

    async def test_the_rules_are_repeated_inside_each_tool_result(self) -> None:
        reminder = proactive_work._Reminder("RULES AGAIN")
        result = ToolMessage(content="the page", tool_call_id="c")

        returned = await reminder.awrap_tool_call(MagicMock(), AsyncMock(return_value=result))

        assert returned.content == "the page\n\nRULES AGAIN"
        assert returned.tool_call_id == "c"


class TestWhatIsOffered:
    def test_no_tool_that_acts_nor_any_third_party_tool_for_the_whole_catalogue(self) -> None:
        """The real catalogue through the filter the work's catalogue applies last."""
        from src.domains.agents.registry.agent_registry import AgentRegistry
        from src.domains.agents.registry.catalogue import ACTING_POLICIES, is_third_party_tool
        from src.domains.agents.registry.catalogue_loader import initialize_catalogue
        from src.domains.agents.services.turn_catalogue import is_offerable_read_only
        from src.domains.agents.tools import tool_registry

        tool_registry.ensure_tools_loaded()
        registry = AgentRegistry()
        initialize_catalogue(registry)
        catalogue = registry.list_tool_manifests()

        offered = [m for m in catalogue if is_offerable_read_only(m)]

        assert offered, "the catalogue offers reading tools"
        assert len(offered) < len(catalogue)
        assert not [m.name for m in offered if m.mutation_policy in ACTING_POLICIES]
        assert not [m.name for m in offered if is_third_party_tool(m)]
        assert {"get_events_tool", "get_emails_tool", "unified_web_search_tool"} <= {
            m.name for m in offered
        }


class TestTheLoopIsWiredForItsPerson:
    async def test_the_runner_gets_the_person_the_tools_and_the_guards(self) -> None:
        request = _request()
        runner = MagicMock()
        runner.return_value.run = AsyncMock(return_value=_finished("ok"))
        reading = MagicMock()
        reading.name = "get_events_tool"
        sms_carrier = MagicMock()
        sms_carrier.name = "get_person_overview_tool"
        tools = [reading, sms_carrier]
        deps = MagicMock(aclose=AsyncMock())

        catalogue = AsyncMock(return_value=[])

        @asynccontextmanager
        async def _db() -> AsyncIterator[Any]:
            yield MagicMock()

        with (
            patch(
                f"{_MODULE}.active_connector_types_of",
                new=AsyncMock(return_value=frozenset({"google_calendar"})),
            ),
            patch(f"{_MODULE}.get_db_context", new=_db),
            patch(f"{_MODULE}.ToolDependencies", return_value=deps),
            patch(f"{_MODULE}.build_turn_catalogue", new=catalogue),
            patch(f"{_MODULE}.wrap_react_tools", return_value=tools),
            patch(f"{_MODULE}.slot_tool_capacity", return_value=MagicMock(defers=False)),
            patch(f"{_MODULE}.eager_tool_ceiling", return_value=50),
            patch(f"{_MODULE}.get_tool_context_store", new=AsyncMock(return_value=None)),
            patch(f"{_MODULE}.load_owner_identity", new=AsyncMock(return_value=MagicMock())),
            patch(f"{_MODULE}.ReactSubAgentRunner", new=runner),
        ):
            await proactive_work._loop(
                request, _Capture(), proactive_work._SpendWatch(request.user_id)
            )

        runner.assert_called_once_with("heartbeat_message", "heartbeat_work_prompt")
        assert catalogue.await_args.kwargs == {"read_only": True}
        # No SMS carrier reaches a loop that does not revalidate SMS evidence.
        assert sms_carrier not in runner.return_value.run.await_args.kwargs["tools"]
        kwargs = runner.return_value.run.await_args.kwargs
        assert kwargs["context"].user_id == request.user_id
        assert kwargs["context"].language == "fr"
        assert kwargs["context"].is_automated_source is True
        assert kwargs["tools"] == [reading]
        assert kwargs["prompt_vars"]["tool_groups"] == ""
        kinds = {type(m).__name__ for m in kwargs["middleware"]}
        assert {"_SpendWatch", "_Reminder", "UrlProvenanceMiddleware"} <= kinds
        deps.aclose.assert_awaited_once()

    async def test_a_slot_that_defers_its_tools_gets_them_deferred_and_announced(self) -> None:
        tools = [MagicMock()]
        groups = (MagicMock(),)

        with (
            patch(f"{_MODULE}.slot_tool_capacity", return_value=MagicMock(defers=True)),
            patch(f"{_MODULE}.slot_provider", return_value="anthropic"),
            patch(f"{_MODULE}.tool_groups", return_value=groups),
            patch(f"{_MODULE}.tool_groups_block", return_value="GROUPS"),
        ):
            binding = await proactive_work._binding("heartbeat_message", tools, "t", [])

        assert binding.tools == tools
        assert binding.announcement == "GROUPS"
        assert [type(m).__name__ for m in binding.middleware] == ["DeferredToolsMiddleware"]

    async def test_a_slot_that_binds_eagerly_keeps_the_most_relevant_under_its_ceiling(
        self,
    ) -> None:
        tools = [MagicMock(), MagicMock(), MagicMock()]
        for index, tool in enumerate(tools):
            tool.name = f"tool_{index}"
        selector = MagicMock()
        selector.embed_query = AsyncMock(return_value=[0.1])
        selector.rank_tools.return_value = ["tool_2", "tool_0", "tool_1"]

        with (
            patch(f"{_MODULE}.slot_tool_capacity", return_value=MagicMock(defers=False)),
            patch(f"{_MODULE}.eager_tool_ceiling", return_value=2),
            patch(
                "src.domains.agents.services.tool_selector.get_tool_selector",
                new=AsyncMock(return_value=selector),
            ),
        ):
            binding = await proactive_work._binding("heartbeat_message", tools, "t", [])

        assert [tool.name for tool in binding.tools] == ["tool_2", "tool_0"]
        assert binding.middleware == ()
