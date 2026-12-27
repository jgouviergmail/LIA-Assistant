"""A model's reply is judged before a word of it is read, and asked for again by one rule.

A provider says how its reply ended beside the reply: finished, cut at its budget, declined,
written outside the schema. The words read alone say none of it. Found on 2026-12-22 with models
that decline a request in a successful answer: twenty-six modules read the words and no verdict,
so a merge that wrote nothing replaced the conversation it summarised, a cut nickname became a
name, and a declined reading of « go ahead? » counted as a yes. The same day a failed call was
found asked again after its outcome was lost, which buys the generation twice (ADR-221).

So a reply goes to a door (``llm/answer_text`` for words, the structured door for an object, the
loop's guard, the turn's answer: ADR-275, ADR-285), and whoever asks again after a failure reads
one of the relaunch rules. Every other place is named here with its reason, and an entry the code
no longer needs is refused.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import pytest

from tests.helpers.model_replies import SourceTree, asked_again, follow_replies

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"
_ANSWER = "infrastructure/llm/answer_text.py"
_RESULTS = "infrastructure/llm/structured_output_results.py"

#: What judges a reply before a word of it is read.
_DOORS = frozenset(
    {
        f"{_ANSWER}::answered_text",
        f"{_ANSWER}::parsable_text",
        f"{_ANSWER}::required_answer",
        f"{_ANSWER}::streamed_answer",
        f"{_ANSWER}::unanswered_reason",
        f"{_RESULTS}::settle_answer",
        f"{_RESULTS}::settle_native_result",
        "domains/agents/nodes/react_output_guard.py::model_call_update",
        "domains/agents/services/unanswered.py::settled_answer",
    }
)

#: A tool answers to a model's names; what it returned is read by its own outcome (ADR-303).
_TOOLS = frozenset(
    {
        "domains/agents/orchestration/parallel_executor.py::_execute_tool",
        "domains/agents/tools/react_tool_wrapper.py::_arun",
    }
)

#: What asks through something else, and who judges what the model answered there.
_ASKED_ELSEWHERE = {
    "domains/agents/services/orchestration/overflow_replay.py::stream_fresh_turn": "the graph",
    "domains/agents/services/orchestration/service.py::execute_graph_stream": "the graph",
    "domains/agents/tools/react_runner.py::run": (
        "an agent's state: the verdict of its last message is the run's typed outcome (ADR-083)"
    ),
    "domains/news/runner.py::run_news_unit": "a job's function, which its caller hands over",
}

#: The words read beside their verdict, never instead of it.
_READ_BESIDE_ITS_VERDICT = {
    "domains/agents/nodes/react_nodes.py::react_call_model_node": "a flag on a log line",
    "domains/agents/nodes/response_node.py::response_node": (
        "the text the turn's door is handed with the reply (settled_answer)"
    ),
    "infrastructure/llm/message_view.py::content_for_model": "an answer the turn has settled",
    "infrastructure/llm/output_refusal.py::_openai_reason": "the refusal IS a block of the reply",
    f"{_RESULTS}::_text_of": "what the structured door reads once the verdict allows it",
    "infrastructure/llm/tool_call_rescue.py::refusal_verdict": "why the structured door refused",
}

#: The model is lent to a library, which asks: what the library reads has been judged.
#: Empty since the history summarizer left (ADR-107 amendment 2026-12-22 (d)): a module
#: that lends a model again is declared here with what ends its answer.
_LENT: dict[str, str] = {}

#: After a failure the code goes on to a model: another request, or a rule of its own.
_ANOTHER_REQUEST = {
    "domains/agents/nodes/post_response_extractions.py::_schedule_post_response_extractions": (
        "the next extractor"
    ),
    "domains/agents/services/orchestration/overflow_replay.py::stream_fresh_turn": (
        "the window refused the request, nothing was generated: once, compacted"
    ),
    "domains/mail_analysis/executor.py::_worker": (
        "the next mail; a failed one is due again later, a bounded number of times (ADR-399)"
    ),
    "domains/notifications/broadcast_service.py::_translate_to_languages": "the next language",
    "domains/personalities/service.py::_auto_translate_missing": "the next language",
    "domains/personalities/service.py::_propagate_translations": "the next language",
    "domains/personalities/translation_service.py::translate_to_all_languages": (
        "the next language"
    ),
    "domains/telephony/reapers.py::telephony_return_reaper": "the next call",
    "domains/telephony/return_synthesis.py::deliver_return_with_retry": (
        "the delivery of a call told once; a synthesis that fails has its own fallback"
    ),
    "infrastructure/scheduler/interest_subject_clustering.py::_run_for_users": "the next account",
    "infrastructure/scheduler/journal_consolidation.py::process_journal_consolidation": (
        "the next account"
    ),
    "infrastructure/scheduler/lia_mailbox_sweep.py::_sweep_every_mailbox": (
        "the next account's e-mail; an e-mail whose turn failed is settled, never run again"
    ),
}


@cache
def _tree() -> SourceTree:
    return SourceTree(
        {
            path.relative_to(_SRC).as_posix(): path.read_text(encoding="utf-8")
            for path in _SRC.rglob("*.py")
        }
    )


def _report(found: set[str], declared: set[str], remedy: str) -> str:
    undeclared, stale = sorted(found - declared), sorted(declared - found)
    return f"{remedy}\n  not declared: {undeclared}\n  declared for nothing: {stale}"


class TestTheTree:
    """What ``src`` does today."""

    def test_the_words_of_a_reply_are_read_by_a_door(self) -> None:
        found = follow_replies(_tree(), doors=_DOORS, not_a_model=_TOOLS)
        declared = set(_READ_BESIDE_ITS_VERDICT)
        assert found.by_hand == declared, _report(
            found.by_hand,
            declared,
            "Read a reply through answered_text, required_answer, streamed_answer or "
            f"parsable_text ({_ANSWER}), never through its .text or .content.",
        )

    def test_every_reply_reaches_a_door(self) -> None:
        found = follow_replies(_tree(), doors=_DOORS, not_a_model=_TOOLS)
        declared = set(_ASKED_ELSEWHERE)
        assert found.unread == declared, _report(
            found.unread,
            declared,
            "Hand the reply to a door in the function that asked, or return it to one that does.",
        )

    def test_a_model_lent_to_a_library_is_declared(self) -> None:
        assert _tree().lent_models() == set(_LENT)

    def test_a_lent_model_is_seen_and_an_asked_one_is_not(self) -> None:
        """The registry is empty today: the eye that fills it is proven on a case."""
        lent = "def build():\n    return Library(get_llm('compaction'))\n"
        asked = (
            "async def ask(messages):\n"
            "    return await get_llm('compaction').ainvoke(messages)\n"
        )
        tree = SourceTree({"domains/lent.py": lent, "domains/asked.py": asked})

        assert tree.lent_models() == {"domains/lent.py"}

    def test_a_failed_call_is_asked_again_by_a_rule(self) -> None:
        found = asked_again(_tree(), not_a_model=_TOOLS)
        declared = set(_ANOTHER_REQUEST)
        assert found == declared, _report(
            found,
            declared,
            "Ask client_retries.may_be_asked_again (the same request) or "
            "may_send_in_another_form (another one) before asking after a failure (ADR-221).",
        )

    def test_every_door_and_every_tool_is_still_there(self) -> None:
        gone = [place for place in sorted(_DOORS | _TOOLS) if not _tree().functions(place)]
        assert not gone


_DOOR = "infrastructure/llm/answer_text.py"
_DOOR_SOURCE = "def answered_text(message): return message.text\n"
_IMPORT = "from src.infrastructure.llm.answer_text import answered_text\n"


def _follow(source: str, **others: str) -> tuple[set[str], set[str]]:
    """What a module does with its replies, by function name."""
    sources = {"domains/a.py": source, _DOOR: _DOOR_SOURCE}
    sources |= {f"domains/{name}.py": text for name, text in others.items()}
    found = follow_replies(SourceTree(sources), doors={f"{_DOOR}::answered_text"})
    return _names(found.by_hand), _names(found.unread)


def _names(places: set[str]) -> set[str]:
    return {place.split("::")[1] for place in places}


_BY_HAND = {
    "content": "    reply = await model.ainvoke(messages)\n    return reply.content",
    "text": "    reply = await model.ainvoke(messages)\n    return reply.text.strip()",
    "in one breath": "    return (await model.ainvoke(messages)).content",
    "str": "    reply = await model.ainvoke(messages)\n    return str(reply)",
    "f-string": "    reply = await model.ainvoke(messages)\n    return f'{reply}'",
    "getattr": "    reply = await model.ainvoke(messages)\n    return getattr(reply, 'content', '')",
    "our own call": (
        "    reply = await invoke_with_instrumentation(model, messages)\n    return reply.text"
    ),
    "under a clock": (
        "    reply = await asyncio.wait_for(model.ainvoke(messages), 5)\n    return reply.text"
    ),
    "walrus": "    if (reply := await model.ainvoke(messages)):\n        return reply.content",
    "one branch": (
        "    reply = await model.ainvoke(messages) if messages else None\n    return reply.text"
    ),
    "streamed": "    async for chunk in model.astream(messages):\n        yield chunk.content",
    "streamed at once": (
        "    said = [chunk.text async for chunk in model.astream(messages)]\n    return said"
    ),
    "side by side": (
        "    replies = await asyncio.gather(model.ainvoke(a), model.ainvoke(b))\n"
        "    return [reply.text for reply in replies]"
    ),
}


class TestItSeesAReplyReadByHand:
    """Each spelling a reader could take, on a source of its own."""

    @pytest.mark.parametrize("body", _BY_HAND.values(), ids=_BY_HAND.keys())
    def test_in_the_function_that_asked(self, body: str) -> None:
        by_hand, unread = _follow(f"async def read(model, messages):\n{body}\n")
        assert by_hand == {"read"}
        assert unread == {"read"}

    def test_beside_a_door_all_the_same(self) -> None:
        """A door asked for one reply does not cover the words of another read."""
        by_hand, _ = _follow(
            f"{_IMPORT}"
            "async def read(model):\n"
            "    reply = await model.ainvoke([])\n"
            "    return answered_text(reply) or reply.content\n"
        )
        assert by_hand == {"read"}

    def test_in_a_helper_it_is_handed_to(self) -> None:
        by_hand, unread = _follow(
            "async def ask(model):\n"
            "    reply = await model.ainvoke([])\n"
            "    return _words(answer=reply)\n"
            "def _words(answer):\n"
            "    return answer.content\n"
        )
        assert (by_hand, unread) == ({"_words"}, {"ask"})

    def test_in_a_method_and_in_another_module(self) -> None:
        by_hand, unread = _follow(
            "from src.domains.b import Reader\n"
            "class Service:\n"
            "    async def ask(self, model):\n"
            "        reply = await self._reply(model)\n"
            "        return Reader().words(reply)\n"
            "    async def _reply(self, model):\n"
            "        return await model.ainvoke([])\n",
            b="class Reader:\n    def words(self, reply):\n        return reply.text\n",
        )
        assert by_hand == {"words"}
        assert unread == set()  # the asker left it to a caller, which is named by what it reads

    def test_through_a_package_that_re_exports_the_reader(self) -> None:
        by_hand, _ = _follow(
            "from src.domains.pack import words\n"
            "async def ask(model):\n"
            "    return words(await model.ainvoke([]))\n",
            **{
                "pack/__init__": "from .reader import words\n",
                "pack/reader": "def words(reply):\n    return reply.content\n",
            },
        )
        assert by_hand == {"words"}


_OUT_OF_SIGHT = {
    "dropped": "    await model.ainvoke([])",
    "kept on an object": "    self.reply = await model.ainvoke([])",
    "unpacked": "    first, second = await asyncio.gather(model.ainvoke(a), model.ainvoke(b))",
    "put in a list": "    found.append(await model.ainvoke([]))",
    "put in a dict": "    return {'reply': await model.ainvoke([])}",
}


class TestItSeesAReplyNobodyJudged:
    """What it cannot follow is reported, never passed over."""

    @pytest.mark.parametrize("body", _OUT_OF_SIGHT.values(), ids=_OUT_OF_SIGHT.keys())
    def test_a_reply_that_goes_out_of_sight(self, body: str) -> None:
        _, unread = _follow(f"async def ask(self, model):\n{body}\n")
        assert unread == {"ask"}

    def test_a_reply_returned_to_nobody(self) -> None:
        _, unread = _follow("async def ask(model):\n    return await model.ainvoke([])\n")
        assert unread == {"ask"}


_TAKEN_TO_A_DOOR = {
    "at once": "async def ask(model):\n    return answered_text(await model.ainvoke([]))\n",
    "by name": (
        "async def ask(model):\n    reply = await model.ainvoke([])\n"
        "    said = answered_text(message=reply)\n    return said\n"
    ),
    "by a helper": (
        "async def ask(model):\n    return _judge(await model.ainvoke([]))\n"
        "def _judge(reply):\n    return answered_text(reply)\n"
    ),
    "by the caller": (
        "async def ask(model):\n    return await model.ainvoke([])\n"
        "async def read(model):\n    return answered_text(await ask(model))\n"
    ),
    "no reply at all": "async def ask(messages):\n    return messages[-1].content\n",
    "a function of ours by the same name": (
        "async def invoke(job):\n    return job.text\n"
        "async def run(job):\n    done = await invoke(job)\n    return done.text\n"
    ),
}


class TestItLeavesTheRestAlone:
    """A reply a door took, by whatever way it went there."""

    @pytest.mark.parametrize("source", _TAKEN_TO_A_DOOR.values(), ids=_TAKEN_TO_A_DOOR.keys())
    def test_nothing_is_reported(self, source: str) -> None:
        assert _follow(_IMPORT + source) == (set(), set())


def _again(source: str, **others: str) -> set[str]:
    sources = {"domains/a.py": source} | {f"domains/{n}.py": text for n, text in others.items()}
    return _names(asked_again(SourceTree(sources)))


class TestItSeesAModelAskedAgain:
    """After a failure, whichever way the code comes back to a model."""

    def test_in_the_handler_through_another_function(self) -> None:
        assert _again(
            "async def ask(model):\n"
            "    try:\n        return await get_structured_output(model)\n"
            "    except ValueError:\n        return await _raw(model)\n"
            "async def _raw(model):\n    return await model.ainvoke([])\n"
        ) == {"ask"}

    def test_by_the_loop_around_it(self) -> None:
        assert _again(
            "async def ask(model):\n"
            "    for _ in range(3):\n"
            "        try:\n            return await model.ainvoke([])\n"
            "        except TimeoutError:\n            logger.warning('again')\n"
        ) == {"ask"}

    def test_further_down_once_the_failure_is_swallowed(self) -> None:
        assert _again(
            "async def ask(model):\n"
            "    reply = None\n"
            "    try:\n        reply = await invoke_with_instrumentation(model)\n"
            "    except Exception:\n        reply = None\n"
            "    return reply or await model.ainvoke([])\n"
        ) == {"ask"}

    def test_around_what_asks_in_another_module(self) -> None:
        assert _again(
            "from src.domains.b import Synthesis\n"
            "async def run():\n"
            "    while True:\n"
            "        try:\n            return await Synthesis().write()\n"
            "        except Exception:\n            await asyncio.sleep(1)\n",
            b="class Synthesis:\n    async def write(self):\n"
            "        return await get_structured_output(self.model)\n",
        ) == {"run"}

    @pytest.mark.parametrize(
        "handler",
        [
            "        except Exception:\n            raise\n",
            "        except Exception:\n            return None\n",
            "        except Exception as lost:\n"
            "            if not may_be_asked_again(model, lost, 0):\n                raise\n",
        ],
        ids=["raises", "returns", "asks the rule"],
    )
    def test_not_when_the_handler_leaves_or_reads_a_rule(self, handler: str) -> None:
        assert not _again(
            "async def ask(model):\n    for _ in range(3):\n"
            f"        try:\n            return await model.ainvoke([])\n{handler}"
        )

    def test_not_when_nothing_is_asked_after_the_failure(self) -> None:
        assert not _again(
            "async def ask(model):\n"
            "    try:\n        reply = await model.ainvoke([])\n"
            "    except Exception:\n        reply = None\n"
            "    return reply\n"
        )
