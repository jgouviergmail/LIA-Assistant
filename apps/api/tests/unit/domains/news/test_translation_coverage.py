"""Independent source-character and multilingual answer oracles for the paid boundary."""

from uuid import uuid4

import pytest

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_POLICY
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.contracts import NewsContentKind
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation.coverage import validate_plan_coverage
from src.domains.news.translation.evidence import source_blocks
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.schemas import (
    NewsContentRef,
    TranslatedBlock,
    TranslatedUnit,
    TranslationPart,
    TranslationPublication,
)
from src.domains.news.translation.validation import validate_unit
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit

# The translation slot as this tree resolves it; each plan leaves the same input room beside
# the slot's own output budget, whatever that budget is.
_SLOT = get_llm_config_for_agent(settings, "news_translation")


@pytest.mark.parametrize(
    "damage", ["missing", "repeat", "changed", "offset", "kind", "language", "extra"]
)
def test_admission_rejects_a_plan_that_does_not_cover_its_evidence(damage: str) -> None:
    source = NewsStoredContent(
        title="A report",
        summary="The budget is 125 euros.",
        blocks=(NewsBlock("body", "paragraph", "The source remains complete."),),
        url=None,
        source_language="en",
        content_kind=NewsContentKind.FULL,
        published_at=None,
        modified_at=None,
        published_raw=None,
        modified_raw=None,
    )
    plan = plan_translation(
        source_blocks(source, TranslationPart.BODY),
        language="fr",
        config=_SLOT,
        context_tokens=_SLOT.max_tokens + 16_000,
    )
    publication = TranslationPublication(
        ref=NewsContentRef(saved_id=uuid4()),
        language="fr",
        part=TranslationPart.BODY,
        policy=NEWS_TRANSLATION_POLICY,
        source=source,
    )
    plan = plan.model_copy(update={"publication": publication})
    validate_plan_coverage(plan)
    unit = plan.units[0]
    assert unit.translation is not None
    spans = list(unit.translation.spans)
    if damage == "missing":
        spans.pop()
    elif damage == "repeat":
        spans.append(spans[0])
    elif damage == "extra":
        spans.append(spans[0].model_copy(update={"id": "extra", "block_id": "invented"}))
    elif damage != "language":
        field, value = {
            "changed": ("text", "Different facts"),
            "offset": ("offset", 1),
            "kind": ("kind", "quote"),
        }[damage]
        spans[0] = spans[0].model_copy(update={field: value})
    spec = unit.translation.model_copy(
        update={"spans": tuple(spans), "language": "de" if damage == "language" else "fr"}
    )
    invalid = plan.model_copy(
        update={"units": (unit.model_copy(update={"translation": spec}), *plan.units[1:])}
    )
    with pytest.raises(ValueError):
        validate_plan_coverage(invalid)


@pytest.mark.parametrize(
    "language,translation",
    [
        (
            "en",
            "The municipality invests 125 euros in public transport. The project will be completed next year.",
        ),
        (
            "fr",
            "La municipalité investit 125 euros dans les transports publics. Le projet sera terminé l'année prochaine.",
        ),
        (
            "de",
            "Die Gemeinde investiert 125 Euro in den öffentlichen Verkehr. Das Projekt wird nächstes Jahr abgeschlossen.",
        ),
        (
            "es",
            "El municipio invierte 125 euros en el transporte público. El proyecto terminará el próximo año.",
        ),
        (
            "it",
            "Il comune investe 125 euro nel trasporto pubblico. Il progetto sarà completato il prossimo anno.",
        ),
        ("zh-CN", "市政府向公共交通投资125欧元。该项目将于明年完成。"),
    ],
)
async def test_all_application_languages_accept_complete_structurally_faithful_answers(
    language: str, translation: str
) -> None:
    plan = plan_translation(
        (
            NewsBlock(
                "source",
                "paragraph",
                "自治体は公共交通に125ユーロを投資します。この事業は来年完了します。",
            ),
        ),
        language=language,
        config=_SLOT,
        context_tokens=_SLOT.max_tokens + 16_000,
    )
    spec = plan.units[0].translation
    assert spec is not None
    result = TranslatedUnit(
        language=language, blocks=[TranslatedBlock(id=spec.spans[0].id, text=translation)]
    )
    assert await validate_unit(spec, result) == result.model_dump_json()
