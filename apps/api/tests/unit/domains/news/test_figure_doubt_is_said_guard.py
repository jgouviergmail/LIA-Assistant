"""No module holds an article's words without saying what it does with a figure in doubt.

A title whose figure its translation could not vouch for is published with that doubt
(ADR-402 (t)). The one way left to mislead is a surface that takes the words and drops the
doubt, and found one surface at a time, the next one forgets again. So the family is the whole
set of modules that hold an article's words, read from what each one NAMES, and every one of
them declares here that it tells the doubt, or why no reader meets these words through it.
"""

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[4] / "src"

#: What gives an article's words: the readers, the shapes they answer in, the evidence of the
#: reading help. Naming one is how a module comes to hold them.
_WORDS = frozenset(
    {
        "read_news_page",
        "read_news_preview",
        "read_news_article",
        "read_news_overview",
        "fetch_news_matches",
        "read_translation",
        "NewsItem",
        "NewsPage",
        "NewsArticleView",
        "NewsArticleItem",
        "NewsLocaleView",
        "NewsEvidence",
        "NewsEvidenceArticle",
        "NewsAssistSnapshot",
        # The home's payload holds a page: under its own name, and under the briefing's.
        "NewsOverview",
        "NewsData",
    }
)
#: The stored words themselves: other domains have a ``preview_text`` of their own.
_COLUMNS = frozenset({"title_text", "preview_text", "view_encrypted"})
_TRANSLATIONS = "NewsTranslation"
#: The feed's window, whose reader shares its name with the calendar's.
_WINDOW = ("src.domains.news.window", "read_window")
#: What says a figure is in doubt: the parts the lists name, or the marks of the blocks.
_DOUBT = frozenset({"figures_to_check", "marks", "figure_marks", "listed_doubts", "listed_words"})

#: They tell it: to the person, to a model, or to the reader of what they build.
_TELLS = frozenset(
    {
        "domains/agents/news/projection.py",
        "domains/agents/news/reading.py",
        "domains/feed/sources/news.py",
        "domains/heartbeat/news_context.py",
        "domains/news/ai/evidence.py",
        "domains/news/ai/feed.py",
        "domains/news/ai/schemas.py",
        "domains/news/discussion_source.py",
        "domains/news/factcheck/prompts.py",
        "domains/news/projection.py",
        "domains/news/read_schemas.py",
        "domains/news/selection.py",
        "domains/news/translation/evidence.py",
        "domains/news/translation/publication.py",
        "domains/news/translation/saved_copy.py",
        "infrastructure/scheduler/condition_evaluators.py",
    }
)
#: They hold the words and say nothing of the doubt: why nothing is lost there.
_SILENT = {
    "domains/agents/news/catalogue_manifests.py": "publishes the item's shape, which projection.py fills",
    "domains/agents/news/snapshots.py": "checks that stored references are still owned, shows no word",
    "domains/briefing/news_card.py": "hands the page on whole, each item with its own doubts",
    "domains/briefing/schemas.py": "names the page among the home's payloads, opens none of it",
    "domains/briefing/service.py": "caches the page whole and answers it whole to the home",
    "domains/news/ai/door.py": "freezes the evidence it was given, its marks inside it",
    "domains/news/ai/eligibility.py": "asks whether a scheduled act may still run, reads no word",
    "domains/news/ai/planning.py": "sends the evidence whole to the model, its marks inside it",
    "domains/news/ai/requests.py": "answers the evidence whole to the page, its marks inside it",
    "domains/news/ai/subjects.py": "matches a subject's terms against the words, shows none",
    "domains/news/ai/validation.py": "holds each quotation to its block, word for word",
    "domains/news/ai/web_context.py": "searches the public web with the title, states nothing of it",
    "domains/news/article_service.py": "gives each prepared view whole, its marks inside it",
    "domains/news/job_state.py": "seals the evidence in the paid job's plan, unread",
    "domains/news/overview.py": "hands the home its page whole, each item with its doubts",
    "domains/news/queries.py": "builds its page from the items of projection.py",
    "domains/news/read_router.py": "answers the page and the article whole, doubts and marks inside",
    "domains/news/translation/service.py": "opens the stored views whole, their marks inside them",
    "domains/news/window.py": "narrows the page to a window and hands it on whole",
    "domains/radio/personal.py": "counts what is unread, an article never enters its pack",
    "infrastructure/scheduler/news_model.py": "runs the call its plan froze, writes no word of its own",
}


def _named(tree: ast.AST) -> set[str]:
    """Every identifier a module names: used, imported, passed or declared; never a mention."""
    found: set[str] = set()
    for node in ast.walk(tree):
        match node:
            case ast.Name(id=name) | ast.Attribute(attr=name) | ast.alias(name=name):
                found.add(name)
            case ast.keyword(arg=str(name)) | ast.AnnAssign(target=ast.Name(id=name)):
                found.add(name)
    return found


def _holds(tree: ast.AST) -> bool:
    """Whether a module comes to hold an article's words."""
    named = _named(tree)
    window, reader = _WINDOW
    return bool(
        _WORDS & named
        or (_TRANSLATIONS in named and _COLUMNS & named)
        or any(
            isinstance(node, ast.ImportFrom)
            and node.module == window
            and any(alias.name == reader for alias in node.names)
            for node in ast.walk(tree)
        )
    )


def _parsed(relative: str) -> ast.AST:
    return ast.parse((_SRC / relative).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def holders() -> frozenset[str]:
    """Every module of the application that holds an article's words."""
    needles = (*_WORDS, *_COLUMNS, _WINDOW[1])
    found: set[str] = set()
    for path in _SRC.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if any(needle in source for needle in needles) and _holds(ast.parse(source)):
            found.add(path.relative_to(_SRC).as_posix())
    return frozenset(found)


def test_every_module_holding_an_article_s_words_declares_what_it_does_of_a_doubt(
    holders: frozenset[str],
) -> None:
    undeclared = sorted(holders - _TELLS - _SILENT.keys())
    assert not undeclared, (
        f"modules holding a News article's words with nothing said of a figure in doubt: "
        f"{undeclared} — read `figures_to_check` (a list) or `figure_marks` (an article) and say "
        "it where the words are shown, or declare why no reader meets them there"
    )


def test_no_declaration_outlives_what_it_declares(holders: frozenset[str]) -> None:
    assert not (_TELLS & _SILENT.keys())
    assert not sorted((_TELLS | _SILENT.keys()) - holders)


def test_a_declaration_is_what_the_module_does() -> None:
    dropped = sorted(module for module in _TELLS if not _DOUBT & _named(_parsed(module)))
    told = sorted(module for module in _SILENT if _DOUBT & _named(_parsed(module)))

    assert not dropped, f"declared to tell the doubt, and never reads it: {dropped}"
    assert not told, f"declared silent, and reads it: {told}"
    assert all(len(reason.split()) >= 5 for reason in _SILENT.values())


@pytest.mark.parametrize(
    "source",
    [
        "from src.domains.news.queries import read_news_page\n",
        "from src.domains.news import queries\nPAGE = queries.read_news_page\n",
        "from src.domains.news.window import read_window\n",
        "from src.domains.news.overview import NewsOverview\n",
        "from src.domains.briefing.schemas import NewsData\n",
        "async def told(item: NewsItem) -> str:\n    return item.title\n",
        "QUERY = select(NewsTranslation.title_text)\n",
    ],
)
def test_a_module_that_takes_the_words_is_seen_whichever_way_it_does(source: str) -> None:
    """A guard that runs for no failing case guards nothing."""
    tree = ast.parse(source)

    assert _holds(tree)
    assert not _DOUBT & _named(tree)


@pytest.mark.parametrize(
    "source",
    [
        '"""This module reads read_news_page and never names figures_to_check."""\n',
        "from src.domains.workbench.calendar_service import read_window\n",
        "class Voice:\n    preview_text: str\n",
    ],
)
def test_a_mention_or_a_homonym_is_not_a_holding(source: str) -> None:
    assert not _holds(ast.parse(source))
