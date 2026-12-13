"""The <AnswerSurface> section: said to a person's own device, and nowhere else."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.prompts import get_response_prompt
from src.domains.agents.prompts.answer_surface import answer_surface_line

pytestmark = pytest.mark.unit


@contextmanager
def _surface(surface: AnswerSurface, *, concise: bool | None = None) -> Iterator[None]:
    surface_token = answer_surface_ctx.set(surface)
    access_token = (
        external_access_ctx.set(
            ExternalAccessContext(uuid4(), "personal_key", AccessLevel.STANDARD, concise)
        )
        if concise is not None
        else None
    )
    try:
        yield
    finally:
        if access_token is not None:
            external_access_ctx.reset(access_token)
        answer_surface_ctx.reset(surface_token)


def test_the_chat_and_telegram_are_told_nothing_new() -> None:
    assert answer_surface_line() == ""
    with _surface(AnswerSurface.TELEGRAM):
        assert answer_surface_line() == ""
        assert "<AnswerSurface>" not in get_response_prompt(user_query="Quelle météo ?")
    assert "<AnswerSurface>" not in get_response_prompt(user_query="Quelle météo ?")


def test_a_device_is_told_it_reads_plain_text() -> None:
    with _surface(AnswerSurface.EXTERNAL, concise=False):
        line = answer_surface_line()
        prompt = get_response_prompt(user_query="Quelle météo ?")

    assert "plain text" in line and "concise" not in line
    assert "<AnswerSurface>" in prompt and line in prompt
    assert prompt.index("<UserQuery>") < prompt.index("<AnswerSurface>")


def test_concise_answers_keep_every_fact_and_drop_the_words() -> None:
    with _surface(AnswerSurface.EXTERNAL, concise=True):
        line = answer_surface_line()

    assert "concise" in line and "Every fact" in line
    assert line.startswith(
        "A device or program of the person's own (a phone shortcut, a small screen, a server)"
    )
