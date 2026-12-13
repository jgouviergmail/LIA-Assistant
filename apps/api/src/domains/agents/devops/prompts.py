"""What the Claude CLI is asked on a host: the two versioned run prompts (ADR-408).

The CLI's standing context is the host kit's own (``context.md``, appended to
its system prompt on every run). These two prompts carry what changes from one
run to the next: the administrator's request, the commands they approved, and
the language the report is owed in.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.core.i18n import get_language_name
from src.domains.agents.prompts.prompt_loader import load_prompt


def inspect_prompt(task: str, language: str) -> str:
    """The prompt of a run that only reads.

    Args:
        task: What the administrator asks.
        language: The person's language, for the report.

    Returns:
        The prompt.
    """
    return load_prompt("devops_inspect_task_prompt").format(
        task=task.strip(), language=get_language_name(language)
    )


def act_prompt(commands: Sequence[str], task: str, language: str) -> str:
    """The prompt of a run that carries out approved commands.

    Args:
        commands: The commands the administrator approved, exactly.
        task: What the administrator wants from them.
        language: The person's language, for the report.

    Returns:
        The prompt.
    """
    numbered = "\n".join(f"{index}. {command}" for index, command in enumerate(commands, start=1))
    return load_prompt("devops_act_task_prompt").format(
        commands=numbered, task=task.strip(), language=get_language_name(language)
    )


__all__ = ["act_prompt", "inspect_prompt"]
