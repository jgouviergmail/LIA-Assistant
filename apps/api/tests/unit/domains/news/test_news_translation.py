"""Whole-evidence translation plans and hostile model answers, without a paid provider."""

import json

import pytest

from src.core.config import settings
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.news.translation.boundaries import complete_boundary
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.schemas import TranslatedBlock, TranslatedUnit
from src.domains.news.translation.validation import validate_unit
from src.infrastructure.web_content.html import NewsBlock

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("text, ceiling", [("12345.6789", 7), ("-12345", 3), ("10/12/2026", 6)])
def test_preview_never_turns_a_cut_number_into_another_number(text: str, ceiling: int) -> None:
    assert complete_boundary(text, ceiling) == 0


def test_large_multilingual_block_is_partitioned_without_losing_one_character() -> None:
    text = ("日本語の記事。 Energia renovável : 12,5 % en 2026.\n" * 180) + "fin"
    block = NewsBlock("source", "paragraph", text)
    config = get_llm_config_for_agent(settings, "news_translation")
    # Little input room beside the slot's own output budget, whatever that budget is.
    window = config.max_tokens + 4_904
    plan = plan_translation((block,), language="fr", config=config, context_tokens=window)
    assert len(plan.units) > 1
    spans = [span for unit in plan.units if unit.translation for span in unit.translation.spans]
    assert "".join(span.text for span in spans) == text
    assert len({span.id for span in spans}) == len(spans)
    assert all(unit.input_tokens + config.max_tokens <= window for unit in plan.units)
    assert plan.model_validate_json(plan.model_dump_json()) == plan


def test_inadequate_slot_refuses_the_whole_plan() -> None:
    config = get_llm_config_for_agent(settings, "news_translation")
    with pytest.raises(ValueError, match="news_translation_window"):
        plan_translation(
            (NewsBlock("x", "paragraph", "source words"),),
            language="de",
            config=config,
            context_tokens=config.max_tokens,
        )


@pytest.mark.parametrize("corruption", ["missing", "duplicate", "extra", "language", "empty"])
async def test_bad_output_never_becomes_a_partial_translation(corruption: str) -> None:
    """An answer that cannot be laid over its source is refused whole, before anything is kept.

    A figure in doubt is no such answer: it is judged once the whole answer is known
    (`test_translation_judgement.py`).
    """
    config = get_llm_config_for_agent(settings, "news_translation")
    unit = plan_translation(
        (NewsBlock("x", "paragraph", "The budget is 125 euros in 2026."),),
        language="fr",
        config=config,
        context_tokens=config.max_tokens + 16_000,
    ).units[0]
    spec = unit.translation
    assert spec is not None
    blocks = [TranslatedBlock(id=spec.spans[0].id, text="Le budget est de 125 euros en 2026.")]
    language = "fr"
    if corruption == "missing":
        blocks = []
    elif corruption == "duplicate":
        blocks *= 2
    elif corruption == "extra":
        blocks.append(TranslatedBlock(id="invented", text="Texte inventé."))
    elif corruption == "language":
        language = "de"
    else:
        blocks[0] = blocks[0].model_copy(update={"text": " "})
    with pytest.raises(ValueError):
        await validate_unit(spec, TranslatedUnit(language=language, blocks=blocks))


async def test_valid_translation_keeps_numbers_names_and_exact_source_spans() -> None:
    config = get_llm_config_for_agent(settings, "news_translation")
    unit = plan_translation(
        (NewsBlock("x", "paragraph", "The company Acme invests 125 euros in 2026."),),
        language="fr",
        config=config,
        context_tokens=config.max_tokens + 16_000,
    ).units[0]
    spec = unit.translation
    assert spec is not None
    result = await validate_unit(
        spec,
        TranslatedUnit(
            language="fr",
            blocks=[
                TranslatedBlock(
                    id=spec.spans[0].id, text="La société Acme investit 125 euros en 2026."
                )
            ],
        ),
    )
    assert json.loads(result)["blocks"][0]["id"] == spec.spans[0].id
