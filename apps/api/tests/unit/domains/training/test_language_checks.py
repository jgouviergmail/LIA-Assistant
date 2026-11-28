"""What a language model answered is checked locally: unsupported parts go, nothing is rescued."""

from typing import Any
from uuid import uuid4

import pytest

from src.domains.language_learning import fsrs
from src.domains.training.errors import InvocationRefused
from src.domains.training.language_checks import (
    acoustic_claim,
    check_card,
    check_debrief,
    check_drill,
    check_grading,
    check_partner,
    grade_drill,
)
from src.domains.training.language_outputs import (
    DrillGrading,
    LanguageDebrief,
    PartnerReply,
)
from src.domains.training.language_publication import drill_ratings, practice_command
from src.domains.training.language_schemas import DrillAnswer
from tests.helpers.language_sessions import card, closed_items, drill, item, profile, turn

pytestmark = pytest.mark.unit


def _debrief(**overrides: Any) -> LanguageDebrief:
    fields: dict[str, Any] = {
        "summary": "La communication est passée.",
        "next_steps": ["Rejoue la scène au niveau B1."],
        "challenge": "right",
    }
    return LanguageDebrief.model_validate({**fields, **overrides})


@pytest.mark.parametrize(
    "text",
    [
        "Your pronunciation of « binario » was clear.",
        "Ton accent est très léger.",
        "Tu as bien prononcé le mot.",
        "Deine Aussprache ist gut.",
        "Tu pronunciación mejoró.",
        "La tua pronuncia è chiara.",
        "你的发音很标准。",
    ],
)
def test_a_claim_about_how_the_learner_sounded_is_recognised_in_every_language(
    text: str,
) -> None:
    assert acoustic_claim(text)


@pytest.mark.parametrize(
    "text",
    [
        "Il manque l'accent aigu sur « café ».",
        "Attention à l'accent grave de « où ».",
        "The stress falls on the second syllable of « binario ».",
        "Le mot « pronunciation » s'écrit sans o.",
        "Usa il congiuntivo dopo « penso che ».",
    ],
)
def test_spelling_accents_and_grammar_are_not_claims_about_sound(text: str) -> None:
    assert not acoustic_claim(text)


def test_a_partners_note_survives_only_inline_quoting_the_last_learner_turn() -> None:
    last = turn("Io voglio cambiare il biglietto.")
    note = {"quote": "Io voglio", "correction": "Vorrei", "explanation": "Plus poli."}
    reply = PartnerReply(text="Certo, per quale treno?", note=note)
    inline = profile(corrections="inline")
    assert check_partner(reply, inline, last).note == reply.note
    assert check_partner(reply, profile(), last).note is None
    assert check_partner(reply, inline, None).note is None
    stray = PartnerReply(text="Certo.", note={**note, "quote": "Tu vuoi"})
    assert check_partner(stray, inline, last).note is None
    heard = PartnerReply(text="Certo.", note={**note, "explanation": "Ta prononciation est floue."})
    assert check_partner(heard, inline, last).note is None
    assert check_partner(reply, inline, last).text == "Certo, per quale treno?"


def test_a_debrief_keeps_only_what_the_learners_own_words_support() -> None:
    said = turn("Vorrei cambiare il biglietto per stasera, quanto costa il supplemento?")
    partner = turn("Dieci euro.", speaker="actor", sequence=2)
    words = said.text
    answer = _debrief(
        objectives=[
            {"index": 0, "verdict": "met", "evidence_id": str(said.id), "quote": "Vorrei cambiare"},
            {"index": 1, "verdict": "met", "evidence_id": str(partner.id), "quote": "Dieci euro"},
            {"index": 2, "verdict": "partial", "evidence_id": str(said.id), "quote": "invented"},
        ],
        strengths=[
            {"evidence_id": str(said.id), "quote": "Vorrei", "comment": "Forme polie."},
            {"evidence_id": str(said.id), "quote": "Vorrei", "comment": "Your accent was fine."},
        ],
        corrections=[
            {
                "evidence_id": str(said.id),
                "quote": "per stasera",
                "corrected": "per questa sera",
                "explanation": "Plus courant à l'écrit.",
                "category": "vocabulary",
                "severity": "minor",
            },
            {
                "evidence_id": str(said.id),
                "quote": "not in the turn",
                "corrected": "x",
                "explanation": "Inventé.",
                "category": "grammar",
                "severity": "minor",
            },
        ],
        vocabulary=[
            {"term": "il supplemento", "gloss": "le supplément", "kind": "word"},
            {"term": "Il Supplemento ", "gloss": "doublon", "kind": "word"},
        ],
        culture_note="Votre intonation était naturelle.",
    )
    kept = check_debrief(answer, profile(), card(), [said, partner])
    assert [o.verdict for o in kept.objectives] == ["met", "no_evidence", "no_evidence"]
    assert [s.comment for s in kept.strengths] == ["Forme polie."]
    assert [c.quote for c in kept.corrections] == ["per stasera"]
    assert [v.term for v in kept.vocabulary] == ["il supplemento"]
    assert kept.culture_note == "" and words in said.text


def test_an_objective_keeps_its_proven_verdict_but_not_a_comment_about_sound() -> None:
    said = turn("Vorrei cambiare il biglietto.")
    answer = _debrief(
        objectives=[
            {
                "index": 0,
                "verdict": "met",
                "evidence_id": str(said.id),
                "quote": "Vorrei cambiare",
                "comment": "Ton accent est parfait.",
            }
        ]
    )
    first = check_debrief(answer, profile(), card(), [said]).objectives[0]
    assert (first.verdict, first.comment, first.quote) == ("met", "", "Vorrei cambiare")


def test_a_debrief_has_one_verdict_per_card_objective_and_none_without_a_card() -> None:
    said = turn("Buonasera.")
    assert len(check_debrief(_debrief(), profile(), card(), [said]).objectives) == 3
    assert check_debrief(_debrief(), profile(), None, [said]).objectives == []


def test_a_reuse_counts_only_when_the_quoted_words_hold_the_entrys_term() -> None:
    entry, other, tried = uuid4(), uuid4(), uuid4()
    targets = [
        {"entry_id": str(entry), "term": "il binario", "gloss": "le quai"},
        {"entry_id": str(other), "term": "la coincidenza", "gloss": "la correspondance"},
        {"entry_id": str(tried), "term": "il treno", "gloss": "le train"},
    ]
    review = profile(activity="review", review_targets=targets)
    said = turn("Da quale Binario parte la treno?")
    claims = [
        (entry, "correct", "Binario"),
        (other, "attempted", "parte"),
        (tried, "attempted", "la treno"),
    ]
    answer = _debrief(
        reuse=[
            {
                "entry_id": str(target),
                "verdict": verdict,
                "evidence_id": str(said.id),
                "quote": quote,
            }
            for target, verdict, quote in claims
        ]
    )
    kept = {r.entry_id: r.verdict for r in check_debrief(answer, review, card(), [said]).reuse}
    assert kept == {entry: "correct", other: "not_used", tried: "attempted"}


def test_a_debrief_summary_about_how_the_learner_sounded_is_refused() -> None:
    with pytest.raises(InvocationRefused, match="training_feedback_unsupported"):
        check_debrief(
            _debrief(summary="Ta prononciation est excellente."), profile(), card(), [turn("Ciao")]
        )


def test_next_steps_about_how_the_learner_sounded_are_dropped_and_none_left_is_refused() -> None:
    said = turn("Buonasera.")
    mixed = _debrief(
        next_steps=["Travaille ta prononciation du r.", "Rejoue la scène du guichet."],
        grammar_focus={
            "title": "Le conditionnel",
            "explanation": "Ton accent est bon, mais le conditionnel manque.",
            "examples": ["Vorrei un biglietto."],
        },
    )
    kept = check_debrief(mixed, profile(), card(), [said])
    assert kept.next_steps == ["Rejoue la scène du guichet."] and kept.grammar_focus is None
    with pytest.raises(InvocationRefused, match="training_feedback_unsupported"):
        check_debrief(
            _debrief(next_steps=["Ta prononciation est à revoir."]), profile(), card(), [said]
        )


def test_a_card_keeps_one_entry_per_term_and_refuses_too_few_words() -> None:
    doubled = card().vocabulary + [
        card().vocabulary[0].model_copy(update={"term": " IL BIGLIETTO"})
    ]
    assert len(check_card(card(vocabulary=doubled)).vocabulary) == 4
    thin = card().vocabulary[:3] + [card().vocabulary[0]]
    with pytest.raises(InvocationRefused, match="training_invalid_answer"):
        check_card(card(vocabulary=thin))


def test_an_exercise_set_keeps_answerable_items_and_its_sessions_entries_only() -> None:
    entry, foreign = uuid4(), uuid4()
    targets = [{"entry_id": str(entry), "term": "il binario", "gloss": "le quai"}]
    session = profile(activity="drill", situation=None, focus="Le quai", review_targets=targets)
    items = [
        *closed_items(entry),
        item("cloze", "No gap here.", ["x"]),
        item("choice", "Quale?", ["d"], choices=["a", "b", "c"]),
        item("reorder", "no separators", ["x"]),
        item("cloze", "Il ___ è qui.", ["binario"], entry_id=foreign),
        item("cloze", "Il ___ parte.", ["treno"], choices=["stray"]),
        *[item("translate", f"Phrase {n}.", [f"Frase {n}."]) for n in range(4)],
    ][:12]
    kept = check_drill(drill(*items), session)
    texts = [kept_item.text for kept_item in kept.items]
    assert "No gap here." not in texts and "Quale?" in texts and "no separators" not in texts
    assert kept.items[0].entry_id == entry
    assert all(kept_item.entry_id != foreign for kept_item in kept.items)
    assert all(kept_item.choices == [] for kept_item in kept.items if kept_item.kind != "choice")
    assert sum(1 for kept_item in kept.items if kept_item.kind == "translate") <= 3


def test_an_exercise_set_left_with_too_few_items_is_refused() -> None:
    session = profile(activity="drill", situation=None, focus="Le quai")
    broken = [item("cloze", f"No gap {n}.", ["x"]) for n in range(3)]
    with pytest.raises(InvocationRefused, match="training_invalid_answer"):
        check_drill(drill(*closed_items()[:3], *broken), session)


def test_closed_items_are_graded_at_once_and_a_written_translation_waits_for_the_coach() -> None:
    sets = drill(
        *closed_items()[:5],
        item("translate", "Le train part.", ["Il treno parte."]),
        item("translate", "Je pars.", ["Parto."]),
    )
    graded = grade_drill(
        sets, {0: "Perso", 1: "la binaria", 2: "il treno è partito", 5: "Il treno parte"}, "it"
    )
    by_index = {answer.index: answer for answer in graded}
    assert by_index[0].grade == "exact" and by_index[1].grade == "wrong"
    assert by_index[3].grade == "wrong" and by_index[3].given == ""
    assert by_index[5].grade == "pending" and by_index[5].awaits_coach
    assert by_index[6].grade == "wrong"


def test_the_coach_grades_waiting_translations_only_and_never_how_one_sounded() -> None:
    answers = [
        DrillAnswer(index=0, given="perso", grade="exact"),
        DrillAnswer(index=4, given="Voglio un biglietto.", grade="pending"),
        DrillAnswer(index=5, given="Il treno parte.", grade="pending"),
    ]
    grading = DrillGrading(
        items=[
            {"index": 0, "verdict": "incorrect", "explanation": "Pas une traduction."},
            {"index": 4, "verdict": "partial", "correction": "Vorrei", "explanation": "Plus poli."},
            {"index": 5, "verdict": "correct", "explanation": "Ta prononciation est parfaite."},
        ]
    )
    graded = {answer.index: answer for answer in check_grading(grading, answers)}
    assert graded[0].verdict is None and graded[4].verdict == "partial"
    assert graded[5].verdict is None and graded[5].awaits_coach
    assert not graded[4].awaits_coach
    with pytest.raises(InvocationRefused, match="training_feedback_unsupported"):
        check_grading(DrillGrading(items=[grading.items[0]]), answers)


def test_an_entry_is_rated_by_its_worst_item_once_every_item_is_graded() -> None:
    first, second = uuid4(), uuid4()
    sets = drill(
        *closed_items(first)[:5],
        item("cloze", "Ho ___ il treno.", ["preso"], entry_id=first),
        item("translate", "Le quai.", ["Il binario."], entry_id=second),
        item("translate", "J'ai pris le train.", ["Ho preso il treno."], entry_id=first),
    )
    answers = [
        DrillAnswer(index=0, given="perso", grade="exact"),
        DrillAnswer(index=5, given="presso", grade="typo"),
        DrillAnswer(index=6, given="Il binario.", grade="pending"),
        DrillAnswer(index=7, given="Ho preso il treno.", grade="pending"),
    ]
    assert drill_ratings(sets, answers) == {}
    answers[2] = answers[2].model_copy(update={"verdict": "incorrect"})
    assert drill_ratings(sets, answers) == {second: fsrs.AGAIN}
    answers[3] = answers[3].model_copy(update={"verdict": "correct"})
    assert drill_ratings(sets, answers) == {first: fsrs.HARD, second: fsrs.AGAIN}


def test_an_entrys_use_has_one_identity_per_session_and_mode() -> None:
    attempt, entry = uuid4(), uuid4()
    assert practice_command(attempt, "context", entry) == practice_command(
        attempt, "context", entry
    )
    assert practice_command(attempt, "context", entry) != practice_command(attempt, "drill", entry)
    assert practice_command(attempt, "context", entry) != practice_command(
        uuid4(), "context", entry
    )
