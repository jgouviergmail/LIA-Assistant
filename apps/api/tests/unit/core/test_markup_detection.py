"""Tests for the markup detection shared by the readers of an answer."""

import pytest

from src.core.markup_detection import carries_lia_markup, lia_markup_start

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "text",
    [
        '<div class="lia-response-wrapper"><div class="lia-card">Mail</div></div>',
        "Voici :\n\n<div class='lia-skill-app'><span class='lia-badge'>App</span></div>",
        '<div class="lia-response"><p>Bonjour</p></div>',
    ],
)
def test_lia_display_vocabulary_is_markup(text: str) -> None:
    assert carries_lia_markup(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "Il pleuvra à **18 h**.",
        "Ligne une<br>ligne deux.",
        '<span class="hljs-keyword">def</span>',
        "",
    ],
)
def test_other_text_is_not_lia_markup(text: str) -> None:
    assert carries_lia_markup(text) is False


def test_lia_markup_starts_at_the_tag_holding_the_first_lia_class() -> None:
    text = 'Voici :<br>\n\n<div data-card-version="2" class="lia-response-wrapper"><p>x</p></div>'
    assert lia_markup_start(text) == text.index("<div")


@pytest.mark.parametrize("text", ["Il pleuvra à **18 h**.", 'class="lia-card" sans balise'])
def test_lia_markup_start_is_none_without_a_tag_of_the_vocabulary(text: str) -> None:
    assert lia_markup_start(text) is None
