"""A language session's frozen profile, the help it asked for and the notes it received.

The profile is fixed at preparation: the practised language and its variant, the level,
the language of the explanations, what kind of session it is (a catalogue situation, the
person's own situation, an encounter with a character of the quarter, a review
conversation, an exercise set) and how corrections are given. Two prototype rows of the
first release (``venue``/``target``/``guided``) still decode, as the closest v2 profile.
"""

from datetime import datetime
from typing import Any, Literal, Self, get_args
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.core.constants import (
    LANGUAGE_DRILL_ITEMS_MAX,
    LANGUAGE_FOCUS_MAX_CHARS,
    LANGUAGE_GLOSS_MAX_CHARS,
    LANGUAGE_HELP_ANSWER_MAX_CHARS,
    LANGUAGE_HELP_EXAMPLES_MAX,
    LANGUAGE_HELP_QUESTION_MAX_CHARS,
    LANGUAGE_LEARNER_GOALS_MAX_CHARS,
    LANGUAGE_LINE_MAX_CHARS,
    LANGUAGE_REVIEW_TARGETS_MAX,
    LANGUAGE_TERM_MAX_CHARS,
    TRAINING_CONTEXT_MAX_CHARS,
    TRAINING_GOAL_MAX_CHARS,
    TRAINING_MESSAGE_MAX_CHARS,
)
from src.core.i18n_types import Language
from src.core.language_learning import CefrLevel, default_variant, require_variant
from src.core.training import PracticeLanguage
from src.domains.language_learning import catalog
from src.domains.training.language_outputs import LanguageDebrief

LanguageActivity = Literal["situation", "custom", "encounter", "review", "drill"]
CorrectionMode = Literal["after", "inline"]
HelpKind = Literal["hint", "translate", "ask"]

#: First-release prototype places, read as the closest catalogue situation.
_LEGACY_SITUATIONS = {"station": "change_ticket", "cafe": "order_coffee"}
_LEGACY_LEVELS = {"guided": "A2", "spontaneous": "B1"}
_PRACTISED: dict[str, PracticeLanguage] = {code: code for code in get_args(PracticeLanguage)}


class CustomSituation(BaseModel):
    """A situation the person describes in their own words."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    setting: str = Field(
        min_length=1,
        max_length=TRAINING_CONTEXT_MAX_CHARS,
        description="Where it happens, who the partner is, what is going on",
    )
    objective: str = Field(
        min_length=1,
        max_length=TRAINING_GOAL_MAX_CHARS,
        description="What the person wants to achieve",
    )


class ReviewTarget(BaseModel):
    """A notebook entry a review conversation should bring back, as it read at preparation."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    entry_id: UUID = Field(description="Notebook entry")
    term: str = Field(min_length=1, max_length=LANGUAGE_TERM_MAX_CHARS, description="Its term")
    gloss: str = Field(min_length=1, max_length=LANGUAGE_GLOSS_MAX_CHARS, description="Its meaning")


def _legacy(data: dict[str, Any]) -> dict[str, Any]:
    """Read a first-release profile as the v2 profile closest to it."""
    target = data.get("target")
    language = _PRACTISED.get(str(target))
    return {
        "language": target,
        "variant": default_variant(language) if language is not None else None,
        "level": _LEGACY_LEVELS.get(str(data.get("level")), "A2"),
        "explanation": data.get("explanation"),
        "activity": "situation",
        "situation": _LEGACY_SITUATIONS.get(str(data.get("venue")), "order_coffee"),
    }


class ImmersionProfile(BaseModel):
    """What a language session practises, frozen at its preparation."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    language: PracticeLanguage = Field(description="Practised language")
    variant: str = Field(max_length=8, description="Regional variant of the practised language")
    level: CefrLevel = Field(description="Level the session is calibrated for")
    explanation: Language = Field(description="Language of explanations, help and debrief")
    activity: LanguageActivity = Field(default="situation", description="Kind of session")
    situation: str | None = Field(
        default=None, max_length=48, description="Catalogue situation, for a situation session"
    )
    custom: CustomSituation | None = Field(
        default=None, description="The person's own situation, for a custom session"
    )
    npc: str | None = Field(
        default=None, max_length=48, description="Character of the quarter, for an encounter"
    )
    corrections: CorrectionMode = Field(
        default="after", description="Corrections after the session, or a discreet note inline"
    )
    review_targets: list[ReviewTarget] = Field(
        default_factory=list,
        max_length=LANGUAGE_REVIEW_TARGETS_MAX,
        description="Notebook entries a review conversation or an exercise set brings back",
    )
    focus: str = Field(
        default="",
        max_length=LANGUAGE_FOCUS_MAX_CHARS,
        description="What the person wants an exercise set or review to work on",
    )
    goals: str = Field(
        default="",
        max_length=LANGUAGE_LEARNER_GOALS_MAX_CHARS,
        description="The person's learning goals, to tailor the situation card",
    )

    @model_validator(mode="before")
    @classmethod
    def _decode_prototype(cls, data: Any) -> Any:
        """A first-release profile names a venue and a target; read it as v2."""
        if isinstance(data, dict) and "venue" in data and "language" not in data:
            return _legacy(data)
        return data

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        """Each kind of session names exactly what it needs, and only that."""
        require_variant(self.language, self.variant)
        needs = {
            "situation": self.situation is not None and catalog.situation(self.situation),
            "custom": self.custom is not None and self.situation is None,
            "encounter": self.npc in catalog.character_ids(),
            "review": bool(self.review_targets),
            "drill": self.situation is None and self.custom is None,
        }
        stray = (self.activity != "custom" and self.custom is not None) or (
            self.activity != "encounter" and self.npc is not None
        )
        if not needs[self.activity] or stray:
            raise ValueError("language_profile_incoherent")
        return self


class HelpRequest(BaseModel):
    """What the person asked the coach during the session; never dialogue."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: HelpKind = Field(description="A hint, a translation of the partner's line, or a question")
    question: str = Field(
        default="",
        max_length=LANGUAGE_HELP_QUESTION_MAX_CHARS,
        description="The person's question, for « ask »",
    )

    @model_validator(mode="after")
    def _question_for_ask(self) -> Self:
        """A question is asked only by « ask », and « ask » always has one."""
        if (self.kind == "ask") != bool(self.question):
            raise ValueError("language_help_question_mismatch")
        return self


class HelpRecord(HelpRequest):
    """A coach answer tied to its accounted execution; never dialogue or evidence."""

    execution_id: UUID = Field(description="Execution that paid for this answer")
    answer: str = Field(
        min_length=1,
        max_length=LANGUAGE_HELP_ANSWER_MAX_CHARS,
        description="In the explanation language",
    )
    examples: list[str] = Field(
        default_factory=list,
        max_length=LANGUAGE_HELP_EXAMPLES_MAX,
        description="Phrases in the practised language",
    )

    @model_validator(mode="before")
    @classmethod
    def _decode_prototype(cls, data: Any) -> Any:
        """A first-release hint (``hint`` alone) reads as a hint answer."""
        if isinstance(data, dict) and "hint" in data and "answer" not in data:
            return {
                "execution_id": data.get("execution_id"),
                "kind": "hint",
                "answer": data["hint"],
            }
        return data


class InlineNote(BaseModel):
    """A discreet correction of one learner turn, shown under it, never said by the partner."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    evidence_id: UUID = Field(description="The learner turn it corrects")
    quote: str = Field(
        min_length=1, max_length=LANGUAGE_LINE_MAX_CHARS, description="Exact words corrected"
    )
    correction: str = Field(
        min_length=1, max_length=LANGUAGE_LINE_MAX_CHARS, description="Corrected form"
    )
    explanation: str = Field(
        min_length=1, max_length=LANGUAGE_LINE_MAX_CHARS, description="Why, briefly"
    )


class DrillAnswer(BaseModel):
    """The learner's answer to one exercise item and how it was graded."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    index: int = Field(ge=0, lt=LANGUAGE_DRILL_ITEMS_MAX, description="Item position")
    given: str = Field(
        default="", max_length=LANGUAGE_LINE_MAX_CHARS, description="What the learner wrote"
    )
    grade: Literal["exact", "close", "typo", "wrong", "pending"] = Field(
        description="Graded locally; a translation waits for the coach"
    )
    verdict: Literal["correct", "partial", "incorrect"] | None = Field(
        default=None, description="The coach's grading of a translation"
    )
    correction: str = Field(
        default="", max_length=LANGUAGE_LINE_MAX_CHARS, description="Coach's corrected form"
    )
    explanation: str = Field(
        default="", max_length=LANGUAGE_LINE_MAX_CHARS, description="Coach's explanation"
    )

    @property
    def awaits_coach(self) -> bool:
        """A translation the coach has not graded yet."""
        return self.grade == "pending" and self.verdict is None


class DebriefRecord(BaseModel):
    """A validated debrief, the execution that paid for it and what it kept in the notebook."""

    execution_id: UUID = Field(description="Accounted execution")
    created_at: datetime = Field(description="Publication instant")
    evidence_ids: list[UUID] = Field(description="Dialogue offered to the coach")
    evidence_revision: int = Field(gt=0, description="Attempt revision the coach read")
    debrief: LanguageDebrief = Field(description="Validated debrief")
    added_entry_ids: list[UUID] = Field(
        default_factory=list, description="Notebook entries this debrief created"
    )
    existing_entry_ids: list[UUID] = Field(
        default_factory=list, description="Entries already kept that it named"
    )
    skipped_entries: int = Field(default=0, description="Entries left out of a full notebook")
    omitted_turns: int = Field(
        default=0,
        ge=0,
        exclude_if=lambda value: not value,
        description="Earliest turns the coach did not read, what its window could not hold",
    )


class DrillGiven(BaseModel):
    """What the learner wrote for one item of an exercise set."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    index: int = Field(ge=0, lt=LANGUAGE_DRILL_ITEMS_MAX, description="Item position")
    text: str = Field(default="", max_length=LANGUAGE_LINE_MAX_CHARS, description="The answer")


class DrillWords(BaseModel):
    """The learner's answers to an exercise set; an item left out counts as blank."""

    model_config = ConfigDict(extra="forbid")
    answers: list[DrillGiven] = Field(
        max_length=LANGUAGE_DRILL_ITEMS_MAX, description="At most one answer per item"
    )

    @model_validator(mode="after")
    def _one_per_item(self) -> Self:
        """An item is answered once."""
        if len({answer.index for answer in self.answers}) != len(self.answers):
            raise ValueError("language_drill_duplicate_answer")
        return self


class CaptionWords(BaseModel):
    """An explicit typed restatement linked to the original observed caption."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(
        min_length=1,
        max_length=TRAINING_MESSAGE_MAX_CHARS,
        description="Learner-confirmed wording; never a claim about sound",
    )
