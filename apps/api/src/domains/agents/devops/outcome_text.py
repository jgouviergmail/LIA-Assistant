"""What a run returned, as a person reads it (ADR-408).

One rendering for the two places a run's answer is shown without a model in
between: under the confirmation card of an action, and in the message that
tells a run's outcome after its turn. It imports nothing of the agent graph, so
the tools can use it.
"""

from __future__ import annotations

import re
from typing import Any

from src.core.i18n_devops import get_late_delivery_phrases, get_refusal_reason
from src.domains.devops.verdict import REWRITE_RULES
from src.domains.shared.markdown_literal import markdown_literal, untrusted_markdown

_BACKTICKS = re.compile(r"`+")


def commands_of(result: dict[str, Any], *, approvable: bool) -> list[dict[str, Any]]:
    """The refused commands of a run's content, by whether an approval would run them.

    Args:
        result: The run's stored content, or a verdict's.
        approvable: The side asked for.

    Returns:
        The entries, in the order the run met them.
    """
    entries = result.get("denied")
    if not isinstance(entries, list):
        return []
    return [
        entry
        for entry in entries
        if isinstance(entry, dict) and bool(entry.get("approvable")) is approvable
    ]


def to_write_again(entry: dict[str, Any]) -> bool:
    """Whether a command no approval runs as typed can be proposed again in another form.

    Args:
        entry: A refused command of a run's content.

    Returns:
        True for a command refused for its SHAPE (more than one line, too long):
        the same commands, one per line, can be approved. False for a command a
        rule of the host refused — which no form lifts.
    """
    return not entry.get("approvable") and entry.get("rule") in REWRITE_RULES


def _fenced(command: str) -> str:
    """A command exactly as typed, in a code block no run of backticks in it can close."""
    longest = max((len(run) for run in _BACKTICKS.findall(command)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{command}\n{fence}"


def _shown(command: object, words: str) -> str:
    """One command as the person reads it: a sentence about it, then its exact text."""
    block = _fenced(str(command or ""))
    return f"{markdown_literal(words.strip())}\n{block}" if words.strip() else block


def _what_it_is_for(entry: dict[str, Any]) -> str:
    """A command that waits: what the CLI said it was for."""
    return _shown(entry.get("command"), str(entry.get("description") or ""))


def _why_not(entry: dict[str, Any], language: str | None) -> str:
    """A command no approval runs as it is: why, in the person's language."""
    reason = get_refusal_reason(entry.get("rule"), language, stated=str(entry.get("why") or ""))
    return _shown(entry.get("command"), reason)


def what_came_back(result: dict[str, Any], language: str | None) -> str:
    """What a run returned: its report, then the commands it could not run.

    The report is Markdown from a host — drawn as such, with nothing in it the
    browser would fetch. Each command is shown in a code block, character for
    character: it is what an approval would run, and what a model reading the
    answer would pass on.

    Args:
        result: The run's stored content (``repository.result_of``, or a verdict's).
        language: The person's language; the declared one when absent.

    Returns:
        The Markdown; empty when the run returned nothing to show.
    """
    phrases = get_late_delivery_phrases(language)
    parts: list[str] = []
    report = str(result.get("report") or "").strip()
    if report:
        parts.append(untrusted_markdown(report))
    waiting = commands_of(result, approvable=True)
    if waiting:
        shown = [_what_it_is_for(entry) for entry in waiting]
        parts.append("\n\n".join([phrases["approval"], *shown]))
    refused = commands_of(result, approvable=False)
    if refused:
        shown = [_why_not(entry, language) for entry in refused]
        parts.append("\n\n".join([phrases["never_approvable"], *shown]))
    return "\n\n".join(parts)


__all__ = ["commands_of", "to_write_again", "what_came_back"]
