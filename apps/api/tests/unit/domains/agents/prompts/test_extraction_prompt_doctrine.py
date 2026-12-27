"""Doctrine guards for the two admission prompts (interests, long-term memory).

A prompt is behaviour. These rules were not written from taste: they were
measured on 2026-07-27 against the production database and 45 replayed real
conversation windows, and they moved the noise rate on negatives from 0.50 to
0.00 while keeping recall at 1.00 on a held-out battery. Nothing in the
repository prevents a future rewrite from quietly dropping them — hence these
guards, in the spirit of the existing ``TestMemoryExtractionPromptDoctrine``.

They pin the ADMISSION rules only: what may become an interest or a memory.
They do not freeze wording, and they must never be relaxed to accommodate a
regression — the measurement harness
(``scripts/measure_extraction_selectivity.py``) is the tool for re-tuning.
"""

from __future__ import annotations

from datetime import UTC
from typing import get_args

import pytest

from src.core.constants import (
    DYNAMIC_CONTEXT_MARKER,
    INTEREST_EXTRACTION_MIN_CONFIDENCE_DEFAULT,
)
from src.domains.agents.prompts import load_prompt
from src.domains.agents.services.memory_extraction_context import render_extraction_prompt
from src.domains.memories.protection import pin_at_birth
from src.domains.memories.schemas import MemoryLifetimeType

pytestmark = pytest.mark.unit


def _flat(text: str) -> str:
    """Collapse whitespace so a guard pins doctrine, not line wrapping.

    These prompts are hand-wrapped at ~90 columns; asserting on raw substrings
    would fail the day someone reflows a paragraph without changing a rule.
    """
    return " ".join(text.split())


@pytest.fixture(scope="module")
def interest_prompt() -> str:
    return _flat(str(load_prompt("interest_extraction_prompt")))


@pytest.fixture(scope="module")
def memory_prompt() -> str:
    return _flat(str(load_prompt("memory_extraction_prompt")))


@pytest.fixture(scope="module")
def interest_prompt_raw() -> str:
    return str(load_prompt("interest_extraction_prompt"))


# =============================================================================
# Interests
# =============================================================================


class TestInterestAdmissionDoctrine:
    def test_it_formats_with_the_extractors_exact_kwargs(self, interest_prompt_raw: str) -> None:
        # The runtime calls .format(**kwargs); a placeholder drift crashes the
        # extraction at the first real turn, not here.
        rendered = interest_prompt_raw.format(
            conversation="USER: bonjour",
            existing_interests="- [id=x] escalade (sports)",
            current_datetime="27/07/2026 20:00",
            user_language="French",
            owner_identity="",
        )

        assert "bonjour" in rendered

    @pytest.mark.parametrize(
        "ground",
        ["stated_passion", "own_practice", "prior_knowledge", "deep_dive"],
    )
    def test_each_admissible_ground_is_named(self, interest_prompt: str, ground: str) -> None:
        # A creation must be justifiable by a NAMED ground. Free-form judgement
        # ("it seemed to interest them") is what admitted every passing subject.
        assert ground in interest_prompt

    def test_a_creation_must_quote_the_user(self, interest_prompt: str) -> None:
        assert "evidence" in interest_prompt
        assert "quote the words that carry it" in interest_prompt
        assert "Do not manufacture one you cannot" in interest_prompt

    @pytest.mark.parametrize(
        ("label", "needle"),
        [
            ("the subject of a request", "THE SUBJECT OF A REQUEST"),
            ("a remark about the assistant", "A REMARK ABOUT THE ASSISTANT"),
            ("someone else's taste", "SOMEONE ELSE'S TASTE"),
            ("something tried once", "SOMETHING TRIED ONCE"),
            ("utilitarian and daily actions", "UTILITARIAN AND DAILY ACTIONS"),
            ("what the assistant introduced", "ANYTHING THE ASSISTANT INTRODUCED"),
        ],
    )
    def test_each_exclusion_class_is_stated(
        self, interest_prompt: str, label: str, needle: str
    ) -> None:
        # Classes, not examples: the model must recognise the mistake, not the
        # instance. Each of these mirrors interests the user actually blocked.
        assert needle in interest_prompt, label

    def test_asking_is_framed_as_a_task_not_a_taste(self, interest_prompt: str) -> None:
        assert "ASKING IS A TASK, NOT A TASTE" in interest_prompt

    def test_one_exchange_yields_at_most_one_creation(self, interest_prompt: str) -> None:
        # One production window produced a subject AND one of its facets.
        assert "At most ONE create per exchange" in interest_prompt

    def test_an_update_needs_a_ground_too(self, interest_prompt: str) -> None:
        # Otherwise a tightened `create` is simply displaced into `update`,
        # which consolidates just the same.
        assert "`update` needs a ground too" in interest_prompt

    def test_silence_is_stated_as_a_correct_answer(self, interest_prompt: str) -> None:
        assert "Most exchanges yield `[]`" in interest_prompt

    def test_the_written_confidence_floor_matches_the_enforced_one(
        self, interest_prompt: str
    ) -> None:
        # The prompt's lowest anchor and the SHIPPED floor are one rule
        # expressed twice; if they drift, either legitimate creations are
        # dropped or the floor stops meaning anything. Compared against the
        # constant, not the effective setting: a deployment that tunes its own
        # floor must not turn this doctrine guard red.
        floor = INTEREST_EXTRACTION_MIN_CONFIDENCE_DEFAULT
        assert f"below {floor} → do not create" in interest_prompt
        assert f"{floor} deep dive" in interest_prompt

    def test_the_static_prefix_stays_cacheable(self, interest_prompt_raw: str) -> None:
        # Guarded generally by test_prompt_cache_hygiene; restated here because
        # this prompt's rules live entirely in the cached prefix.
        marker = interest_prompt_raw.find(DYNAMIC_CONTEXT_MARKER)
        assert marker > 0
        assert "stated_passion" in interest_prompt_raw[:marker]


# =============================================================================
# Memory
# =============================================================================


class TestMemoryAdmissionDoctrine:
    """What becomes a memory. The passing facts were opened on 2026-12-21, by decision.

    ADR-415 gave a memory a lifetime while this prompt still refused whatever would not
    outlive its date: measured on three model families, two of them kept one passing fact
    in four. What is refused now is the bare slot, by its nature and not by its date.
    """

    def test_it_formats_with_the_extractors_exact_kwargs(self) -> None:
        rendered = render_extraction_prompt(
            conversation="USER: bonjour",
            existing_memories="None",
            known_relationships=[],
            health_context="",
            zone=UTC,
        )

        assert "bonjour" in rendered

    def test_the_catch_all_clause_stays_closed(self, memory_prompt: str) -> None:
        # "…or useful informations" re-admitted everything the other three
        # criteria excluded. It must not come back.
        assert "useful informations" not in memory_prompt
        assert "LATER, unrelated conversation" in memory_prompt

    def test_the_subject_of_the_exchange_is_excluded(self, memory_prompt: str) -> None:
        assert "The SUBJECT of the exchange" in memory_prompt

    def test_a_strangers_facts_are_excluded(self, memory_prompt: str) -> None:
        # Production stored "X is a man" as a `relationship` — a person with no
        # link to the user is not a memory about the user.
        assert "A third party's own facts" in memory_prompt

    def test_a_universally_true_statement_is_excluded(self, memory_prompt: str) -> None:
        assert "What is true of almost anyone" in memory_prompt

    def test_words_that_are_not_the_users_are_excluded(self, memory_prompt: str) -> None:
        # « Translate: we moved to Lille in September » was stored as the user's own move.
        assert "Words that are not the user's" in memory_prompt

    def test_what_is_being_lived_is_worth_keeping(self, memory_prompt: str) -> None:
        assert "A `passing` fact is as worth keeping as a `lasting` one" in memory_prompt
        assert "something the user lives, prepares or goes through, keep it" in memory_prompt

    def test_what_they_ask_to_be_remembered_is_kept_whoever_wrote_it(
        self, memory_prompt: str
    ) -> None:
        # « Remember this: … » may quote a passage of LIA's answer: two model families of
        # three dropped it in silence, as words that are not the user's.
        assert "What the user asks to be remembered is always kept" in memory_prompt
        assert "whoever wrote it" in memory_prompt
        assert "Asking to be REMINDED of something is an errand" in memory_prompt

    def test_a_secret_is_left_out_even_when_they_ask(self, memory_prompt: str) -> None:
        # A memory goes to the model at every recall, is shown and leaves in the export.
        # A rule that always kept what they ask for kept their passwords too.
        assert "a secret excepted" in memory_prompt
        assert (
            "**A secret, even when they ask** — a password, a bank card's number or PIN, "
            "a one-time code" in memory_prompt
        )

    def test_the_message_is_read_last_and_alone_sets_the_language(self) -> None:
        """What is read last pulls the answer's language, more than any rule stated above.

        With the memories after the message, a Spanish instruction or a German code came
        out in the language of the memories, every time or never, as distant words moved.
        """
        prompt = str(load_prompt("memory_extraction_prompt"))
        assert prompt.index("{existing_memories}") < prompt.index("{conversation}")
        assert "That message alone sets the language of every `content`" in _flat(prompt)
        # « The user's language » reads as the one of everything known about them.
        assert "in the user's language" not in _flat(prompt)

    @pytest.mark.parametrize("lifetime", get_args(MemoryLifetimeType))
    def test_each_lifetime_the_schema_reads_is_explained(
        self, memory_prompt: str, lifetime: str
    ) -> None:
        assert f"- `{lifetime}` —" in memory_prompt

    def test_doubt_reads_as_lasting_in_the_prompt_as_in_the_code(self, memory_prompt: str) -> None:
        # A lasting fact that fades is the grave error; a passing one that stays costs room.
        assert "In doubt between the two, state `lasting`" in memory_prompt
        assert pin_at_birth("personal", None) is True

    def test_a_passing_fact_says_when_with_its_year(self, memory_prompt: str) -> None:
        # Undated, nobody can tell later whether it is over; the wrong year misleads.
        assert "A `passing` fact ALWAYS says when, with the year" in memory_prompt
        assert "What is still ahead comes AFTER the moment the user speaks" in memory_prompt

    def test_a_perishable_world_claim_is_excluded(self, memory_prompt: str) -> None:
        assert "false in a few months" in memory_prompt

    def test_a_recurring_slot_is_a_pattern_not_logistics(self, memory_prompt: str) -> None:
        # The ambiguity cost recall on a child's weekly class: a recurring slot
        # shapes the user's weeks, a one-off does not.
        assert "A RECURRING slot is the opposite" in memory_prompt

    def test_the_look_alike_examples_are_present(self, memory_prompt: str) -> None:
        # Textbook positives only teach "extract"; boundary pairs teach where
        # the boundary is.
        assert "Look-alikes" in memory_prompt

    def test_the_bare_slot_doctrine_survives(self, memory_prompt: str) -> None:
        # Pinned since 2026-07-23 by TestMemoryExtractionPromptDoctrine; the
        # rewrite must not have taken it out.
        lowered = memory_prompt.lower()
        assert "a bare slot or errand" in lowered
        assert "appointment" in lowered and "reservation" in lowered
