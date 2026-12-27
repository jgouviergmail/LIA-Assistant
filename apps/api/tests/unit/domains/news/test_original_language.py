"""Original words need no model; uncertainty must never become the default language."""

from uuid import uuid4

import pytest

from src.core.constants import (
    NEWS_LANGUAGE_CORROBORATED_MIN_CONFIDENCE,
    NEWS_LANGUAGE_MIN_LETTERS_DEFAULT,
    NEWS_TRANSLATION_POLICY,
)
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation import language as language_policy
from src.domains.news.translation import service
from src.domains.news.translation.coverage import validate_plan_coverage
from src.domains.news.translation.publication import _assemble
from src.domains.news.translation.schemas import (
    NewsContentRef,
    TranslatedBlock,
    TranslatedUnit,
    TranslationPart,
    TranslationPublication,
)
from src.infrastructure.web_content.html import NewsBlock
from src.infrastructure.web_content.language import LanguageEvidence

pytestmark = pytest.mark.unit

FRENCH = (
    "Les scientifiques présentent les résultats de leurs recherches. "
    "Des observations supplémentaires seront nécessaires pour confirmer cette découverte."
)
ENGLISH = (
    "The researchers presented the results of their scientific observations. "
    "Further studies are needed to confirm this discovery and understand its implications."
)


def publication(*, text: str, declared: str | None, target: str) -> TranslationPublication:
    """Use complete source evidence, including literal punctuation and whitespace."""
    return TranslationPublication(
        ref=NewsContentRef(saved_id=uuid4()),
        language=target,
        part=TranslationPart.BODY,
        policy=NEWS_TRANSLATION_POLICY,
        source=NewsStoredContent(
            title="2026 — 125 €",
            summary="",
            blocks=(NewsBlock("body", "paragraph", text),),
            url=None,
            source_language=declared,
            content_kind=NewsContentKind.FULL,
            published_at=None,
            modified_at=None,
            published_raw=None,
            modified_raw=None,
        ),
    )


@pytest.mark.parametrize("declared", [None, "fr", "fr-FR", "fr_CA", "en-US"])
async def test_original_french_never_resolves_a_model_or_changes_one_character(
    monkeypatch: pytest.MonkeyPatch, declared: str | None
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("original-language content must not resolve a model")

    monkeypatch.setattr(service, "get_llm_config_for_agent", forbidden)
    evidence = publication(text=FRENCH + "\n  125 € — fin.", declared=declared, target="fr")
    plan = await service._build_plan(evidence)
    assert plan.config is None and not plan.units
    validate_plan_coverage(plan)
    view = await _assemble(plan, (), job_id=uuid4())
    assert view.title == evidence.source.title
    assert view.blocks == evidence.source.blocks
    assert view.treatment == "original"
    assert plan.model_validate_json(plan.model_dump_json()) == plan


@pytest.mark.parametrize(
    "target,declared,text",
    [
        ("en", "en-GB", ENGLISH),
        (
            "es",
            "es-MX",
            "Los investigadores presentaron los resultados de sus observaciones científicas. Todavía se necesitan nuevos estudios para confirmar el descubrimiento.",
        ),
        (
            "de",
            "de-AT",
            "Die Wissenschaftler haben die Ergebnisse ihrer Untersuchungen vorgestellt. Weitere Beobachtungen sind erforderlich, um diese Entdeckung zu bestätigen.",
        ),
        (
            "it",
            "it-CH",
            "I ricercatori hanno presentato i risultati delle osservazioni scientifiche. Sono ancora necessari nuovi studi per confermare questa scoperta.",
        ),
        (
            "zh-CN",
            "zh-Hans",
            "研究人员公布了科学观测的结果。为了证实这一发现，还需要进行更多的研究和实验。目前，科学家们仍在仔细分析收集到的数据，并且尚未得出最终结论。",
        ),
    ],
)
async def test_every_supported_language_keeps_originals(
    monkeypatch: pytest.MonkeyPatch, target: str, declared: str, text: str
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("no model for an original-language view")

    monkeypatch.setattr(service, "get_llm_config_for_agent", forbidden)
    plan = await service._build_plan(publication(text=text, declared=declared, target=target))
    view = await _assemble(plan, (), job_id=uuid4())
    assert not plan.units and view.blocks[0].text == text


@pytest.mark.parametrize(
    "declared,text", [("fr-FR", ENGLISH), (None, "Brief report"), ("ja", "速報")]
)
async def test_foreign_or_unresolved_words_still_require_translation(
    declared: str | None, text: str
) -> None:
    plan = await service._build_plan(publication(text=text, declared=declared, target="fr"))
    assert plan.units and plan.config is not None
    assert text in "".join(
        span.text for unit in plan.units if unit.translation for span in unit.translation.spans
    )
    validate_plan_coverage(plan)


async def test_a_mixed_article_sends_only_foreign_blocks_and_keeps_complete_coverage() -> None:
    evidence = publication(text=FRENCH, declared="fr", target="fr")
    evidence = evidence.model_copy(
        update={
            "source": evidence.source.model_copy(
                update={
                    "blocks": (*evidence.source.blocks, NewsBlock("foreign", "quote", ENGLISH)),
                }
            )
        }
    )
    plan = await service._build_plan(evidence)
    sent = "".join(
        span.text for unit in plan.units if unit.translation for span in unit.translation.spans
    )
    assert ENGLISH in sent and FRENCH not in sent
    validate_plan_coverage(plan)
    assert plan.publication is not None
    translated = "Les chercheurs ont présenté leurs résultats. Des études supplémentaires sont nécessaires pour confirmer cette découverte et comprendre ses conséquences."
    assert len(plan.units) == 1 and plan.units[0].translation is not None
    answer = TranslatedUnit(
        language="fr",
        blocks=[
            TranslatedBlock(id=span.id, text=translated) for span in plan.units[0].translation.spans
        ],
    )
    view = await _assemble(plan, (answer.model_dump_json(),), job_id=uuid4())
    assert view.blocks[0] == evidence.source.blocks[0]
    assert view.blocks[1].text == translated and view.treatment == "mixed"
    damaged = plan.model_copy(
        update={
            "publication": plan.publication.model_copy(
                update={
                    "preserved_blocks": (NewsBlock("body", "paragraph", "Invented words"),),
                }
            )
        }
    )
    with pytest.raises(ValueError):
        validate_plan_coverage(damaged)


async def test_a_long_same_language_body_is_examined_whole_and_preserved() -> None:
    text = (FRENCH + "\n") * 180
    plan = await service._build_plan(publication(text=text, declared=None, target="fr"))
    assert not plan.units
    assert (await _assemble(plan, (), job_id=uuid4())).blocks[0].text == text


@pytest.mark.parametrize(
    "candidate,delta,declared,kept",
    [
        ("zh", 0.01, "zh-Hans", True),
        ("zh", -0.01, "zh-Hans", False),
        ("ja", 0.01, "zh-Hans", False),
        ("zh", 0.01, None, False),
    ],
)
async def test_uncertain_evidence_needs_an_agreeing_hint_and_the_corroboration_floor(
    monkeypatch: pytest.MonkeyPatch, candidate: str, delta: float, declared: str | None, kept: bool
) -> None:
    async def identify(
        text: str, *, min_letters: int = NEWS_LANGUAGE_MIN_LETTERS_DEFAULT
    ) -> LanguageEvidence:
        return LanguageEvidence(
            None, NEWS_LANGUAGE_CORROBORATED_MIN_CONFIDENCE + delta, "uncertain", candidate
        )

    monkeypatch.setattr(language_policy, "identify_language", identify)
    block = NewsBlock("source", "paragraph", "Ambiguous source evidence")
    partition = await language_policy.partition_language(
        (block,), language="zh-CN", declared_language=declared
    )
    assert partition.preserved == ((block,) if kept else ())
    assert partition.translate == (() if kept else (block,))


@pytest.mark.parametrize(
    "candidate,confidence,declared,kept",
    [
        # A weak guess of the article's own language follows the article, tag or not.
        ("fr", 0.55, "fr-FR", True),
        ("fr", 0.55, None, True),
        # A weak foreign guess overrules neither the article nor its publisher…
        ("es", 0.40, "fr-FR", True),
        # … but with no publisher's word for it, the title is translated.
        ("es", 0.40, None, False),
        ("es", 0.40, "en-GB", False),
        # A foreign candidate at the corroboration floor is a contradiction.
        ("en", NEWS_LANGUAGE_CORROBORATED_MIN_CONFIDENCE, "fr-FR", False),
    ],
)
async def test_an_uncertain_title_follows_its_positively_identified_article(
    monkeypatch: pytest.MonkeyPatch,
    candidate: str,
    confidence: float,
    declared: str | None,
    kept: bool,
) -> None:
    """Measured on a real French feed (2026-12-02): 105 leads identified, 19 titles uncertain."""

    async def identify(
        text: str, *, min_letters: int = NEWS_LANGUAGE_MIN_LETTERS_DEFAULT
    ) -> LanguageEvidence:
        if text == FRENCH:
            return LanguageEvidence("fr", 0.99, "identified")
        return LanguageEvidence(None, confidence, "uncertain", candidate)

    monkeypatch.setattr(language_policy, "identify_language", identify)
    title = NewsBlock("title", "heading", "A headline made of proper nouns and figures")
    lead = NewsBlock("preview", "paragraph", FRENCH)
    partition = await language_policy.partition_language(
        (title, lead), language="fr", declared_language=declared
    )
    assert partition.preserved == ((title, lead) if kept else (lead,))
    assert partition.translate == (() if kept else (title,))


async def test_an_uncertain_title_never_follows_a_foreign_article(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def identify(
        text: str, *, min_letters: int = NEWS_LANGUAGE_MIN_LETTERS_DEFAULT
    ) -> LanguageEvidence:
        if text == ENGLISH:
            return LanguageEvidence("en", 0.99, "identified")
        return LanguageEvidence(None, 0.55, "uncertain", "fr")

    monkeypatch.setattr(language_policy, "identify_language", identify)
    title = NewsBlock("title", "heading", "A headline whose language is not settled")
    lead = NewsBlock("preview", "paragraph", ENGLISH)
    partition = await language_policy.partition_language(
        (title, lead), language="fr", declared_language="fr-FR"
    )
    assert partition.translate == (title, lead)


async def test_a_publisher_language_tag_never_certifies_unresolved_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unknown(
        text: str, *, min_letters: int = NEWS_LANGUAGE_MIN_LETTERS_DEFAULT
    ) -> LanguageEvidence:
        return LanguageEvidence(None, 0.0, "insufficient_text")

    monkeypatch.setattr(language_policy, "identify_language", unknown)
    block = NewsBlock("source", "heading", "Ambiguous")
    result = await language_policy.partition_language(
        (block,), language="fr", declared_language="fr-FR"
    )
    assert not result.preserved and result.translate == (block,)


async def test_a_foreign_tail_outside_the_first_window_is_never_certified_local() -> None:
    text = (FRENCH + "\n") * 180 + (ENGLISH + "\n") * 180
    block = NewsBlock("source", "paragraph", text)
    result = await language_policy.partition_language(
        (block,), language="fr", declared_language="fr"
    )
    assert not result.preserved and result.translate == (block,)
