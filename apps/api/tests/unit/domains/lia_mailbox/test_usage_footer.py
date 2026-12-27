"""What a turn consumed, as an e-mail's last line: exact figures in the person's language, or nothing."""

from __future__ import annotations

from string import Formatter

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_lia_mailbox import (
    LIA_MAILBOX_SENTENCES,
    lia_mailbox_sentence,
    written_cost,
    written_count,
    written_duration,
)
from src.core.llm_usage import LLMUsage
from src.domains.lia_mailbox.usage_footer import UsageSentence, usage_footer

pytestmark = pytest.mark.unit

USED = LLMUsage(tokens_in=12_345, tokens_out=678, tokens_cache=0, cost_eur=0.0123456)


def _placeholders(sentence: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(sentence) if name}


# --- the footer ------------------------------------------------------------------------


def test_a_finished_turn_states_its_tokens_and_its_cost() -> None:
    footer = usage_footer(USED, language="fr", sentence=UsageSentence.ANSWER)

    assert footer == (
        "Cette réponse a consommé 12\u00a0345 tokens en entrée et 678 en sortie, pour 0,0123\u00a0€."
    )


def test_an_email_that_left_before_its_turn_ended_says_so() -> None:
    footer = usage_footer(USED, language="fr", sentence=UsageSentence.TURN_AT_SEND)

    assert footer is not None
    # The owner's own words, and why the final figure may differ.
    assert footer.startswith("Consommation du tour à l'envoi\u00a0: 12\u00a0345 tokens en entrée")
    assert "0,0123\u00a0€" in footer and "son total final peut être plus élevé" in footer


def test_a_notification_is_a_message_never_an_answer() -> None:
    # Nobody asked: « this answer » would name a question that was never put.
    footer = usage_footer(USED, language="fr", sentence=UsageSentence.MESSAGE)

    assert footer == (
        "Ce message a consommé 12\u00a0345 tokens en entrée et 678 en sortie, pour 0,0123\u00a0€."
    )


def test_a_notification_sent_before_its_accounts_closed_says_so() -> None:
    footer = usage_footer(USED, language="fr", sentence=UsageSentence.MESSAGE_AT_SEND)

    assert footer is not None
    # No turn the person knows of: the figures at the sending, and where the final ones are.
    assert footer.startswith(
        "Consommation à l'envoi\u00a0: 12\u00a0345 tokens en entrée, 678 en sortie"
    )
    assert "0,0123\u00a0€" in footer and "peut être plus élevé" in footer
    assert "tour" not in footer and "application" in footer


@pytest.mark.parametrize("sentence", list(UsageSentence))
@pytest.mark.parametrize(
    "usage",
    [None, LLMUsage(tokens_in=0, tokens_out=0, tokens_cache=0, cost_eur=0.0)],
)
def test_nothing_known_or_nothing_consumed_gives_no_footer(
    usage: LLMUsage | None, sentence: UsageSentence
) -> None:
    # A figure is exact or absent: « 0 token, 0 € » would be a claim nobody measured.
    assert usage_footer(usage, language="fr", sentence=sentence) is None


def test_a_run_that_only_cost_money_still_says_it() -> None:
    paid = LLMUsage(tokens_in=0, tokens_out=0, tokens_cache=0, cost_eur=0.002)

    assert "€0.0020" in (usage_footer(paid, language="en", sentence=UsageSentence.ANSWER) or "")


@pytest.mark.parametrize("sentence", list(UsageSentence))
@pytest.mark.parametrize("language", sorted(SUPPORTED_LANGUAGES))
def test_every_way_to_state_a_consumption_is_written_in_every_language(
    sentence: UsageSentence, language: str
) -> None:
    footer = usage_footer(USED, language=language, sentence=sentence)

    # The three figures, written as the language writes them, in a sentence of its own.
    assert footer is not None and written_cost(USED.cost_eur, language) in footer
    assert written_count(USED.tokens_in, language) in footer
    assert written_count(USED.tokens_out, language) in footer
    assert footer == LIA_MAILBOX_SENTENCES[sentence.value][language].format(
        tokens_in=written_count(USED.tokens_in, language),
        tokens_out=written_count(USED.tokens_out, language),
        cost=written_cost(USED.cost_eur, language),
    )


def test_the_four_sentences_are_four_different_things_to_say() -> None:
    said = {usage_footer(USED, language="en", sentence=sentence) for sentence in UsageSentence}

    assert len(said) == len(UsageSentence) == 4


# --- the six languages -----------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(LIA_MAILBOX_SENTENCES))
def test_every_sentence_exists_in_the_six_languages_with_the_same_values(key: str) -> None:
    sentences = LIA_MAILBOX_SENTENCES[key]

    assert set(sentences) == set(SUPPORTED_LANGUAGES)
    reference = _placeholders(sentences["en"])
    for language, sentence in sentences.items():
        assert sentence.strip() == sentence and sentence, language
        assert _placeholders(sentence) == reference, language


@pytest.mark.parametrize(
    ("language", "count", "cost"),
    [
        ("en", "1,234,567", "€1,234.5679"),
        ("fr", "1\u00a0234\u00a0567", "1\u00a0234,5679\u00a0€"),
        ("de", "1.234.567", "1.234,5679\u00a0€"),
        ("es", "1.234.567", "1.234,5679\u00a0€"),
        ("it", "1.234.567", "1.234,5679\u00a0€"),
        ("zh-CN", "1,234,567", "€1,234.5679"),
    ],
)
def test_a_count_and_a_cost_are_written_as_the_language_writes_them(
    language: str, count: str, cost: str
) -> None:
    assert written_count(1_234_567, language) == count
    assert written_cost(1234.56789, language) == cost


def test_a_small_cost_keeps_its_four_decimals() -> None:
    assert written_cost(0.0042, "fr") == "0,0042\u00a0€"
    assert written_cost(0.00004, "en") == "€0.0000"
    assert written_count(0, "fr") == "0" and written_count(999, "de") == "999"


@pytest.mark.parametrize(
    ("language", "an_hour", "two_hours", "ninety_minutes", "a_minute", "seconds"),
    [
        ("en", "1 hour", "2 hours", "90 minutes", "1 minute", "45 seconds"),
        ("fr", "1 heure", "2 heures", "90 minutes", "1 minute", "45 secondes"),
        ("de", "1 Stunde", "2 Stunden", "90 Minuten", "1 Minute", "45 Sekunden"),
        ("es", "1 hora", "2 horas", "90 minutos", "1 minuto", "45 segundos"),
        ("it", "1 ora", "2 ore", "90 minuti", "1 minuto", "45 secondi"),
        ("zh-CN", "1 小时", "2 小时", "90 分钟", "1 分钟", "45 秒"),
    ],
)
def test_a_wait_is_written_in_the_largest_unit_that_says_it_whole(
    language: str, an_hour: str, two_hours: str, ninety_minutes: str, a_minute: str, seconds: str
) -> None:
    assert written_duration(3_600, language) == an_hour
    assert written_duration(7_200, language) == two_hours
    assert written_duration(5_400, language) == ninety_minutes
    assert written_duration(60, language) == a_minute
    assert written_duration(45, language) == seconds


def test_a_wait_is_never_written_longer_than_it_is() -> None:
    # Part of a minute is dropped, never rounded up: nobody is told they have longer.
    assert written_duration(3_700, "fr") == "61 minutes"
    assert written_duration(119, "en") == "1 minute"
    assert written_duration(1, "en") == "1 second"


def test_a_long_wait_is_counted_as_the_language_counts() -> None:
    assert written_duration(6_000_000, "fr") == "100\u00a0000 minutes"
    assert written_duration(90_000, "de") == "25 Stunden"


@pytest.mark.parametrize("seconds", [0, -60])
def test_a_wait_that_is_none_is_never_written(seconds: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        written_duration(seconds, "fr")


def test_how_a_question_is_answered_says_how_long_it_waits() -> None:
    said = lia_mailbox_sentence("answer_by_reply", "fr", wait=written_duration(3_600, "fr"))

    assert said == (
        "Pour répondre, réponds à cet e-mail. La question attend environ 1 heure\u00a0: "
        "passé ce délai, rien n'est fait."
    )


def test_a_frontend_spelling_of_a_language_is_read_as_its_own() -> None:
    assert lia_mailbox_sentence(
        "usage_of_turn", "zh", tokens_in="1", tokens_out="2", cost="€0.0001"
    ) == lia_mailbox_sentence(
        "usage_of_turn", "zh-CN", tokens_in="1", tokens_out="2", cost="€0.0001"
    )


def test_an_unknown_sentence_is_never_guessed() -> None:
    with pytest.raises(KeyError):
        lia_mailbox_sentence("no_such_sentence", "fr")
