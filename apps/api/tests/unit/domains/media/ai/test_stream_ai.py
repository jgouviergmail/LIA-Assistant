"""Typed Stream AI inputs and vocabulary cannot become TV or invent a source identity."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.domains.media.ai import works
from src.domains.media.ai.answers import SearchFilters
from src.domains.media.ai.schemas import SearchRequest, TonightRequest, WorkRequest
from src.domains.media.ai.stream_search import StreamVocabulary, resolve_stream
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import GenreRef, StreamWork
from src.domains.media.works import WorkRef

pytestmark = pytest.mark.unit


def test_all_paid_requests_require_gesture_identity() -> None:
    for model, fields in (
        (TonightRequest, {}),
        (SearchRequest, {"text": "a film", "tab": "stream"}),
        (WorkRequest, {"work": {"kind": "tv", "tmdb_id": 42}}),
    ):
        with pytest.raises(ValidationError):
            model.model_validate(fields)
        assert model.model_validate({**fields, "request_id": str(uuid4())}).request_id


def test_typed_work_is_exclusive_with_both_legacy_shapes() -> None:
    work = {"kind": "tv", "tmdb_id": 42}
    for extra in ({"film": 42}, {"channel": "x", "start": "2026-12-01T20:00:00Z"}):
        with pytest.raises(ValidationError):
            WorkRequest.model_validate({"request_id": str(uuid4()), "work": work, **extra})
    for fields in ({"film": 42}, {"work": work}):
        assert WorkRequest.model_validate({"request_id": str(uuid4()), **fields})


def test_stream_search_does_not_fall_back_to_tv() -> None:
    assert SearchRequest(request_id=uuid4(), text="series", tab="stream").tab == "stream"


def test_unknown_values_are_counted_and_genres_remain_kind_scoped() -> None:
    movie, series = GenreRef(kind="movie", tmdb_id=18), GenreRef(kind="tv", tmdb_id=99)
    vocabulary = StreamVocabulary(((movie, "Drama"), (series, "Drama")))
    resolved, unmatched = resolve_stream(
        SearchFilters(
            genres=["Drama", "Invented"], platform="invented", kind="tv", view="invented"
        ),
        vocabulary,
    )
    assert resolved.genres == [series] and resolved.kind == "tv"
    assert resolved.platform is None and resolved.view is None and unmatched == 3
    both, unmatched = resolve_stream(SearchFilters(genres=["Drama"]), vocabulary)
    assert both.genres == [movie, series] and unmatched == 0


async def test_series_translation_source_and_episode_facts_are_server_owned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ref = WorkRef(kind="tv", tmdb_id=42)
    detail = WorkDetail(
        work=StreamWork(
            ref=ref, title="Twin", overview="The server's synopsis", overview_language="en"
        ),
        episode_runtime_minutes=48,
        last_episode_runtime_minutes=90,
    )
    source = AsyncMock(return_value=detail)
    monkeypatch.setattr(works, "read_work_detail", source)
    read = await works.read_work(
        WorkRequest(request_id=uuid4(), work=ref), code="FR", language="fr", now=datetime.now(UTC)
    )
    assert read.text == "The server's synopsis" and read.text_language == "en"
    assert "Typical episode minutes: 48" in read.lines
    assert "Last episode minutes: 90" in read.lines
    assert "Regional offers unknown" in read.lines
    assert all("Movie minutes" not in line for line in read.lines)
    source.assert_awaited_once_with(ref, country="FR", language="fr")
    with pytest.raises(ValidationError):
        WorkRequest.model_validate(
            {"request_id": str(uuid4()), "work": ref.model_dump(), "text": "caller injection"}
        )
