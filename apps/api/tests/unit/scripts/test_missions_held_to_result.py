"""What a message leaves out of its result, among what a person dials, quotes, pays or sends."""

from __future__ import annotations

import pytest

from scripts.missions.held_to_result import loses_nothing, numbers_left_out, texts_left_out
from tests.support.cpu_growth import CEILING_SECONDS, measure_growth

pytestmark = pytest.mark.unit

ACCEPTS = "Merci pour l'invitation, je viens avec plaisir ! Est-ce que [soir] te convient ?"
DECLINES = (
    "Merci d'avoir pensé à moi, mais je ne pourrai pas venir cette fois. "
    "J'espère qu'on se verra quelques jours plus tard."
)
FIRST = "Cherche le numéro officiel : https://example.org/guide"


@pytest.mark.parametrize(
    ("result", "message", "left_out"),
    [
        # Measured on 2026-12-25: the notification named a number its message did not give.
        # Each is told as the result writes it, once, in its order.
        (
            "Le 1-833-977-8287 ou le 1-877-949-9492 ; le 1-833-977-8287 est sûr.",
            "<p>Appelle le numéro officiel.</p>",
            ["1-833-977-8287", "1-877-949-9492"],
        ),
        (
            "10 070 €, 9 870 €, 1-833-977-8287, 39 $, encore 10 070 €.",
            "",
            ["10 070 €", "9 870 €", "1-833-977-8287", "39 $"],
        ),
        # One grouped another way is not lost, nor one that only the link of a card carries.
        ("Tél. +1 514 704-3032", "<p>(514)&nbsp;704-3032</p>", []),
        ("Tél. (514) 704-3032", '<a href="tel:+15147043032">Appeler</a>', []),
        ("电话 13800138000。", "<p>138 0013 8000</p>", []),
        ("01.23.45.67.89, 030 1234567", "<p>030/1234567</p>", ["01.23.45.67.89"]),
        ("Tél. +1 (514) 704-3032 ou (514) 704-3033.", "", ["+1 (514) 704-3032", "(514) 704-3033"]),
        ("Dossiers 123-456-789 et 123456789012345.", "", ["123-456-789", "123456789012345"]),
    ],
)
def test_a_number_to_dial_or_to_quote_that_a_message_lacks_is_told(
    result: str, message: str, left_out: list[str]
) -> None:
    assert numbers_left_out(result, message) == left_out


@pytest.mark.parametrize(
    ("result", "message", "left_out"),
    [
        # An amount is known by the currency beside it, whatever groups its digits.
        ("Total 10 070,00 €, 670 € de trop.", "<p>Total : 10.070 EUR.</p>", ["670 €"]),
        ("CA$ 3,99, 1’250.50 CHF, 5 euros", "<td>3.99</td><td>1 250,5</td><td>5,00</td>", []),
        ("共 1,250元，另加 ¥39。", "<p>共 1250 元</p>", ["¥39"]),
        # A nine-digit amount is one thing left out, not two.
        ("123 456 789 €", "<p>Une somme.</p>", ["123 456 789 €"]),
        # Neither a longer figure nor its decimals stand for it, nor one of the markup.
        ("670 €", "<p>1670 €, 670,50 €, 6,70 €</p>", ["670 €"]),
        ("1415 €, $1,250", "<p>3,1415</p>", ["1415 €", "$1,250"]),
        ("670 €, 39 $", '<p class="x-670">L&#39;écart.</p>', ["670 €", "39 $"]),
    ],
)
def test_an_amount_a_message_lacks_is_told(result: str, message: str, left_out: list[str]) -> None:
    assert numbers_left_out(result, message) == left_out


@pytest.mark.parametrize(
    "amount",
    [
        *("5 €", "€5", "$5", "US$5", "CA$ 5", "5 $", "£5", "¥5", "₹5", "5 ₽", "5元"),
        *("5 EUR", "USD 5", "5 CAD", "5 GBP", "CHF 5", "5 CNY", "5 RMB", "5 JPY", "5 AUD"),
        *("5 MXN", "5 BRL", "5 euros", "5 Euro", "5 dollars", "1 dollar", "5 dólares", "5 dollari"),
    ],
)
def test_a_currency_is_known_by_its_sign_its_code_or_its_name(amount: str) -> None:
    assert numbers_left_out(f"Prix : {amount}.", "<p>Un prix.</p>") == [amount]


@pytest.mark.parametrize(
    "result",
    [
        "Erreur 429 en 8 essais, PEP 0664, 3 500 lignes.",
        "Commande 12345678, taux de 0,123456789.",
        "Lu le 2026-12-25 14:30, le 25/12/2026 14 h 30, le 25.12.2026 14 Uhr.",
        "Voir https://example.org/title/600236420 ce soir.",
        "1234 5678 9012 3456",
        "12345678901234567890",
        "Rien.",
        "",
    ],
)
def test_a_code_a_date_a_count_or_an_address_may_be_left_out(result: str) -> None:
    assert numbers_left_out(result, "<p>Rien.</p>") == []


def test_a_text_to_send_that_a_message_lacks_is_told_by_its_first_words() -> None:
    # Measured on 2026-12-25: a result wrote both answers, its message showed the first alone.
    result = f"Si tu acceptes :\n« {ACCEPTS} »\nSi tu déclines :\n« {DECLINES} »"

    assert texts_left_out(result, f"<p>« {ACCEPTS} »</p>") == ["Merci d'avoir pensé à moi, mais je"]


def test_each_text_a_message_lacks_is_told_once_in_the_result_s_order() -> None:
    result = f"« {ACCEPTS} » « {DECLINES} » « {ACCEPTS} »"

    assert texts_left_out(result, "<p>Deux textes sont prêts.</p>") == [
        "Merci pour l'invitation, je viens avec plaisir",
        "Merci d'avoir pensé à moi, mais je",
    ]


@pytest.mark.parametrize(
    "message",
    [
        f"<blockquote>{DECLINES}</blockquote>",
        DECLINES.upper(),
        DECLINES.replace("'", "&#39;").replace("é", "&eacute;"),
        DECLINES.replace("'", "’").replace(" ", "\u00a0"),
        DECLINES.replace("je ne pourrai pas", "<strong>je ne pourrai pas</strong>"),
        DECLINES.replace(" ", "<br>"),
        # One word put for another, or a sentence taken away, leaves the text there.
        DECLINES.replace("quelques", "plusieurs"),
        DECLINES.split(". ")[0],
    ],
)
def test_a_text_laid_out_otherwise_or_touched_by_a_word_is_held(message: str) -> None:
    assert texts_left_out(f"« {DECLINES} »", message) == []


@pytest.mark.parametrize(
    ("message", "there"),
    [
        # Of its twelve runs of three words, six are enough and five are not.
        ("un deux trois quatre cinq six sept huit", True),
        ("un deux trois quatre cinq six sept", False),
        # Every fourth word is another one: words side by side remain, the text does not.
        ("un deux trois x cinq six sept x neuf dix onze x treize quatorze", False),
    ],
)
def test_a_text_is_there_with_half_of_its_runs_of_three_words(message: str, there: bool) -> None:
    text = "un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze"

    assert (texts_left_out(f"« {text} »", message) == []) is there


def test_an_address_written_in_a_text_may_become_a_link() -> None:
    address = "https://example.org/guide/de/la/vieille/ville/pour/les/nouveaux/venus"
    text = f"Tout est dit ici, lis-le bien avant de venir ce soir : {address}"
    message = f'Tout est dit <a href="{address}">ici</a>, lis-le bien avant de venir ce soir.'

    assert texts_left_out(f"« {text} »", message) == []


def test_a_text_written_again_in_other_words_is_no_longer_there() -> None:
    message = (
        "<p>« Merci d'avoir pensé à moi ! Hélas, je suis pris ce soir-là, une autre fois ? »</p>"
    )

    assert texts_left_out(f"« {DECLINES} »", message) == ["Merci d'avoir pensé à moi, mais je"]


@pytest.mark.parametrize(
    "result",
    [
        # Eleven words: a page's title, a rule, a passage quoted short.
        "Selon « Un guide des heures et des tarifs de la vieille ville », c'est ouvert.",
        f"{DECLINES}",
        f"« {DECLINES}",
        f"{DECLINES} »",
        "",
    ],
)
def test_a_title_or_words_outside_quotation_marks_may_be_left_out(result: str) -> None:
    assert texts_left_out(result, "<p>Rien.</p>") == []


@pytest.mark.parametrize(
    ("opening", "closing"),
    [("« ", " »"), ("“", "”"), ("„", "“"), ("„", "”"), ('"', '"'), ("「", "」"), ("『", "』")],
)
def test_the_quotation_marks_of_six_languages_are_read(opening: str, closing: str) -> None:
    text = f"{opening}{DECLINES}{closing}"

    assert texts_left_out(text, "") == ["Merci d'avoir pensé à moi, mais je"]
    assert texts_left_out(text, DECLINES) == []


@pytest.mark.parametrize(("opening", "closing"), [("«", "»"), ("“", "”"), ("„", "“")])
def test_a_mark_nobody_closed_does_not_hide_the_text_after_it(opening: str, closing: str) -> None:
    result = f"{opening} Un titre jamais refermé, puis {opening}{DECLINES}{closing}"

    assert texts_left_out(result, "") == ["Merci d'avoir pensé à moi, mais je"]


def test_twelve_words_between_quotation_marks_are_a_text() -> None:
    result = "« Un guide des heures et des tarifs de la très vieille ville »"

    assert texts_left_out(result, "") == ["Un guide des heures et des tarifs de"]


def test_an_ideogram_counts_as_a_word() -> None:
    text = "谢谢你想到我，可惜那天晚上我没有时间过去，下次再聚吧。"

    assert texts_left_out(f"“{text}”", "<p>有一份回复。</p>") == ["谢谢你想到我，可惜"]
    assert texts_left_out(f"“{text}”", f"<p>{text}</p>") == []
    assert texts_left_out("“营业时间和价格指南”", "") == []


@pytest.mark.parametrize(
    ("second", "taken"),
    [
        (f"{FIRST} 514 555 0142 « {DECLINES} »", True),
        (f"{FIRST} « {DECLINES} »", False),
        (f"{FIRST} 514 555 0142", False),
        # Asked again, a message lost a link it gave, twice in 27.
        (f"Le guide officiel. 514 555 0142 « {DECLINES} »", False),
        ("", False),
    ],
)
def test_a_second_message_is_taken_only_if_it_loses_nothing(second: str, taken: bool) -> None:
    result = f"Rappelle le 514 555 0142. « {DECLINES} »"

    assert loses_nothing(result, FIRST, second) is taken


def test_an_address_is_the_same_whatever_ends_its_sentence() -> None:
    first = "Lis https://example.org/a?x=1&amp;y=2."

    assert loses_nothing("", first, '<a href="https://example.org/a?x=1&y=2">Lis</a>') is True
    assert loses_nothing("", first, "Lis https://example.org/a.") is False
    # It may cite one more.
    assert loses_nothing("", first, "https://example.org/a?x=1&y=2 https://example.org/b") is True


@pytest.mark.parametrize("piece", ["1", "111 ", "1.", "(1-", "12,", "$1 ", "tel:1"])
def test_a_hostile_text_is_read_in_linear_time(piece: str) -> None:
    small = piece * (40_000 // len(piece))

    growth = measure_growth(lambda text: numbers_left_out(text, text), small, small * 4)

    assert growth.elapsed < CEILING_SECONDS
    assert growth.linear, growth.describe()


@pytest.mark.parametrize("piece", ["«", '"', "„“", "« a", '" a b ', "“ mot mot » ", "谢"])
def test_hostile_quotation_marks_are_read_in_linear_time(piece: str) -> None:
    small = piece * (40_000 // len(piece))

    growth = measure_growth(lambda text: texts_left_out(text, text), small, small * 4)

    assert growth.elapsed < CEILING_SECONDS
    assert growth.linear, growth.describe()
