"""Native HITL exclusion is atomic, positional and never authorizes an action."""

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.time_utils import now_utc
from src.domains.llm_config import jev_statistics_sink as sink_module
from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer
from src.domains.llm_config.jev_gates import gate_defaults
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import JevStatisticsSink
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import ChoiceAnswer

pytestmark = pytest.mark.unit

EXCLUSION = JevUsage.HITL_EXCLUSION


@pytest.fixture
def sink() -> Iterator[JevStatisticsSink]:
    fresh = JevStatisticsSink()
    with patch.object(sink_module, "_SINK", fresh):
        yield fresh


def answer(choice, confidence=0.999):
    return ChoiceAnswer(
        type="choice",
        choice=choice,
        confidence=confidence,
        probabilities={choice: confidence, "uncertain": 1 - confidence},
    )


def clear_answers(items):
    return {**items, "reference_scope": answer("clear", 0.8)}


async def call(items, answers, **kwargs):
    """What the native filter keeps, with the request it sent and its debug record."""
    kept, _, request, debug = await call_with_unapplied(items, answers, **kwargs)
    return kept, request, debug


async def call_with_unapplied(
    items, answers, *, outcome="success", mutate=False, criteria="Exclude newsletters"
):
    from src.domains.agents.services.hitl import jev_item_filter as module

    async def native(**kwargs):
        if mutate:
            items.reverse()
        return DecisionAttempt(outcome=outcome, answers=answers)

    with (
        patch.object(
            module, "runtime_context_if_running", return_value=SimpleNamespace(user_id=uuid4())
        ),
        patch.object(module, "choose_many_with_jev", AsyncMock(side_effect=native)) as request,
        patch.object(module, "record_action", AsyncMock()) as debug,
    ):
        kept, unapplied = await module.try_filter_items(items, criteria, "run")
    return kept, unapplied, request, debug


async def test_full_previews_shared_in_one_batch_and_original_indices_kept():
    items = [
        {"id": "a", "subject": "same", "body": "a" * 500},
        {"id": "b", "subject": "same", "read": False},
    ]
    result, request, debug = await call(
        items, clear_answers({"item_0": answer("exclude"), "item_1": answer("keep")})
    )
    assert result == [1] and request.await_count == 1
    assert request.call_args.kwargs["state"]["items"]["item_0"]["body"] == "a" * 500
    assert request.call_args.kwargs["state"]["items"]["item_1"]["read"] is False
    assert "items.item_0" in request.call_args.kwargs["questions"]["item_0"].instructions
    assert set(request.call_args.kwargs["questions"]) == {"item_0", "item_1", "reference_scope"}
    assert (
        "`exclude_criteria`"
        in request.call_args.kwargs["questions"]["reference_scope"].instructions
    )
    assert debug.call_args.kwargs["target"] == "human_reconfirmation"
    assert (
        debug.call_args.kwargs["decision_labels"]()["reference_scope"]
        == "Exclusion reference scope"
    )
    assert len(items) == 2


@pytest.mark.parametrize(
    "answers",
    [
        {"item_0": answer("exclude"), "item_1": answer("keep", 0.6)},
        {"item_0": answer("exclude"), "item_1": answer("uncertain")},
        {"item_0": answer("exclude")},
        {"item_0": answer("exclude"), "item_1": answer("invented")},
    ],
)
async def test_one_ambiguous_or_missing_answer_falls_back_for_entire_list(answers):
    result, _, debug = await call([{"subject": "a"}, {"subject": "b"}], clear_answers(answers))
    assert result is None and debug.call_args.kwargs["action"] == "fallback"


@pytest.mark.parametrize("outcome", ["disabled", "timeout", "invalid_response", "unavailable"])
async def test_native_unavailability_leaves_existing_filter(outcome):
    assert (await call([{"subject": "a"}], {}, outcome=outcome))[0] is None


async def test_all_exclusions_are_distinct_from_failure():
    assert (await call([{"subject": "a"}], clear_answers({"item_0": answer("exclude")})))[0] == []


async def test_changed_input_never_receives_a_stale_native_decision():
    assert (
        await call(
            [{"subject": "a"}, {"subject": "b"}],
            clear_answers({"item_0": answer("exclude"), "item_1": answer("keep")}),
            mutate=True,
        )
    )[0] is None


@pytest.mark.parametrize("count", [24, 25])
async def test_over_limit_batch_never_qualifies_only_a_subset(count):
    result, request, _ = await call([{"subject": str(i)} for i in range(count)], {})
    assert result is None
    request.assert_not_awaited()


async def test_twenty_three_items_share_the_last_question_with_reference_scope():
    items = [{"subject": str(i)} for i in range(23)]
    verdicts = clear_answers({f"item_{i}": answer("keep") for i in range(23)})
    result, request, debug = await call(items, verdicts)
    assert result == list(range(23))
    assert request.await_count == 1
    assert len(request.call_args.kwargs["questions"]) == 24
    labels = debug.call_args.kwargs["decision_labels"]()
    assert len(labels) == 24 and labels["item_22"] == "22"
    assert labels["reference_scope"] == "Exclusion reference scope"


@pytest.mark.parametrize(
    "scope",
    [
        {},
        {"reference_scope": answer("clear", 0.799)},
        {"reference_scope": answer("uncertain")},
        {"reference_scope": answer("invented")},
        {"arbitrary_scope": answer("clear")},
        {"reference_scope": answer("clear"), "foreign": answer("keep")},
    ],
    ids=[
        "missing",
        "low-confidence",
        "ambiguous",
        "unknown-choice",
        "foreign-name",
        "extra-answer",
    ],
)
async def test_missing_ambiguous_or_foreign_scope_never_applies_confident_items(scope):
    result, request, debug = await call(
        [{"subject": "a"}, {"subject": "b"}],
        {"item_0": answer("exclude"), "item_1": answer("keep"), **scope},
    )
    assert result is None and request.await_count == 1
    assert debug.call_args.kwargs["action"] == "fallback"
    assert debug.call_args.kwargs["outcome"] == "uncertain"


@pytest.mark.parametrize("name", ["Robin", "Keala", "Zoë", "光"])
async def test_duplicate_names_cannot_expand_singular_exclusion_when_scope_is_ambiguous(name):
    items = [{"id": "a", "from": name}, {"id": "b", "from": name}]
    result, _, debug = await call(
        items,
        {
            "item_0": answer("exclude"),
            "item_1": answer("exclude"),
            "reference_scope": answer("uncertain"),
        },
        criteria=f"Exclude the email from {name}.",
    )
    assert result is None and items == [{"id": "a", "from": name}, {"id": "b", "from": name}]
    assert debug.call_args.kwargs["target"] == "item_filter"


async def test_a_list_handed_back_keeps_each_item_answer_for_comparison():
    """One hesitant item sends the WHOLE list back: the clear ones were not applied either."""
    kept, unapplied, _, _ = await call_with_unapplied(
        [{"subject": "a"}, {"subject": "b"}, {"subject": "c"}],
        clear_answers(
            {
                "item_0": answer("exclude"),
                "item_1": answer("keep", 0.6),
                "item_2": answer("uncertain"),
            }
        ),
    )
    assert kept is None
    # An abstention decides nothing about its item: there is nothing to compare for it.
    assert unapplied == {
        0: UnappliedAnswer(EXCLUSION, "item", 0.999, False),
        1: UnappliedAnswer(EXCLUSION, "item", 0.6, True),
    }


async def test_an_applied_changed_or_failed_list_leaves_nothing_to_compare():
    items = [{"subject": "a"}, {"subject": "b"}]
    verdicts = clear_answers({"item_0": answer("exclude"), "item_1": answer("keep")})
    assert (await call_with_unapplied(list(items), verdicts))[:2] == ([1], {})
    # Judged on a list that changed meanwhile: the filter answers another question.
    assert (await call_with_unapplied(list(items), verdicts, mutate=True))[:2] == (None, {})
    assert (await call_with_unapplied(list(items), verdicts, outcome="timeout"))[:2] == (None, {})


@pytest.mark.parametrize(
    ("filter_answer", "agreed"),
    [("[0]", (True, True)), ("[]", (False, True)), ("[0, 1]", (True, False))],
)
async def test_each_unapplied_item_answer_is_compared_with_the_existing_filter(
    sink, filter_answer, agreed
):
    """Item 0 was « exclude » at 0.999, item 1 « keep » at 0.6: the filter confirms each or not."""
    from src.domains.agents.services.hitl import item_filter as service_module
    from src.domains.agents.services.hitl import jev_item_filter as module

    unapplied = {
        0: UnappliedAnswer(EXCLUSION, "item", 0.999, False),
        1: UnappliedAnswer(EXCLUSION, "item", 0.6, True),
    }
    llm = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text=filter_answer)))
    with patch.object(service_module, "get_llm", return_value=llm):
        service = service_module.ItemFilterService()
    with patch.object(module, "try_filter_items", AsyncMock(return_value=(None, unapplied))):
        await service.filter([{"title": "a"}, {"title": "b"}], "a", "r")
    day = now_utc().date()
    assert sink.take().fallback == {
        (day, EXCLUSION.value, "item", 99, agreed[0]): 1,
        (day, EXCLUSION.value, "item", 60, agreed[1]): 1,
    }


async def test_an_unreadable_filter_answer_keeps_every_item_and_compares_nothing(sink):
    from src.domains.agents.services.hitl import item_filter as service_module
    from src.domains.agents.services.hitl import jev_item_filter as module

    unapplied = {0: UnappliedAnswer(EXCLUSION, "item", 0.999, False)}
    llm = SimpleNamespace(
        ainvoke=AsyncMock(return_value=SimpleNamespace(text="Item 0 matches, I would drop it."))
    )
    with patch.object(service_module, "get_llm", return_value=llm):
        service = service_module.ItemFilterService()
    with patch.object(module, "try_filter_items", AsyncMock(return_value=(None, unapplied))):
        assert await service.filter([{"title": "a"}, {"title": "b"}], "a", "r") == [0, 1]
    assert sink.take().fallback == {}


async def test_clear_scope_does_not_lower_the_individual_item_threshold():

    result, _, _ = await call(
        [{"subject": "a"}],
        {
            "item_0": answer(
                "exclude", float(gate_defaults(JevUsage.HITL_EXCLUSION)["item"]) - 0.001
            ),
            "reference_scope": answer("clear", 0.99),
        },
    )
    assert result is None


async def test_real_service_shortcut_and_fallback_share_the_existing_contract():
    from src.domains.agents.services.hitl import item_filter as service_module
    from src.domains.agents.services.hitl import jev_item_filter as module

    llm = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(text="[1]")))
    with patch.object(service_module, "get_llm", return_value=llm):
        service = service_module.ItemFilterService()
    with patch.object(module, "try_filter_items", AsyncMock(return_value=([1], {}))):
        assert await service.filter([{"title": "a"}, {"title": "b"}], "a", "r") == [1]
        llm.ainvoke.assert_not_awaited()
    with patch.object(module, "try_filter_items", AsyncMock(return_value=(None, {}))):
        assert await service.filter([{"title": "a"}, {"title": "b"}], "b", "r") == [0]
        llm.ainvoke.assert_awaited_once()


async def test_real_native_filter_is_checkpointed_and_reconfirmation_stays_mandatory():
    from langgraph.types import Command

    from src.domains.agents.constants import STATE_KEY_FOR_EACH_HITL_CTX
    from src.domains.agents.services.hitl import item_filter as service_module
    from src.domains.agents.services.hitl import jev_item_filter as module
    from tests.unit.domains.agents.nodes.test_for_each_confirm_replay import (
        _build_graph,
        _initial_input,
        _interrupt_payload,
        _make_ctx,
    )

    llm = SimpleNamespace(ainvoke=AsyncMock())
    with patch.object(service_module, "get_llm", return_value=llm):
        service = service_module.ItemFilterService()
    graph = _build_graph()
    config = {"configurable": {"thread_id": "jev-real-filter-replay"}}
    verdicts = [
        DecisionAttempt(
            outcome="success",
            answers=clear_answers(
                {f"item_{i}": answer("exclude" if i == 1 else "keep") for i in range(4)}
            ),
        ),
        DecisionAttempt(
            outcome="success",
            answers=clear_answers(
                {f"item_{i}": answer("exclude" if i == 0 else "keep") for i in range(3)}
            ),
        ),
    ]
    with (
        patch(
            "src.domains.agents.nodes.for_each_confirm_node.get_item_filter_service",
            return_value=service,
        ),
        patch.object(
            module, "runtime_context_if_running", return_value=SimpleNamespace(user_id=uuid4())
        ),
        patch.object(module, "choose_many_with_jev", AsyncMock(side_effect=verdicts)) as native,
    ):
        await graph.ainvoke(_initial_input(_make_ctx()), config)
        for criterion in ("Remove the second item", "Remove the first remaining item"):
            pending = await graph.ainvoke(
                Command(resume={"decision": "EDIT", "exclude_criteria": criterion}), config
            )
            _interrupt_payload(pending)
            checkpoint = await graph.aget_state(config)
            assert checkpoint.values[STATE_KEY_FOR_EACH_HITL_CTX]["approved"] is False
        assert [
            p["subject"] for p in _interrupt_payload(pending)["action_requests"][0]["item_previews"]
        ] == ["item-2", "item-3"]
        approved = await graph.ainvoke(Command(resume={"decision": "APPROVE"}), config)
    assert approved[STATE_KEY_FOR_EACH_HITL_CTX]["filtered_indices"] == [2, 3]
    assert native.await_count == 2
    llm.ainvoke.assert_not_awaited()
