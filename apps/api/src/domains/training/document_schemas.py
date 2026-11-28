"""Bounded, explicitly supplied document text, stored only with private preparation."""

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import TRAINING_DOCUMENT_MAX_CHARS, TRAINING_DOCUMENT_NAME_MAX_CHARS


class TrainingDocument(BaseModel):
    """The text preview the person adopts; no reference to an ordinary attachment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(
        min_length=1,
        max_length=TRAINING_DOCUMENT_NAME_MAX_CHARS,
        description="Display filename supplied by the person, never a storage path",
    )
    text: str = Field(
        min_length=1,
        max_length=TRAINING_DOCUMENT_MAX_CHARS,
        description="Complete extracted text explicitly supplied for this rehearsal",
    )
