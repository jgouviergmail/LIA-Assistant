"""Unit tests for the response-context prefetch module.

Covers the prefetch registry lifecycle (start / pop / eviction / kill-switch)
and the neutral-degradation contract of fetch_response_context.

Reference: services/response_context.py (initiative ∥ response latency overlap).
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage

from src.domains.agents.analysis.resolved_references import (
    ReferenceSource,
    ReferenceValueKind,
    ResolvedReferenceEntry,
)
from src.domains.agents.services import response_context as rc
from src.domains.memories.emotional_state import EmotionalState
from tests.helpers.runtime_context import installed_runtime_context


@pytest.fixture(autouse=True)
def _isolated_registry() -> Any:
    """Guarantee an empty prefetch registry around every test."""
    rc.reset_response_context_prefetch()
    yield
    rc.reset_response_context_prefetch()


def _make_bundle(**overrides: Any) -> rc.ResponseContextBundle:
    return rc.ResponseContextBundle(**overrides)


@pytest.mark.unit
@pytest.mark.asyncio
class TestWhatTheTurnRecalls:
    """The exchanges a turn recalls join its bundle, after the injections (ADR-417)."""

    async def test_the_recall_is_asked_with_the_vector_the_injections_computed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: dict[str, Any] = {}

        async def _injections(
            state: Any, config: Any, run_id: str, **kwargs: Any
        ) -> rc.ResponseContextBundle:
            asked["injections"] = kwargs
            return _make_bundle(user_message_embedding=[0.1, 0.2], rag_context="DOCS")

        async def _recall(**kwargs: Any) -> str:
            asked.update(kwargs)
            return "SAID"

        monkeypatch.setattr(rc, "_fetch_injections", _injections)
        monkeypatch.setattr(rc, "past_exchanges_for_turn", _recall)
        owner, discussion = uuid4(), uuid4()

        with installed_runtime_context(
            user_id=owner, conversation_id=str(discussion), runtime_id=uuid4()
        ):
            bundle = await rc.fetch_response_context(
                {"user_timezone": "America/New_York"},
                {"configurable": {}},
                "run-9",
                include_system_rag=False,
                profile_subjects=("my brother",),
            )

        assert (bundle.past_exchanges, bundle.rag_context) == ("SAID", "DOCS")
        assert asked["injections"] == {
            "include_system_rag": False,
            "profile_subjects": ("my brother",),
        }
        assert (asked["user_id"], asked["run_id"]) == (str(owner), "run-9")
        assert asked["vector"] == [0.1, 0.2]
        assert asked["discussion"] == str(discussion)
        # Every line is dated on the person's clock, the one the state carries.
        assert str(asked["zone"]) == "America/New_York"

    async def test_a_turn_with_no_vector_still_asks_and_is_answered_nothing(self) -> None:
        """No owner, no vector: the builder itself answers the empty block."""
        bundle = await rc.fetch_response_context({}, {"configurable": {}}, "run-x")

        assert bundle.past_exchanges == ""


@pytest.mark.unit
@pytest.mark.asyncio
class TestPrefetchRegistry:
    """start_response_context_prefetch / pop_response_context lifecycle."""

    async def test_start_then_pop_returns_bundle_marked_prefetched(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def _fake_fetch(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            return _make_bundle(psyche_context="XML")

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")
        bundle = await rc.pop_response_context("run-1")

        assert bundle is not None
        assert bundle.prefetched is True
        assert bundle.psyche_context == "XML"

    async def test_pop_without_start_returns_none(self) -> None:
        assert await rc.pop_response_context("never-started") is None

    async def test_peek_reads_the_bundle_without_consuming_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The ReAct setup reads the prefetched RAG block; the response node still pops it."""

        async def _fake_fetch(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            return _make_bundle(rag_context="DOCS")

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")
        peeked = await rc.peek_response_context("run-1")
        popped = await rc.pop_response_context("run-1")

        assert peeked is not None and peeked.rag_context == "DOCS"
        assert popped is peeked
        assert await rc.peek_response_context("run-1") is None, "gone once popped"

    async def test_peek_without_start_returns_none(self) -> None:
        assert await rc.peek_response_context("never-started") is None

    async def test_pop_consumes_the_task(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def _fake_fetch(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            return _make_bundle()

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")
        assert await rc.pop_response_context("run-1") is not None
        assert await rc.pop_response_context("run-1") is None

    async def test_start_is_idempotent_per_run_id(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[str] = []

        async def _fake_fetch(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            calls.append(run_id)
            return _make_bundle()

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")
        rc.start_response_context_prefetch({}, {}, "run-1")
        await rc.pop_response_context("run-1")

        assert calls == ["run-1"]

    async def test_kill_switch_disables_prefetch(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", False, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")

        assert await rc.pop_response_context("run-1") is None

    async def test_unknown_run_id_is_ignored(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "unknown")
        rc.start_response_context_prefetch({}, {}, "")

        assert await rc.pop_response_context("unknown") is None
        assert await rc.pop_response_context("") is None

    async def test_failed_fetch_returns_none_from_pop(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        async def _boom(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            raise RuntimeError("fetch exploded")

        monkeypatch.setattr(rc, "fetch_response_context", _boom)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")

        assert await rc.pop_response_context("run-1") is None

    async def test_pop_times_out_and_falls_back(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def _slow_fetch(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            await asyncio.sleep(30)
            return _make_bundle()

        monkeypatch.setattr(rc, "fetch_response_context", _slow_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)
        monkeypatch.setattr(
            rc.settings, "response_context_prefetch_await_timeout_seconds", 0.01, raising=False
        )

        rc.start_response_context_prefetch({}, {}, "run-1")

        assert await rc.pop_response_context("run-1") is None

    async def test_registry_bounded_with_eviction(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def _fake_fetch(
            state: Any, config: Any, run_id: str, **_kw: Any
        ) -> rc.ResponseContextBundle:
            await asyncio.sleep(30)  # keep tasks pending so they stay registered
            return _make_bundle()

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_max_entries", 2, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1")
        rc.start_response_context_prefetch({}, {}, "run-2")
        rc.start_response_context_prefetch({}, {}, "run-3")

        # Oldest evicted (and cancelled), newest two remain
        assert await rc.pop_response_context("run-1") is None
        assert "run-2" in rc._prefetch_tasks
        assert "run-3" in rc._prefetch_tasks


@pytest.mark.unit
@pytest.mark.asyncio
class TestFetchResponseContextNeutral:
    """fetch_response_context degrades to a neutral bundle without I/O."""

    async def test_empty_state_and_config_yield_neutral_bundle(self) -> None:
        bundle = await rc.fetch_response_context({}, {"configurable": {}}, "run-x")

        assert bundle.prefetched is False
        assert bundle.psychological_profile is None
        assert bundle.rag_context is None
        assert bundle.app_knowledge_context == ""
        assert bundle.journal_context == ""
        assert bundle.journal_injected_ids == []
        assert bundle.user_model_block == ""
        assert bundle.psyche_context == ""
        assert bundle.user_msg_is_trivial is True
        assert bundle.user_message_embedding is None


@pytest.mark.unit
@pytest.mark.asyncio
class TestSystemRagDeferral:
    """Latency lot R2 — router-entry prefetch defers the QI-dependent system RAG.

    `_inject_system_rag` reads `is_app_help_query` from query_intelligence,
    which does not exist yet when the prefetch starts at router entry: the
    bundle must flag the deferral so the response node resolves it inline
    with the fresh, current-turn intelligence.
    """

    async def test_include_system_rag_false_sets_deferred_flag(self) -> None:
        bundle = await rc.fetch_response_context(
            {}, {"configurable": {}}, "run-x", include_system_rag=False
        )

        assert bundle.system_rag_deferred is True
        assert bundle.app_knowledge_context == ""

    async def test_default_keeps_system_rag_inline(self) -> None:
        bundle = await rc.fetch_response_context({}, {"configurable": {}}, "run-x")

        assert bundle.system_rag_deferred is False

    async def test_start_prefetch_propagates_include_system_rag(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict[str, Any] = {}

        async def _fake_fetch(
            state: Any, config: Any, run_id: str, include_system_rag: bool = True
        ) -> rc.ResponseContextBundle:
            seen["include_system_rag"] = include_system_rag
            return _make_bundle()

        monkeypatch.setattr(rc, "fetch_response_context", _fake_fetch)
        monkeypatch.setattr(rc.settings, "response_context_prefetch_enabled", True, raising=False)

        rc.start_response_context_prefetch({}, {}, "run-1", include_system_rag=False)
        assert await rc.pop_response_context("run-1") is not None
        assert seen["include_system_rag"] is False

    async def test_fetch_app_knowledge_context_empty_when_not_app_help(self) -> None:
        assert await rc.fetch_app_knowledge_context({}, "any question", "run-x") == ""

    async def test_fetch_app_knowledge_context_marker_on_app_help(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # System RAG chunks disabled → the bare APP_HELP_QUERY marker is
        # returned (get_response_prompt then loads the app identity prompt).
        monkeypatch.setattr(rc.settings, "rag_spaces_system_enabled", False, raising=False)
        state = {"query_intelligence": {"is_app_help_query": True}}

        ctx = await rc.fetch_app_knowledge_context(state, "how do I use LIA?", "run-x")

        assert ctx == "APP_HELP_QUERY"


@pytest.mark.unit
@pytest.mark.asyncio
class TestUserRagDebugPayload:
    """The response observes the injected results; retrieval owns its at-use bounds."""

    async def _run(self, monkeypatch: pytest.MonkeyPatch, chunks: list[Any]) -> dict[str, Any]:
        from uuid import uuid4

        class _Ctx:
            async def __aenter__(self) -> Any:
                return object()

            async def __aexit__(self, *_a: Any) -> bool:
                return False

        result = type(
            "R",
            (),
            {
                "chunks": chunks,
                "spaces_searched": 1,
                "total_results": len(chunks),
                "to_prompt_context": lambda self: "CTX",
            },
        )()

        async def _fake_retrieve(**_kw: Any) -> Any:
            return result

        # The neighbouring injections are not under test. Memory and journals are
        # off for this account, so no reader needs the message embedding; the
        # rhythm block of an account with nothing learned is empty. Patched
        # before the session factory below: importing the ambient module here
        # binds the real factory, never this test's double.
        monkeypatch.setattr(
            "src.infrastructure.llm.user_message_embedding.get_or_compute_embedding",
            AsyncMock(return_value=None),
        )
        monkeypatch.setattr(
            "src.domains.habits.ambient.build_habits_rhythm_block", AsyncMock(return_value="")
        )
        monkeypatch.setattr(
            "src.domains.relations.debrief.injection._directory",
            AsyncMock(return_value=([], None)),
        )

        monkeypatch.setattr(rc.settings, "rag_spaces_enabled", True, raising=False)
        monkeypatch.setattr(rc.settings, "rag_spaces_retrieval_min_score", 0.62, raising=False)
        monkeypatch.setattr(rc.settings, "rag_spaces_retrieval_limit", 5, raising=False)
        monkeypatch.setattr(
            "src.domains.rag_spaces.retrieval.retrieve_rag_context", _fake_retrieve, raising=False
        )
        monkeypatch.setattr(
            "src.infrastructure.database.session.get_db_context", lambda: _Ctx(), raising=False
        )

        from langchain_core.messages import HumanMessage

        from tests.helpers.debug_observation import observing

        with (
            observing("run-1") as probe,
            installed_runtime_context(user_id=uuid4(), thread_id="t-1"),
        ):
            bundle = await rc.fetch_response_context(
                {"messages": [HumanMessage(content="what does my contract say?")]},
                {"configurable": {"thread_id": "t-1"}},
                "run-1",
            )
        assert bundle.rag_context == ("CTX" if chunks else None)
        return next((e.data for e in probe.events if e.phase == "rag_context"), {})

    async def test_payload_describes_the_chunks_actually_injected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        chunk = type(
            "C", (), {"space_name": "Legal", "original_filename": "c.pdf", "score": 0.74}
        )()

        debug = await self._run(monkeypatch, [chunk])

        assert debug == {
            "spaces_searched": 1,
            "chunks_found": 1,
            "chunks_injected": 1,
            "chunks": [{"space": "Legal", "file": "c.pdf", "score": 0.74}],
        }

    async def test_no_injection_snapshot_when_nothing_is_injected(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The retrieval observation separately explains the empty search."""
        debug = await self._run(monkeypatch, [])

        assert debug == {}


@pytest.mark.unit
@pytest.mark.asyncio
class TestAMessagesDocumentsAreDeclaredUnasked:
    """The documents a message is given on its own are the one unasked context.

    A reranking may leave a passage out of them alone; a search a turn or a person asks
    for says nothing and loses none (ADR-325 amendment 2026-12-23).
    """

    async def test_the_injection_tells_the_search_nobody_asked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        retrieve = AsyncMock(return_value=None)
        monkeypatch.setattr(rc.settings, "rag_spaces_enabled", True, raising=False)
        monkeypatch.setattr("src.domains.rag_spaces.retrieval.retrieve_rag_context", retrieve)

        with installed_runtime_context(user_id=uuid4(), thread_id="t-1"):
            await rc.fetch_user_rag_context(
                config={"configurable": {"thread_id": "t-1"}},
                last_user_message="what does my contract say?",
                run_id="run-1",
            )

        retrieve.assert_awaited_once()
        assert retrieve.await_args.kwargs["unasked"] is True


@pytest.mark.unit
class TestExtractLastUserMessage:
    """extract_last_user_message mirrors the response-node convention."""

    def test_returns_last_human_message_text(self) -> None:
        from langchain_core.messages import AIMessage, HumanMessage

        state = {
            "messages": [
                HumanMessage(content="first"),
                AIMessage(content="reply"),
                HumanMessage(content="second"),
            ]
        }
        assert rc.extract_last_user_message(state) == "second"

    def test_empty_state_returns_empty_string(self) -> None:
        assert rc.extract_last_user_message({}) == ""


@pytest.mark.unit
@pytest.mark.asyncio
class TestPeerContextInjectionFailsSoft:
    """An enrichment must never be able to cost the user their answer.

    The injection promises its "own failure boundary", but the UUID conversion
    that feeds it sat OUTSIDE the try — so a malformed `langgraph_user_id`
    raised straight through `asyncio.gather` and took the whole response node
    with it. Same shape as the psyche injection right above it, which wraps its
    own `UUID(...)` for exactly this reason.
    """

    async def test_a_malformed_user_id_degrades_to_no_context(self) -> None:
        from langchain_core.messages import HumanMessage

        bundle = await rc.fetch_response_context(
            {"messages": [HumanMessage(content="des nouvelles de Marie ?")]},
            {"configurable": {}},
            "run-x",
        )

        assert bundle.peer_context == ""


@pytest.mark.unit
class TestExtractLastUserMessageIsAPlainStr:
    """``HumanMessage.text`` is a ``TextAccessor``, a ``str`` SUBCLASS.

    What this function returns fans out to five consumers; one of them, the RAG
    query, handed it to a SDK that turns a subclass into an empty request
    (measured 2026-09-05: ``500 INTERNAL`` on every turn). The embedding funnel
    now normalises on its own, but the chokepoint that names "the user's
    message" must not hand out a type its readers do not expect either.
    """

    def test_str_content_is_returned_as_an_exact_str(self) -> None:
        from langchain_core.messages import HumanMessage

        state: Any = {"messages": [HumanMessage(content="où en est le rapport ?")]}

        result = rc.extract_last_user_message(state)

        assert type(result) is str
        assert result == "où en est le rapport ?"

    def test_block_content_is_flattened_to_an_exact_str(self) -> None:
        from langchain_core.messages import HumanMessage

        state: Any = {
            "messages": [
                HumanMessage(content=[{"type": "text", "text": "a"}, {"type": "text", "text": "b"}])
            ]
        }

        result = rc.extract_last_user_message(state)

        assert type(result) is str
        assert result == "ab"


_BROTHER = ResolvedReferenceEntry(
    "my brother", "Jean", ReferenceValueKind.PERSON_NAME, ReferenceSource.MEMORY
)


def _turn(*entries: ResolvedReferenceEntry) -> dict[str, Any]:
    return {
        "messages": [HumanMessage(content="Plan a dinner with my brother on Friday")],
        "query_intelligence": {"resolved_references": [entry.to_dict() for entry in entries]},
    }


@pytest.mark.unit
@pytest.mark.asyncio
class TestTheTurnsDesignatedPeople:
    """The response's profile looks up the people the turn designates (2026-12-07).

    The router-entry prefetch builds the profile before the turn's references are
    resolved. When the turn designates someone that profile did not look up, the
    response completes it through the one builder.
    """

    async def test_a_prefetched_profile_is_completed_with_them(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[tuple[str, list[float] | None, tuple[str, ...]]] = []

        async def _fetch(
            config: Any,
            run_id: str,
            *,
            last_user_message: str,
            user_message_embedding: list[float] | None,
            subjects: Any = (),
        ) -> str:
            calls.append((last_user_message, user_message_embedding, tuple(subjects)))
            return "WITH JEAN"

        monkeypatch.setattr(rc, "fetch_memory_profile", _fetch)
        bundle = _make_bundle(psychological_profile="PREFETCHED", user_message_embedding=[0.2])

        profile = await rc.profile_for_turn(_turn(_BROTHER), {}, "run-1", bundle)

        assert profile == "WITH JEAN"
        assert calls == [("Plan a dinner with my brother on Friday", [0.2], ("my brother", "Jean"))]

    async def test_a_profile_that_looked_them_up_is_used_as_is(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rc, "fetch_memory_profile", AsyncMock(side_effect=AssertionError))
        bundle = _make_bundle(
            psychological_profile="INLINE", profile_subjects=("my brother", "Jean")
        )

        assert await rc.profile_for_turn(_turn(_BROTHER), {}, "run-1", bundle) == "INLINE"

    async def test_a_turn_designating_nobody_keeps_the_prefetched_profile(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rc, "fetch_memory_profile", AsyncMock(side_effect=AssertionError))
        bundle = _make_bundle(psychological_profile="PREFETCHED")

        assert await rc.profile_for_turn(_turn(), {}, "run-1", bundle) == "PREFETCHED"

    async def test_a_rebuild_that_yields_nothing_keeps_the_prefetched_profile(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(rc, "fetch_memory_profile", AsyncMock(return_value=None))
        bundle = _make_bundle(psychological_profile="PREFETCHED")

        assert await rc.profile_for_turn(_turn(_BROTHER), {}, "run-1", bundle) == "PREFETCHED"

    async def test_the_inline_fetch_looks_them_up_at_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict[str, Any] = {}

        async def _fetch(config: Any, run_id: str, **kwargs: Any) -> str:
            seen.update(kwargs)
            return "PROFILE"

        monkeypatch.setattr(rc, "fetch_memory_profile", _fetch)

        bundle = await rc.fetch_response_context(
            {}, {"configurable": {}}, "run-x", profile_subjects=("my brother", "Jean")
        )

        assert seen["subjects"] == ("my brother", "Jean")
        assert bundle.psychological_profile == "PROFILE"
        assert bundle.profile_subjects == ("my brother", "Jean")

    async def test_the_memory_profile_hands_the_subjects_to_the_one_builder(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        seen: dict[str, Any] = {}

        async def _build(**kwargs: Any) -> tuple[str, EmotionalState, None]:
            seen.update(kwargs)
            return "PROFILE", EmotionalState.NEUTRAL, None

        monkeypatch.setattr(rc, "build_psychological_profile", _build)

        with installed_runtime_context(user_id=uuid4(), memory_enabled=True):
            profile = await rc.fetch_memory_profile(
                {"configurable": {"thread_id": "thread-1"}},
                "run-1",
                last_user_message="Plan a dinner with my brother on Friday",
                user_message_embedding=[0.1],
                subjects=("my brother",),
            )

        assert profile == "PROFILE"
        assert seen["subjects"] == ("my brother",)
        assert seen["query_embedding"] == [0.1]

    async def test_memory_switched_off_builds_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            rc, "build_psychological_profile", AsyncMock(side_effect=AssertionError)
        )

        with installed_runtime_context(user_id=uuid4(), memory_enabled=False):
            profile = await rc.fetch_memory_profile(
                {"configurable": {}},
                "run-1",
                last_user_message="Plan a dinner with my brother on Friday",
                user_message_embedding=[0.1],
                subjects=("my brother",),
            )

        assert profile is None
