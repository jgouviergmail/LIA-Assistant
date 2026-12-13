"""An inserted reference that names nothing stops its step; it never travels as a literal (M3).

Measured 2026-12-06 with the real ``ReferenceResolver``: « Résultat : $steps.step_1.content »
stayed literal when the producer had no ``content``, so an e-mail or a note would have left
with the raw marker. A whole-value reference already failed the step; an inserted one now
fails it the same way, before the tool runs.
"""

from __future__ import annotations

import pytest

from src.domains.agents.orchestration.condition_evaluator import ReferenceResolver

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "text",
    ["Résultat : $steps.step_1.content", "Résultat : ($steps.step_1.content)"],
    ids=["inline", "parenthesized"],
)
def test_an_inserted_reference_that_names_nothing_stops_the_step(text: str) -> None:
    completed = {"step_1": {"url": "https://shop.example/", "title": "Boutique"}}

    with pytest.raises((KeyError, ValueError)):
        ReferenceResolver().resolve_args({"body": text}, completed, None, None)


def test_an_inserted_reference_reads_the_value_it_names() -> None:
    completed = {"step_1": {"content": "Prix : 49 €"}}

    args = ReferenceResolver().resolve_args(
        {"body": "Résultat : $steps.step_1.content"}, completed, None, None
    )

    assert "Prix : 49 €" in args["body"]
    assert "$steps" not in args["body"]
