"""The one call per seam behind which every declaration of an answer is handled.

The response node and the stream that assembles ``done`` are frozen at their
size and each call ONE function. What must hold is that this function forgets
no declaration: an instruction not injected is a tag never written, a tag not
taken is a tag the person reads, and a declaration not attached never reaches
whoever acts on it.
"""

from __future__ import annotations

from typing import Any

import pytest
import structlog

from src.core.config import settings
from src.domains.agents.expressivity.annotation import TONE_TAG_MARKER
from src.domains.agents.prompts.prompt_loader import FINAL_REMINDER_MARKER
from src.domains.agents.services import nothing_new
from src.domains.agents.services.answer_annotations import (
    attach_answer_annotations_to_done,
    inject_answer_declarations,
    take_answer_declarations,
)
from src.domains.agents.services.nothing_new import NOTHING_NEW_TAG_MARKER, quiet_run_scope
from src.domains.psyche.engine import PsycheEngine

pytestmark = pytest.mark.unit

_PROMPT = f"You are LIA.\n\n{FINAL_REMINDER_MARKER}\nAnswer in the person's language."
_ANSWER = 'Nothing new.\n<lia_nothing_new/>\n<lia_tone register="factual" intensity="0.3"/>'


@pytest.fixture(autouse=True)
def _expressive_and_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "expressivity_enabled", True)
    nothing_new._declared.clear()


def test_a_quiet_run_is_asked_for_both_declarations_before_the_final_reminder() -> None:
    with quiet_run_scope(True):
        prompt = inject_answer_declarations(_PROMPT, psyche_requested=False)

    reminder = prompt.index(FINAL_REMINDER_MARKER)
    assert 0 < prompt.index(TONE_TAG_MARKER) < reminder
    assert 0 < prompt.index(NOTHING_NEW_TAG_MARKER) < reminder


def test_an_ordinary_turn_is_asked_for_its_tone_alone() -> None:
    prompt = inject_answer_declarations(_PROMPT, psyche_requested=False)

    assert TONE_TAG_MARKER in prompt
    assert NOTHING_NEW_TAG_MARKER not in prompt


def test_every_declaration_leaves_the_answer_and_reaches_done() -> None:
    with quiet_run_scope(True):
        cleaned = take_answer_declarations(_ANSWER, "run-both", psyche_enabled=False).content
    done: dict[str, Any] = {}
    attach_answer_annotations_to_done(done, "run-both")

    assert cleaned == "Nothing new."
    assert done["nothing_new"] is True
    assert done["expressivity"]["register"] == "factual"


def test_an_answer_that_declares_nothing_is_left_as_written() -> None:
    with quiet_run_scope(True):
        cleaned = take_answer_declarations(
            "Two invoices arrived.", "run-plain", psyche_enabled=False
        ).content
    done: dict[str, Any] = {}
    attach_answer_annotations_to_done(done, "run-plain")

    assert cleaned == "Two invoices arrived."
    assert done == {}


# ---------------------------------------------------------------------------
# One door for every declaration, the self-report included (ADR-253 amendment
# 2026-12-13): read and removed whatever envelope the model gave it.
# ---------------------------------------------------------------------------

_HTML = '<div class="lia-response">\n<p>Two late broadcasts.</p>\n</div>'
#: The self-report the person read under an answer on 2026-12-13, as written.
_MEASURED_JSON = '{"valence":0.0,"arousal":0.3,"dominance":-0.4,"emotions":"serenity:0.3"}'
_TONE = '<lia_tone register="careful" intensity="0.3" accent="none"/>'


def _done_for(run_id: str) -> dict[str, Any]:
    done: dict[str, Any] = {}
    attach_answer_annotations_to_done(done, run_id)
    return done


def test_the_self_report_the_person_read_is_removed_and_read() -> None:
    declared = take_answer_declarations(
        f"{_HTML}\n\n{_MEASURED_JSON}\n{_TONE}", "run-json", psyche_enabled=True
    )

    assert declared.content == _HTML
    assert declared.psyche is not None
    assert (declared.psyche.valence, declared.psyche.arousal) == (0.0, 0.3)
    assert declared.psyche.dominance == -0.4
    assert declared.psyche.emotions == [("serenity", 0.3)]
    assert _done_for("run-json")["expressivity"]["register"] == "careful"


def test_a_self_report_nobody_reads_still_leaves_the_answer() -> None:
    declared = take_answer_declarations(
        f'{_HTML}\n<psyche_eval valence="0.2" quality="0.8"/>', "run-off", psyche_enabled=False
    )

    assert declared.content == _HTML
    assert declared.psyche is None


def test_a_tone_tag_nobody_asked_for_still_leaves_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "expressivity_enabled", False)
    declared = take_answer_declarations(f"{_HTML}\n{_TONE}", "run-faceless", psyche_enabled=False)

    assert declared.content == _HTML
    assert "expressivity" not in _done_for("run-faceless")


def test_a_garbled_nothing_new_leaves_the_answer_but_declares_nothing() -> None:
    """Doubt notifies: silence needs the complete tag, a repaired one is not it."""
    with quiet_run_scope(True):
        complete = take_answer_declarations(
            "Nothing new.\n<lia_nothing_new/>", "run-q1", psyche_enabled=False
        )
        garbled = take_answer_declarations(
            "Nothing new.\nlia_nothing_new", "run-q2", psyche_enabled=False
        )

    assert complete.content == garbled.content == "Nothing new."
    assert _done_for("run-q1")["nothing_new"] is True
    assert "nothing_new" not in _done_for("run-q2")


def test_a_repaired_envelope_is_said() -> None:
    with structlog.testing.capture_logs() as captured:
        take_answer_declarations(f"{_HTML}\n{_MEASURED_JSON}", "run-said", psyche_enabled=True)

    repaired = [entry for entry in captured if entry["event"] == "answer_declaration_repaired"]
    assert repaired == [
        {
            "event": "answer_declaration_repaired",
            "log_level": "info",
            "run_id": "run-said",
            "declaration": "psyche_eval",
            "form": "object",
        }
    ]


def test_a_declaration_left_in_place_is_said() -> None:
    content = f'<div class="lia-response"><p>Ok.</p></div>{_MEASURED_JSON}'
    with structlog.testing.capture_logs() as captured:
        declared = take_answer_declarations(content, "run-left", psyche_enabled=True)

    assert declared.content == content
    suspected = [entry for entry in captured if entry["event"] == "answer_declaration_suspected"]
    assert [entry["declarations"] for entry in suspected] == [["psyche_eval"]]


def test_a_reader_that_fails_costs_the_declaration_never_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(_attributes: object) -> None:
        raise ValueError("unreadable")

    monkeypatch.setattr(PsycheEngine, "appraisal_from_attributes", staticmethod(fail))
    declared = take_answer_declarations(
        f'{_HTML}\n<psyche_eval valence="0.2"/>', "run-fail", psyche_enabled=True
    )

    assert declared.content == _HTML
    assert declared.psyche is None


class TestEveryDeclarationIsAskedForAndPlacedOnce:
    """Each instruction says what its declaration means; ONE rule says where they go.

    Measured 2026-12-13: the psyche instruction claimed « the very end of your
    response » and the tone instruction « a new line immediately following the
    response body » — two instructions for one last line, and the declaration
    squeezed between them was the one the model garbled, every time.
    """

    @staticmethod
    def _prompt(*, psyche: bool) -> str:
        return inject_answer_declarations(_PROMPT, psyche_requested=psyche)

    def test_a_quiet_run_with_a_psyche_is_asked_for_all_three_in_order(self) -> None:
        with quiet_run_scope(True):
            prompt = self._prompt(psyche=True)

        reminder = prompt.index(FINAL_REMINDER_MARKER)
        placement = prompt.index("<declarations_placement>")
        assert placement < reminder
        listed = prompt[placement:reminder]
        assert (
            listed.index("<psyche_eval")
            < listed.index("<lia_tone")
            < listed.index("<lia_nothing_new")
        )
        for marker in ("<psyche_eval", TONE_TAG_MARKER, NOTHING_NEW_TAG_MARKER):
            assert 0 < prompt.index(marker) < placement

    def test_an_ordinary_turn_lists_only_what_it_asks_for(self) -> None:
        prompt = self._prompt(psyche=False)
        listed = prompt[prompt.index("<declarations_placement>") :]

        assert TONE_TAG_MARKER in listed
        assert "<psyche_eval" not in prompt
        assert NOTHING_NEW_TAG_MARKER not in prompt

    def test_a_turn_that_asks_for_nothing_is_left_as_written(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "expressivity_enabled", False)

        assert self._prompt(psyche=False) == _PROMPT

    @pytest.mark.parametrize(
        ("prompt_name", "claims"),
        [
            ("psyche_self_report_instruction", ["very end of your response"]),
            ("expressivity_tone_instruction", ["dedicated final line", "immediately following"]),
            ("routine_nothing_new_instruction", ["very last line"]),
        ],
    )
    def test_no_instruction_claims_the_last_line_for_itself(
        self, prompt_name: str, claims: list[str]
    ) -> None:
        from src.domains.agents.prompts.prompt_loader import load_prompt

        text = str(load_prompt(prompt_name))  # type: ignore[arg-type]
        assert not [claim for claim in claims if claim in text]
        assert "placement" in text
