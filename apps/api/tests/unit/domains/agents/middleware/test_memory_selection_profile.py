"""The memory judge wired into the profile a turn's answer reads (plan 2026-12-22, lot C4).

The similarity search serves the facts close to the message; the judge ADDS the facts the
message calls for. What these tests hold: nothing the search serves is ever lost — not on
a failure of the judge, not on an error in its code; the judge is asked where the search
serves nothing; an added fact counts as recalled and weighs on the emotional state; and
only a turn's two callers ask for it.
"""

from __future__ import annotations

import ast
from collections.abc import AsyncIterator, Sequence
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.agents.middleware import memory_injection
from src.domains.agents.services.memory_observation import memory_context_facts
from src.domains.agents.services.memory_selection import USAGE
from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.memories.emotional_state import EmotionalState
from src.domains.memories.models import Memory
from src.domains.memories.repository import MemoryRepository
from tests.unit.domains.agents.services.memory_selection_harness import (
    CELLO,
    COFFEE,
    MESSAGE,
    OFF,
    ON,
    OWNER,
    SISTER,
    VECTOR,
    Judge,
    SelectionStage,
    account,
    fact,
)

pytestmark = pytest.mark.unit

type Hits = list[tuple[Memory, float]]

SRC = Path(__file__).resolve().parents[5] / "src"
#: The header the emotional safety directive opens with (``memory_danger_directive``).
SAFETY = "DIRECTIVE DE SÉCURITÉ ÉMOTIONNELLE"


class _Profile:
    """The profile's own reads, stubbed: its session, the consent, the search, the count."""

    def __init__(
        self,
        stage: SelectionStage,
        snapshot: JevSnapshot,
        semantic: Hits,
        *,
        consent: int | None = 1,
    ) -> None:
        self.stage = stage
        self.switch = stage.switch(snapshot)
        self.semantic = semantic
        self.consent = consent
        self.track = AsyncMock()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        self.stage.events.append("profile session")
        yield AsyncMock(spec=AsyncSession)
        self.stage.events.append("profile session closed")

    async def build(
        self,
        *,
        judged: bool = True,
        embedding: list[float] | None = VECTOR,
        recent: Sequence[Memory] = (),
    ) -> tuple[str | None, EmotionalState]:
        with ExitStack() as stack:
            for target, replacement in (
                ("src.infrastructure.database.session.get_db_context", self._session),
                (
                    "src.domains.users.extraction_consent.snapshot_extraction_consent",
                    AsyncMock(return_value=self.consent),
                ),
            ):
                stack.enter_context(patch(target, replacement))
            for method, answer in (
                ("search_by_relevance", list(self.semantic)),
                ("get_recent_for_user", list(recent)),
                # No directive stands in these scenarios (ADR-415): rows, count, size.
                ("read_directives", ([], 0, 0)),
            ):
                stack.enter_context(
                    patch.object(MemoryRepository, method, AsyncMock(return_value=answer))
                )
            stack.enter_context(patch.object(memory_injection, "track_memory_usage", self.track))
            profile, state, _debug = await memory_injection.build_psychological_profile(
                str(OWNER), MESSAGE, embedding, judged=judged
            )
        return profile, state

    def recalled(self) -> Hits:
        """The facts the build counted as given to the model."""
        return list(self.track.await_args.args[1]) if self.track.await_args else []


def _stage(monkeypatch: pytest.MonkeyPatch, judge: Judge | None = None) -> SelectionStage:
    return SelectionStage(monkeypatch, account(), judge or Judge({SISTER.content: 0.93}))


class TestNothingServedIsLost:
    async def test_switched_off_reads_and_asks_nothing_more(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """One short read of the switch a turn, and that is all a turn pays."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, OFF, [(COFFEE, 0.81)])

        text, _state = await profile.build()
        today, _ = await profile.build(judged=False)

        assert text == today and text is not None and COFFEE.content in text
        assert profile.switch.await_count == 1  # the judged build alone read it
        assert stage.limits == [] and stage.judge.asked == []

    async def test_every_fact_the_search_serves_stays_served(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The judge adds and never removes: asked about the coffee, it does not keep it, and
        the coffee stays in the profile, served once."""
        stage = _stage(monkeypatch, Judge({COFFEE.content: 0.01, SISTER.content: 0.93}))
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])

        text, _state = await profile.build()

        assert COFFEE.content in stage.judge.words_asked()  # asked, and answered no
        assert text is not None and SISTER.content in text
        assert text.count(COFFEE.content) == 1

    @pytest.mark.parametrize("outcome", ["timeout", "failure", "skipped", "missing_key"])
    async def test_a_failed_judgement_serves_todays_profile(
        self, monkeypatch: pytest.MonkeyPatch, outcome: str
    ) -> None:
        stage = _stage(monkeypatch, Judge(outcome=outcome))
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])

        text, state = await profile.build()
        today, state_today = await profile.build(judged=False)

        assert (text, state) == (today, state_today) and text is not None
        assert stage.outcomes == [(USAGE, outcome)]

    async def test_an_unexpected_error_in_the_judge_keeps_todays_profile(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The builder turns any exception into an EMPTY profile: nothing of the judge's
        code may raise through it — a bug of its own included."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])
        today, _ = await profile.build(judged=False)

        stage.candidates_error = RuntimeError("database down")
        unreadable, _ = await profile.build()

        monkeypatch.setattr(
            memory_injection, "judged_for_profile", AsyncMock(side_effect=RuntimeError("a bug"))
        )
        broken, _ = await profile.build()

        assert unreadable == today and broken == today and today is not None


class TestTheJudgeAdds:
    async def test_the_judge_is_asked_when_the_search_serves_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The most frequent case, and where the judge brings the most: the builder used
        to hand back nothing before reaching it."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [])

        text, _state = await profile.build()
        today, _ = await profile.build(judged=False)

        assert today is None
        assert text is not None and SISTER.content in text

    async def test_an_added_fact_is_in_the_profile_and_counts_as_recalled(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ADR-415: what the model is given was recalled; its count of days starts again."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])

        text, _state = await profile.build()

        assert text is not None and SISTER.content in text
        recalled = dict(profile.recalled())
        assert set(recalled) == {COFFEE, SISTER}
        assert recalled[SISTER] > memory_injection.UNRANKED_SCORE  # a ranked fact is a recall

    async def test_a_painful_fact_the_judge_adds_fires_the_safety_directive(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The selection treats no memory apart: the profile's rendering handles a painful
        one at the answer (owner decision 2026-12-22)."""
        grief = fact("Her father died in March", weight=-9, category="sensitivity")
        stage = SelectionStage(
            monkeypatch, [(COFFEE, 0.81), (grief, 0.40)], Judge({grief.content: 0.88})
        )
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])

        text, state = await profile.build()
        today, state_today = await profile.build(judged=False)

        assert state is EmotionalState.DANGER and text is not None and SAFETY in text
        assert state_today is not EmotionalState.DANGER and today is not None
        assert SAFETY not in today

    async def test_search_and_judge_together_never_pass_the_search_s_maximum(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        limit = settings.memory_max_results
        served = [(fact(f"served fact {number}"), 0.9) for number in range(limit - 1)]
        stage = _stage(monkeypatch, Judge({SISTER.content: 0.93, CELLO.content: 0.90}))
        profile = _Profile(stage, ON, served)

        await profile.build()

        assert len(profile.recalled()) == limit


class TestWhenNothingIsAsked:
    async def test_nothing_is_asked_when_memory_is_off(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A withdrawn consent reads nothing: no switch, no fact, no request."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [(COFFEE, 0.81)], consent=None)

        text, _state = await profile.build()

        assert text is None
        assert profile.switch.await_count == 0
        assert stage.limits == [] and stage.judge.asked == []

    async def test_a_trivial_message_asks_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """« ok » has no vector: the profile shows the recent memories, as today."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [])

        text, _state = await profile.build(embedding=None, recent=[COFFEE])

        assert text is not None and COFFEE.content in text
        assert profile.switch.await_count == 0 and stage.judge.asked == []

    async def test_a_lookup_profile_is_never_judged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The phone's lookup and the owner call's context answer a question: no judge."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])
        monkeypatch.setattr(
            "src.domains.memories.search.embed_lookup", AsyncMock(return_value=VECTOR)
        )
        with ExitStack() as stack:
            stack.enter_context(
                patch("src.infrastructure.database.session.get_db_context", profile._session)
            )
            stack.enter_context(
                patch(
                    "src.domains.users.extraction_consent.snapshot_extraction_consent",
                    AsyncMock(return_value=1),
                )
            )
            stack.enter_context(
                patch.object(
                    MemoryRepository, "search_by_relevance", AsyncMock(return_value=[(COFFEE, 0.8)])
                )
            )
            stack.enter_context(patch.object(memory_injection, "track_memory_usage", AsyncMock()))
            text, _state, _debug = await memory_injection.build_profile_for_lookup(
                str(OWNER), "my dentist"
            )

        assert text is not None
        assert profile.switch.await_count == 0 and stage.judge.asked == []

    def test_only_a_turn_s_two_callers_ask_for_the_judge(self) -> None:
        """The pipeline's profile and the ReAct setup's: every other reader of the memory
        (the lookup, the delivery between connected people) keeps today's profile."""
        judged: dict[str, list[object]] = {}
        for path in sorted(SRC.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if "build_psychological_profile" not in source:
                continue
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, ast.Call):
                    continue
                name = getattr(node.func, "id", getattr(node.func, "attr", None))
                if name != "build_psychological_profile":
                    continue
                for keyword in node.keywords:
                    if keyword.arg == "judged":
                        value = getattr(keyword.value, "value", None)
                        judged.setdefault(path.relative_to(SRC).as_posix(), []).append(value)

        assert judged == {
            "domains/agents/nodes/react_context.py": [True],
            "domains/agents/services/response_context.py": [True],
        }


class TestNoSessionAcrossTheCall:
    async def test_the_profile_session_is_closed_before_the_judge_is_asked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """ADR-304: the switch, the candidates and the request all come after the
        profile's own session returned its connection."""
        stage = _stage(monkeypatch)
        profile = _Profile(stage, ON, [(COFFEE, 0.81)])

        await profile.build()

        assert stage.events == [
            "profile session",
            "profile session closed",
            "switch read",
            "candidates read",
            "judge asked",
        ]


class TestWhatTheDebugPanelIsTold:
    def test_each_fact_says_where_it_comes_from(self) -> None:
        """Lot C5: an addition says the judge chose it, and how sure the judge was."""
        results = [(COFFEE, 0.81), (SISTER, 0.55)]
        facts: dict[str, Any] = memory_context_facts(
            results, "neutral", 25, 0.7, judged={str(SISTER.id): 0.93}
        )

        by_words = {entry["content"]: entry for entry in facts["memories"]}
        assert by_words[COFFEE.content]["origin"] == "search"
        assert "probability" not in by_words[COFFEE.content]
        assert by_words[SISTER.content]["origin"] == "judge"
        assert by_words[SISTER.content]["probability"] == 0.93
        assert facts["judged_count"] == 1

    def test_a_profile_no_judge_touched_reads_as_before(self) -> None:
        facts: dict[str, Any] = memory_context_facts([(COFFEE, 0.81)], "neutral", 25, 0.7)

        assert facts["judged_count"] == 0
        assert [entry["origin"] for entry in facts["memories"]] == ["search"]
