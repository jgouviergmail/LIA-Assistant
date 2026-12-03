"""Durable gesture identity depends on explicit input, never a mutable reader preference."""

from uuid import uuid4

import pytest

from src.domains.media.ai import request_context, request_results
from src.domains.media.ai.request_identity import request_digest
from src.domains.media.ai.schemas import SearchRequest, WorkRequest
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def test_identity_normalizes_explicit_country_but_preserves_omission() -> None:
    gesture = uuid4()
    absent = SearchRequest(request_id=gesture, text="你好 🎬", tab="stream")
    lower = absent.model_copy(update={"country": "fr"})
    upper = absent.model_copy(update={"country": "FR"})
    assert request_digest("search", lower) == request_digest("search", upper)
    assert request_digest("search", absent) != request_digest("search", upper)
    assert request_digest("search", absent) != request_digest("why", absent)
    assert request_digest("search", absent) == request_digest(
        "search", absent.model_copy(update={"request_id": uuid4()})
    )


def test_same_number_different_namespace_is_a_different_request() -> None:
    fields = {"request_id": str(uuid4()), "work": {"kind": "movie", "tmdb_id": 42}}
    film = WorkRequest.model_validate(fields)
    fields["work"] = {"kind": "tv", "tmdb_id": 42}
    series = WorkRequest.model_validate(fields)
    assert request_digest("why", film) != request_digest("why", series)


def test_admission_freezes_the_model_configuration_against_later_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = request_context.request_config("why").llm.model_copy(deep=True)
    monkeypatch.setattr(request_context, "short_answer_config", lambda slot: original)
    frozen = request_context.request_config("why")
    previous_model = frozen.llm.model
    previous_output = frozen.llm.max_tokens
    original.model = "changed-after-admission"
    original.max_tokens += 1
    assert frozen.llm.model == previous_model
    assert frozen.llm.max_tokens == previous_output
    assert frozen.llm is not original


def test_an_operation_without_a_result_reader_refuses_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(request_results._RESULT, "translate")
    with pytest.raises(StartupCompletenessError):
        request_results.assert_result_types_complete()
