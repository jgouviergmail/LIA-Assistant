"""The raw material a plan hands to a writer, as text (ADR-226, ADR-370).

A plan chains an earlier step's result into ``source_data`` by reference, as the manifests
of both artefact tools tell it to (``$steps.step_1.web_searches``), and what that reference
resolves to is a LIST. The executor holds a native tool's input to its declaration before
its body runs, so a parameter declared as text alone refused every « look for this, then
make a page of it » before a word was written (measured 2026-12-24). ``SourceMaterial``
declares what is really accepted, while a model goes on being asked for text.

One door for both artefact tools: whatever a step returned, the writer reads text. Read as
it came, a list's length was counted in items, never in characters: the cap published for
the material bounded nothing, and a cut was never stated.

The same door says what a writer was HANDED when no dataset was: the size of that text, or,
with none, the instructions it worked from. The answer reads a tool's words, never the
artefact. Told nothing, it presented a page made from no source as built on the person's own
documents (measured 2026-12-24 on a real Pipeline turn, the page itself saying it held no
data). Told « no source » and the size of the instructions, it called empty a document that
held every amount the person had just given (2026-12-25, eight answers of eight replayed) and
announced a shopping list « without your own data ». With the instructions under its eyes it
says what is missing when something is; the words « no source » stay, since without them it
presents the document as built on the documents its instructions name.
"""

from __future__ import annotations

import json
from typing import Annotated, Final

from pydantic import WithJsonSchema

from src.core.external_content import wrap_external_content

#: The type of a ``source_data`` parameter: text when a model writes it, which is all its
#: schema publishes, or whatever a step returned when a plan chained it by reference. Never
#: a union naming a list: the executor splits a text on its commas for a parameter that
#: takes one (``type_coercion``), and « 16,28 » would reach the writer as two numbers.
SourceMaterial = Annotated[object, WithJsonSchema({"type": "string"})]

#: What is quoted of the instructions: a request with its data typed into it fits, and a
#: longer text is said to be cut.
_QUOTED_MAX_CHARS: Final = 2000
_NOTHING_HANDED: Final = " Its writer had no source, only these instructions{cut}:\n{quoted}"
_CUT: Final = " (the first {kept} of their {length} characters)"
_TEXT_HANDED: Final = (
    " Its writer was handed {length} character(s) of source data and no dataset: it holds "
    "what that text and its instructions say."
)


def source_text(given: object) -> str:
    """What a writer reads of the material a call was handed.

    Args:
        given: The value of a ``source_data`` parameter: text when the loop wrote it, any
            JSON value when a plan chained a step's result into it.

    Returns:
        The text unchanged; an empty string for nothing; the JSON of anything else, as
        its documents write it (no escape for a letter), a value JSON cannot say given
        in its own words.
    """
    if isinstance(given, str):
        return given
    if given is None:
        return ""
    return json.dumps(given, ensure_ascii=False, default=str)


def handed_said(material: str, *, instructions: str) -> str:
    """What a result says its writer was handed, for an artefact built on no dataset.

    Tool payload words (technical English, ADR-256): the size of the material, never a word
    of it. The instructions are all an artefact with no material can hold: they are quoted,
    as data, since a plan may have chained into them what someone else wrote.

    Args:
        material: The text of ``source_data``, as ``source_text`` returned it.
        instructions: The instructions the writer was given.

    Returns:
        What to add to the result's message: how much text the writer had, or that it had
        none, with the instructions it worked from.
    """
    if material.strip():
        return _TEXT_HANDED.format(length=len(material))
    length = len(instructions)
    return _NOTHING_HANDED.format(
        cut=(
            _CUT.format(kept=_QUOTED_MAX_CHARS, length=length) if length > _QUOTED_MAX_CHARS else ""
        ),
        quoted=wrap_external_content(
            instructions[:_QUOTED_MAX_CHARS], "what its writer was told", "instructions"
        ),
    )
