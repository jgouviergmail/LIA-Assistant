"""The one-line scaffolds of the heartbeat prompts, read once from the store (ADR-284).

A leaf: the prompt assembly (``prompts``) and the context projection
(``context_prompt``) both read these lines, and ``prompts`` already imports the
schemas the projection is called from.
"""

from __future__ import annotations

from functools import lru_cache

from src.core.prompt_store import parse_prompt_sections, read_prompt_file


@lru_cache(maxsize=1)
def heartbeat_lines() -> dict[str, str]:
    """Every ``key|template`` line of ``heartbeat_prompt_lines``, by its key."""
    return dict(parse_prompt_sections(read_prompt_file("heartbeat_prompt_lines"), 2))


__all__ = ["heartbeat_lines"]
