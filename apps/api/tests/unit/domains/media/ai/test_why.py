"""Why watch it and a translation: one work, read on the server, kept for the instance.

What must hold (lot H spec): the facts are the page's — TMDB's detail of a film, a broadcast's
description, credits and matched film — and nothing of the person; the answer is kept for the
instance, one per work and language (or per text and language), until a broadcast ends; a
translation reads its text on the server and is refused, with no model asked, when there is
none or it is already in the reader's language; an empty answer is a failure.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.constants import (
    MEDIA_AI_BRIEF_MAX_CHARS,
    MEDIA_AI_HELD_MIN_SECONDS,
    MEDIA_AI_SHARED_TTL_SECONDS,
    MEDIA_AI_TRANSLATION_PREFIX,
    MEDIA_AI_WHY_PREFIX,
)
from src.core.exceptions import BaseAPIException
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai import door, why, works
from src.domains.media.ai.answers import TranslatedText, WorkBrief
from src.domains.media.ai.errors import MEDIA_AI_FAILED, MEDIA_AI_NOTHING_TO_TRANSLATE
from src.domains.media.ai.schemas import WorkRequest
from src.domains.media.ai.why import kept_for
from src.domains.media.cinema import Film, FilmDetail, Person
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.schemas import (
    TvBroadcastDetailResponse,
    TvBroadcastResponse,
    TvChannelResponse,
)
from src.domains.media.tv_genres import TvGenre
from src.domains.media.works import WorkRef
from tests.unit.domains.media.ai.conftest import DoorDoubles, outcome_count

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
START = NOW + timedelta(hours=2)
FILM = WorkRequest(request_id=uuid4(), film=550)
BROADCAST = WorkRequest(request_id=uuid4(), channel="arte.fr", start=START)


class TestTheReference:
    @pytest.mark.parametrize(
        "asked",
        [
            {},
            {"film": 550, "channel": "arte.fr", "start": START},
            {"channel": "arte.fr"},
            {"start": START},
        ],
    )
    def test_it_names_a_film_or_a_broadcast_whole(self, asked: dict[str, Any]) -> None:
        with pytest.raises(ValidationError):
            WorkRequest(request_id=uuid4(), **asked)


class TestHowLongItIsKept:
    def test_an_answer_about_a_film_is_kept_the_shared_time(self) -> None:
        assert kept_for(None, NOW) == MEDIA_AI_SHARED_TTL_SECONDS

    def test_an_answer_about_a_broadcast_is_kept_until_it_ends(self) -> None:
        assert kept_for(NOW + timedelta(hours=3), NOW) == 3 * 3600
        assert kept_for(NOW + timedelta(seconds=5), NOW) == MEDIA_AI_HELD_MIN_SECONDS
        assert kept_for(NOW + timedelta(days=90), NOW) == MEDIA_AI_SHARED_TTL_SECONDS


def _detail(overview: str | None = "An English synopsis.", language: str | None = "en") -> Any:
    return FilmDetail(
        film=Film(
            tmdb_id=550, title="Fight Club", overview=overview, vote_average=8.4, vote_count=30000
        ),
        overview_language=language,
        genres=("Drame",),
        directors=(Person(name="David Fincher"),),
    )


def _broadcast_detail(description: str | None = "Une soirée au musée.") -> Any:
    broadcast = TvBroadcastResponse(
        channel_id="arte.fr",
        start_at=START,
        stop_at=START + timedelta(hours=1),
        title="Le Musée",
        genre=TvGenre.DOCUMENTARY,
    )
    return TvBroadcastDetailResponse(
        broadcast=broadcast,
        channel=TvChannelResponse(source_id="arte.fr", name="Arte"),
        description=description,
        credits={"director": ["Jeanne Doe"]},
        language="fr",
    )


@asynccontextmanager
async def _a_snapshot() -> AsyncIterator[object]:
    yield object()


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    held: dict[str, Any] = {
        "detail": _detail(),
        "broadcast": _broadcast_detail(),
        "prompts": [],
        "brief": WorkBrief(brief="A sharp satire, rated 8.4 by thirty thousand viewers."),
        "translated": TranslatedText(text="Un synopsis en français."),
    }

    async def read_film_detail(tmdb_id: int, **asked: Any) -> Any:
        return held["detail"]

    async def read_broadcast(_db: object, code: str, channel: str, start: datetime) -> Any:
        return held["broadcast"]

    async def ask(run: Any, prompt: str, schema: type[Any]) -> Any:
        held["prompts"].append((run.slot, prompt))
        return held["brief"] if schema is WorkBrief else held["translated"]

    monkeypatch.setattr(works, "read_film_detail", read_film_detail)
    monkeypatch.setattr(works, "read_broadcast", read_broadcast)
    monkeypatch.setattr(works, "guide_snapshot", _a_snapshot)
    monkeypatch.setattr(why, "ask_media_slot", ask)
    return held


async def _why(reference: WorkRequest, language: Language = "fr") -> Any:
    return await why.why_watch(
        reference, user_id=uuid.uuid4(), language=language, code="FR", now=NOW
    )


async def _translate(reference: WorkRequest, language: Language = "fr") -> Any:
    return await why.translate_work(
        reference, user_id=uuid.uuid4(), language=language, code="FR", now=NOW
    )


class TestWhyWatchIt:
    async def test_a_film_s_brief_is_written_from_its_facts_and_kept_for_everyone(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        answered = await _why(FILM)

        assert answered.value.brief.startswith("A sharp satire")
        [(slot, prompt)] = read["prompts"]
        assert slot == "media_curator"
        assert "Title: Fight Club" in prompt and "Director: David Fincher" in prompt
        assert "Rating: 8.4/10 by 30000 TMDB users" in prompt
        [key] = doubles.redis.values
        assert key.startswith(f"{MEDIA_AI_WHY_PREFIX}:fr:")
        # Nothing of the person in a key every reader shares.
        assert "-" not in key.removeprefix(f"{MEDIA_AI_WHY_PREFIX}:fr:")

        second = await why.why_watch(FILM, user_id=uuid.uuid4(), language="fr", code="FR", now=NOW)
        assert second.held is True and len(read["prompts"]) == 1

    async def test_another_language_is_another_answer(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        await _why(FILM, "fr")
        await _why(FILM, "en")

        assert len(read["prompts"]) == 2

    async def test_a_broadcast_s_brief_is_kept_until_it_ends(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        await _why(BROADCAST)

        [(_slot, prompt)] = read["prompts"]
        assert "Synopsis: Une soirée au musée." in prompt and "Channel: Arte" in prompt
        [key] = doubles.redis.values
        assert doubles.redis.expiries[key] == 3 * 3600

    async def test_a_brief_is_cut_to_its_bound_and_an_empty_one_is_a_failure(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        read["brief"] = WorkBrief(brief="word " * MEDIA_AI_BRIEF_MAX_CHARS)
        long = await _why(FILM)
        assert len(long.value.brief) <= MEDIA_AI_BRIEF_MAX_CHARS

        read["brief"] = WorkBrief(brief="   ")
        with pytest.raises(BaseAPIException) as refused:
            await _why(FILM, "de")
        assert refused.value.detail == {"code": MEDIA_AI_FAILED}

    async def test_a_film_tmdb_does_not_know_is_a_404(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        read["detail"] = None

        with pytest.raises(BaseAPIException) as refused:
            await _why(FILM)

        assert refused.value.status_code == 404
        assert read["prompts"] == []


class TestATranslation:
    async def test_a_synopsis_in_another_language_is_translated_and_kept(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        answered = await _translate(FILM)

        assert answered.value.text == "Un synopsis en français."
        assert answered.value.source_language == "en"
        [(slot, prompt)] = read["prompts"]
        assert slot == "media_translation"
        assert "Written in (ISO 639-1 code): en" in prompt
        assert "Target language: French" in prompt
        assert prompt.endswith("An English synopsis.\n") or prompt.endswith("An English synopsis.")
        [key] = doubles.redis.values
        assert key.startswith(f"{MEDIA_AI_TRANSLATION_PREFIX}:fr:")

    async def test_a_broadcast_s_description_is_read_in_its_guide_s_language(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        answered = await _translate(BROADCAST, "en")

        assert answered.value.source_language == "fr"
        assert "Une soirée au musée." in read["prompts"][0][1]

    @pytest.mark.parametrize(
        ("detail", "language"),
        [
            (_detail(language="fr"), "fr"),
            (_detail(overview=None, language=None), "fr"),
            (_detail(language="zh"), "zh-CN"),
        ],
    )
    async def test_nothing_to_translate_asks_no_model(
        self, read: dict[str, Any], doubles: DoorDoubles, detail: Any, language: Language
    ) -> None:
        read["detail"] = detail

        with pytest.raises(BaseAPIException) as refused:
            await _translate(FILM, language)

        assert refused.value.status_code == 422
        assert refused.value.detail == {"code": MEDIA_AI_NOTHING_TO_TRANSLATE}
        assert read["prompts"] == []
        doubles.ceilings.assert_not_called()

    async def test_a_synopsis_in_a_language_outside_the_six_is_named_by_its_code(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        # TMDB had it only in the film's original Korean: no name of ours covers it, and naming
        # it through the six would name the instance's default language instead.
        read["detail"] = _detail(overview="한국어 줄거리.", language="ko")

        answered = await _translate(FILM, "en")

        assert answered.value.source_language == "ko"
        assert "Written in (ISO 639-1 code): ko" in read["prompts"][0][1]

    async def test_a_chinese_guide_is_not_translated_for_a_chinese_reader(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        # The guide's « zh-CN » and the reader's « zh-CN » compare as ISO 639-1 « zh ».
        with pytest.raises(BaseAPIException) as refused:
            await why.translate_work(
                BROADCAST, user_id=uuid.uuid4(), language="zh-CN", code="CN", now=NOW
            )

        assert refused.value.detail == {"code": MEDIA_AI_NOTHING_TO_TRANSLATE}
        assert read["prompts"] == []

    async def test_a_description_in_the_reader_s_language_is_not_translated(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        with pytest.raises(BaseAPIException):
            await _translate(BROADCAST, "fr")

        assert read["prompts"] == []


class TestWhatTheWorkReadRefuses:
    """Each refusal is the page's own route's, counted refused, and asks no model."""

    @pytest.mark.parametrize(
        ("failure", "status"),
        [(CinemaUnavailable("no_key"), 503), (TmdbError("unavailable", 503), 503)],
    )
    @pytest.mark.parametrize("feature", ["why", "translate"])
    async def test_tmdb_s_refusal_is_said_as_tmdb_s(
        self,
        read: dict[str, Any],
        doubles: DoorDoubles,
        monkeypatch: pytest.MonkeyPatch,
        failure: Exception,
        status: int,
        feature: str,
    ) -> None:
        async def failing(tmdb_id: int, **asked: Any) -> Any:
            raise failure

        monkeypatch.setattr(works, "read_film_detail", failing)
        refusals, failures = outcome_count(feature, "refused"), outcome_count(feature, "failed")

        with pytest.raises(BaseAPIException) as refused:
            await (_why(FILM) if feature == "why" else _translate(FILM))

        assert refused.value.status_code == status
        assert outcome_count(feature, "refused") == refusals + 1
        assert outcome_count(feature, "failed") == failures
        assert read["prompts"] == []

    @pytest.mark.parametrize("feature", ["why", "translate"])
    async def test_a_broadcast_the_guide_no_longer_holds_is_a_404(
        self, read: dict[str, Any], doubles: DoorDoubles, feature: str
    ) -> None:
        read["broadcast"] = None

        with pytest.raises(BaseAPIException) as refused:
            await (_why(BROADCAST) if feature == "why" else _translate(BROADCAST))

        assert refused.value.status_code == 404
        assert read["prompts"] == []

    @pytest.mark.parametrize("feature", ["why", "translate"])
    async def test_a_start_out_of_the_guide_s_reach_is_a_422(
        self, read: dict[str, Any], doubles: DoorDoubles, feature: str
    ) -> None:
        far = WorkRequest(request_id=uuid4(), channel="arte.fr", start=NOW + timedelta(days=60))

        with pytest.raises(BaseAPIException) as refused:
            await (_why(far) if feature == "why" else _translate(far))

        assert refused.value.status_code == 422
        assert read["prompts"] == []


class TestWhatTheClickSaysItRead:
    """The catalogue a work comes from is what the register says the click read."""

    @pytest.mark.parametrize(
        ("reference", "section"),
        [
            (FILM, "film"),
            (WorkRequest(request_id=uuid4(), work=WorkRef(kind="movie", tmdb_id=7)), "film"),
            (WorkRequest(request_id=uuid4(), work=WorkRef(kind="tv", tmdb_id=7)), "series"),
            (BROADCAST, "guide"),
        ],
    )
    def test_a_work_reads_as_the_catalogue_it_comes_from(
        self, reference: WorkRequest, section: str
    ) -> None:
        assert works.work_section(reference) == section

    @pytest.mark.parametrize(("reference", "section"), [(FILM, "film"), (BROADCAST, "guide")])
    async def test_a_paid_brief_files_the_work_it_read(
        self,
        read: dict[str, Any],
        doubles: DoorDoubles,
        monkeypatch: pytest.MonkeyPatch,
        reference: WorkRequest,
        section: str,
    ) -> None:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))

        await _why(reference)

        [row] = filed
        assert (row["surface"], list(row["opened"])) == ("media_ai", [section])

    async def test_a_paid_translation_files_the_work_it_read(
        self, read: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))

        await why.translate_work(FILM, user_id=uuid.uuid4(), language="fr", code="FR", now=NOW)

        [row] = filed
        assert list(row["opened"]) == ["film"]
