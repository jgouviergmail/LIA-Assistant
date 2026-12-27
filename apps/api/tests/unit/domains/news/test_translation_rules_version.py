"""Refusals judged under older rules are offered again: the rules version follows the rules.

Production, 2026-12-13: 93 titles stayed refused for good after the figure rule that refused
them was corrected on 2026-12-05 (ADR-402 amendment (s)). A refusal now records the rules
version it was judged under (`translation/retry_policy.py`), and a refusal judged under an
older version is offered again. That holds only if the version moves when the rules do: this
test pins what the two doors of a paid answer decide (`translation/validation.py` on its
structure, `translation/judgement.py` on its figures and its language) on cases exercising each
of their rules, under the version recorded beside them.

When it fails because a verdict changed: bump `NEWS_TRANSLATION_RULES_VERSION` (every refusal
judged under the older rules is then offered again) and record the new verdicts and version.
"""

from collections import Counter
from dataclasses import dataclass
from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_POLICY, NEWS_TRANSLATION_RULES_VERSION
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation import judgement, validation
from src.domains.news.translation.boundaries import NUMBERS
from src.domains.news.translation.evidence import TITLE_BLOCK, source_blocks
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    TranslatedBlock,
    TranslatedUnit,
    TranslationPart,
    TranslationPublication,
)
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

ADMITTED = "admitted"
SOLD = "The company sold 10,000 phones last year, up 1.5% on the year before."
SOLD_FR = (
    "La société a vendu 10 000 téléphones l'an dernier, soit 1,5 % de plus que l'année "
    "précédente."
)
CLOSING = "The company announced on Tuesday that it would close two factories next year."
CLOSING_FR = "L'entreprise a annoncé mardi qu'elle fermerait deux usines l'année prochaine."
PRICES = "Prices rose 1.5% in March."
PRICES_FR_WRONG = "Les prix ont augmenté de 15 % en mars."
VISITORS = "来場者は3万人を超えました。"
QUOTED = (
    "Die Kommission wird ihre endgültigen Empfehlungen noch vor dem Ende des Jahres "
    "veröffentlichen."
)


@dataclass(frozen=True, slots=True)
class Case:
    """Source words, the language asked for, and what a model answered for each of them.

    One pair is a title, judged as a title is; several are the blocks of a whole article.
    An absent answer is a span the model did not return.
    """

    language: str
    blocks: tuple[tuple[str, str | None], ...]
    declared: str | None = None


def _title(source: str, language: str, answer: str | None, declared: str | None = None) -> Case:
    return Case(language, ((source, answer),), declared)


CASES: dict[str, Case] = {
    "figures-written-as-the-target-writes-them": _title(SOLD, "fr", SOLD_FR),
    "figures-grouped-the-german-way": _title(
        SOLD,
        "de",
        "Das Unternehmen verkaufte im vergangenen Jahr 10.000 Telefone, 1,5 % mehr als im Jahr "
        "davor.",
    ),
    "a-date-written-day-first": _title(
        "The vote is set for 12/04/2026 in the capital.",
        "fr",
        "Le vote est prévu le 04/12/2026 dans la capitale.",
    ),
    "a-figure-whose-value-changed": _title(PRICES, "fr", PRICES_FR_WRONG),
    "a-figure-that-vanished": _title(
        "The city will plant 10,000 trees this winter.",
        "fr",
        "La ville plantera des milliers d'arbres cet hiver.",
    ),
    "a-figure-the-source-spelled-out": _title(
        "One minister resigned on Monday.", "fr", "1 ministre a démissionné lundi."
    ),
    "a-small-number-the-answer-spelled-out": _title(
        "The team met 3 times in 2026.", "fr", "L'équipe s'est réunie trois fois en 2026."
    ),
    "a-month-the-answer-spelled-out": _title(
        "会議は2026年11月29日に開かれます。", "fr", "La réunion se tiendra le 29 novembre 2026."
    ),
    "a-figure-counted-in-myriads": _title(VISITORS, "fr", "Plus de 30 000 visiteurs sont venus."),
    "a-myriad-read-as-a-thousand": _title(VISITORS, "fr", "Plus de 3 000 visiteurs sont venus."),
    "a-billion-read-as-a-million": _title(
        "A $7 billion deal was signed.", "fr", "Un contrat de 7 millions de dollars a été signé."
    ),
    "a-small-count-of-millions-spelled-out": _title(
        "Nearly 1 million people came.", "fr", "Près d'un million de personnes sont venues."
    ),
    "an-afternoon-hour-on-the-other-clock": _title(
        "The session opens at 9 p.m. on Friday.", "fr", "La séance ouvre à 21 h vendredi."
    ),
    "a-precise-figure-the-source-never-wrote": _title(
        "The strike lasted forty-eight hours.", "fr", "La grève a duré 48 heures."
    ),
    "an-empty-answer": _title(CLOSING, "fr", "   "),
    "an-answer-declared-in-another-language": _title(
        CLOSING, "fr", "Das Unternehmen kündigte an, zwei Fabriken zu schließen.", declared="de"
    ),
    "a-missing-span": _title(CLOSING, "fr", None),
    "an-answer-left-in-the-source-language": _title(CLOSING, "fr", CLOSING),
    "a-faithful-answer": _title(CLOSING, "fr", CLOSING_FR),
    "an-article-with-a-figure-in-doubt": Case(
        "fr", ((CLOSING, CLOSING_FR), (PRICES, PRICES_FR_WRONG))
    ),
    "an-article-quoting-another-language": Case(
        "fr", ((CLOSING, CLOSING_FR), (SOLD, SOLD_FR), (QUOTED, QUOTED))
    ),
    "an-article-left-untranslated": Case("fr", ((CLOSING, CLOSING), (SOLD, SOLD))),
}

#: What the rules decided under `RECORDED_UNDER`, case by case: a refusal by its code, words
#: shown with marks by their kinds.
RECORDED_UNDER = 2
RECORDED: dict[str, str] = {
    "figures-written-as-the-target-writes-them": ADMITTED,
    "figures-grouped-the-german-way": ADMITTED,
    "a-date-written-day-first": ADMITTED,
    "a-figure-whose-value-changed": "marked:figures",
    "a-figure-that-vanished": "marked:figures",
    "a-figure-the-source-spelled-out": ADMITTED,
    "a-small-number-the-answer-spelled-out": ADMITTED,
    "a-month-the-answer-spelled-out": ADMITTED,
    "a-figure-counted-in-myriads": ADMITTED,
    "a-myriad-read-as-a-thousand": "marked:figures",
    "a-billion-read-as-a-million": "marked:figures",
    "a-small-count-of-millions-spelled-out": ADMITTED,
    "an-afternoon-hour-on-the-other-clock": ADMITTED,
    "a-precise-figure-the-source-never-wrote": "marked:figures",
    "an-empty-answer": "news_translation_empty",
    "an-answer-declared-in-another-language": "news_translation_coverage",
    "a-missing-span": "news_translation_coverage",
    "an-answer-left-in-the-source-language": "news_translation_language",
    "a-faithful-answer": ADMITTED,
    "an-article-with-a-figure-in-doubt": "marked:figures",
    "an-article-quoting-another-language": "marked:language",
    "an-article-left-untranslated": "news_translation_language",
}


def _publication(case: Case) -> TranslationPublication:
    whole = len(case.blocks) > 1
    source = NewsStoredContent(
        title=None if whole else case.blocks[0][0],
        summary="",
        blocks=tuple(
            NewsBlock(str(rank), "paragraph", text)
            for rank, (text, _) in enumerate(case.blocks)
            if whole
        ),
        url=None,
        source_language=None,
        content_kind=NewsContentKind.FULL,
        published_at=None,
        modified_at=None,
        published_raw=None,
        modified_raw=None,
    )
    return TranslationPublication(
        ref=NewsContentRef(saved_id=uuid4()),
        language=case.language,
        part=TranslationPart.BODY if whole else TranslationPart.METADATA,
        policy=NEWS_TRANSLATION_POLICY,
        source=source,
    )


async def _verdict(case: Case) -> str:
    publication = _publication(case)
    config = get_llm_config_for_agent(settings, "news_translation")
    plan = plan_translation(
        source_blocks(publication.source, publication.part),
        language=case.language,
        config=config,
        context_tokens=config.max_tokens + 16_000,
    )
    answers = {
        (TITLE_BLOCK if len(case.blocks) == 1 else str(rank)): answer
        for rank, (_, answer) in enumerate(case.blocks)
    }
    pairs = []
    try:
        for unit in plan.units:
            spec = unit.translation
            assert spec is not None
            answer = TranslatedUnit(
                language=case.declared or case.language,
                blocks=[
                    TranslatedBlock(id=span.id, text=text)
                    for span in spec.spans
                    if (text := answers[span.block_id]) is not None
                ],
            )
            await validation.validate_unit(spec, answer)
            pairs.append((spec, answer))
    except validation.NewsTranslationRefused as refusal:
        return refusal.code
    judged = await judgement.judge_translation(publication, pairs)
    if judged.refusal is not None:
        return judged.refusal
    kinds = sorted({mark.kind for mark in judged.marks})
    return "marked:" + "+".join(kinds) if kinds else ADMITTED


async def _verdicts() -> dict[str, str]:
    return {name: await _verdict(case) for name, case in CASES.items()}


async def test_the_rules_version_follows_what_the_rules_decide() -> None:
    verdicts = await _verdicts()
    changed = sorted(name for name in CASES if verdicts[name] != RECORDED[name])
    assert (NEWS_TRANSLATION_RULES_VERSION, changed) == (RECORDED_UNDER, []), (
        f"translation/validation.py and translation/judgement.py decide differently on "
        f"{changed} than rules version {RECORDED_UNDER} recorded: bump "
        "NEWS_TRANSLATION_RULES_VERSION (refusals judged under the older rules are offered "
        "again) and record the new verdicts and version here."
    )


async def test_the_correction_of_2026_12_05_would_have_moved_the_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The guard sees the change that was missed: v6.1.0 compared figures by their spelling."""

    def spelled_differently(source: str, translation: str) -> bool:
        return Counter(NUMBERS.findall(source)) != Counter(NUMBERS.findall(translation))

    monkeypatch.setattr(judgement, "figure_in_doubt", spelled_differently)
    verdicts = await _verdicts()
    assert verdicts["figures-written-as-the-target-writes-them"] == "marked:figures"
    assert verdicts != RECORDED
