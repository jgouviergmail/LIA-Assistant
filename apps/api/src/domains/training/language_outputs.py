"""What a language model call may answer, and the bounds a validator enforces on it.

Every field is bounded here and published to the model through its JSON schema, so what a
validator can refuse, its producer could read (ADR-184); a long free-text field's bound is
also stated in the words of its prompt, from the same constant, because a model writing
prose does not count against a ``maxLength``. An optional part or a list item outside its
bound leaves the answer, never the answer itself (``tolerant``). A situation card's partner
brief and the partner's gender are the partner's alone (``PARTNER_ONLY``): they never leave
the server.
"""

from typing import Annotated, Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from src.core.constants import (
    LANGUAGE_CARD_BRIEF_MAX_CHARS,
    LANGUAGE_CARD_CULTURE_MAX,
    LANGUAGE_CARD_OBJECTIVES_MAX,
    LANGUAGE_CARD_OBJECTIVES_MIN,
    LANGUAGE_CARD_PARTNER_NAME_MAX_CHARS,
    LANGUAGE_CARD_PARTNER_ROLE_MAX_CHARS,
    LANGUAGE_CARD_SETTING_MAX_CHARS,
    LANGUAGE_CARD_STARTER_MAX_CHARS,
    LANGUAGE_CARD_VOCABULARY_MAX,
    LANGUAGE_CARD_VOCABULARY_MIN,
    LANGUAGE_DEBRIEF_CORRECTIONS_MAX,
    LANGUAGE_DEBRIEF_NEXT_STEPS_MAX,
    LANGUAGE_DEBRIEF_STRENGTHS_MAX,
    LANGUAGE_DEBRIEF_UPGRADES_MAX,
    LANGUAGE_DEBRIEF_VOCABULARY_MAX,
    LANGUAGE_DRILL_ANSWERS_MAX,
    LANGUAGE_DRILL_CHOICES_MAX,
    LANGUAGE_DRILL_FOCUS_MAX_CHARS,
    LANGUAGE_DRILL_ITEMS_MAX,
    LANGUAGE_DRILL_ITEMS_MIN,
    LANGUAGE_DRILL_PROMPT_MAX_CHARS,
    LANGUAGE_DRILL_TITLE_MAX_CHARS,
    LANGUAGE_EXAMPLE_MAX_CHARS,
    LANGUAGE_GLOSS_MAX_CHARS,
    LANGUAGE_GRAMMAR_EXAMPLES_MAX,
    LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS,
    LANGUAGE_GRAMMAR_TITLE_MAX_CHARS,
    LANGUAGE_HELP_ANSWER_MAX_CHARS,
    LANGUAGE_HELP_EXAMPLES_MAX,
    LANGUAGE_LINE_MAX_CHARS,
    LANGUAGE_NOTE_MAX_CHARS,
    LANGUAGE_REVIEW_TARGETS_MAX,
    LANGUAGE_TERM_MAX_CHARS,
    TRAINING_FEEDBACK_MAX_CHARS,
)
from src.core.training import VoiceGender
from src.domains.training.evidence import ActorReply
from src.domains.training.tolerant import items_within, optional_part, prose_within

_LINE = LANGUAGE_LINE_MAX_CHARS
#: An example phrase a model gives, in the practised language.
Example = Annotated[str, StringConstraints(max_length=LANGUAGE_EXAMPLE_MAX_CHARS)]

CorrectionCategory = Literal[
    "grammar",
    "conjugation",
    "agreement",
    "article",
    "preposition",
    "word_order",
    "vocabulary",
    "idiom",
    "register",
    "spelling",
]
Verdict = Literal["met", "partial", "unresolved", "no_evidence"]
Challenge = Literal["too_easy", "right", "too_hard"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CardVocabulary(_Strict):
    """A word or expression the situation will need."""

    term: str = Field(
        min_length=1, max_length=LANGUAGE_TERM_MAX_CHARS, description="In the practised language"
    )
    gloss: str = Field(
        min_length=1, max_length=LANGUAGE_GLOSS_MAX_CHARS, description="In the explanation language"
    )
    kind: Literal["word", "expression"] = Field(description="A single word or a chunk")


class CardView(_Strict):
    """The pre-task as the learner reads it: who the partner is, what to achieve, which words."""

    partner_name: str = Field(
        min_length=1,
        max_length=LANGUAGE_CARD_PARTNER_NAME_MAX_CHARS,
        description="The partner's name",
    )
    partner_role: str = Field(
        min_length=1,
        max_length=LANGUAGE_CARD_PARTNER_ROLE_MAX_CHARS,
        description="Their role, in the explanation language",
    )
    setting: Annotated[str, prose_within("setting", LANGUAGE_CARD_SETTING_MAX_CHARS)] = Field(
        min_length=1,
        max_length=LANGUAGE_CARD_SETTING_MAX_CHARS,
        description="The scene, in the explanation language",
    )
    objectives: Annotated[
        list[str], items_within(str, "objectives", LANGUAGE_CARD_OBJECTIVES_MAX)
    ] = Field(
        min_length=LANGUAGE_CARD_OBJECTIVES_MIN,
        max_length=LANGUAGE_CARD_OBJECTIVES_MAX,
        description="Steps to achieve, each in the explanation language",
    )
    vocabulary: Annotated[
        list[CardVocabulary],
        items_within(CardVocabulary, "vocabulary", LANGUAGE_CARD_VOCABULARY_MAX),
    ] = Field(
        min_length=LANGUAGE_CARD_VOCABULARY_MIN,
        max_length=LANGUAGE_CARD_VOCABULARY_MAX,
        description="Key words and chunks",
    )
    culture: Annotated[list[str], items_within(str, "culture", LANGUAGE_CARD_CULTURE_MAX)] = Field(
        min_length=1,
        max_length=LANGUAGE_CARD_CULTURE_MAX,
        description="Customs and register notes, in the explanation language",
    )
    starter: str = Field(
        default="",
        max_length=LANGUAGE_CARD_STARTER_MAX_CHARS,
        description="A possible first sentence, in the practised language",
    )


class SituationCard(CardView):
    """The card as generated: what the learner reads and the partner's private brief."""

    partner_brief: Annotated[str, prose_within("partner_brief", LANGUAGE_CARD_BRIEF_MAX_CHARS)] = (
        Field(
            min_length=1,
            max_length=LANGUAGE_CARD_BRIEF_MAX_CHARS,
            description="Model-only English: facts the partner holds and how they behave",
        )
    )
    # The partner is invented with the card: only its writer knows who speaks. Read by
    # the choice of a spoken session's voice; a card written before this field has none.
    partner_gender: Annotated[VoiceGender | None, optional_part("partner_gender", None)] = Field(
        default=None,
        description="The gender the partner's name and role say, for the voice they speak in",
    )


#: What a card holds beyond what the learner reads: the partner's alone.
PARTNER_ONLY: Final[frozenset[str]] = frozenset(SituationCard.model_fields) - frozenset(
    CardView.model_fields
)


class InlineNoteOutput(_Strict):
    """A private correction of the learner's last turn."""

    quote: str = Field(
        min_length=1, max_length=_LINE, description="Exact words of the learner's last turn"
    )
    correction: str = Field(
        min_length=1, max_length=_LINE, description="Corrected form, practised language"
    )
    explanation: str = Field(
        min_length=1, max_length=_LINE, description="Why, in the explanation language"
    )


class PartnerReply(ActorReply):
    """The partner's turn, and at most one private note on the learner's last turn."""

    # A note outside its bound is no note: the partner's reply stays.
    note: Annotated[InlineNoteOutput | None, optional_part("note", None)] = Field(
        default=None,
        description="Only in inline-correction sessions, only for an error that matters",
    )


class LanguageHelp(_Strict):
    """The coach's answer to a hint, a translation or a question."""

    answer: Annotated[str, prose_within("answer", LANGUAGE_HELP_ANSWER_MAX_CHARS)] = Field(
        min_length=1,
        max_length=LANGUAGE_HELP_ANSWER_MAX_CHARS,
        description="In the explanation language",
    )
    examples: Annotated[
        list[Example], items_within(Example, "examples", LANGUAGE_HELP_EXAMPLES_MAX)
    ] = Field(
        default_factory=list,
        max_length=LANGUAGE_HELP_EXAMPLES_MAX,
        description="Phrases in the practised language",
    )


class DebriefObjective(_Strict):
    """One objective of the card and how far the learner's words achieved it."""

    index: int = Field(
        ge=0, lt=LANGUAGE_CARD_OBJECTIVES_MAX, description="Position of the objective on the card"
    )
    verdict: Verdict = Field(description="Achieved, partly, not resolved, or no words to judge")
    evidence_id: UUID | None = Field(default=None, description="Learner turn quoted")
    quote: str = Field(default="", max_length=_LINE, description="Exact learner words")
    comment: str = Field(default="", max_length=_LINE, description="In the explanation language")


class DebriefQuote(_Strict):
    """Something the learner did well, quoted."""

    evidence_id: UUID = Field(description="Learner turn quoted")
    quote: str = Field(min_length=1, max_length=_LINE, description="Exact learner words")
    comment: str = Field(min_length=1, max_length=_LINE, description="In the explanation language")


class DebriefCorrection(_Strict):
    """An error, quoted, corrected and explained."""

    evidence_id: UUID = Field(description="Learner turn quoted")
    quote: str = Field(min_length=1, max_length=_LINE, description="Exact learner words")
    corrected: str = Field(
        min_length=1, max_length=_LINE, description="Corrected form, practised language"
    )
    explanation: str = Field(
        min_length=1, max_length=_LINE, description="In the explanation language"
    )
    category: CorrectionCategory = Field(description="What kind of error")
    severity: Literal["blocking", "minor"] = Field(description="Whether it hindered understanding")


class DebriefUpgrade(_Strict):
    """A correct sentence said one step better."""

    evidence_id: UUID = Field(description="Learner turn quoted")
    quote: str = Field(min_length=1, max_length=_LINE, description="Exact learner words")
    better: str = Field(
        min_length=1, max_length=_LINE, description="Upgraded wording, practised language"
    )
    why: str = Field(min_length=1, max_length=_LINE, description="In the explanation language")


class DebriefVocabulary(_Strict):
    """A word, chunk, pattern or custom worth keeping in the notebook."""

    term: str = Field(
        min_length=1, max_length=LANGUAGE_TERM_MAX_CHARS, description="Practised language"
    )
    gloss: str = Field(
        min_length=1, max_length=LANGUAGE_GLOSS_MAX_CHARS, description="Explanation language"
    )
    kind: Literal["word", "expression", "grammar", "culture"] = Field(description="What it is")
    example: str = Field(
        default="", max_length=LANGUAGE_EXAMPLE_MAX_CHARS, description="Practised language"
    )
    note: str = Field(
        default="", max_length=LANGUAGE_NOTE_MAX_CHARS, description="Explanation language"
    )


class DebriefReuse(_Strict):
    """Whether the learner used a review target, and where."""

    entry_id: UUID = Field(description="Review target")
    verdict: Literal["correct", "attempted", "not_used"] = Field(description="How it was used")
    evidence_id: UUID | None = Field(default=None, description="Learner turn quoted")
    quote: str = Field(default="", max_length=_LINE, description="Exact learner words")


class GrammarFocus(_Strict):
    """The one grammar point the session most calls for."""

    title: str = Field(
        min_length=1,
        max_length=LANGUAGE_GRAMMAR_TITLE_MAX_CHARS,
        description="In the explanation language",
    )
    explanation: Annotated[
        str, prose_within("explanation", LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS)
    ] = Field(
        min_length=1,
        max_length=LANGUAGE_GRAMMAR_EXPLANATION_MAX_CHARS,
        description="In the explanation language",
    )
    examples: Annotated[
        list[Example], items_within(Example, "grammar_examples", LANGUAGE_GRAMMAR_EXAMPLES_MAX)
    ] = Field(
        min_length=1, max_length=LANGUAGE_GRAMMAR_EXAMPLES_MAX, description="Practised language"
    )


class LanguageDebrief(_Strict):
    """The debrief of a conversation: what worked, what to fix, what to keep, what next.

    Every part but the summary, the next steps and the challenge is optional: one outside its
    bound leaves the debrief, which keeps the rest (``tolerant``).
    """

    summary: Annotated[str, prose_within("summary", TRAINING_FEEDBACK_MAX_CHARS)] = Field(
        min_length=1, max_length=TRAINING_FEEDBACK_MAX_CHARS, description="Explanation language"
    )
    objectives: Annotated[
        list[DebriefObjective],
        items_within(DebriefObjective, "objectives", LANGUAGE_CARD_OBJECTIVES_MAX),
    ] = Field(
        default_factory=list, max_length=LANGUAGE_CARD_OBJECTIVES_MAX, description="Per objective"
    )
    strengths: Annotated[
        list[DebriefQuote], items_within(DebriefQuote, "strengths", LANGUAGE_DEBRIEF_STRENGTHS_MAX)
    ] = Field(
        default_factory=list, max_length=LANGUAGE_DEBRIEF_STRENGTHS_MAX, description="What worked"
    )
    corrections: Annotated[
        list[DebriefCorrection],
        items_within(DebriefCorrection, "corrections", LANGUAGE_DEBRIEF_CORRECTIONS_MAX),
    ] = Field(
        default_factory=list, max_length=LANGUAGE_DEBRIEF_CORRECTIONS_MAX, description="Errors"
    )
    upgrades: Annotated[
        list[DebriefUpgrade],
        items_within(DebriefUpgrade, "upgrades", LANGUAGE_DEBRIEF_UPGRADES_MAX),
    ] = Field(
        default_factory=list, max_length=LANGUAGE_DEBRIEF_UPGRADES_MAX, description="One step up"
    )
    vocabulary: Annotated[
        list[DebriefVocabulary],
        items_within(DebriefVocabulary, "vocabulary", LANGUAGE_DEBRIEF_VOCABULARY_MAX),
    ] = Field(
        default_factory=list, max_length=LANGUAGE_DEBRIEF_VOCABULARY_MAX, description="To keep"
    )
    grammar_focus: Annotated[GrammarFocus | None, optional_part("grammar_focus", None)] = Field(
        default=None, description="The session's grammar point"
    )
    culture_note: Annotated[str, optional_part("culture_note", "")] = Field(
        default="", max_length=LANGUAGE_NOTE_MAX_CHARS, description="Explanation language"
    )
    reuse: Annotated[
        list[DebriefReuse], items_within(DebriefReuse, "reuse", LANGUAGE_REVIEW_TARGETS_MAX)
    ] = Field(
        default_factory=list,
        max_length=LANGUAGE_REVIEW_TARGETS_MAX,
        description="Review targets used",
    )
    next_steps: Annotated[
        list[str], items_within(str, "next_steps", LANGUAGE_DEBRIEF_NEXT_STEPS_MAX)
    ] = Field(
        min_length=1, max_length=LANGUAGE_DEBRIEF_NEXT_STEPS_MAX, description="Explanation language"
    )
    challenge: Challenge = Field(description="Whether the level felt too easy, right or too hard")


DrillKind = Literal["cloze", "choice", "reorder", "translate"]


class DrillItem(_Strict):
    """One exercise item and the answers it accepts."""

    kind: DrillKind = Field(description="Fill the gap, choose, reorder or translate")
    prompt: str = Field(
        min_length=1,
        max_length=LANGUAGE_DRILL_PROMPT_MAX_CHARS,
        description="Instruction, explanation language",
    )
    text: str = Field(
        min_length=1,
        max_length=_LINE,
        description="Cloze sentence with ___, words to reorder separated by ' / ', or a sentence to translate",
    )
    choices: list[str] = Field(
        default_factory=list,
        max_length=LANGUAGE_DRILL_CHOICES_MAX,
        description="Options of a choice item",
    )
    # The first answers are the reference: alternatives past the bound leave, the item stays.
    answers: Annotated[list[str], items_within(str, "answers", LANGUAGE_DRILL_ANSWERS_MAX)] = Field(
        min_length=1,
        max_length=LANGUAGE_DRILL_ANSWERS_MAX,
        description="Accepted answers, practised language",
    )
    explanation: str = Field(min_length=1, max_length=_LINE, description="Shown after answering")
    entry_id: UUID | None = Field(default=None, description="Notebook entry the item practises")


class DrillSet(_Strict):
    """A targeted exercise set; an item outside its bounds leaves it, the set keeps the rest."""

    title: str = Field(
        min_length=1, max_length=LANGUAGE_DRILL_TITLE_MAX_CHARS, description="Explanation language"
    )
    focus: str = Field(
        min_length=1,
        max_length=LANGUAGE_DRILL_FOCUS_MAX_CHARS,
        description="What it trains, explanation language",
    )
    items: Annotated[
        list[DrillItem], items_within(DrillItem, "items", LANGUAGE_DRILL_ITEMS_MAX)
    ] = Field(
        min_length=LANGUAGE_DRILL_ITEMS_MIN,
        max_length=LANGUAGE_DRILL_ITEMS_MAX,
        description="Items in order",
    )


class DrillVerdict(_Strict):
    """The coach's grading of one translation."""

    index: int = Field(ge=0, lt=LANGUAGE_DRILL_ITEMS_MAX, description="Item position")
    verdict: Literal["correct", "partial", "incorrect"] = Field(description="Grading")
    correction: str = Field(default="", max_length=_LINE, description="Practised language")
    explanation: str = Field(min_length=1, max_length=_LINE, description="Explanation language")


class DrillGrading(_Strict):
    """The coach's grading of the translations a drill could not grade alone."""

    items: Annotated[
        list[DrillVerdict], items_within(DrillVerdict, "items", LANGUAGE_DRILL_ITEMS_MAX)
    ] = Field(min_length=1, max_length=LANGUAGE_DRILL_ITEMS_MAX, description="Per translated item")
