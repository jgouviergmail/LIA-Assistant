"""The Media AI door: held first and free, both ceilings, billed whatever happens, counted.

What must hold (lot H spec, the ADR-372 precedent): an answer already kept is served with no
ceiling asked, no bill and no usage; otherwise the ceilings are asked BEFORE any model; a
paid call is billed on success and on failure; every click's outcome is counted under its
closed label; a model that fails is a ``media_ai_failed`` refusal, never a retry; a refusal
keeps its own code; a store that cannot be read or written costs an answer, never the click.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from pydantic import BaseModel

from src.core.constants import INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, MEDIA_AI_TASK_TYPE
from src.core.exceptions import BaseAPIException
from src.core.exceptions_domains import UsageLimitExceededError
from src.domains.media.ai import door
from src.domains.media.ai.door import (
    Kept,
    MediaAIFeature,
    MediaAIRun,
    NoUsableAnswer,
    media_ai_click,
)
from src.domains.media.ai.errors import (
    MEDIA_AI_FAILED,
    MEDIA_AI_PAUSED,
    MEDIA_AI_QUOTA,
    MEDIA_AI_TOO_LARGE,
    refuse,
)
from tests.unit.domains.media.ai.conftest import USAGE, DoorDoubles, outcome_count

pytestmark = pytest.mark.unit

USER = uuid.uuid4()


class Said(BaseModel):
    words: str


def _kept(key: str = "media:ai:why:fr:abc") -> Kept[Said]:
    return Kept(key, Said, 600)


async def _ask(work: Any, *, kept: Kept[Said] | None = None) -> Any:
    async with media_ai_click(MediaAIFeature.WHY) as click:
        return await click.ask(
            user_id=USER, language="fr", slot="media_curator", work=work, kept=kept
        )


async def _words(run: MediaAIRun) -> Said:
    return Said(words=f"asked {run.slot} for {run.language}")


class TestWhatIsKept:
    async def test_a_kept_answer_is_served_with_no_ceiling_no_bill_and_no_usage(
        self, doubles: DoorDoubles
    ) -> None:
        doubles.redis.values["media:ai:why:fr:abc"] = Said(words="kept").model_dump_json()
        before = outcome_count("why", "held")

        async def never(run: MediaAIRun) -> Said:
            raise AssertionError("a kept answer asked a model")

        answered = await _ask(never, kept=_kept())

        assert (answered.value.words, answered.usage, answered.held) == ("kept", None, True)
        doubles.ceilings.assert_not_called()
        assert doubles.bills == []
        assert outcome_count("why", "held") == before + 1

    async def test_a_paid_answer_is_kept_for_its_time(self, doubles: DoorDoubles) -> None:
        answered = await _ask(_words, kept=_kept())

        assert answered.held is False
        assert Said.model_validate_json(doubles.redis.values["media:ai:why:fr:abc"]) == (
            answered.value
        )
        assert doubles.redis.expiries["media:ai:why:fr:abc"] == 600

    async def test_a_kept_entry_of_another_shape_is_asked_again(self, doubles: DoorDoubles) -> None:
        doubles.redis.values["media:ai:why:fr:abc"] = '{"other": 1}'

        answered = await _ask(_words, kept=_kept())

        assert answered.value.words == "asked media_curator for fr"
        doubles.ceilings.assert_awaited_once()

    async def test_a_store_that_cannot_be_read_or_written_costs_an_answer_not_the_click(
        self, doubles: DoorDoubles
    ) -> None:
        doubles.redis.failing = True

        answered = await _ask(_words, kept=_kept())

        assert answered.value.words == "asked media_curator for fr"
        assert answered.usage == USAGE


class TestTheCeilings:
    async def test_both_ceilings_are_asked_before_any_model(self, doubles: DoorDoubles) -> None:
        order: list[str] = []
        doubles.ceilings.side_effect = lambda *a, **k: order.append("ceilings")

        async def work(run: MediaAIRun) -> Said:
            order.append("model")
            return Said(words="ok")

        await _ask(work)

        assert order == ["ceilings", "model"]
        doubles.ceilings.assert_awaited_once_with(USER, layer=MEDIA_AI_TASK_TYPE)

    async def test_the_account_s_own_ceiling_refuses_and_asks_no_model(
        self, doubles: DoorDoubles
    ) -> None:
        doubles.ceilings.side_effect = UsageLimitExceededError(limit_name="tokens")
        before = outcome_count("why", "quota")

        async def never(run: MediaAIRun) -> Said:
            raise AssertionError("a closed ceiling asked a model")

        with pytest.raises(BaseAPIException) as refused:
            await _ask(never)

        assert refused.value.status_code == 429
        assert refused.value.detail == {"code": MEDIA_AI_QUOTA}
        assert doubles.bills == []
        assert outcome_count("why", "quota") == before + 1

    async def test_the_instance_s_pause_is_told_apart_with_its_wait(
        self, doubles: DoorDoubles
    ) -> None:
        paused = UsageLimitExceededError(
            error_code=INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, retry_after_seconds=3600
        )
        doubles.ceilings.side_effect = paused
        before = outcome_count("why", "paused")

        with pytest.raises(BaseAPIException) as refused:
            await _ask(_words)

        assert refused.value.status_code == 429
        assert refused.value.detail == {"code": MEDIA_AI_PAUSED, "retry_after": 3600}
        assert refused.value.headers == {"Retry-After": "3600"}
        assert outcome_count("why", "paused") == before + 1

    async def test_a_ceiling_the_structured_door_meets_mid_click_is_still_a_ceiling(
        self, doubles: DoorDoubles
    ) -> None:
        async def raced(run: MediaAIRun) -> Said:
            raise UsageLimitExceededError(limit_name="tokens")

        with pytest.raises(BaseAPIException) as refused:
            await _ask(raced)

        assert refused.value.detail == {"code": MEDIA_AI_QUOTA}


class TestTheBill:
    async def test_a_paid_answer_is_billed_to_the_account_under_media_ai(
        self, doubles: DoorDoubles
    ) -> None:
        before = outcome_count("why", "ok")

        answered = await _ask(_words)

        [(kind, billed)] = doubles.bills
        assert kind == "billed"
        assert billed["user_id"] == USER
        assert billed["task_type"] == MEDIA_AI_TASK_TYPE
        assert billed["target_id"] == "why"
        assert billed["source"] == "user"
        assert billed["llm_type"] == "media_curator"
        assert billed["model_name"] == "model-of-media_curator"
        assert billed["run_id"].startswith(f"proactive_{MEDIA_AI_TASK_TYPE}_why_")
        assert answered.usage == USAGE
        assert outcome_count("why", "ok") == before + 1

    async def test_a_call_that_spent_nothing_carries_no_usage(self, doubles: DoorDoubles) -> None:
        doubles.spent.update({"in": 0, "out": 0})

        answered = await _ask(_words)

        assert answered.usage is None
        assert answered.held is False

    async def test_a_failed_call_is_billed_and_told_as_a_failure_never_retried(
        self, doubles: DoorDoubles
    ) -> None:
        calls = 0
        before = outcome_count("why", "failed")

        async def failing(run: MediaAIRun) -> Said:
            nonlocal calls
            calls += 1
            raise RuntimeError("the provider said something about the person")

        with pytest.raises(BaseAPIException) as refused:
            await _ask(failing)

        assert calls == 1
        assert refused.value.status_code == 502
        assert refused.value.detail == {"code": MEDIA_AI_FAILED}
        assert [kind for kind, _billed in doubles.bills] == ["failed"]
        assert outcome_count("why", "failed") == before + 1

    async def test_an_answer_with_nothing_to_show_is_a_failure(self, doubles: DoorDoubles) -> None:
        async def empty(run: MediaAIRun) -> Said:
            raise NoUsableAnswer

        with pytest.raises(BaseAPIException) as refused:
            await _ask(empty)

        assert refused.value.detail == {"code": MEDIA_AI_FAILED}

    async def test_a_refusal_of_the_work_keeps_its_own_code(self, doubles: DoorDoubles) -> None:
        before = outcome_count("why", "refused")

        async def too_large(run: MediaAIRun) -> Said:
            refuse(MEDIA_AI_TOO_LARGE)

        with pytest.raises(BaseAPIException) as refused:
            await _ask(too_large)

        assert refused.value.status_code == 413
        assert refused.value.detail == {"code": MEDIA_AI_TOO_LARGE}
        assert outcome_count("why", "refused") == before + 1


class TestTheClick:
    async def test_nothing_to_ask_about_asks_no_model_and_is_counted_empty(
        self, doubles: DoorDoubles
    ) -> None:
        before = outcome_count("tonight", "empty")

        async with media_ai_click(MediaAIFeature.TONIGHT) as click:
            answered = click.without_a_model(Said(words="nothing tonight"))

        assert (answered.usage, answered.held) == (None, False)
        doubles.ceilings.assert_not_called()
        assert outcome_count("tonight", "empty") == before + 1

    async def test_a_read_refused_before_asking_is_counted_refused(self) -> None:
        before = outcome_count("translate", "refused")

        with pytest.raises(BaseAPIException):
            async with media_ai_click(MediaAIFeature.TRANSLATE):
                refuse(MEDIA_AI_TOO_LARGE)

        assert outcome_count("translate", "refused") == before + 1

    async def test_a_person_who_leaves_is_counted_abandoned(self, doubles: DoorDoubles) -> None:
        before = outcome_count("search", "abandoned")

        async def slow(run: MediaAIRun) -> Said:
            await asyncio.sleep(3600)
            return Said(words="never")

        async def click() -> None:
            async with media_ai_click(MediaAIFeature.SEARCH) as asked:
                await asked.ask(user_id=USER, language="fr", slot="media_curator", work=slow)

        task = asyncio.create_task(click())
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert outcome_count("search", "abandoned") == before + 1

    def test_every_feature_and_outcome_is_a_closed_vocabulary(self) -> None:
        assert [feature.value for feature in door.MediaAIFeature] == [
            "tonight",
            "search",
            "why",
            "translate",
        ]
        assert {outcome.value for outcome in door.MediaAIOutcome} == {
            "ok",
            "held",
            "empty",
            "quota",
            "paused",
            "refused",
            "failed",
            "error",
            "abandoned",
        }

    async def test_a_read_that_breaks_before_any_model_is_an_error_not_the_slot_s_failure(
        self, doubles: DoorDoubles
    ) -> None:
        errors, failures = outcome_count("tonight", "error"), outcome_count("tonight", "failed")

        with pytest.raises(BaseAPIException) as refused:
            async with media_ai_click(MediaAIFeature.TONIGHT):
                raise ConnectionError("the guide's database is down")

        # The person reads the same sentence; the operator tells the database from the slot.
        assert refused.value.detail == {"code": MEDIA_AI_FAILED}
        assert outcome_count("tonight", "error") == errors + 1
        assert outcome_count("tonight", "failed") == failures
        doubles.ceilings.assert_not_called()


class TestWhatAClickReadIsFiled:
    """A click's model writes about what the click read of the public catalogues — tonight's
    picks, a broadcast in the guide, a film or a series on TMDB — as the News AI's model about
    an article: the consultation register says so, beside the click's decision (lot H had
    declared the section a non-reader, 2026-12-03)."""

    @staticmethod
    def _filed(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))
        return filed

    @staticmethod
    async def _facts() -> str:
        return "facts"

    async def test_what_a_paid_click_read_is_filed_under_its_decision_s_run(
        self, doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed = self._filed(monkeypatch)

        async with media_ai_click(MediaAIFeature.WHY) as click:
            assert await click.read(self._facts(), "film") == "facts"
            await click.ask(user_id=USER, language="fr", slot="media_curator", work=_words)

        [(_kind, billed)] = doubles.bills
        [row] = filed
        assert (row["surface"], row["user_id"], row["run_id"]) == (
            "media_ai",
            USER,
            billed["run_id"],
        )
        assert list(row["opened"]) == ["film"]

    async def test_a_paid_call_that_failed_still_files_what_it_read(
        self, doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed = self._filed(monkeypatch)

        async def failing(run: MediaAIRun) -> Said:
            raise RuntimeError("broken")

        with pytest.raises(BaseAPIException):
            async with media_ai_click(MediaAIFeature.SEARCH) as click:
                await click.read(self._facts(), "film", "series")
                await click.ask(user_id=USER, language="fr", slot="media_curator", work=failing)

        [row] = filed
        assert list(row["opened"]) == ["film", "series"]

    async def test_a_kept_answer_asked_no_model_and_files_no_read(
        self, doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed = self._filed(monkeypatch)
        doubles.redis.values["media:ai:why:fr:abc"] = Said(words="kept").model_dump_json()

        async with media_ai_click(MediaAIFeature.WHY) as click:
            await click.read(self._facts(), "guide")
            await click.ask(
                user_id=USER, language="fr", slot="media_curator", work=_words, kept=_kept()
            )

        assert filed == []

    async def test_a_call_that_spent_nothing_files_no_read(
        self, doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed = self._filed(monkeypatch)
        doubles.spent.update({"in": 0, "out": 0})

        async with media_ai_click(MediaAIFeature.TONIGHT) as click:
            await click.read(self._facts(), "tonight")
            await click.ask(user_id=USER, language="fr", slot="media_curator", work=_words)

        assert filed == []

    def test_each_catalogue_reads_as_its_own_domain(self) -> None:
        from src.domains.agents.effects.user_data_readers import (
            CONSULTATION_RECORDERS,
            NOT_A_READER,
        )
        from src.domains.shared.consultation_surfaces import capability_domains

        domains = capability_domains()
        assert [domains[f"media_ai:{section}"] for section in ("tonight", "guide")] == [
            "broadcast",
            "broadcast",
        ]
        assert (domains["media_ai:film"], domains["media_ai:series"]) == ("film", "series")
        assert CONSULTATION_RECORDERS["media_ai"] == "domains/media/ai/door.py"
        assert "media_ai" not in NOT_A_READER


async def test_a_cancellation_while_the_read_is_filed_never_costs_the_bill(
    doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bill comes first: the register's write is the one a late cancellation may lose."""

    def cancelled(**_row: Any) -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(door, "record_surface_consultations", cancelled)

    with pytest.raises(asyncio.CancelledError):
        async with media_ai_click(MediaAIFeature.WHY) as click:
            await click.read(TestWhatAClickReadIsFiled._facts(), "film")
            await click.ask(user_id=USER, language="fr", slot="media_curator", work=_words)

    assert [kind for kind, _billed in doubles.bills] == ["billed"]
