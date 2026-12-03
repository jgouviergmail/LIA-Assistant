"""Account-owned passive News readers; all execution modes use the native tool gate."""

from typing import Annotated

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import Field

from src.core.i18n import normalize_language
from src.domains.agents.constants import AGENT_NEWS_ARTICLE, CONTEXT_DOMAIN_NEWS_ARTICLES
from src.domains.agents.context.runtime_context import LiaRuntimeContext, tool_runtime_context
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.news.catalogue_manifests import GET_DESCRIPTION, SEARCH_DESCRIPTION
from src.domains.agents.news.query_schema import NewsToolQuery
from src.domains.agents.news.reading import read_article, search_articles
from src.domains.agents.news.references import NEWS_REFERENCE_PATTERN
from src.domains.agents.registry.value_dispositions import READ_PART, UI_REQUEST
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import parse_user_id, validate_runtime_config
from src.domains.news.translation.schemas import NewsReadContext

_RuntimeArg = Annotated[ToolRuntime[LiaRuntimeContext, object], InjectedToolArg]


def _context(
    runtime: ToolRuntime[LiaRuntimeContext, object], tool: str
) -> NewsReadContext | UnifiedToolOutput:
    """Use authenticated native runtime identity, never an argument supplied by the model."""
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    return NewsReadContext(
        parse_user_id(config.user_id),
        normalize_language(tool_runtime_context(runtime).language),
    )


@connector_tool(
    name="search_news",
    agent_name=AGENT_NEWS_ARTICLE,
    context_domain=CONTEXT_DOMAIN_NEWS_ARTICLES,
    context_save_mode=ContextSaveMode.LIST,
    description=SEARCH_DESCRIPTION,
)
async def search_news_tool(
    request: Annotated[NewsToolQuery, UI_REQUEST], runtime: _RuntimeArg
) -> UnifiedToolOutput:
    """Search the current owned feed or retained copies using native News selectors."""
    context = _context(runtime, "search_news_tool")
    if isinstance(context, UnifiedToolOutput):
        return context
    return await search_articles(context, request)


@connector_tool(
    name="get_news_article",
    agent_name=AGENT_NEWS_ARTICLE,
    context_domain=CONTEXT_DOMAIN_NEWS_ARTICLES,
    context_save_mode=ContextSaveMode.CURRENT,
    description=GET_DESCRIPTION,
)
async def get_news_article_tool(
    reference: Annotated[str, Field(pattern=f"^{NEWS_REFERENCE_PATTERN}$")],
    runtime: _RuntimeArg,
    offset: Annotated[int, Field(ge=0), READ_PART] = 0,
) -> UnifiedToolOutput:
    """Read an immutable prepared article in explicit character windows, without new work."""
    context = _context(runtime, "get_news_article_tool")
    if isinstance(context, UnifiedToolOutput):
        return context
    return await read_article(context, reference, offset)
