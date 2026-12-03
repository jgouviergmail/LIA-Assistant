"""Stream choices are typed, bounded and never confused with TV-guide or cinema genres."""

import pytest
from pydantic import ValidationError

from src.domains.media.schemas import MediaPreferencesUpdate

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "change",
    [
        {"favorite_stream_platforms": ["unknown"]},
        {"stream_kind": "series"},
        {"stream_view": "upcoming"},
        {"favorite_stream_movie_genres": [True]},
        {"favorite_stream_tv_genres": [-1]},
    ],
)
def test_invalid_stream_choice_is_rejected_instead_of_silently_discarded(
    change: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        MediaPreferencesUpdate.model_validate(change)


def test_typed_genre_and_platform_lists_keep_order_without_duplicates() -> None:
    change = MediaPreferencesUpdate.model_validate(
        {
            "favorite_stream_movie_genres": [28, 12, 28],
            "favorite_stream_tv_genres": [10765, 16, 10765],
            "favorite_stream_platforms": ["netflix", "arte", "netflix"],
        }
    )
    assert change.favorite_stream_movie_genres == [28, 12]
    assert change.favorite_stream_tv_genres == [10765, 16]
    assert change.favorite_stream_platforms == ["netflix", "arte"]
