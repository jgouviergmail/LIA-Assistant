"""Every JEV threshold is declared once, with its default, bounds and what it judges (ADR-374)."""

import re
from decimal import Decimal
from pathlib import Path

import pytest

from src.domains.llm_config import jev_gates
from src.domains.llm_config.constants import JEV_DECISION_MODEL, LLM_DEFAULTS
from src.domains.llm_config.jev_gates import (
    JEV_GATES,
    GateKind,
    GateScope,
    assert_jev_gates_complete,
    confidence_bucket,
    gate,
    gate_defaults,
    judged_absent,
    judged_scores,
    judgement_bucket,
    passes,
    threshold_refusal,
)
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, NoulAnswer, choice_confidence

pytestmark = pytest.mark.unit

_MIGRATIONS = Path(__file__).resolve().parents[4] / "alembic" / "versions"

# A default changes only with a paid requalification, and it holds for the model version
# it was read on. These are the values read on jev-1.16.0 on 2026-12-18, every gate on its
# own corpora (``scripts/jev_practices/requalify.py``): seven moved from the ones read on
# jev-1.14.0 — the consultation's path (0.92), the radio margin (0.16), the e-mail
# category, alert and reply margin (0.80, 0.80, 0.30), the appointment category (0.80)
# and the memory pin (0.35) — and the others were kept.
#: The version SHIPPED was read on: the one the decision slots run by default (ADR-325
#: amendment 2026-12-18). Moving one without the other fails here.
QUALIFIED_ON = "jev-1.16.0"
SHIPPED = {
    JevUsage.MEETING_TEMPLATE: {"template": "0.85"},
    JevUsage.RADIO_VERIFICATION: {"line_margin": "0.08"},
    JevUsage.CONSULTATION_PATH: {"path": "0.99", "steering": "0.30"},
    JevUsage.CONSULTATION_BOUNDED: {"path": "0.99", "steering": "0.30"},
    JevUsage.HITL_EXCLUSION: {"item": "0.90", "reference_scope": "0.80"},
    JevUsage.HITL_REJECTION: {"rejection": "0.80"},
    JevUsage.MEMORY_REFERENCE_PRESENCE: {"absence": "0.99"},
    JevUsage.PARAMETER_KIND: {"kind": "0.30"},
    JevUsage.EMAIL_CLASSIFICATION: {
        "category": "0.95",
        "priority": "0.80",
        "alert": "0.60",
        "reply_expected": "0.08",
    },
    JevUsage.EVENT_CLASSIFICATION: {"category": "0.93"},
    JevUsage.EXECUTION_MODE: {
        "computed": "0.20",
        "cross_check": "0.50",
        "open_ended": "0.50",
        "named_in_text": "0.48",
    },
    JevUsage.NEWS_CATEGORIES: {"category": "0.30", "commercial": "0.50"},
    JevUsage.MEMORY_PIN: {"lasting": "0.10"},
    JevUsage.STORY_REPEAT: {"repeat": "0.30"},
    JevUsage.PASSAGE_RERANK_OBSERVATION: {"useful": "0.30"},
    JevUsage.PASSAGE_RERANK: {"useful": "0.30"},
    # Read on jev-1.16.0 on 2026-12-22 (qualification record
    # docs/superpowers/qualification/jev-memory-selection-2026-12/README.md).
    JevUsage.MEMORY_SELECTION: {"in_mind": "0.60"},
    JevUsage.PSYCHE_APPRAISAL: {
        "valence": "0.80",
        "energy": "0.80",
        "initiative": "0.80",
        "quality": "0.80",
    },
}


def _choice(choice: str, confidence: float, options: tuple[str, ...]) -> ChoiceAnswer:
    rest = (1 - confidence) / (len(options) - 1)
    return ChoiceAnswer(
        type="choice",
        choice=choice,
        confidence=confidence,
        probabilities={option: confidence if option == choice else rest for option in options},
    )


def test_defaults_equal_shipped_values() -> None:
    declared = {usage: gate_defaults(usage) for usage in JEV_GATES}
    assert declared == {
        usage: {key: Decimal(value) for key, value in gates.items()}
        for usage, gates in SHIPPED.items()
    }


def test_every_decision_slot_runs_by_default_the_version_the_gates_were_read_on() -> None:
    """A threshold holds for the version it was read on: the pair moves together.

    The version is ONE declaration every decision slot names: moving it without reading
    the gates again (``SHIPPED``, ``QUALIFIED_ON``) fails here, and so does a slot that
    names a version of its own.
    """
    assert JEV_DECISION_MODEL == QUALIFIED_ON
    slots = {spec.llm_type for spec in JEV_USAGES.values()}
    assert {LLM_DEFAULTS[slot].model for slot in slots} == {JEV_DECISION_MODEL}
    assert {LLM_DEFAULTS[slot].provider for slot in slots} == {"typesafe"}


def test_the_version_the_slots_run_by_default_reaches_upgraded_instances() -> None:
    """An upgraded instance never replays the seed bundle: a default only the bundle
    knew would read every decision slot as unavailable there, and hand each native
    decision back. Some migration has to carry the model's row."""
    named = re.compile(rf"[\"']{re.escape(QUALIFIED_ON)}[\"']")
    carriers = [
        path.name
        for path in sorted(_MIGRATIONS.glob("*.py"))
        if "INSERT INTO llm_models" in (text := path.read_text(encoding="utf-8"))
        and named.search(text)
    ]
    assert carriers, f"no migration inserts {QUALIFIED_ON} into the catalogue"


def test_bounds_hold_the_default_and_are_published() -> None:
    for usage, gates in JEV_GATES.items():
        for declared in gates:
            assert declared.minimum <= declared.default <= declared.maximum, (usage, declared.key)
    by_key = {(u, g.key): g for u, gates in JEV_GATES.items() for g in gates}
    assert (
        by_key[(JevUsage.PARAMETER_KIND, "kind")].minimum,
        by_key[(JevUsage.PARAMETER_KIND, "kind")].maximum,
    ) == (Decimal("0.10"), Decimal("1.00"))
    radio = by_key[(JevUsage.RADIO_VERIFICATION, "line_margin")]
    assert (radio.kind, radio.scope, radio.minimum, radio.maximum) == (
        GateKind.MARGIN,
        GateScope.ALL,
        Decimal("0.02"),
        Decimal("0.40"),
    )
    assert by_key[(JevUsage.HITL_EXCLUSION, "item")].scope is GateScope.ALL
    # A reply is expected from p >= 1 - margin and not expected up to p <= margin.
    reply = by_key[(JevUsage.EMAIL_CLASSIFICATION, "reply_expected")]
    assert (reply.kind, reply.scope, reply.minimum, reply.maximum) == (
        GateKind.MARGIN,
        GateScope.EACH,
        Decimal("0.05"),
        Decimal("0.50"),
    )
    assert reply.judges("i3_reply", None) and not reply.judges("i3_priority", None)


@pytest.mark.parametrize("usage", [JevUsage.CONSULTATION_PATH, JevUsage.CONSULTATION_BOUNDED])
def test_a_consultation_concludes_through_two_keys(usage: JevUsage) -> None:
    path, steering = gate(usage, "path"), gate(usage, "steering")
    assert path.kind is GateKind.CHOICE_CONFIDENCE and path.excluded == frozenset({"other"})
    assert (steering.kind, steering.scope, steering.minimum, steering.maximum) == (
        GateKind.MARGIN,
        GateScope.EACH,
        Decimal("0.05"),
        Decimal("0.50"),
    )
    # Each key reads its own answer: the listing chosen never lands under the margin, and
    # the steering Noul never under the confidence.
    assert steering.judges("steering", None) and not steering.judges("selection", "email_recent")
    assert path.judges("selection", "email_recent") and not path.judges("steering", None)


def test_a_condition_is_absent_only_when_decided_and_leaning_no() -> None:
    usage, key = JevUsage.CONSULTATION_PATH, "steering"
    assert judged_absent({}, usage, key, 0.05)
    # The margin itself concludes (compared exactly); one hundredth past it is undecided.
    assert judged_absent({}, usage, key, 0.30)
    assert not judged_absent({}, usage, key, 0.31)
    # Decided, but PRESENT: a margin also concludes near 1.
    assert not judged_absent({}, usage, key, 0.97)
    # The operation's own margin decides, not the default.
    assert judged_absent({key: Decimal("0.45")}, usage, key, 0.40)
    assert not judged_absent({key: Decimal("0.10")}, usage, key, 0.20)
    # At the widest margin a coin flip is « decided » and still never leans no.
    assert not judged_absent({key: Decimal("0.50")}, usage, key, 0.50)


def test_a_margin_compares_exactly() -> None:
    radio = next(iter(JEV_GATES[JevUsage.RADIO_VERIFICATION]))
    # In floating point 0.82 >= 1 - 0.18 is False (measured 2026-11-06).
    assert 0.82 < 1 - 0.18
    assert passes(radio, 0.82, Decimal("0.18"))
    assert passes(radio, 0.18, Decimal("0.18"))
    assert not passes(radio, 0.5, Decimal("0.18"))
    assert not passes(radio, 0.19, Decimal("0.18"))


def test_a_confidence_threshold_is_inclusive_and_exact() -> None:
    gate = next(iter(JEV_GATES[JevUsage.MEETING_TEMPLATE]))
    assert passes(gate, 0.85, Decimal("0.85"))
    assert not passes(gate, 0.8499999999999999, Decimal("0.85"))


@pytest.mark.parametrize(
    ("value", "refusal"),
    [
        (Decimal("0.80"), None),
        (Decimal("0.8000"), None),
        (Decimal("1"), None),
        (Decimal("0.805"), "precision"),
        (Decimal("0.49"), "out_of_bounds"),
        (Decimal("1.01"), "out_of_bounds"),
        (Decimal("NaN"), "not_finite"),
        (Decimal("Infinity"), "not_finite"),
    ],
)
def test_one_predicate_admits_a_threshold_for_both_doors(
    value: Decimal, refusal: str | None
) -> None:
    """The screen's write and a stored row's read refuse exactly the same values."""
    assert threshold_refusal(gate(JevUsage.EMAIL_CLASSIFICATION, "priority"), value) == refusal


@pytest.mark.parametrize(
    ("usage", "key", "score", "bucket"),
    [
        (JevUsage.EMAIL_CLASSIFICATION, "priority", 0.29, 29),
        (JevUsage.EMAIL_CLASSIFICATION, "priority", 1.0, 100),
        (JevUsage.EMAIL_CLASSIFICATION, "priority", 0.0, 0),
        (JevUsage.EMAIL_CLASSIFICATION, "priority", 0.999, 99),
        # A margin's judgement lands at its distance to a certain answer, rounded up.
        (JevUsage.RADIO_VERIFICATION, "line_margin", 0.0, 0),
        (JevUsage.RADIO_VERIFICATION, "line_margin", 1.0, 0),
        (JevUsage.RADIO_VERIFICATION, "line_margin", 0.84, 16),
        (JevUsage.RADIO_VERIFICATION, "line_margin", 0.155, 16),
        (JevUsage.RADIO_VERIFICATION, "line_margin", 0.5, 50),
        (JevUsage.EMAIL_CLASSIFICATION, "priority", float("nan"), None),
    ],
)
def test_a_judgement_lands_in_its_exact_bucket(
    usage: JevUsage, key: str, score: float, bucket: int | None
) -> None:
    assert judgement_bucket(gate(usage, key), score) == bucket


def test_a_confidence_bucket_is_the_exact_floor_of_its_decimal() -> None:
    """In floating point 0.29 * 100 is 28.999999999999996: the bucket reads the decimal."""
    assert 0.29 * 100 < 29
    assert [confidence_bucket(s) for s in (0.29, 0.57, 1.0, 0.0)] == [29, 57, 100, 0]
    assert confidence_bucket(float("inf")) is None


def test_a_bucket_concludes_exactly_when_its_score_passes() -> None:
    """The share concluded at a threshold is computed from buckets alone, exactly.

    The screen reads the rule « a confidence concludes from bucket t × 100 up, a margin
    up to bucket m × 100 »; it must agree with ``passes`` at every threshold it offers,
    for scores on the hundredth and between them.
    """
    scores = sorted(
        {i / 1000 for i in range(1001)}
        | {i / 100 + delta for i in range(101) for delta in (-1e-9, 1e-9)}
        | {0.8499999999999999, 0.82, 0.18, 0.155, 0.845}
    )
    scores = [s for s in scores if 0.0 <= s <= 1.0]
    for gates in JEV_GATES.values():
        for candidate in gates:
            low, high = int(candidate.minimum * 100), int(candidate.maximum * 100)
            for hundredths in range(low, high + 1):
                threshold = Decimal(hundredths) / 100
                for score in scores:
                    bucket = judgement_bucket(candidate, score)
                    assert bucket is not None
                    concludes = (
                        bucket <= hundredths
                        if candidate.kind is GateKind.MARGIN
                        else bucket >= hundredths
                    )
                    assert concludes == passes(candidate, score, threshold), (
                        candidate.key,
                        score,
                        threshold,
                    )


def test_registry_complete_at_boot() -> None:
    assert_jev_gates_complete()
    assert set(JEV_GATES) == set(JevUsage)
    for gates in JEV_GATES.values():
        keys = [gate.key for gate in gates]
        assert len(keys) == len(set(keys))


def test_the_boot_refuses_a_usage_left_without_a_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every usage decides or observes through a declared gate: one left out of the gates
    stops the boot, it is never served with no threshold. The extraction observers, the
    only usages that held none, were retired on 2026-12-23."""
    incomplete = {
        usage: gates for usage, gates in JEV_GATES.items() if usage is not JevUsage.MEMORY_PIN
    }
    monkeypatch.setattr(jev_gates, "JEV_GATES", incomplete)

    with pytest.raises(RuntimeError, match="declares its gates"):
        assert_jev_gates_complete()


def test_the_boot_refuses_a_gate_declared_for_no_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    """« And only those »: a gate filed under a name the registry does not hold is refused
    like a usage with none."""
    kept = {usage: gates for usage, gates in JEV_GATES.items() if usage is not JevUsage.MEMORY_PIN}
    stray = {**kept, "a_usage_nobody_declared": JEV_GATES[JevUsage.MEMORY_PIN]}
    monkeypatch.setattr(jev_gates, "JEV_GATES", stray)

    with pytest.raises(RuntimeError, match="declares its gates"):
        assert_jev_gates_complete()


def test_each_answer_is_filed_under_the_gate_that_judges_it() -> None:
    category = ("unknown", "professional", "personal", "spam", "phishing_scam")
    priority = ("unknown", "normal", "urgent", "critical")
    answers = {
        "i0_category": _choice("professional", 0.9, category),
        "i0_priority": _choice("critical", 0.95, priority),
        "i1_category": _choice("phishing_scam", 0.7, category),
        "i1_priority": _choice("unknown", 1.0, priority),
    }
    scores = judged_scores(JevUsage.EMAIL_CLASSIFICATION, answers, {})
    # The classification judges the provider's confidence bounded by the concentration.
    expected = [
        ("category", choice_confidence(answers["i0_category"])),
        ("alert", choice_confidence(answers["i0_priority"])),
        ("alert", choice_confidence(answers["i1_category"])),
    ]
    assert sorted(scores) == sorted(expected)
    assert expected[0][1] < 0.9  # bounded: n=5, p=0.9 gives a 0.875 concentration


def test_a_score_is_judged_by_its_confidence_and_only_by_a_confidence_gate() -> None:
    from src.domains.llm_config.jev_gates import JevGate, gate_score
    from src.infrastructure.llm.typesafe_client import ScoreAnswer

    answer = ScoreAnswer(
        type="score", score=0.1, confidence=0.83, probabilities={"0": 0.9, "1": 0.1}
    )
    confidence = JevGate(
        "level",
        GateKind.CHOICE_CONFIDENCE,
        Decimal("0.8"),
        Decimal("0.5"),
        Decimal("1"),
        GateScope.EACH,
        r"level",
    )
    margin = JevGate(
        "level",
        GateKind.MARGIN,
        Decimal("0.2"),
        Decimal("0.02"),
        Decimal("0.5"),
        GateScope.EACH,
        r"level",
    )
    assert gate_score(confidence, answer) == 0.83
    assert gate_score(margin, answer) is None


def test_an_answer_that_cannot_conclude_is_not_a_judgement() -> None:
    options = ("absent", "preserve")
    assert (
        judged_scores(
            JevUsage.MEMORY_REFERENCE_PRESENCE, {"selection": _choice("preserve", 1.0, options)}, {}
        )
        == []
    )
    assert judged_scores(
        JevUsage.MEMORY_REFERENCE_PRESENCE, {"selection": _choice("absent", 0.99, options)}, {}
    ) == [("absence", 0.99)]
    nouls = {"line0": NoulAnswer(type="noul", noul=0.9), "line1": NoulAnswer(type="noul", noul=0.1)}
    assert sorted(judged_scores(JevUsage.RADIO_VERIFICATION, {}, nouls)) == [
        ("line_margin", 0.1),
        ("line_margin", 0.9),
    ]
