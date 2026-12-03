"""Tonight for me: the section's picks, reasons by a model, kept for the account's TV day.

What must hold (lot H spec, the picks moved to ``domains/media/tonight.py`` in lot I and proven
in ``test_tonight_picks.py``): the click reads the section's picks; the model writes one reason
per pick, cut to its bound. Nothing to pick asks no model. Only the reasons are kept, per
account, country, TV day, language and picks, and laid on picks read afresh.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.core.constants import MEDIA_AI_REASON_MAX_CHARS, MEDIA_AI_TONIGHT_PREFIX
from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai import tonight
from src.domains.media.ai.answers import PickReason, TonightReasons
from src.domains.media.ai.errors import MEDIA_AI_FAILED
from src.domains.media.ai.schemas import TonightAnswer, TonightBroadcastPick, TonightFilmPick
from src.domains.media.ai.tonight import with_reasons
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.schemas import CinemaFilmResponse, GuideState
from src.domains.media.tv_windows import evening_bounds
from tests.unit.domains.media.ai.conftest import USAGE, DoorDoubles, outcome_count
from tests.unit.domains.media.tonight_doubles import (
    ARTE,
    DAY,
    NOW,
    PARIS,
    TF1,
    broadcast,
    guide,
    install_tonight_reads,
    listing,
)

pytestmark = pytest.mark.unit

USER = uuid.uuid4()


def _answer(broadcasts: int = 2, *, film: bool = True) -> TonightAnswer:
    picks = [
        TonightBroadcastPick(broadcast=broadcast("tf1.fr", title=f"Show {i}"), channel=TF1)
        for i in range(broadcasts)
    ]
    return TonightAnswer(
        country="FR",
        zone="Europe/Paris",
        day=DAY,
        guide_state=GuideState.READY,
        pool="main",
        broadcasts=picks,
        cinema_state="used" if film else "empty",
        film=TonightFilmPick(film=CinemaFilmResponse(tmdb_id=9, title="Le Film")) if film else None,
    )


class TestTheReasons:
    def test_each_pick_gets_its_own_reason_cut_on_a_word(self) -> None:
        long = "word " * MEDIA_AI_REASON_MAX_CHARS
        said = TonightReasons(
            reasons=[
                PickReason(pick=1, reason="First one."),
                PickReason(pick=1, reason="A second reason for the same pick."),
                PickReason(pick=3, reason=long),
                PickReason(pick=9, reason="For no pick."),
            ]
        )

        answer = with_reasons(_answer(), said)

        assert answer.broadcasts[0].reason == "First one."
        assert answer.broadcasts[1].reason is None
        assert answer.film is not None and answer.film.reason is not None
        assert len(answer.film.reason) <= MEDIA_AI_REASON_MAX_CHARS
        assert answer.film.reason.endswith("…")


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The section's doors tonight reads, doubled; the prompts the model was handed."""
    held = install_tonight_reads(monkeypatch)
    held["prompts"] = []
    held["reasons"] = TonightReasons(reasons=[PickReason(pick=1, reason="Worth it.")])

    async def ask(run: Any, prompt: str, schema: type[Any]) -> Any:
        held["prompts"].append(prompt)
        return held["reasons"]

    monkeypatch.setattr(tonight, "ask_media_slot", ask)
    return held


async def _tonight(favorites: Sequence[str] = (), code: str = "FR", now: datetime = NOW) -> Any:
    return await tonight.tonight_for_me(
        user_id=USER, language="fr", code=code, favorites=favorites, now=now
    )


class TestTonightForMe:
    async def test_the_favourite_channels_come_first_when_one_airs_something(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        reads["favorites"] = guide([(ARTE, [broadcast("arte.fr", title="Mine")])])

        answered = await _tonight(favorites=["arte.fr"])

        assert answered.value.pool == "favorites"
        assert [p.broadcast.title for p in answered.value.broadcasts] == ["Mine"]
        assert answered.value.broadcasts[0].reason == "Worth it."
        assert answered.usage == USAGE

    async def test_favourites_with_nothing_tonight_fall_back_to_the_main_channels(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        answered = await _tonight(favorites=["arte.fr"])

        assert answered.value.pool == "main"
        assert [p.broadcast.title for p in answered.value.broadcasts] == ["Show"]

    async def test_the_model_is_handed_the_picks_facts_their_bound_and_the_language(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        await _tonight()

        [prompt] = reads["prompts"]
        assert "Pick 1 (TV):" in prompt and "Pick 2 (cinema, showing now):" in prompt
        assert "Title: Le Film" in prompt and "Genres: Drame" in prompt
        assert f"At most {MEDIA_AI_REASON_MAX_CHARS} characters" in prompt
        assert "Language of the reasons: French" in prompt
        # The hour is the guide's country's: 20:10 UTC is 21:10 in Paris.
        assert "Airs: Friday 21:10" in prompt
        assert "{" not in prompt.split("--- DYNAMIC CONTEXT")[0].replace("{{", "")

    async def test_it_is_kept_for_tonight_s_evening_and_its_picks(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        await _tonight()

        [key] = doubles.redis.values
        assert key.startswith(f"{MEDIA_AI_TONIGHT_PREFIX}:{USER}:FR:{DAY.isoformat()}:fr:")
        # Held until tonight's evening ends (01:00 in Paris): past it, another evening.
        evening_ends = evening_bounds(DAY, PARIS)[1]
        assert doubles.redis.expiries[key] == int((evening_ends - NOW).total_seconds())

        again = await _tonight()
        assert again.held is True and again.usage is None
        assert len(reads["prompts"]) == 1

    async def test_other_picks_ask_again(self, reads: dict[str, Any], doubles: DoorDoubles) -> None:
        await _tonight()
        reads["main"] = guide([(TF1, [broadcast("tf1.fr", title="Another show")])])

        answered = await _tonight()

        assert answered.held is False
        assert len(reads["prompts"]) == 2

    async def test_a_kept_answer_says_where_its_picks_come_from_now(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        reads["cinema"] = listing()
        first = await _tonight()
        assert (first.value.pool, first.value.cinema_state) == ("main", "empty")
        # The person stars the very channel the main picks came from, and TMDB goes down: the
        # same picks, so the same words are served — said from their own channels now, and the
        # cinema as it reads now.
        reads["favorites"] = reads["main"]
        reads["cinema"] = TmdbError("unavailable", 503)

        answered = await _tonight(favorites=["tf1.fr"])

        assert answered.held is True and answered.usage is None
        assert answered.value.pool == "favorites"
        assert answered.value.cinema_state == "unavailable"
        assert answered.value.broadcasts[0].reason == "Worth it."

    @pytest.mark.parametrize(
        "said",
        [
            TonightReasons(reasons=[]),
            TonightReasons(reasons=[PickReason(pick=9, reason="For no pick.")]),
            TonightReasons(reasons=[PickReason(pick=1, reason="   ")]),
        ],
    )
    async def test_an_answer_giving_no_pick_a_reason_is_a_failure_never_kept(
        self, reads: dict[str, Any], doubles: DoorDoubles, said: TonightReasons
    ) -> None:
        reads["reasons"] = said
        before = outcome_count("tonight", "failed")

        with pytest.raises(BaseAPIException) as refused:
            await _tonight()

        assert refused.value.detail == {"code": MEDIA_AI_FAILED}
        assert doubles.redis.values == {}
        assert [kind for kind, _billed in doubles.bills] == ["failed"]
        assert outcome_count("tonight", "failed") == before + 1

    async def test_nothing_to_pick_asks_no_model(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        reads["main"] = guide([])
        reads["cinema"] = listing()
        before = outcome_count("tonight", "empty")

        answered = await _tonight()

        assert answered.value.broadcasts == [] and answered.value.film is None
        assert answered.value.cinema_state == "empty"
        assert (answered.usage, answered.held) == (None, False)
        assert reads["prompts"] == []
        doubles.ceilings.assert_not_called()
        assert outcome_count("tonight", "empty") == before + 1

    @pytest.mark.parametrize(
        ("failure", "said"),
        [(CinemaUnavailable("no_key"), "disabled"), (TmdbError("unavailable", 503), "unavailable")],
    )
    async def test_a_cinema_that_could_not_be_read_is_said_and_tv_still_answers(
        self, reads: dict[str, Any], doubles: DoorDoubles, failure: Exception, said: str
    ) -> None:
        # « Not served here » (switched off, no key) is said apart from « could not look ».
        reads["cinema"] = failure

        answered = await _tonight()

        assert answered.value.cinema_state == said
        assert answered.value.film is None
        assert [p.broadcast.title for p in answered.value.broadcasts] == ["Show"]

    async def test_a_guide_not_ready_keeps_the_answer_on_the_country_s_tonight(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        # 05:30 in Paris on the 28th: the 27th's evening ended at 01:00, tonight is the 28th's.
        early = datetime(2026, 11, 28, 4, 30, tzinfo=UTC)
        reads["main"] = guide([]).model_copy(update={"state": GuideState.PREPARING})

        answered = await _tonight(now=early)

        assert answered.value.guide_state is GuideState.PREPARING
        assert answered.value.day is None
        [key] = doubles.redis.values
        assert f":FR:{(DAY + timedelta(days=1)).isoformat()}:fr:" in key
        # Held until that evening ends, 01:00 in Paris on the 29th: nineteen and a half hours.
        assert doubles.redis.expiries[key] == int(19.5 * 3600)

    async def test_a_country_the_section_does_not_serve_is_refused(
        self, reads: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        with pytest.raises(BaseAPIException) as refused:
            await _tonight(code="ZZ")

        assert refused.value.status_code == 404
        assert reads["prompts"] == []


async def test_tonight_s_paid_reasons_file_the_evening_they_read(
    reads: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tonight's picks are the guide's evening, the cinema's and the platforms' — read as the
    home card reads them, filed like its ``briefing:media``: the TV guide."""
    from src.domains.media.ai import door

    filed: list[dict[str, Any]] = []
    monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))

    await _tonight()

    [row] = filed
    assert (row["surface"], list(row["opened"])) == ("media_ai", ["tonight"])
