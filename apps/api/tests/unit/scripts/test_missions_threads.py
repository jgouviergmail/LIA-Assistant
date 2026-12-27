"""A work left unsaid leaves its discussion where it found it (lot 0).

Six scenes were played on 2026-12-25: the person asks something, a work they never hear of
runs in the same discussion, they go on. In four of them the next answers spoke of it (« the
invoice still matches its quote »). What is proven here, on a real graph, a real saver and a
real store, is that the next turn reads the thread the person knows, and that « answer them »
still names whom it named.
"""

from __future__ import annotations

from collections.abc import Iterable
from types import SimpleNamespace
from typing import Annotated, Any, TypedDict
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.store.base import Op, PutOp, Result
from langgraph.store.memory import InMemoryStore

from scripts.missions import measure_work as bench
from scripts.missions import threads
from src.core.constants import CONVERSATION_CLEANUP_PAGE_SIZE
from src.core.conversation_execution import ExecutionRevoked
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.tool_context_scope import tool_context_namespace
from src.domains.conversations.runtime_identity import checkpoint_config
from src.infrastructure.scheduler import out_of_turn_run
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult

pytestmark = pytest.mark.unit

FAILS = "un travail qui échoue"


class _Kept(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    turns: int


async def _answered(state: _Kept) -> _Kept:
    asked = str(state["messages"][-1].content)
    if asked == FAILS:
        raise RuntimeError("the page never answered")
    return {"messages": [AIMessage(content=f"lu : {asked}")], "turns": state.get("turns", 0) + 1}


class _Store(InMemoryStore):
    """A real store that counts what is written to it."""

    written = 0

    async def abatch(self, ops: Iterable[Op]) -> list[Result]:
        asked = list(ops)
        self.written += sum(isinstance(op, PutOp) for op in asked)
        return await super().abatch(asked)


class _Discussion:
    """One discussion on a real graph, its thread kept by a real saver."""

    def __init__(self) -> None:
        graph = StateGraph(_Kept)
        graph.add_node("answer", _answered)
        graph.add_edge(START, "answer")
        graph.add_edge("answer", END)
        self.store = _Store()
        self.graph = graph.compile(checkpointer=InMemorySaver(), store=self.store)
        self.target = ConversationRef(uuid4(), uuid4(), ConversationKind.MAIN, 1, uuid4())

    async def hears(self, words: str) -> None:
        said = {"messages": [HumanMessage(content=words)]}
        await self.graph.ainvoke(said, checkpoint_config(self.target))

    async def holds(self) -> tuple[list[str], int | None]:
        values = (await self.graph.aget_state(checkpoint_config(self.target))).values
        return [str(one.content) for one in values.get("messages", [])], values.get("turns")

    async def looks_up(self, domain: str, **named: str | None) -> None:
        """What a lookup leaves behind it (``context/manager``); None clears an entry."""
        owner, runtime = str(self.target.owner_id), str(self.target.runtime_id)
        place = tool_context_namespace(owner, runtime, domain)
        for key, item in named.items():
            if item is None:
                await self.store.adelete(place, key)
            else:
                await self.store.aput(place, key, {"item": item}, index=False)

    async def names(self) -> dict[tuple[str, str], str]:
        """What « it » and « the second one » name, by domain."""
        prefix = (str(self.target.owner_id), str(self.target.runtime_id), "context")
        found = await self.store.asearch(prefix, limit=10_000)
        return {(one.namespace[3], one.key): one.value["item"] for one in found}


@pytest.fixture
def discussion() -> _Discussion:
    return _Discussion()


async def test_the_next_turn_starts_from_what_the_person_knows(discussion: _Discussion) -> None:
    await discussion.hears("le Canada")
    mark = await threads.mark_of(discussion.graph, discussion.target)
    await discussion.hears("une facture")

    await threads.put_back(discussion.graph, mark)

    assert await discussion.holds() == (["le Canada", "lu : le Canada"], 1)
    await discussion.hears("les États-Unis")
    assert await discussion.holds() == (
        ["le Canada", "lu : le Canada", "les États-Unis", "lu : les États-Unis"],
        2,
    )


async def test_a_work_that_failed_half_way_leaves_nothing_either(discussion: _Discussion) -> None:
    await discussion.hears("le Canada")
    mark = await threads.mark_of(discussion.graph, discussion.target)
    with pytest.raises(RuntimeError):
        await discussion.hears(FAILS)
    assert FAILS in (await discussion.holds())[0]

    await threads.put_back(discussion.graph, mark)

    assert await discussion.holds() == (["le Canada", "lu : le Canada"], 1)


async def test_a_discussion_nothing_was_said_in_is_left_with_nothing(
    discussion: _Discussion,
) -> None:
    mark = await threads.mark_of(discussion.graph, discussion.target)
    await discussion.hears("une facture")

    await threads.put_back(discussion.graph, mark)

    assert await discussion.holds() == ([], None)
    await discussion.hears("bonjour")
    assert await discussion.holds() == (["bonjour", "lu : bonjour"], 1)


async def test_answer_them_names_again_whom_it_named(discussion: _Discussion) -> None:
    """A pronoun reads the last item opened: a work nobody heard of opens items too."""
    await discussion.looks_up("emails", list="Marc, Léa", current="Marc")
    await discussion.looks_up("events", list="the week", current="the dinner")
    mark = await threads.mark_of(discussion.graph, discussion.target)
    await discussion.looks_up("emails", list="the invoices", current="the invoice")
    await discussion.looks_up("events", current=None)
    await discussion.looks_up("files", current="the quote")

    await threads.put_back(discussion.graph, mark)

    assert await discussion.names() == {
        ("emails", "list"): "Marc, Léa",
        ("emails", "current"): "Marc",
        ("events", "list"): "the week",
        ("events", "current"): "the dinner",
    }


async def test_what_a_work_never_touched_is_not_written_again(
    discussion: _Discussion,
) -> None:
    await discussion.looks_up("emails", list="Marc, Léa", current="Marc")
    mark = await threads.mark_of(discussion.graph, discussion.target)
    await discussion.hears("une facture")
    before = discussion.store.written

    await threads.put_back(discussion.graph, mark)

    assert discussion.store.written == before
    assert await discussion.names() == {
        ("emails", "list"): "Marc, Léa",
        ("emails", "current"): "Marc",
    }


async def test_every_item_goes_back_however_many_there_are(discussion: _Discussion) -> None:
    domains = [f"domain-{one}" for one in range(CONVERSATION_CLEANUP_PAGE_SIZE + 1)]
    for domain in domains:
        await discussion.looks_up(domain, current="theirs")
    mark = await threads.mark_of(discussion.graph, discussion.target)
    for domain in domains:
        await discussion.looks_up(domain, current="a work's")

    await threads.put_back(discussion.graph, mark)

    names = await discussion.names()
    assert len(names) == len(domains) and set(names.values()) == {"theirs"}


async def test_nothing_goes_back_but_what_this_discussion_names(discussion: _Discussion) -> None:
    """The same store keeps the account's memories and its other discussions."""
    owner = str(discussion.target.owner_id)
    beside = [(owner, "memories"), tool_context_namespace(owner, str(uuid4()), "emails")]
    mark = await threads.mark_of(discussion.graph, discussion.target)
    for place in beside:
        await discussion.store.aput(place, "current", {"item": "Marc"}, index=False)

    await threads.put_back(discussion.graph, mark)

    kept = [await discussion.store.aget(place, "current") for place in beside]
    assert [one.value for one in kept if one is not None] == [{"item": "Marc"}] * 2


async def test_a_run_that_lost_its_discussion_moves_nothing_there(
    discussion: _Discussion, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The thread goes first: its write is the one that is refused to a lost run."""
    await discussion.hears("le Canada")
    await discussion.looks_up("emails", current="Marc")
    mark = await threads.mark_of(discussion.graph, discussion.target)
    await discussion.looks_up("emails", current="what the next run opened")

    async def refused(*_args: Any, **_kwargs: Any) -> None:
        raise ExecutionRevoked()

    monkeypatch.setattr(discussion.graph.checkpointer, "aput", refused)
    with pytest.raises(ExecutionRevoked):
        await threads.put_back(discussion.graph, mark)

    assert await discussion.names() == {("emails", "current"): "what the next run opened"}


@pytest.mark.parametrize(
    ("outcome", "told", "left_as_found"),
    [
        pytest.param(RunOutcome.SUCCESS, True, False, id="told: the thread keeps it"),
        pytest.param(RunOutcome.SUCCESS, False, True, id="not told"),
        pytest.param(RunOutcome.SUCCESS, None, True, id="nobody decided"),
        pytest.param(RunOutcome.FAILED, None, True, id="failed"),
        pytest.param(RunOutcome.FAILED, True, True, id="failed once decided"),
    ],
)
async def test_a_work_left_unsaid_puts_its_discussion_back(
    outcome: RunOutcome,
    told: bool | None,
    left_as_found: bool,
    discussion: _Discussion,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    said = bench.Said()

    async def attempts(_request: Any) -> RunResult:
        await discussion.hears("une facture")
        said.told = told
        return RunResult(outcome=outcome, text="Tout concorde.")

    async def graph() -> Any:
        return discussion.graph

    monkeypatch.setattr(out_of_turn_run, "_attempt_until_settled", attempts)
    monkeypatch.setattr(bench, "built_graph", graph)
    await discussion.hears("le Canada")
    asked: Any = SimpleNamespace(admission=SimpleNamespace(target=discussion.target))
    arm = bench.Arm("told", "FRAME", verdict="Decided.")

    with bench.substitutions(bench.AddressRecorder(bound=False), said, arm):
        result = await out_of_turn_run._attempt_until_settled(asked)

    assert (result.outcome, result.text) == (outcome, "Tout concorde.")
    held, _ = await discussion.holds()
    assert held[:2] == ["le Canada", "lu : le Canada"]
    assert (held[2:] == []) is left_as_found
    assert out_of_turn_run._attempt_until_settled is attempts
