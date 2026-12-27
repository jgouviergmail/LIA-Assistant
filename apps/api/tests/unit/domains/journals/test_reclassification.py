"""A rule moved to another theme keeps what proved it, unless it becomes a trait.

ADR-079 amendment 2026-12-22 (b), owner decision of that day. Every change of theme
started the rule unproven (amendment 2026-10-07), and the consolidation's own
reclassification step asks for such moves. Measured on three models: in four English
runs of eight a pass moved a rule holding two confirmations to another theme without
changing a word of it, and the rule fell back from « high » to « medium » with no
evidence — a rule whose proof a reclassification takes away never matures.

The proof belongs to the words. What the rule of 2026-10-07 guards stays guarded: an
entry that BECOMES an observation about the person claims a trait, and what it earned as
a lesson, a reading or a note on LIA's own delivery proves no trait of theirs.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from src.domains.journals.evidence import starts_unproven
from src.domains.journals.models import JournalTheme

pytestmark = pytest.mark.unit

JOURNALS = Path(__file__).resolve().parents[4] / "src" / "domains" / "journals"

#: The functions that start a rule's validation again, each having asked the door.
RETIRES_A_VALIDATION = [
    "evidence.py:apply_update",
    "manual_update_projection.py:preview_manual_journal_update",
]

#: Each theme, by what a rule that MOVES to it does with its evidence.
KEEPS_ITS_PROOF = ("self_reflection", "ideas_analyses", "learnings")
STARTS_UNPROVEN = ("user_observations",)


class TestWhatMakesARuleANewProposition:
    @pytest.mark.parametrize("theme", KEEPS_ITS_PROOF)
    def test_moved_to_a_theme_that_claims_no_trait_the_same_words_keep_their_proof(
        self, theme: str
    ) -> None:
        assert not starts_unproven({"theme": theme})

    @pytest.mark.parametrize("theme", STARTS_UNPROVEN)
    def test_a_rule_that_becomes_an_observation_about_the_person_starts_unproven(
        self, theme: str
    ) -> None:
        assert starts_unproven({"theme": theme})

    @pytest.mark.parametrize("field", ["content", "level"])
    def test_new_words_or_a_new_level_start_unproven(self, field: str) -> None:
        assert starts_unproven({field: "anything else"})

    @pytest.mark.parametrize("theme", KEEPS_ITS_PROOF)
    def test_new_words_start_unproven_whatever_the_theme_they_come_with(self, theme: str) -> None:
        assert starts_unproven({"theme": theme, "content": "WHEN asked -> DO answer."})
        assert starts_unproven({"theme": theme, "level": "L2"})

    @pytest.mark.parametrize(
        "changed",
        [
            {},
            {"title": "A clearer title"},
            {"search_hints": ["tables", "comparisons"]},
            {"mood": "curious"},
            {"embedding": [0.1, 0.2], "keyword_embedding": None},
        ],
    )
    def test_what_changes_no_proposition_starts_nothing(self, changed: dict[str, object]) -> None:
        assert not starts_unproven(changed)

    def test_every_theme_of_the_vocabulary_is_decided(self) -> None:
        """A theme added to the journal is filed on one side before it ships."""
        assert sorted((*KEEPS_ITS_PROOF, *STARTS_UNPROVEN)) == sorted(
            theme.value for theme in JournalTheme
        )


def _called(function: ast.AST) -> set[str]:
    """The names a function calls, read from its calls."""
    names: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Call):
            target = node.func
            names.add(
                target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
            )
    return names


class TestOneDoorDecidesIt:
    def test_whoever_starts_a_validation_again_asked_the_door(self) -> None:
        """The preview of a person's edit must decide as the update door does.

        ``update_commands._settle_manual_update`` refuses an edit whose effects differ
        from its preview: a second reading of « what makes a new proposition » would
        fail the person's own edit the day the two part. Found 2026-12-22: the preview
        had kept the rule decision 12 replaced.
        """
        retiring: list[str] = []
        past_the_door: list[str] = []
        for path in sorted(JOURNALS.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                called = _called(node)
                if "_retire_validation" not in called:
                    continue
                retiring.append(f"{path.name}:{node.name}")
                if "starts_unproven" not in called:
                    past_the_door.append(f"{path.name}:{node.name}")
        assert past_the_door == []
        assert retiring == RETIRES_A_VALIDATION
