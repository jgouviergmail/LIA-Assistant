"""The conditions a decision provider judges of one article, assembled from versioned files.

Thirteen conditions say what an article is about, one says whether it is advertising or
sponsored content. The conditions and the rules they are judged under are prose a model
reads: they live in two lines files, and this module only assembles them and checks, when
imported, that the file and the vocabulary agree. The words AND their order are the ones
qualified (`tests/fixtures/news_categories/qualified_questions.json`).
"""

from typing import Final

from pydantic import JsonValue

from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.news.categories import JUDGED_CATEGORIES
from src.infrastructure.llm.typesafe_client import NoulCriteria, NoulQuestion

#: The condition that is no category: advertising or sponsored content.
COMMERCIAL_CONDITION: Final = "commercial"
CONDITIONS_PROMPT: Final = "jev_news_conditions"
RULES_PROMPT: Final = "jev_news_condition_rules"


def _read_questions() -> dict[str, NoulQuestion]:
    """One question per condition, from the two versioned files.

    Returns:
        Condition key to the question the decision provider is asked, in the order of the
        conditions file.

    Raises:
        RuntimeError: The conditions file and the vocabulary disagree: a category would
            never be judged, or a condition would be read by nobody.
    """
    rules = [rule for _, rule in parse_prompt_sections(read_prompt_file(RULES_PROMPT), 2)]
    lines = parse_prompt_sections(read_prompt_file(CONDITIONS_PROMPT), 4)
    expected = {category.value for category in JUDGED_CATEGORIES} | {COMMERCIAL_CONDITION}
    declared = [key for key, _, _, _ in lines]
    if set(declared) != expected or len(declared) != len(expected):
        raise RuntimeError(f"news_conditions_incomplete:{sorted(expected ^ set(declared))}")
    return {
        key: NoulQuestion(
            instructions={"question": condition, "rules": list(rules)},
            criteria=NoulCriteria(true=holds, false=fails),
        )
        for key, condition, holds, fails in lines
    }


#: What a decision provider is asked of one article.
NEWS_CONDITIONS: Final[dict[str, NoulQuestion]] = _read_questions()


def article_state(title: str, lead: str, language: str) -> JsonValue:
    """The one article a request judges, as the conditions name it (`article`).

    Args:
        title: The title the reader is shown.
        lead: The lead the reader is shown; may be empty.
        language: The language those words are written in.

    Returns:
        The state of one decision request: one article, so that one article's failure never
        voids another's answer.
    """
    return {"article": {"title": title, "lead": lead, "language": language}}
