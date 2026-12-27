"""What a search over the knowledge spaces returns, and how it reads in a prompt.

The passages a search serves (``RAGRetrievedChunk``), the result that holds them
(``RAGContext``) and the block a prompt receives: a header, each passage under its labels,
then what the result covers of what was searched (``coverage.py``). The labels are read from
``rag_context_format.txt``; the instruction on how to use the block is the response prompt's
own, in the section that wraps it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import lru_cache
from uuid import UUID

from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.token_budget import count_external_tokens
from src.domains.rag_spaces.coverage import (
    SearchCoverage,
    coverage_statement,
    place_lines,
    statement_lines,
)
from src.domains.rag_spaces.mail_provenance import MailProvenance


@dataclass
class RAGRetrievedChunk:
    """A single retrieved chunk with metadata."""

    content: str
    score: float
    space_name: str
    original_filename: str
    chunk_index: int
    #: The document it was cut from: what a whole read of that document names.
    document_id: str | None = None
    #: The message of a followed mail thread the passage belongs to, derived at
    #: reading (ADR-262 amendment 2026-12-21); None for any other document.
    provenance: MailProvenance | None = None
    #: The passage itself: what a reranking orders (``jev_rerank``).
    chunk_id: UUID | None = None


def _message_line(labels: dict[str, str], provenance: MailProvenance) -> str:
    """The label line naming a mail passage's message: its instant (UTC, minute), its sender."""
    sent_at = provenance.sent_at.isoformat(timespec="minutes")
    if provenance.sender is None:
        return labels["chunk_message_unsigned"].format(sent_at=sent_at)
    return labels["chunk_message"].format(sent_at=sent_at, sender=provenance.sender)


@lru_cache(maxsize=1)
def _context_labels() -> dict[str, str]:
    """The retrieved-context labels, read once from the versioned prompt store."""
    return dict(parse_prompt_sections(read_prompt_file("rag_context_format"), 2))


@dataclass
class RAGContext:
    """Result of RAG retrieval across user's or system's active spaces."""

    chunks: list[RAGRetrievedChunk] = field(default_factory=list)
    spaces_searched: int = 0
    total_results: int = 0
    context_type: str = "user"  # "user" or "system"
    #: What ``chunks`` cover of what the search matched and of what their spaces hold,
    #: counted in the search's snapshot; None for a result that states none (the
    #: application's own knowledge base, a context built by hand).
    coverage: SearchCoverage | None = None

    def to_prompt_context(self) -> str:
        """Format retrieved chunks as prompt context for injection.

        The block NAMES its content (a header and per-chunk labels, each passage's place
        in its document, then the result's coverage, all read from
        ``rag_context_format.txt``); the instruction on how to use it is the response
        prompt's own, in the section that wraps this block.
        """
        if not self.chunks:
            return ""

        labels = _context_labels()
        header = labels["system_header" if self.context_type == "system" else "user_header"]
        lines = [header + "\n"]
        for chunk in self.chunks:
            lines.append(labels["chunk_space"].format(space_name=chunk.space_name))
            lines.append(labels["chunk_source"].format(original_filename=chunk.original_filename))
            lines.extend(place_lines(labels, self.coverage, chunk))
            if chunk.provenance is not None:
                lines.append(_message_line(labels, chunk.provenance))
            lines.append(chunk.content)
            lines.append(labels["chunk_separator"] + "\n")
        lines.extend(statement_lines(labels, self.coverage))

        return "\n".join(lines)

    def coverage_statement(self, *, name_spaces: bool = True) -> str:
        """The result's coverage in the block's own words; empty when it states none.

        Args:
            name_spaces: Whether each touched space is said with its name; a tool's own
                header leaves the names to its data.
        """
        if self.coverage is None:
            return ""
        return coverage_statement(_context_labels(), self.coverage, name_spaces=name_spaces)

    def truncate_to_token_budget(self, max_tokens: int) -> RAGContext:
        """Keep whole ranked chunks within the complete rendered context's budget.

        Labels, names, separators and literal special-token-looking words all
        count. The shared tokenizer's byte bound also covers CJK when its
        assets are unavailable. Retrieval bounds the number of candidates.
        A coverage belongs to the passages it was counted on: the result kept
        here states none, and its search counts it again on what it serves.
        """
        if not self.chunks:
            return self
        result = replace(self, chunks=[], coverage=None)
        for chunk in self.chunks:
            result.chunks.append(chunk)
            if count_external_tokens(result.to_prompt_context()) > max_tokens:
                result.chunks.pop()
                break
        return result
