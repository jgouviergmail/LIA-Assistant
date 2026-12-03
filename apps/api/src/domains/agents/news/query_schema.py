"""Semantic maintenance metadata on the native query, with no second validation contract."""

from typing import ClassVar

from pydantic import Field, GetJsonSchemaHandler, JsonValue
from pydantic_core import CoreSchema

from src.core.constants import NEWS_PAGE_SIZE, NEWS_TOOL_PAGE_SIZE_MAX
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    FREE_QUERY,
    PAGE_CURSOR,
    RESULT_BOUND,
)
from src.domains.news.read_schemas import NewsQuery


class NewsToolQuery(NewsQuery):
    """The UI query's fields, validators and bounds, annotated at the assistant boundary.

    One bound is the assistant's own: a person chooses how long a page they read, a tool
    call brings a page into a turn, so its ceiling stays `NEWS_TOOL_PAGE_SIZE_MAX`.
    """

    limit: int = Field(
        default=NEWS_PAGE_SIZE,
        ge=1,
        le=NEWS_TOOL_PAGE_SIZE_MAX,
        description="Page row ceiling; totals cover the whole local selection.",
    )

    _dispositions: ClassVar[dict[str, SemanticDisposition]] = {
        "surface": BEHAVIOUR_SWITCH,
        "topics_only": BEHAVIOUR_SWITCH,
        "source_ids": BEHAVIOUR_SWITCH,
        "topic_ids": BEHAVIOUR_SWITCH,
        "categories": BEHAVIOUR_SWITCH,
        "my_categories": BEHAVIOUR_SWITCH,
        "set_aside": BEHAVIOUR_SWITCH,
        "search": FREE_QUERY,
        "read": BEHAVIOUR_SWITCH,
        "hidden": BEHAVIOUR_SWITCH,
        "translation": BEHAVIOUR_SWITCH,
        "content_kind": BEHAVIOUR_SWITCH,
        "source_language": BEHAVIOUR_SWITCH,
        "since": BEHAVIOUR_SWITCH,
        "until": BEHAVIOUR_SWITCH,
        "order": BEHAVIOUR_SWITCH,
        "limit": RESULT_BOUND,
        "cursor": PAGE_CURSOR,
    }

    @classmethod
    def __get_pydantic_json_schema__(
        cls, schema: CoreSchema, handler: GetJsonSchemaHandler
    ) -> dict[str, JsonValue]:
        """Refuse a new unclassified selector; never change what the native query accepts."""
        result = handler.resolve_ref_schema(handler(schema))
        properties = result["properties"]
        if set(properties) != set(cls._dispositions):
            raise ValueError("news_query_semantic_completeness")
        for name, disposition in cls._dispositions.items():
            annotation = {"category": disposition.category, "reason": disposition.reason}
            properties[name]["x-semantic-disposition"] = annotation
            if name in {"source_ids", "topic_ids", "categories"}:
                properties[name]["items"]["x-semantic-disposition"] = annotation
        return {**result}
