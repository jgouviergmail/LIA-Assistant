"""The <AnswerSurface> section: said to a person's own device, and nowhere else."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import pytest

from src.core.access_levels import AccessLevel
from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.api.access_scope import ExternalAccessContext, external_access_ctx
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.prompts import get_response_prompt
from src.domains.agents.prompts.answer_surface import answer_surface_line
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.infrastructure.email.markdown_email import email_bodies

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


def test_an_email_is_told_how_its_answer_is_read() -> None:
    with _surface(AnswerSurface.EMAIL):
        line = answer_surface_line()
        prompt = get_response_prompt(user_query="Quelle météo ?")

    # What the code enforces, and nothing else: Markdown is rendered, nothing interactive is.
    assert "e-mail" in line and "Markdown" in line and "plain text" not in line
    assert "<AnswerSurface>" in prompt and line in prompt
    assert prompt.index("<UserQuery>") < prompt.index("<AnswerSurface>")


@pytest.mark.parametrize(
    ("named", "markdown", "mark"),
    [
        ("headings", "## Titre", "<h2>"),
        ("lists", "- un\n- deux", "<li>"),
        ("tables", "| a | b |\n|---|---|\n| 1 | 2 |", "<table"),
        ("links", "[ici](https://example.com/x)", '<a href="https://example.com/x">'),
        ("code", "```\nx = 1\n```", "<pre"),
    ],
)
def test_what_the_email_line_says_is_rendered_is_rendered(
    named: str, markdown: str, mark: str
) -> None:
    with _surface(AnswerSurface.EMAIL):
        line = answer_surface_line()

    # A prompt promises what the code does (ADR-284): each word of the line has its mark.
    assert named in line
    assert mark in email_bodies(markdown, footer=None)[0]


def test_the_email_line_is_said_on_email_only() -> None:
    with _surface(AnswerSurface.EMAIL):
        by_email = answer_surface_line()
    with _surface(AnswerSurface.EXTERNAL, concise=False):
        to_a_device = answer_surface_line()

    assert by_email and by_email != to_a_device
    # « Concise answers » is a device key's option: an e-mail reads its own line.
    with _surface(AnswerSurface.EMAIL, concise=True):
        assert answer_surface_line() == by_email


def test_concise_answers_keep_every_fact_and_drop_the_words() -> None:
    with _surface(AnswerSurface.EXTERNAL, concise=True):
        line = answer_surface_line()

    assert "concise" in line and "Every fact" in line
    assert line.startswith(
        "A device or program of the person's own (a phone shortcut, a small screen, a server)"
    )


def test_a_lived_in_accounts_holder_is_told_it_reads_plain_text() -> None:
    with _surface(AnswerSurface.RESIDENT):
        line = answer_surface_line()
        prompt = get_response_prompt(user_query="Quelle météo ?")

    assert "plain text" in line and "no card" in line and "no markup" in line
    # Its own line: the holder is no device, and nothing is read aloud.
    assert "device" not in line and "aloud" not in line
    assert "<AnswerSurface>" in prompt and line in prompt
    assert prompt.index("<UserQuery>") < prompt.index("<AnswerSurface>")


def test_the_holders_line_is_said_to_the_holder_only() -> None:
    with _surface(AnswerSurface.RESIDENT):
        to_the_holder = answer_surface_line()
    said_elsewhere = set()
    for surface in (AnswerSurface.TELEGRAM, AnswerSurface.EXTERNAL, AnswerSurface.EMAIL):
        with _surface(surface):
            said_elsewhere.add(answer_surface_line())

    assert to_the_holder and to_the_holder not in said_elsewhere
    # « Concise answers » is a device key's option: the holder reads its own line.
    with _surface(AnswerSurface.RESIDENT, concise=True):
        assert answer_surface_line() == to_the_holder


def test_every_surface_is_decided_and_every_line_is_read() -> None:
    written = dict(parse_prompt_sections(load_prompt("answer_surface_lines"), 2))
    said: set[str] = set()
    for surface in AnswerSurface:
        for concise in (None, False, True):
            with _surface(surface, concise=concise):
                said.add(answer_surface_line())

    # A surface is told a line of the file or nothing, and no line of the file waits
    # for a surface that will never read it (ADR-284).
    assert said - {""} == set(written.values())
