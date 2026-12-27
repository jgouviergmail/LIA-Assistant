"""Structural refusal of one unit's answer; what its words say is judged in `judgement.py`."""

from src.domains.news.translation.schemas import TranslatedUnit, TranslationUnitSpec


class NewsTranslationRefused(ValueError):
    """A paid translation a rule refused.

    Attributes:
        code: Which rule, from a bounded vocabulary (this module's and `judgement.py`'s): a
            fact a log may carry, never a word of the source or of the answer (ADR-317).
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def validate_unit(spec: TranslationUnitSpec, result: TranslatedUnit) -> str:
    """Require exact coverage: every span once, in order, none left empty.

    An answer that fails here cannot be laid over its source, so nothing of it is kept and
    the units after it are not sent. Its figures and its language are judged once the whole
    answer is known, block by block (`judgement.judge_translation`): one block in doubt no
    longer refuses an article.

    Args:
        spec: The unit's source spans and the language asked for.
        result: What the model answered.

    Returns:
        The answer, serialized as it is stored.

    Raises:
        NewsTranslationRefused: The answer declares another language, misses, repeats or
            invents a span, or leaves one empty.
    """
    if result.language != spec.language or [row.id for row in result.blocks] != [
        span.id for span in spec.spans
    ]:
        raise NewsTranslationRefused("news_translation_coverage")
    if any(not output.text.strip() for output in result.blocks):
        raise NewsTranslationRefused("news_translation_empty")
    return result.model_dump_json()
