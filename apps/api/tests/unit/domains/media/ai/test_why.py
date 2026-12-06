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
    MEDIA_AI_HELD_MIN_SECONDS,
    MEDIA_AI_SHARED_TTL_SECONDS,
    MEDIA_AI_TRANSLATION_PREFIX,
    MEDIA_AI_WHY_PITCH_CHARS,
    MEDIA_AI_WHY_PREFIX,
)
from src.core.exceptions import BaseAPIException
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.ai import door, why, works
from src.domains.media.ai.answers import CitedLine, TranslatedText, WorkWhy
from src.domains.media.ai.errors import MEDIA_AI_FAILED, MEDIA_AI_NOTHING_TO_TRANSLATE
from src.domains.media.ai.schemas import WorkRequest
from src.domains.media.ai.why import kept_for
from src.domains.media.ai.why_people import Career, CareerWork
from src.domains.media.ai.why_research import WhyPage, WhyResearch
from src.domains.media.ai.why_sites import WhySite, WhySiteKind
from src.domains.media.cinema import Film, FilmDetail, Person
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.schemas import (
    TvBroadcastDetailResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvFilmMatchResponse,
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
        directors=(Person(name="David Fincher", tmdb_id=7467),),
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
        "brief": WorkWhy(pitch="A sharp satire, rated 8.4 by thirty thousand viewers."),
        "research": WhyResearch(status="disabled"),
        "careers": (),
        "researched": [],
        "careers_read": [],
        "translated": TranslatedText(text="Un synopsis en français."),
    }

    async def read_film_detail(tmdb_id: int, **asked: Any) -> Any:
        return held["detail"]

    async def read_broadcast(_db: object, code: str, channel: str, start: datetime) -> Any:
        return held["broadcast"]

    async def ask(run: Any, prompt: str, schema: type[Any]) -> Any:
        held["prompts"].append((run.slot, prompt))
        return held["brief"] if schema is WorkWhy else held["translated"]

    async def research_work(subject: Any, **asked: Any) -> Any:
        held["researched"].append(subject)
        return held["research"]

    async def read_careers(people: Any, **asked: Any) -> Any:
        held["careers_read"].append((tuple(people), asked))
        return held["careers"]

    monkeypatch.setattr(works, "read_film_detail", read_film_detail)
    monkeypatch.setattr(works, "read_broadcast", read_broadcast)
    monkeypatch.setattr(works, "guide_snapshot", _a_snapshot)
    monkeypatch.setattr(why, "ask_media_slot", ask)
    monkeypatch.setattr(why, "research_work", research_work)
    monkeypatch.setattr(why, "read_careers", read_careers)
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
        # A kept answer is served before anything is read for a new one.
        assert len(read["researched"]) == 1 and len(read["careers_read"]) == 1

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
        read["brief"] = WorkWhy(pitch="word " * MEDIA_AI_WHY_PITCH_CHARS)
        long = await _why(FILM)
        assert len(long.value.brief) <= MEDIA_AI_WHY_PITCH_CHARS

        read["brief"] = WorkWhy(pitch="   ")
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


TELERAMA = WhySite("telerama", WhySiteKind.CRITIC, "telerama.fr", "Télérama")
WIKI = WhySite("wikipedia", WhySiteKind.REFERENCE, "wikipedia.org", "Wikipedia")


def _research(*pages: WhyPage, **counts: Any) -> WhyResearch:
    return WhyResearch(status="used", provider="brave", pages=pages, searched=3, **counts)


def _page(number: int, text: str, *, site: WhySite = TELERAMA, angle: Any = "reception") -> WhyPage:
    return WhyPage(
        number=number,
        angle=angle,
        site=site,
        url=f"https://www.{site.site}/page-{number}",
        title=f"Page {number}",
        text=text,
        read="page",
    )


class TestWhatTheBriefCompiles:
    """Owner request 2026-12-05: compiled from the specialised sites, never the synopsis again."""

    async def test_the_model_reads_the_pages_and_the_makers_it_is_handed(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        read["research"] = _research(_page(1, "Une satire mordante, filmée au cordeau."))
        read["careers"] = (
            Career(
                tmdb_id=7467,
                name="David Fincher",
                role="director",
                born="1962-08-28",
                works=(
                    CareerWork(
                        kind="movie",
                        tmdb_id=807,
                        title="Se7en",
                        year=1995,
                        rating=8.4,
                        votes=21000,
                        role="director",
                    ),
                ),
                works_total=12,
            ),
        )

        await _why(FILM)

        [(_slot, prompt)] = read["prompts"]
        assert "[page 1] Télérama (critic)" in prompt
        assert "Une satire mordante" in prompt
        assert "Director: David Fincher (born 1962-08-28); 12 other work(s) on TMDB" in prompt
        assert "Se7en (1995, film, rated 8.4/10 by 21000 TMDB users)" in prompt
        # The careers are read for the film's directors TMDB names, the film itself left out.
        [(people, asked)] = read["careers_read"]
        assert [person.tmdb_id for person in people] == [7467]
        assert asked["exclude"] == ("movie", 550)
        # The searches name the film by its title and year.
        [subject] = read["researched"]
        assert subject.title == "Fight Club" and subject.people == ("David Fincher",)

    async def test_a_point_is_held_to_the_page_it_cites(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        read["research"] = _research(
            _page(1, "Un film culte, d’une noirceur jubilatoire."),
            _page(2, "Le tournage a duré cent trente-huit jours.", site=WIKI, angle="anecdotes"),
            _page(3, "Une page que personne ne cite."),
        )
        read["brief"] = WorkWhy(
            pitch="Une satire qui n'a rien perdu de son mordant.",
            reception=[
                # Kept: its page holds these words, typography aside (the apostrophe).
                CitedLine(
                    text="Télérama salue un film culte.", page=1, quote="d'une noirceur jubilatoire"
                ),
                # Set aside: its page does not hold these words.
                CitedLine(text="Un chef-d'œuvre absolu.", page=1, quote="un chef-d'œuvre absolu"),
                # Set aside: no page 9 was handed to the model.
                CitedLine(text="Une invention.", page=9, quote="Une invention"),
            ],
            anecdotes=[
                CitedLine(
                    text="Un tournage de 138 jours.",
                    page=2,
                    quote="Le tournage a duré cent trente-huit jours.",
                )
            ],
        )

        answer = (await _why(FILM)).value

        assert [point.text for point in answer.reception] == ["Télérama salue un film culte."]
        # The page's own words, as the page spells them.
        assert answer.reception[0].quote == "d’une noirceur jubilatoire"
        assert [source.site for source in answer.sources] == ["Télérama", "Wikipedia"]
        # Only the cited pages are shown, numbered again from 1.
        assert [source.number for source in answer.sources] == [1, 2]
        assert answer.anecdotes[0].page == 2
        assert answer.research == "used"

    async def test_a_career_needs_facts_on_the_makers(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        read["brief"] = WorkWhy(pitch="Une satire.", career="Une carrière inventée.")

        answer = (await _why(FILM)).value

        assert answer.career == "" and answer.careers == []

    async def test_the_makers_other_works_are_tmdb_s_never_the_model_s(
        self, read: dict[str, Any], doubles: DoorDoubles
    ) -> None:
        work = CareerWork(kind="movie", tmdb_id=807, title="Se7en", year=1995, role="director")
        read["careers"] = (
            Career(
                tmdb_id=7467, name="David Fincher", role="director", works=(work,), works_total=1
            ),
        )
        read["brief"] = WorkWhy(pitch="Une satire.", career="Venu du clip, il impose un style.")

        answer = (await _why(FILM)).value

        assert answer.career == "Venu du clip, il impose un style."
        assert [item.title for item in answer.careers[0].works] == ["Se7en"]

    async def test_a_broadcast_s_film_is_read_on_tmdb_for_its_makers_and_filed_as_a_film(
        self, read: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))
        read["broadcast"].broadcast.film = TvFilmMatchResponse(
            tmdb_id=550, title="Fight Club", year=1999
        )

        await _why(BROADCAST)

        [(people, asked)] = read["careers_read"]
        assert [person.tmdb_id for person in people] == [7467]
        assert asked["exclude"] == ("movie", 550)
        # The searches name the film TMDB matched, by its title and year.
        [subject] = read["researched"]
        assert (subject.title, subject.year) == ("Fight Club", 1999)
        # TMDB was read: the register says so beside the guide.
        [row] = filed
        assert row["opened"] == ("guide", "film")
        assert row["failed"] == ()

    async def test_a_translation_never_reads_a_broadcast_s_film(
        self, read: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked: list[int] = []
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))

        async def read_film_detail(tmdb_id: int, **_asked: Any) -> Any:
            asked.append(tmdb_id)
            return read["detail"]

        monkeypatch.setattr(works, "read_film_detail", read_film_detail)
        read["broadcast"].broadcast.film = TvFilmMatchResponse(tmdb_id=550)

        await _translate(BROADCAST, "en")

        assert asked == []
        [row] = filed
        assert list(row["opened"]) == ["guide"]

    async def test_a_broadcast_s_film_tmdb_cannot_read_is_filed_as_a_failure(
        self, read: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))

        async def failing(tmdb_id: int, **asked: Any) -> Any:
            raise TmdbError("unavailable", 503)

        monkeypatch.setattr(works, "read_film_detail", failing)
        read["broadcast"].broadcast.film = TvFilmMatchResponse(tmdb_id=550)

        answered = await _why(BROADCAST)

        # The brief is written without a career, and the register says TMDB could not be read.
        assert answered.value.brief
        assert read["careers_read"] == []
        [row] = filed
        assert row["opened"] == ("guide", "film")
        assert row["failed"] == ("film",)

    async def test_a_broadcast_s_film_is_never_opened_when_tmdb_is_off(
        self, read: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))

        async def switched_off(tmdb_id: int, **asked: Any) -> Any:
            raise CinemaUnavailable("disabled")

        monkeypatch.setattr(works, "read_film_detail", switched_off)
        read["broadcast"].broadcast.film = TvFilmMatchResponse(tmdb_id=550)

        answered = await _why(BROADCAST)

        # Switched off is not « could not look »: nothing of TMDB is filed (ADR-280).
        assert answered.value.brief
        [row] = filed
        assert row["opened"] == ("guide",) and row["failed"] == ()

    async def test_what_the_research_read_is_filed_with_what_it_could_not(
        self, read: dict[str, Any], doubles: DoorDoubles, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        filed: list[dict[str, Any]] = []
        monkeypatch.setattr(door, "record_surface_consultations", lambda **row: filed.append(row))
        read["research"] = _research(_page(1, "Un film culte."), pages_asked=2, pages_opened=0)

        await _why(FILM)

        [row] = filed
        assert row["opened"] == ("film", "brave", "page")
        assert row["failed"] == ("page",)
