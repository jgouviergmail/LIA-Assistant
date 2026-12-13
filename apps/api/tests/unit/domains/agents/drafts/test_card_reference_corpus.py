"""The browser's confirmation cards are the backend's own rendering, byte for byte."""

import json
from pathlib import Path

import pytest

from tests.helpers.card_draft_reference import draft_card_references

pytestmark = pytest.mark.unit


def test_browser_draft_corpus_matches_real_backend_rendering() -> None:
    corpus = json.loads(
        Path(__file__).with_name("card_reference_corpus.json").read_text(encoding="utf-8")
    )
    assert corpus == draft_card_references()


def test_the_corpus_holds_every_language_of_every_card() -> None:
    cards = draft_card_references()

    assert {card["id"] for card in cards} == {"draft_email", "draft_event"}
    assert len(cards) == 12
    for card in cards:
        assert 'class="lia-card lia-draft"' in card["html"], card["id"]
