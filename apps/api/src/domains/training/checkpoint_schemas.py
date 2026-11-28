"""An explicit acknowledged boundary, never a hidden model-state snapshot."""

from pydantic import Field

from src.core.constants import TRAINING_EVIDENCE_MAX_ITEMS
from src.domains.training.schemas import RevisionCommand


class CheckpointRequest(RevisionCommand):
    """Select an inclusive acknowledged prefix; zero starts before all dialogue."""

    watermark: int = Field(
        ge=0,
        le=TRAINING_EVIDENCE_MAX_ITEMS,
        description="Number of acknowledged leading segments to retain",
    )
