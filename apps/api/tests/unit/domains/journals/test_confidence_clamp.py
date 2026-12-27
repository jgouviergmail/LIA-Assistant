"""Epistemic clamp on journal confidence (audit B-06, lot 2).

The ``JournalEntryConfidence`` contract says high = "confirmed by repeated
evidence", transitions "based on the visible evidence_count" — yet prod held
six entries at ``confidence=high`` with ``evidence_count=0`` everywhere: the
LLM promoted without proof and nothing stopped it. The clamp makes the
docstring true in code: an L0/L1 directive cannot hold ``high`` while its
``evidence_count`` is zero (demoted to ``medium``, logged, counted). L2/L3
stay free — their evidence is cross-entry convergence, not a reaction
counter.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.journals.constants import JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN
from src.domains.journals.evidence import carried_confidence, evidence_carries_high
from src.domains.journals.models import (
    JournalEntryConfidence,
)
from src.domains.journals.service import JournalService, _clamp_confidence

pytestmark = pytest.mark.unit

#: The bar of « high », read from the code: a test never restates it.
ENOUGH = JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN


def _service() -> JournalService:
    service = JournalService(MagicMock())
    service.repo = MagicMock()
    service.repo.create = AsyncMock(side_effect=lambda e: e)
    return service


class TestUpdateClamp:
    def test_l1_high_without_evidence_is_demoted(self) -> None:
        assert _clamp_confidence("high", "L1", 0, "update") == "medium"

    def test_l1_high_with_repeated_evidence_is_accepted(self) -> None:
        assert _clamp_confidence("high", "L1", 2, "update") == "high"

    def test_first_reaction_cannot_certify_repeated_evidence(self) -> None:
        assert _clamp_confidence("high", "L1", 1, "update") == "medium"

    def test_contradicted_rule_is_low_even_after_positive_evidence(self) -> None:
        assert _clamp_confidence("high", "L1", 10, "update", contradiction_count=1) == "low"

    def test_l2_high_without_reactions_is_accepted(self) -> None:
        assert _clamp_confidence("high", "L2", 0, "update") == "high"

    def test_low_and_medium_pass_through_without_contradictions(self) -> None:
        assert _clamp_confidence("low", "L1", 0, "update") == "low"
        assert _clamp_confidence("medium", "L1", 0, "update") == "medium"

    def test_the_bar_of_high_is_the_published_constant(self) -> None:
        assert _clamp_confidence("high", "L1", ENOUGH - 1, "update") == "medium"
        assert _clamp_confidence("high", "L1", ENOUGH, "update") == "high"


class TestConfidenceFollowsCertifiedEvidence:
    """A confirmation raises a rule to the confidence its evidence carries, unasked.

    Counted in production on 2026-12-22: six directives held two certified
    confirmations or more and none was « high » — it was granted only to a model that
    thought of asking (ADR-079 amendment 2026-12-22).
    """

    @pytest.mark.parametrize("level", ["L0", "L1"])
    def test_an_observation_or_a_directive_is_carried_by_its_evidence(self, level: str) -> None:
        assert evidence_carries_high(level, ENOUGH, 0)
        assert not evidence_carries_high(level, ENOUGH - 1, 0)

    def test_one_contradiction_carries_nothing(self) -> None:
        assert not evidence_carries_high("L1", ENOUGH + 5, 1)

    @pytest.mark.parametrize("level", ["L2", "L3"])
    def test_a_pattern_or_a_facet_is_not_bound_to_a_reaction_counter(self, level: str) -> None:
        """Their evidence is the convergence of their supports (audit B-06)."""
        assert not evidence_carries_high(level, ENOUGH + 5, 0)

    def test_a_confirmation_that_names_no_confidence_takes_what_the_evidence_carries(
        self,
    ) -> None:
        for held in ("low", "medium"):
            assert carried_confidence(None, held, "L1", "evidence", ENOUGH, 0) == "high"

    def test_a_first_confirmation_changes_no_confidence(self) -> None:
        """Below the bar nothing moves: a hypothesis stays one until it is seen again."""
        assert carried_confidence(None, "low", "L1", "evidence", ENOUGH - 1, 0) == "low"
        assert carried_confidence(None, "medium", "L0", "evidence", ENOUGH - 1, 0) == "medium"

    def test_an_update_that_states_no_confirmation_keeps_the_confidence_held(self) -> None:
        """A title edited, a manual change: the evidence is there, nobody stated one."""
        assert carried_confidence(None, "medium", "L1", None, ENOUGH + 3, 0) == "medium"

    def test_a_contradiction_never_asks_for_high(self) -> None:
        assert carried_confidence(None, "medium", "L1", "contradiction", ENOUGH, 1) == "medium"

    def test_a_confidence_the_caller_names_is_the_callers(self) -> None:
        """Lowering a rule it doubts stays the caller's right, evidence or not."""
        assert carried_confidence("low", "medium", "L1", "evidence", ENOUGH, 0) == "low"
        assert carried_confidence("medium", "low", "L1", "evidence", ENOUGH, 0) == "medium"

    def test_a_pattern_keeps_the_confidence_it_holds(self) -> None:
        assert carried_confidence(None, "medium", "L2", "evidence", ENOUGH + 5, 0) == "medium"


@pytest.fixture(autouse=True)
def stub_persistence_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.domains.journals.service.lock_journal_owner", AsyncMock())
    monkeypatch.setattr("src.domains.journals.service.mark_journal_changed", AsyncMock())


class TestCreateClamp:
    async def test_created_l1_cannot_be_born_high(self) -> None:
        """A fresh directive has zero evidence by definition."""
        with patch(
            "src.domains.journals.service._generate_dual_embeddings",
            AsyncMock(return_value=(None, None)),
        ):
            created = await _service().create_entry(
                user_id=uuid4(),
                theme="learnings",
                title="t",
                content="c",
                confidence="high",
                level="L1",
            )
        assert created.confidence == JournalEntryConfidence.MEDIUM.value

    async def test_created_l2_may_be_born_high(self) -> None:
        with patch(
            "src.domains.journals.service._generate_dual_embeddings",
            AsyncMock(return_value=(None, None)),
        ):
            created = await _service().create_entry(
                user_id=uuid4(),
                theme="learnings",
                title="t",
                content="c",
                confidence="high",
                level="L2",
            )
        assert created.confidence == JournalEntryConfidence.HIGH.value
