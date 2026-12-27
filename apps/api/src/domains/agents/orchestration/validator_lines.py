"""The words of the plan's deterministic verdicts, read once from the prompt store.

The planner reads them on replan, so they are prompt text and live in
``semantic_validator_lines`` (prompt audit 2026-09-12, lot B). A leaf module: the semantic
validator and the rules it calls (``for_each_rules``) read the same file through it.
"""

from __future__ import annotations

from functools import lru_cache

from src.core.prompt_store import parse_prompt_sections, read_prompt_file


@lru_cache(maxsize=1)
def validator_lines() -> dict[str, str]:
    """The verdicts of the deterministic rules.

    Returns:
        Verdict key → str.format template.
    """
    return dict(parse_prompt_sections(read_prompt_file("semantic_validator_lines"), 2))
