"""Native News card: literal localized preview and a revision-bound application link."""

from typing import Literal

from src.core.constants import NEWS_METADATA_PREVIEW_CHARS
from src.core.i18n import normalize_language
from src.core.i18n_news import news_label
from src.domains.agents.display.components.base import (
    BaseComponent,
    RenderContext,
    escape_html,
    format_date,
    render_card_top,
    render_chip,
    safe_url,
    wrap_with_response,
)
from src.domains.agents.display.components.card_content import render_folded_text
from src.domains.agents.display.icons import Icons
from src.domains.agents.display.values import scalar_text
from src.domains.agents.news.references import reader_path


class NewsArticleCard(BaseComponent):
    """No arbitrary payload URL or image is ever made active by this renderer."""

    def render(
        self,
        data: dict[str, object],
        ctx: RenderContext,
        is_first_item: bool = True,
        is_last_item: bool = True,
    ) -> str:
        raw = data.get("payload", data)
        item = raw if isinstance(raw, dict) else {}
        current = scalar_text(item.get("language")) == normalize_language(ctx.language)
        ready = current and item.get("translation") == "ready"
        title = scalar_text(item.get("title")) if ready else ""
        label = title or news_label("article", ctx.language)
        try:
            target = safe_url(reader_path(scalar_text(item.get("id")), ctx.language))
        except ValueError:
            target = ""
        title_html = (
            f'<a class="lia-card-top__title" href="{target}">{escape_html(label)}</a>'
            if target
            else f'<span class="lia-card-top__title">{escape_html(label)}</span>'
        )
        # A feed's excerpt carries no mark (ADR-402 amendment (i)): nearly every article is one.
        badges = render_chip(scalar_text(item.get("source_label")), "blue")
        if ready and item.get("figures_to_check"):
            badges += render_chip(
                news_label("figures_to_check", ctx.language), "amber", Icons.WARNING
            )
        date = scalar_text(item.get("published_at"))
        top = render_card_top(
            "newspaper",
            "blue",
            title_html,
            badges_html=badges,
            subtitle_html=(
                escape_html(format_date(date, ctx.language, ctx.timezone)) if date else ""
            ),
        )
        if ready:
            body = render_folded_text(
                item.get("preview"), ctx, preview_chars=NEWS_METADATA_PREVIEW_CHARS
            )
        else:
            status: Literal["pending", "unavailable"] = (
                "pending" if current and item.get("translation") == "pending" else "unavailable"
            )
            body = f'<p class="lia-card-text">{escape_html(news_label(status, ctx.language))}</p>'
        card = f'<div class="lia-card lia-news {self._nested_class(ctx)}">{top}{body}</div>'
        return wrap_with_response(
            card_html=card,
            domain="news_articles",
            with_top_separator=is_first_item,
            with_bottom_separator=is_last_item,
        )
