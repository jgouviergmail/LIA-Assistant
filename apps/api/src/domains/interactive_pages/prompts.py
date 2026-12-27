"""Versioned prompt loading for the interactive pages domain.

The prompt FILES live in the central store with every other prompt, entries mirrored
in the agents ``PromptName`` Literal. Read by path through ``core.prompt_store``:
``agents.tools.interactive_page_tools`` imports this domain, so importing the
agents package from here would close a runtime cycle (F009 ratchet).
"""

from __future__ import annotations

from functools import lru_cache

from src.core.prompt_store import parse_prompt_sections, read_prompt_file

PAGE_PROMPT_NAME = "interactive_page_prompt"
PAGE_LINES_NAME = "interactive_page_lines"
PAGE_DATA_PROMPT_NAME = "interactive_page_data_prompt"
PAGE_RUN_LINES_NAME = "interactive_page_run_lines"


def load_page_prompt() -> str:
    """Load the page writer's prompt from the central store.

    Returns:
        The prompt text.

    Raises:
        PromptFileError: When the file does not exist or cannot be read.
    """
    return read_prompt_file(PAGE_PROMPT_NAME, "v1")


def load_page_data_prompt() -> str:
    """Load what a writer is told when its page is built on data the host holds.

    One instruction per context, emitted only when the content exists (ADR-284): a page
    with no data is told nothing of a data element.

    Returns:
        The section's text, a ``str.format`` template.

    Raises:
        PromptFileError: When the file does not exist or cannot be read.
    """
    return read_prompt_file(PAGE_DATA_PROMPT_NAME, "v1")


@lru_cache(maxsize=1)
def load_page_run_lines() -> dict[str, str]:
    """Load the one-line scaffolds of what a page's run tells its writer, by key.

    Returns:
        ``{key: template}``, as the lines file declares them.

    Raises:
        PromptFileError: When the file does not exist or cannot be read.
    """
    return dict(parse_prompt_sections(read_prompt_file(PAGE_RUN_LINES_NAME, "v1"), 2))


@lru_cache(maxsize=1)
def load_page_lines() -> dict[str, str]:
    """Load the one-line scaffolds of the page prompt, by key.

    Returns:
        ``{key: template}``, as the lines file declares them.

    Raises:
        PromptFileError: When the file does not exist or cannot be read.
    """
    return dict(parse_prompt_sections(read_prompt_file(PAGE_LINES_NAME, "v1"), 2))
