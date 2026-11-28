"""Rebase disjoint direct-style spans when an editor or LIA changes paragraph text."""

from src.domains.writing.style_schemas import WordParagraphSpan, WordStyleSpan


def coalesce_styles(spans: tuple[WordStyleSpan, ...]) -> tuple[WordStyleSpan, ...]:
    """Give equivalent adjacent formatting one representation for content equality."""
    result: list[WordStyleSpan] = []
    for span in spans:
        if not span.formatting.has_overrides:
            continue
        if result and result[-1].end == span.start and result[-1].formatting == span.formatting:
            result[-1] = result[-1].model_copy(update={"end": span.end})
        else:
            result.append(span)
    return tuple(result)


def utf16_length(text: str) -> int:
    """Return the browser's offset unit without splitting an astral character."""
    return len(text.encode("utf-16-le")) // 2


def rebase_styles[S: (WordStyleSpan, WordParagraphSpan)](
    before: str, after: str, spans: tuple[S, ...]
) -> tuple[S, ...]:
    """Keep the common prefix/suffix, inheriting the insertion point's style inside the edit."""
    if before == after or not spans:
        return spans
    prefix = 0
    while prefix < min(len(before), len(after)) and before[prefix] == after[prefix]:
        prefix += 1
    suffix = 0
    while (
        suffix < min(len(before), len(after)) - prefix and before[-suffix - 1] == after[-suffix - 1]
    ):
        suffix += 1
    start = utf16_length(before[:prefix])
    end = utf16_length(before[: len(before) - suffix])
    inserted_end = utf16_length(after[: len(after) - suffix])
    delta = inserted_end - end
    result: list[S] = []
    for span in spans:
        inherits = span.start <= start < span.end
        left = span.start if span.start < start or inherits else max(start, span.start + delta)
        right = span.end + delta if span.end > end else min(start, span.end)
        if inherits:
            right = max(right, inserted_end)
        if left < right:
            result.append(span.model_copy(update={"start": left, "end": right}))
    return tuple(result)
