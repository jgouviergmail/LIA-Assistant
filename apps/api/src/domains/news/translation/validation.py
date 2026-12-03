"""Structural and linguistic refusal checks, never a claim of semantic equivalence."""

from collections import Counter

from src.core.i18n_types import canonical_language
from src.domains.news.translation.boundaries import NUMBERS
from src.domains.news.translation.schemas import TranslatedUnit, TranslationUnitSpec
from src.infrastructure.web_content.language import identify_language


async def validate_unit(spec: TranslationUnitSpec, result: TranslatedUnit) -> str:
    """Require exact coverage and numeric evidence, rejecting a detected wrong language.

    Short names and titles can have insufficient evidence for the offline classifier.
    They still pass through the translation model; its declared target alone never
    overrides positive contrary language evidence. Semantic fidelity needs corpus review.
    """
    if result.language != spec.language or [row.id for row in result.blocks] != [
        span.id for span in spec.spans
    ]:
        raise ValueError("news_translation_coverage")
    for source, output in zip(spec.spans, result.blocks, strict=True):
        if not output.text.strip():
            raise ValueError("news_translation_empty")
        if Counter(NUMBERS.findall(source.text)) != Counter(NUMBERS.findall(output.text)):
            raise ValueError("news_translation_numbers")
        evidence = await identify_language(output.text)
        if evidence.language is not None and canonical_language(evidence.language) != spec.language:
            raise ValueError("news_translation_language")
    return result.model_dump_json()
