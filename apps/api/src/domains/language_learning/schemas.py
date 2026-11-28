"""Requests and views of the learning store; bounds are the ones the doors enforce."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import LANGUAGE_LEARNER_GOALS_MAX_CHARS
from src.core.i18n_types import Language
from src.core.language_learning import CefrLevel
from src.core.training import PracticeLanguage


class LearnerProfileRequest(BaseModel):
    """Create a profile (no revision) or replace it at the revision the person saw."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    level: CefrLevel = Field(description="Self-declared CEFR level for this language")
    explanation_language: Language = Field(
        description="Language the coach explains and translates into"
    )
    variant: str | None = Field(
        default=None,
        max_length=8,
        description="Regional variant of the practised language; absent means its default",
    )
    goals: str = Field(
        default="",
        max_length=LANGUAGE_LEARNER_GOALS_MAX_CHARS,
        description="Optional learning goals, used to tailor the situations",
    )
    revision: int | None = Field(
        default=None, gt=0, description="Revision being replaced; absent creates the profile"
    )


class LearnerDeletion(BaseModel):
    """Delete a profile at the revision the person saw; its notebook stays."""

    model_config = ConfigDict(extra="forbid")
    revision: int = Field(gt=0, description="Observed profile revision")


class LearnerView(BaseModel):
    """One language the person learns."""

    language: PracticeLanguage = Field(description="Practised language")
    level: CefrLevel = Field(description="Self-declared CEFR level")
    explanation_language: Language = Field(description="Language of the explanations")
    variant: str = Field(description="Regional variant practised")
    goals: str = Field(description="Learning goals in the person's words")
    revision: int = Field(description="Current revision, required to change the profile")
    created_at: datetime = Field(description="When the language was added")
    practised_at: datetime | None = Field(description="Start of the latest session, if any")


class LearnersView(BaseModel):
    """Every language the person learns, the most recently practised first."""

    learners: list[LearnerView] = Field(description="Profiles, most recently practised first")
    goals_chars: int = Field(
        default=LANGUAGE_LEARNER_GOALS_MAX_CHARS, description="Maximum learning-goals length"
    )
