"""Source hyperlink block for interest notification content (ADR-131).

Citations are appended deterministically AFTER LLM presentation — never
LLM-generated — so URLs cannot be hallucinated or malformed. The chat UI
renders markdown links (MarkdownContent.tsx); push/Telegram surfaces get a
plain-text conversion in the dispatcher (markdown_links_to_plain).
"""

from urllib.parse import urlparse

from src.core.i18n_drafts import label_separator
from src.core.i18n_proactive import ProactiveMessages

_LINK_SEPARATOR = " · "
#: The block is the content's last paragraph.
_BLOCK_BREAK = "\n\n"


def build_sources_block(citations: list[str], language: str, max_links: int) -> str:
    """Build the markdown sources block appended to notification content.

    Args:
        citations: Raw citation URLs from the content source.
        language: User language (backend-canonical, e.g. "fr", "zh-CN").
        max_links: Cap on rendered links; 0 disables the block entirely.

    Returns:
        "\\n\\n<label><separator>[domain](url) · ..." — the separator is the
        reader's (``label_separator``) — or "" when disabled or empty.
    """
    if max_links <= 0 or not citations:
        return ""

    links: list[str] = []
    seen: set[str] = set()
    for url in citations:
        if url in seen:
            continue
        seen.add(url)
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            continue
        domain = parsed.netloc.removeprefix("www.")
        links.append(f"[{domain}]({url})")
        if len(links) >= max_links:
            break

    if not links:
        return ""
    label = ProactiveMessages.sources_label(language)
    return f"{_BLOCK_BREAK}{label}{label_separator(language)}{_LINK_SEPARATOR.join(links)}"


def without_sources_block(content: str) -> str:
    """A delivered notification without the sources block appended to it.

    What the writer is shown of its own recent messages is its words: the links
    were never its own. The block is this module's (its last paragraph, holding
    markdown links), so reading it back belongs here too.

    Args:
        content: A notification as it was delivered and stored.

    Returns:
        The message alone; the content unchanged when it carries no such block.
    """
    head, block = _split_block(content)
    return head if block else content


def sources_block_urls(content: str) -> list[str]:
    """The addresses a delivered notification linked, read back from its sources block.

    What remembers the articles a notification told, for a message stored before
    that memory existed (ADR-407): the block is the one place its addresses were kept.

    Args:
        content: A notification as it was delivered and stored.

    Returns:
        The linked addresses, in the order they were linked; none without a block.
    """
    return [url for _label, url in sources_block_links(content)]


def sources_block_links(content: str) -> list[tuple[str, str]]:
    """The links a delivered notification's sources block holds: what each reads, and where.

    What a surface showing the message without Markdown draws as links (the feed, ADR-422),
    named as the chat names them: the site.

    Args:
        content: A notification as it was delivered and stored.

    Returns:
        ``(label, url)`` in the order they were linked, http(s) addresses only; none without a
        block.
    """
    _head, block = _split_block(content)
    links: list[tuple[str, str]] = []
    for link in block.split(_LINK_SEPARATOR) if block else ():
        left, opened, rest = link.rpartition("](")
        # The block's first link follows its label (« Sources: [site](url) »).
        _before, bracket, label = left.rpartition("[")
        if not (opened and bracket and rest.endswith(")")):
            continue
        url = rest[:-1]
        parsed = urlparse(url)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            links.append((label, url))
    return links


def _split_block(content: str) -> tuple[str, str]:
    """``(message, block)`` — the block is the last paragraph when it holds this module's links.

    One reading of « is there a sources block », for both readers of it.
    """
    head, separator, tail = content.rpartition(_BLOCK_BREAK)
    if separator and "](http" in tail and "\n" not in tail:
        return head, tail
    return content, ""
