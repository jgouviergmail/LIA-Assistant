"""One door for an answer read without cards: Telegram's Markdown and a device's plain text."""

import pytest

from src.domains.agents.display.answer_text import (
    answer_markdown,
    answer_plain_text,
    strip_html_cards,
)

pytestmark = pytest.mark.unit

_CARDS = '<div class="lia-response-wrapper"><div class="lia-card">Paris 12 °C</div></div>'


def test_the_cards_under_a_markdown_answer_are_left_out_and_its_prose_kept() -> None:
    content = f"Demain : **réunion** à 9 h.\n\n{_CARDS}"

    assert answer_markdown(content) == "Demain : **réunion** à 9 h."
    assert answer_plain_text(content) == "Demain : réunion à 9 h."


def test_an_html_document_is_read_as_its_prose_and_its_cards_left_out() -> None:
    content = f'<div class="lia-response"><p>Il fera <strong>beau</strong>.</p></div>{_CARDS}'

    text = answer_plain_text(content)

    assert "beau" in text and "Paris 12" not in text
    assert "<" not in text and "*" not in text


def test_plain_text_carries_no_mark_and_keeps_its_lines_and_addresses() -> None:
    text = answer_plain_text("# Titre\n\n- **A** [le lien](https://x.example/a)\n- B")

    assert "#" not in text and "*" not in text and "](" not in text
    assert "le lien (https://x.example/a)" in text
    assert text.count("\n") >= 2


def test_cards_alone_read_as_nothing() -> None:
    assert answer_plain_text(_CARDS) == ""
    assert answer_plain_text("") == ""


# --- the host's blocks, wherever they stand (the real renderers' own markup) ----------------

_WORDS = "Voici **deux** adresses :\n\n1. Chez Paul\n2. Le Bistrot"


def _position_map() -> str:
    """The map the host puts BEFORE an answer that names places."""
    from src.domains.agents.display.places_position import render_positions

    drawn = render_positions(
        {
            "place_1": {
                "type": "PLACE",
                "meta": {"source": "google_places"},
                "payload": {
                    "place_id": "p1",
                    "name": "Chez Paul",
                    "location": {"lat": 48.85, "lng": 2.35},
                    "google_maps_url": "https://maps.example.com/p1",
                },
            }
        },
        language="fr",
    )
    assert drawn, "the host draws a map for a place it located"
    return drawn


def _placed_medium() -> str:
    """The block a media marker of the model becomes, inside its answer."""
    from src.domains.agents.data_registry.media import MediaSet, Medium
    from src.domains.agents.display.components.media_block import render_media_block

    picture = Medium(
        kind="image",
        src="https://example.com/terrasse.jpg",
        link="https://example.com/chez-paul",
        caption="La terrasse",
    )
    return render_media_block(MediaSet(items=[picture]))


def test_a_block_the_host_put_before_the_answer_is_left_out_and_the_answer_kept() -> None:
    content = f"{_position_map()}\n\n{_WORDS}"

    # The map leads a place list: the words under it were read as part of it, and lost.
    assert answer_markdown(content) == _WORDS
    assert answer_plain_text(content).startswith("Voici deux adresses")


def test_a_medium_placed_inside_the_answer_is_left_out_and_what_follows_it_kept() -> None:
    content = f"Voici la terrasse :\n{_placed_medium()}\n\nL'adresse : 3 rue Haute."

    assert answer_markdown(content) == "Voici la terrasse :\n\nL'adresse : 3 rue Haute."


def test_blocks_before_inside_and_under_one_answer_all_leave_its_words() -> None:
    content = f"{_position_map()}\n\nUn.\n{_placed_medium()}\n\nDeux.\n\n{_CARDS}"

    assert answer_markdown(content) == "Un.\n\nDeux."


def test_the_host_s_blocks_inside_an_html_document_are_left_out_too() -> None:
    document = (
        f'{_position_map()}\n\n<div class="lia-response"><p>Un <strong>texte</strong>.</p>'
        f"{_placed_medium()}<p>Sa suite.</p></div>\n\n{_CARDS}"
    )

    read = answer_markdown(document)

    assert "Un **texte**." in read and "Sa suite." in read
    assert "Position" not in read and "terrasse" not in read and "Paris 12" not in read


def test_a_block_the_host_never_closed_cuts_the_answer_where_it_opens() -> None:
    # A stream cut inside a card: what precedes it is the answer, the rest was never words.
    content = 'Demain, pluie.\n\n<div class="lia-response-wrapper"><div class="lia-card">Paris'

    assert answer_markdown(content) == "Demain, pluie."


def test_a_medium_never_closed_inside_a_document_leaves_none_of_its_own_words() -> None:
    # Cut inside a placed medium: its caption and its link are no words of the answer.
    unclosed = _placed_medium().removesuffix("</ul></div>")
    document = f'<div class="lia-response"><p>Voici la terrasse.</p>{unclosed}'

    read = answer_markdown(document)

    assert read == "Voici la terrasse."


def test_a_block_cut_inside_its_closing_tag_was_never_closed() -> None:
    # The stream stopped one character short of the block's end: none of it is words.
    content = f"Demain, pluie.\n\n{_CARDS.removesuffix('>')}"

    assert answer_markdown(content) == "Demain, pluie."


# --- only what the host wrote is left out ---------------------------------------------------


def test_a_rule_the_model_drew_in_its_document_stays_a_rule() -> None:
    # The host's own rule is named by its class; any other is the answer's.
    document = '<div class="lia-response"><p>Un.</p><hr><p>Deux.</p></div>'

    assert answer_markdown(document) == "Un.\n\n---\n\nDeux."


def test_a_division_whose_class_only_starts_like_the_host_s_keeps_its_words() -> None:
    document = (
        '<div class="lia-response"><p>Un.</p>'
        '<div class="lia-media-note"><p>Une note.</p></div></div>'
    )

    assert answer_markdown(document) == "Un.\n\nUne note."


# --- code is shown as typed --------------------------------------------------------------


def test_a_closing_tag_shown_in_a_code_block_cuts_nothing() -> None:
    answer = (
        "Voici la page :\n\n```html\n<title>Ma page</title>\n\n"
        '<div class="carte">\n  <p>Bonjour</p>\n</div>\n```\n\nEt voilà.'
    )

    # The card stripper read « </title> » as a leaked card and dropped the rest of the answer.
    assert answer_markdown(answer) == answer


def test_a_tag_named_in_a_code_span_cuts_nothing() -> None:
    answer = 'Ferme avec `</div>`, ouvre avec `<a href="x">`, puis continue.'

    assert answer_markdown(answer) == answer


def test_cards_under_an_answer_that_shows_code_are_still_left_out() -> None:
    answer = "Exemple :\n\n```html\n<p>Bonjour</p>\n```"

    assert answer_markdown(f"{answer}\n\n{_CARDS}") == answer


def test_markup_leaked_outside_code_still_cuts_the_answer_there() -> None:
    # Unchanged: a card fragment the model echoed in its prose is no word of the answer.
    assert answer_markdown("Il fait beau.</div><span>12°</span>") == "Il fait beau."
    assert answer_markdown('Il fait beau. <span class="x">12°</span> Fin.') == "Il fait beau."


def test_nothing_after_the_place_an_answer_was_cut_is_read_again() -> None:
    # A card the host's roots do not name, holding a code span: its code is no answer.
    answer = 'Il fait beau.\n\n<div class="lia-card">Tape `ls` ici</div>\n\nEt après.'

    assert answer_markdown(answer) == "Il fait beau."


def test_a_bare_line_break_tag_is_left_out_of_the_prose() -> None:
    # Telegram and a mail body end a line on its newline: the tag itself is no word.
    assert answer_markdown("Ligne 1<br/>\nLigne 2<hr/>") == "Ligne 1\nLigne 2"


def test_an_answer_with_a_long_run_of_backticks_is_read_in_bounded_time() -> None:
    import time

    hostile = "`" * 60_000 + "</div>"

    started = time.perf_counter()
    answer_markdown(hostile)

    assert time.perf_counter() - started < 3.0


def test_the_telegram_formatter_reads_the_one_implementation() -> None:
    from src.infrastructure.channels.telegram import formatter

    assert formatter.answer_markdown is answer_markdown
    assert formatter.strip_html_cards is strip_html_cards
