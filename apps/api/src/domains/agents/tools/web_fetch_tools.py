"""
Web Fetch Tool for LangGraph.

Fetches and extracts content from web pages, returning clean Markdown.
No OAuth or API key required — fetches public URLs directly with httpx.

Design Decision:
    Uses @tool + decorators instead of @connector_tool because:
    - Web Fetch is a standalone operation (no external OAuth/API key)
    - @connector_tool is designed for Google/external API connectors
    - Simpler pattern: @tool + @track_tool_metrics + @rate_limit

Security (CRITICAL — multi-tenant):
    - SSRF prevention via url_validator.py (private IP/hostname blacklists)
    - Every hop validated BEFORE it is contacted, and requested on the address
      the check saw (ADR-326): redirects are walked here, one validated
      ``pinned_stream`` per hop, never by the client. The former shape (the
      client following redirects, then a check on where it ended up) was
      measured to GET a cloud metadata address and a private host on a
      redirect before refusing, and to hand an internal page back when the
      name resolved differently at connect time (DNS rebinding).
    - Content size limit (500KB): headers (Content-Type/Content-Length) are
      checked before download, but the body is then read IN FULL into memory
      and size-checked after the fact — there is no incremental streaming cap
    - Request timeout (15s)
    - Rate limiting (10 fetches/min per user)
    - HTTPS enforcement (HTTP → HTTPS upgrade, on every hop)
    - Markdown sanitization (strip javascript:/data: URIs)

Architecture:
    fetch_web_page_tool (@tool)
        ├── validate_url()              → SSRF prevention (async DNS), every hop
        ├── web_risk_gate()             → Google Web Risk screening (lot D, fail-open)
        ├── pinned_stream()             → HTTP fetch on the validated address (header checks pre-download)
        ├── read_bounded()              → Body counted WHILE decoded, under WEB_FETCH_MAX_CONTENT_LENGTH
        ├── readability.Document()      → Content extraction (article mode)
        ├── markdownify.markdownify()   → HTML → Markdown
        ├── _sanitize_markdown()        → Strip dangerous URIs
        ├── wrap_external_content()     → Prompt injection prevention (F2)
        └── UnifiedToolOutput           → Structured response
"""

import re
from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import urljoin, urlparse

import httpx
import markdownify
import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg, tool
from pydantic import BaseModel
from readability import Document

from src.core.config import settings
from src.core.constants import (
    WEB_FETCH_ARTICLE_RATIO_THRESHOLD,
    WEB_FETCH_DEFAULT_EXTRACT_MODE,
    WEB_FETCH_MAX_CONTENT_LENGTH,
    WEB_FETCH_MAX_OUTPUT_LENGTH,
    WEB_FETCH_MAX_REDIRECTS,
    WEB_FETCH_MIN_ARTICLE_LENGTH,
    WEB_FETCH_MIN_ARTICLE_WORDS,
    WEB_FETCH_MIN_OUTPUT_LENGTH,
    WEB_FETCH_TRUNCATION_MARKER,
    WEB_FETCH_USER_AGENT,
)
from src.domains.agents.constants import (
    AGENT_WEB_FETCH,
    CONTEXT_DOMAIN_WEB_FETCH,
)
from src.domains.agents.context.registry import ContextTypeDefinition, ContextTypeRegistry
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.data_registry.media import find_media, https_address, media_display
from src.domains.agents.data_registry.models import (
    RegistryItem,
    RegistryItemMeta,
    RegistryItemType,
    generate_registry_id,
)
from src.domains.agents.tools.common import http_status_to_error_code
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.agents.tools.url_screening import web_risk_gate
from src.domains.agents.utils.content_wrapper import wrap_external_content
from src.domains.agents.utils.rate_limiting import rate_limit
from src.domains.agents.web_fetch.url_validator import (
    UrlValidationResult,
    pinned_stream,
    validate_url,
)
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.cache.web_search_cache import WebSearchCache
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.log_facts import url_host
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)
from src.infrastructure.utils.bounded_read import (
    BodyTooLargeError,
    UnsupportedEncodingError,
    read_bounded,
)
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient

logger = structlog.get_logger(__name__)

# ============================================================================
# DATA REGISTRY INTEGRATION
# ============================================================================


class WebFetchItem(BaseModel):
    """Schema for web fetch data in context registry."""

    title: str
    url: str
    content: str = ""
    word_count: int = 0
    language: str | None = None


ContextTypeRegistry.register(
    ContextTypeDefinition(
        domain=CONTEXT_DOMAIN_WEB_FETCH,
        agent_name=AGENT_WEB_FETCH,
        item_schema=WebFetchItem,
        primary_id_field="url",
        display_name_field="title",
        reference_fields=["title", "url"],
        icon="🌐",
    )
)

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

# Regex to strip dangerous URIs from markdown links/images
_DANGEROUS_URI_PATTERN = re.compile(
    r"\[([^\]]*)\]\((javascript:|data:|vbscript:|file:|about:)[^)]*\)", re.IGNORECASE
)
# Regex to extract lang attribute from <html> tag
_HTML_LANG_PATTERN = re.compile(r"<html[^>]+lang=[\"']([^\"']+)[\"']", re.IGNORECASE)
# Regex to strip <script>, <style>, <noscript>, <iframe> blocks and their content.
# markdownify's `strip` param removes tags but leaves their TEXT content (e.g. JS code).
# This regex removes both the tags AND the content between them.
_REMOVABLE_BLOCKS_PATTERN = re.compile(
    r"<(script|style|noscript|iframe|svg)[^>]*>.*?</\1>",
    re.IGNORECASE | re.DOTALL,
)
# Regex to also catch self-closing or unclosed script/style tags
_REMOVABLE_TAGS_PATTERN = re.compile(
    r"<(script|style|noscript|iframe|svg)[^>]*/?>",
    re.IGNORECASE,
)
# A header value the server chose, quoted in a failure message the model reads —
# which is not wrapped as external content: only a short token passes.
_HEADER_TOKEN_PATTERN = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+/,-]{0,63}")
# The page's own declared picture (Open Graph, then Twitter's card): read from the meta tags
# of the HTML already fetched, never a request of its own (owner rule 2026-12-11).
_META_TAG_PATTERN = re.compile(r"<meta\b[^<>]{0,2000}>", re.IGNORECASE)
_META_ATTRIBUTE_PATTERN = re.compile(
    r"""\b(property|name|content)\s*=\s*["']([^"'<>]{0,2048})["']""", re.IGNORECASE
)
_PAGE_PICTURE_KEYS = ("og:image", "og:image:url", "og:image:secure_url", "twitter:image")
#: How many meta tags a page is read for its picture: a head holds a few dozen.
_META_TAGS_READ = 300


def _page_picture(html: str, page_url: str) -> str | None:
    """The picture a page declares for itself, as an https address a browser may load.

    Args:
        html: The page as fetched.
        page_url: The page's address, which a relative picture address is resolved against.

    Returns:
        The picture's address, or None when the page declares none a page could load.
    """
    declared: dict[str, str] = {}
    for index, tag in enumerate(_META_TAG_PATTERN.finditer(html)):
        if index >= _META_TAGS_READ:
            break
        attributes = {
            key.lower(): value for key, value in _META_ATTRIBUTE_PATTERN.findall(tag.group(0))
        }
        key = (attributes.get("property") or attributes.get("name") or "").lower()
        if key in _PAGE_PICTURE_KEYS and attributes.get("content", "").strip():
            declared.setdefault(key, attributes["content"].strip())
    for key in _PAGE_PICTURE_KEYS:
        if key in declared and (address := https_address(urljoin(page_url, declared[key]))):
            return address
    return None


def _header_token(value: str) -> str:
    """``value``'s first token (a media type, a list of codings), or a neutral word."""
    token = value.split(";", 1)[0].strip().lower()
    if not token:
        return "none"
    return token if _HEADER_TOKEN_PATTERN.fullmatch(token) else "unreadable"


def _extract_language(html: str) -> str | None:
    """Extract language from HTML lang attribute (lightweight, no external lib)."""
    match = _HTML_LANG_PATTERN.search(html[:2000])  # Only check head of document
    if match:
        lang = match.group(1).strip()
        return lang.split("-")[0].lower() if lang else None
    return None


def _clean_html(html: str) -> str:
    """Remove non-content HTML blocks (script, style, noscript, iframe, svg).

    markdownify's ``strip`` parameter removes tags but preserves their TEXT content,
    which means inline JavaScript (``<script>try{var t=...}</script>``) leaks into
    the Markdown output. This function removes both the tags AND their inner content
    before markdownify runs.

    Also extracts only the ``<body>`` content when present to avoid ``<head>`` metadata
    leaking into the output.
    """
    # 1. Extract <body> content if present (avoids <head> metadata, <link>, <meta>)
    body_match = re.search(r"<body[^>]*>(.*)</body>", html, re.IGNORECASE | re.DOTALL)
    cleaned = body_match.group(1) if body_match else html

    # 2. Remove <script>...</script>, <style>...</style>, etc. blocks
    cleaned = _REMOVABLE_BLOCKS_PATTERN.sub("", cleaned)

    # 3. Remove any remaining self-closing or orphaned opening tags
    cleaned = _REMOVABLE_TAGS_PATTERN.sub("", cleaned)

    return cleaned


def _estimate_text_word_count(html_content: str) -> int:
    """Estimate word count from HTML by stripping tags."""
    text = re.sub(r"<[^<>]+>", " ", html_content)
    text = re.sub(r"\s+", " ", text).strip()
    return len(text.split()) if text else 0


def _html_to_markdown(html: str, extract_mode: str) -> tuple[str, str]:
    """
    Convert HTML to clean Markdown.

    Args:
        html: Raw HTML content
        extract_mode: "article" uses readability, "full" converts entire page

    Returns:
        Tuple of (title, markdown_content)
    """
    if extract_mode == "article":
        doc = Document(html)
        title = doc.title() or ""
        article_html = doc.summary() or ""

        # Smart fallback: detect when readability captured too little content.
        # This happens on homepages, listing pages, and other non-article pages
        # where readability extracts only the featured item.
        should_fallback = False
        fallback_reason = ""

        if len(article_html) < WEB_FETCH_MIN_ARTICLE_LENGTH:
            should_fallback = True
            fallback_reason = "html_too_short"
        else:
            article_words = _estimate_text_word_count(article_html)
            if article_words < WEB_FETCH_MIN_ARTICLE_WORDS:
                full_words = _estimate_text_word_count(html)
                ratio = article_words / full_words if full_words > 0 else 1.0
                if ratio < WEB_FETCH_ARTICLE_RATIO_THRESHOLD:
                    should_fallback = True
                    fallback_reason = "low_extraction_ratio"
                    logger.info(
                        "readability_ratio_check",
                        article_words=article_words,
                        full_words=full_words,
                        ratio=round(ratio, 3),
                    )

        if should_fallback:
            logger.info(
                "readability_fallback_to_full",
                article_length=len(article_html),
                reason=fallback_reason,
            )
            return _html_to_markdown(html, "full")
    else:
        # Full mode: extract title from <title> tag, use entire body
        title_match = re.search(r"<title[^>]*>([^<]+)</title>", html, re.IGNORECASE)
        title = title_match.group(1).strip() if title_match else ""
        article_html = html

    # Pre-clean HTML: remove <script>/<style> blocks WITH their content.
    # markdownify's `strip` only removes tags but preserves inner text,
    # which leaks JS code into the output on real-world pages.
    article_html = _clean_html(article_html)

    md_content = markdownify.markdownify(
        article_html,
        heading_style="ATX",
        strip=["img"],
    )

    # Clean up excessive whitespace (3+ newlines → 2)
    md_content = re.sub(r"\n{3,}", "\n\n", md_content).strip()

    return title, md_content


def _sanitize_markdown(content: str) -> str:
    """Strip dangerous URIs (javascript:, data:) from markdown links."""
    return _DANGEROUS_URI_PATTERN.sub(r"\1", content)


def _truncate_content(content: str, max_length: int) -> tuple[str, bool]:
    """Truncate content to max_length with marker."""
    if len(content) <= max_length:
        return content, False
    truncated = content[:max_length] + WEB_FETCH_TRUNCATION_MARKER
    return truncated, True


class _NotHtml(Exception):
    """The final hop is not an HTML page."""

    def __init__(self, content_type: str) -> None:
        super().__init__(content_type)
        self.content_type = content_type


class _TooLarge(Exception):
    """The final hop's body is past the size ceiling.

    Attributes:
        size: The size the server declared, or None when the body itself ran
            past the ceiling while it was read (its full size is never learned).
    """

    def __init__(self, size: int | None) -> None:
        super().__init__(size)
        self.size = size


class _TooManyRedirects(Exception):
    """The chain ran past ``WEB_FETCH_MAX_REDIRECTS`` hops."""


async def _read_html_following_redirects(
    client: PinnedAsyncClient,
    verdict: UrlValidationResult,
    *,
    user_id: str,
) -> tuple[str | None, str]:
    """GET the page, validating every hop before it is contacted (ADR-326).

    Args:
        client: The tool's client (``follow_redirects=False``).
        verdict: The validated starting URL.
        user_id: The account, for the blocked-redirect log line.

    Returns:
        ``(html, final_url)`` — ``html`` is None when a hop was refused by the
        validator; ``final_url`` is the validated URL the body came from, which
        is what the content is attributed to.

    Raises:
        _NotHtml, _TooLarge, _TooManyRedirects: the refusals the caller names.
        httpx.DecodingError: the body is in a coding the bounded reader refuses
            (``UnsupportedEncodingError``), corrupt, or cut short.
        httpx.HTTPStatusError, httpx.HTTPError: as the client raises them.
    """
    current = verdict
    for _hop in range(WEB_FETCH_MAX_REDIRECTS + 1):
        async with pinned_stream(
            client, "GET", current, timeout=settings.web_fetch_timeout_seconds
        ) as response:
            if response.has_redirect_location:
                target = urljoin(current.url, response.headers["location"])
                next_verdict = await validate_url(target)
                if not next_verdict.valid:
                    logger.warning(
                        "ssrf_redirect_blocked",
                        original_host=url_host(verdict.url),
                        redirect_host=url_host(target),
                        user_id=user_id[:8],
                    )
                    return None, current.url
                current = next_verdict
                continue

            response.raise_for_status()

            # Check Content-Type before downloading the body (case-insensitive per HTTP spec)
            content_type = response.headers.get("content-type", "").lower()
            if not any(ct in content_type for ct in ("text/html", "application/xhtml")):
                raise _NotHtml(content_type)

            # A declared size past the ceiling is refused before a byte is read.
            # It is the size ON THE WIRE: a compressed body that inflates past
            # the ceiling is stopped by the bounded read below.
            content_length_header = response.headers.get("content-length")
            if content_length_header:
                # Invalid Content-Length header, proceed with download
                with suppress(ValueError):
                    declared_length = int(content_length_header)
                    if declared_length > WEB_FETCH_MAX_CONTENT_LENGTH:
                        raise _TooLarge(declared_length)

            # The body is counted WHILE it is decoded (F2): read in full first,
            # a 64 KiB gzip body inflated to 64 MiB before anyone measured it.
            # A refused body is logged by its host: a bomb looks like this.
            try:
                body = await read_bounded(response, WEB_FETCH_MAX_CONTENT_LENGTH)
            except BodyTooLargeError:
                logger.warning(
                    "web_fetch_body_refused",
                    reason="too_large",
                    url_host=url_host(current.url),
                    user_id=user_id[:8],
                )
                raise _TooLarge(None) from None
            except httpx.DecodingError as refusal:
                logger.warning(
                    "web_fetch_body_refused",
                    reason=(
                        "unsupported_encoding"
                        if isinstance(refusal, UnsupportedEncodingError)
                        else "undecodable"
                    ),
                    url_host=url_host(current.url),
                    user_id=user_id[:8],
                )
                raise
            # What ``response.text`` did: the declared charset when it is a
            # known one, else UTF-8, undecodable bytes replaced.
            return body.decode(response.encoding or "utf-8", errors="replace"), current.url
    raise _TooManyRedirects


# ============================================================================
# TOOL IMPLEMENTATION
# ============================================================================


@tool
@track_tool_metrics(
    tool_name="web_fetch",
    agent_name=AGENT_WEB_FETCH,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
    log_execution=True,
)
@rate_limit(
    max_calls=lambda: settings.web_fetch_rate_limit_calls,
    window_seconds=lambda: settings.web_fetch_rate_limit_window,
    scope="user",
)
async def fetch_web_page_tool(
    url: Annotated[str, "The URL of the web page to fetch and read"],
    extract_mode: Annotated[
        str,
        "Content extraction mode: 'article' (main content only, recommended) "
        "or 'full' (entire page)",
    ] = "article",
    max_length: Annotated[
        int,
        "Maximum content length in characters (default 30000)",
    ] = WEB_FETCH_MAX_OUTPUT_LENGTH,
    force_refresh: Annotated[
        bool,
        "Force bypass cache and fetch fresh content (use when user asks to refresh/reload)",
    ] = False,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Fetch a web page and extract its content as clean Markdown.

    Use this tool when you need to read the full content of a specific web page.
    Unlike search tools (Brave, Perplexity) that return snippets, this tool
    fetches and reads the complete page content.

    WHEN TO USE:
    - User provides a URL and wants to know what's on the page
    - You found a URL via search and need the full article content
    - User asks to "read", "fetch", "open", or "get content from" a URL

    WHEN NOT TO USE:
    - Searching for information (use web_search or brave_search instead)
    - URL is not a public web page (e.g., file://, ftp://)

    Args:
        url: Complete URL to fetch (e.g., "https://example.com/article")
        extract_mode: "article" extracts main content (recommended), "full" gets everything
        max_length: Maximum output length in characters (default: 30000)
        runtime: Tool runtime (injected)

    Returns:
        Page content as clean Markdown with title and metadata
    """
    # 1. Validate runtime config
    config = validate_runtime_config(runtime, "fetch_web_page_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    user_id_str = str(config.user_id)

    # 2. Cache check (before any external HTTP call)
    if not force_refresh:
        try:
            redis_client = await get_redis_cache()
            cache = WebSearchCache(redis_client)
            cache_result = await cache.get_fetch(config.user_id, url)
            if cache_result.from_cache and cache_result.data:
                logger.info(
                    "web_fetch_from_cache",
                    url_host=url_host(url),
                    user_id=user_id_str[:8],
                    cache_age_seconds=cache_result.cache_age_seconds,
                )
                # Note: registry_updates not restored from cache (RegistryItem
                # objects cannot be reconstructed from plain dicts without loss).
                # The text message contains all information the agent needs.
                return UnifiedToolOutput.data_success(
                    message=cache_result.data.get("message", ""),
                    structured_data={
                        **cache_result.data.get("structured_data", {}),
                        "from_cache": True,
                        "cache_age_seconds": cache_result.cache_age_seconds,
                    },
                )
        except Exception as e:
            logger.warning("web_fetch_cache_check_failed", error=str(e))

    # 3. Validate extract_mode
    if extract_mode not in ("article", "full"):
        extract_mode = WEB_FETCH_DEFAULT_EXTRACT_MODE

    # 4. Clamp max_length
    effective_max_length = min(
        max(WEB_FETCH_MIN_OUTPUT_LENGTH, max_length), WEB_FETCH_MAX_OUTPUT_LENGTH
    )

    # 5. Validate URL (SSRF prevention with async DNS)
    validation = await validate_url(url)
    if not validation.valid:
        return UnifiedToolOutput.failure(
            message=f"URL rejected: {validation.error}",
            error_code="INVALID_INPUT",
        )
    safe_url = validation.url

    # 5b. Web Risk screening (lot D, 2026-08): a flagged URL is never fetched.
    # Fail-open inside the gate — screening unavailability never blocks.
    blocked_output = await web_risk_gate(safe_url, runtime)
    if blocked_output is not None:
        return blocked_output

    # 6. Fetch page: stream() lets us check headers BEFORE downloading the
    # body, which is then read under its ceiling while it is decoded.
    # Redirects are walked HERE (ADR-326): each hop is validated before it is
    # contacted and requested on the address the check saw; the client itself
    # follows nothing.
    try:
        async with PinnedAsyncClient(
            timeout=settings.web_fetch_timeout_seconds,
            follow_redirects=False,
            headers={"User-Agent": WEB_FETCH_USER_AGENT},
        ) as client:
            html, safe_url = await _read_html_following_redirects(
                client, validation, user_id=user_id_str
            )
            if html is None:
                return UnifiedToolOutput.failure(
                    message="URL redirected to a blocked destination",
                    error_code="INVALID_INPUT",
                )
    except _NotHtml as refusal:
        return UnifiedToolOutput.failure(
            message=f"Not an HTML page (content-type: {_header_token(refusal.content_type)})",
            error_code="INVALID_RESPONSE_FORMAT",
        )
    except _TooLarge as refusal:
        size = (
            f"more than {WEB_FETCH_MAX_CONTENT_LENGTH:,} bytes"
            if refusal.size is None
            else f"{refusal.size:,} bytes, max {WEB_FETCH_MAX_CONTENT_LENGTH:,}"
        )
        return UnifiedToolOutput.failure(
            message=f"Page too large ({size})",
            error_code="CONSTRAINT_VIOLATION",
        )
    except _TooManyRedirects:
        return UnifiedToolOutput.failure(
            message=f"Too many redirects (more than {WEB_FETCH_MAX_REDIRECTS})",
            error_code="INVALID_INPUT",
        )
    except UnsupportedEncodingError as refusal:
        # Never offered (pinned_stream offers what the reader decodes): the
        # server answered in a coding nobody asked for.
        return UnifiedToolOutput.failure(
            message=(
                "The page uses a content encoding that is not read "
                f"({_header_token(refusal.encoding)})"
            ),
            error_code="INVALID_RESPONSE_FORMAT",
        )
    except httpx.DecodingError:
        return UnifiedToolOutput.failure(
            message="The page's compressed body is corrupt or incomplete",
            error_code="INVALID_RESPONSE_FORMAT",
        )
    except httpx.TimeoutException:
        return UnifiedToolOutput.failure(
            message=f"Request timed out after {settings.web_fetch_timeout_seconds}s",
            error_code="TIMEOUT",
        )
    except httpx.HTTPStatusError as e:
        status_code = e.response.status_code
        code = http_status_to_error_code(status_code)
        logger.warning(
            "web_fetch_failed",
            domain=urlparse(safe_url).netloc,
            status=status_code,
            error_code=code.value,
            user_id=user_id_str[:8],
        )
        return UnifiedToolOutput.failure(
            message=f"HTTP error {status_code} fetching {safe_url}",
            error_code=code.value,
        )
    except httpx.RequestError as e:
        return UnifiedToolOutput.failure(
            message=f"Network error: {type(e).__name__}",
            error_code="EXTERNAL_API_ERROR",
        )

    # 7. Extract content (with article → full fallback)
    language = _extract_language(html)
    picture = _page_picture(html, safe_url)
    try:
        title, markdown_content = _html_to_markdown(html, extract_mode)
    except Exception as e:
        logger.warning("html_extraction_error", error=str(e), url_host=url_host(safe_url))
        return UnifiedToolOutput.failure(
            message="Failed to extract content from page",
            error_code="INVALID_RESPONSE_FORMAT",
        )

    # 8. Sanitize markdown (strip javascript:/data: URIs)
    markdown_content = _sanitize_markdown(markdown_content)

    # 9. Truncate if needed
    markdown_content, was_truncated = _truncate_content(markdown_content, effective_max_length)

    # 10. Calculate word count (before wrapping to avoid inflated count)
    word_count = len(markdown_content.split())

    # 11. Wrap external content (prompt injection prevention)
    if getattr(settings, "external_content_wrapping_enabled", True):
        markdown_content = wrap_external_content(
            content=markdown_content,
            source_url=safe_url,
            source_type="web_page",
        )

    # 12. Build registry item
    source_domain = urlparse(safe_url).netloc
    extracted_at = datetime.now(UTC).isoformat()

    item_id = generate_registry_id(RegistryItemType.WEB_PAGE, safe_url)
    registry_item = RegistryItem(
        id=item_id,
        type=RegistryItemType.WEB_PAGE,
        payload={
            "title": title,
            "url": safe_url,
            "content": markdown_content,
            "word_count": word_count,
            "language": language,
            "extracted_at": extracted_at,
            "source_domain": source_domain,
            "extract_mode": extract_mode,
            "was_truncated": was_truncated,
        },
        meta=RegistryItemMeta(
            source="web_fetch",
            domain=CONTEXT_DOMAIN_WEB_FETCH,
            tool_name="fetch_web_page_tool",
            # The page's own picture, for the answer to place; never read by a model.
            display=(
                media_display(find_media({"title": title, "image": picture, "url": safe_url}))
                if picture
                else {}
            ),
        ),
    )

    # 13. Build summary for LLM
    truncation_note = " [truncated]" if was_truncated else ""
    https_warning = " (upgraded to HTTPS)" if validation.https_upgraded else ""
    summary = (
        f"Article '{title}' ({word_count} words{truncation_note}) "
        f"— source: {source_domain}{https_warning}"
    )

    logger.info(
        "web_fetch_success",
        url_host=url_host(safe_url),
        word_count=word_count,
        extract_mode=extract_mode,
        was_truncated=was_truncated,
        user_id=user_id_str[:8],
    )

    structured_data = {
        "title": title,
        "content": markdown_content,
        "url": safe_url,
        "word_count": word_count,
        "language": language,
        "extracted_at": extracted_at,
        "from_cache": False,
        "web_fetchs": [
            {
                "title": title,
                "url": safe_url,
                "word_count": word_count,
                "language": language,
            }
        ],
    }

    # Cache store (after successful extraction)
    try:
        redis_client = await get_redis_cache()
        cache = WebSearchCache(redis_client)
        await cache.set_fetch(
            user_id=config.user_id,
            url=url,
            data={
                "message": summary,
                "structured_data": structured_data,
            },
        )
    except Exception as e:
        logger.warning("web_fetch_cache_store_failed", error=str(e))

    return UnifiedToolOutput.data_success(
        message=summary,
        registry_updates={item_id: registry_item},
        structured_data=structured_data,
    )


__all__ = [
    "fetch_web_page_tool",
    "WebFetchItem",
]
