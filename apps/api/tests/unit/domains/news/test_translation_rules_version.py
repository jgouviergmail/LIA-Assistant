"""Refusals judged under older rules are offered again: the rules version follows the rules.

Production, 2026-12-13: 93 titles stayed refused for good after the figure rule that refused
them was corrected on 2026-12-05 (ADR-402 amendment (s)). A refusal now records the rules
version it was judged under (`translation/retry_policy.py`), and a refusal judged under an
older version is offered again. That holds only if the version moves when the rules do: this
test pins what `translation/validation.py` decides on cases exercising each of its rules,
under the version recorded beside them.

When it fails because a verdict changed: bump `NEWS_TRANSLATION_RULES_VERSION` (every refusal
judged under the older rules is then offered again) and record the new verdicts and version.
"""

from collections import Counter
from dataclasses import dataclass

import pytest

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_RULES_VERSION
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.translation import validation
from src.domains.news.translation.boundaries import NUMBERS
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.schemas import (
    TranslatedBlock,
    TranslatedUnit,
    TranslationUnitSpec,
)
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

ADMITTED = "admitted"
SOLD = "The company sold 10,000 phones last year, up 1.5% on the year before."
CLOSING = "The company announced on Tuesday that it would close two factories next year."


@dataclass(frozen=True, slots=True)
class Case:
    """A source sentence, the language asked for, and the answer a model returned."""

    source: str
    language: str
    answer: str | None
    declared: str | None = None


CASES: dict[str, Case] = {
    "figures-written-as-the-target-writes-them": Case(
        SOLD,
        "fr",
        "La société a vendu 10 000 téléphones l'an dernier, soit 1,5 % de plus que l'année "
        "précédente.",
    ),
    "figures-grouped-the-german-way": Case(
        SOLD,
        "de",
        "Das Unternehmen verkaufte im vergangenen Jahr 10.000 Telefone, 1,5 % mehr als im Jahr "
        "davor.",
    ),
    "a-date-written-day-first": Case(
        "The vote is set for 12/04/2026 in the capital.",
        "fr",
        "Le vote est prévu le 04/12/2026 dans la capitale.",
    ),
    "a-figure-whose-value-changed": Case(
        "Prices rose 1.5% in March.", "fr", "Les prix ont augmenté de 15 % en mars."
    ),
    "a-figure-that-vanished": Case(
        "The city will plant 10,000 trees this winter.",
        "fr",
        "La ville plantera des milliers d'arbres cet hiver.",
    ),
    "a-figure-the-source-spelled-out": Case(
        "One minister resigned on Monday.", "fr", "1 ministre a démissionné lundi."
    ),
    "an-empty-answer": Case(CLOSING, "fr", "   "),
    "an-answer-declared-in-another-language": Case(
        CLOSING, "fr", "Das Unternehmen kündigte an, zwei Fabriken zu schließen.", declared="de"
    ),
    "a-missing-span": Case(CLOSING, "fr", None),
    "an-answer-left-in-the-source-language": Case(CLOSING, "fr", CLOSING),
    "a-faithful-answer": Case(
        CLOSING,
        "fr",
        "L'entreprise a annoncé mardi qu'elle fermerait deux usines l'année prochaine.",
    ),
}

#: What the rules decided under `RECORDED_UNDER`, case by case.
RECORDED_UNDER = 1
RECORDED: dict[str, str] = {
    "figures-written-as-the-target-writes-them": ADMITTED,
    "figures-grouped-the-german-way": ADMITTED,
    "a-date-written-day-first": ADMITTED,
    "a-figure-whose-value-changed": "news_translation_numbers",
    "a-figure-that-vanished": "news_translation_numbers",
    "a-figure-the-source-spelled-out": "news_translation_numbers",
    "an-empty-answer": "news_translation_empty",
    "an-answer-declared-in-another-language": "news_translation_coverage",
    "a-missing-span": "news_translation_coverage",
    "an-answer-left-in-the-source-language": "news_translation_language",
    "a-faithful-answer": ADMITTED,
}


def _spec(text: str, language: str) -> TranslationUnitSpec:
    config = get_llm_config_for_agent(settings, "news_translation")
    unit = plan_translation(
        (NewsBlock("x", "paragraph", text),),
        language=language,
        config=config,
        context_tokens=config.max_tokens + 16_000,
    ).units[0]
    assert unit.translation is not None
    return unit.translation


async def _verdict(case: Case) -> str:
    spec = _spec(case.source, case.language)
    blocks = (
        []
        if case.answer is None
        else [TranslatedBlock(id=span.id, text=case.answer) for span in spec.spans]
    )
    answer = TranslatedUnit(language=case.declared or case.language, blocks=blocks)
    try:
        await validation.validate_unit(spec, answer)
    except validation.NewsTranslationRefused as refusal:
        return refusal.code
    return ADMITTED


async def _verdicts() -> dict[str, str]:
    return {name: await _verdict(case) for name, case in CASES.items()}


async def test_the_rules_version_follows_what_the_rules_decide() -> None:
    verdicts = await _verdicts()
    changed = sorted(name for name in CASES if verdicts[name] != RECORDED[name])
    assert (NEWS_TRANSLATION_RULES_VERSION, changed) == (RECORDED_UNDER, []), (
        f"translation/validation.py decides differently on {changed} than rules version "
        f"{RECORDED_UNDER} recorded: bump NEWS_TRANSLATION_RULES_VERSION (refusals judged "
        "under the older rules are offered again) and record the new verdicts and version here."
    )


async def test_the_correction_of_2026_12_05_would_have_moved_the_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The guard sees the change that was missed: v6.1.0 compared figures by their spelling."""

    def spelled_alike(source: str, translation: str) -> bool:
        return Counter(NUMBERS.findall(source)) == Counter(NUMBERS.findall(translation))

    monkeypatch.setattr(validation, "same_figures", spelled_alike)
    verdicts = await _verdicts()
    assert verdicts["figures-written-as-the-target-writes-them"] == "news_translation_numbers"
    assert verdicts != RECORDED
