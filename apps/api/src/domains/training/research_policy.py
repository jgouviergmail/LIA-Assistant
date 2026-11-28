"""Bind opted-in research to the exact preparation or next reply it serves."""

import hashlib
import json

from src.core.config import settings
from src.core.constants import TRAINING_RESEARCH_NETWORK_MARGIN_SECONDS
from src.domains.training.errors import refuse
from src.domains.training.research_schemas import ResearchInput, ResearchPurpose, ResearchRecord
from src.domains.training.schemas import AttemptContent


def research_network_seconds() -> float:
    """Bound public-network work separately from the model's declared slot time."""
    return (
        max(settings.http_timeout_brave_search, settings.http_timeout_searxng)
        + TRAINING_RESEARCH_NETWORK_MARGIN_SECONDS
    )


def latest_research(content: AttemptContent, purpose: ResearchPurpose) -> ResearchRecord | None:
    """A later in-exchange lookup does not discard the preparation's research."""
    return next((item for item in reversed(content.research) if item.purpose == purpose), None)


def research_input_digest(content: AttemptContent, draft: str | None) -> str:
    """Bind lookup to acknowledged dialogue and the exact next draft, without duplicating text."""
    data = json.dumps([[str(piece.id) for piece in content.evidence], draft], ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def admit_research(content: AttemptContent, purpose: ResearchPurpose, draft: str | None) -> None:
    """Each independent switch admits its own step, once per unchanged input."""
    enabled = (
        content.preparation.research_before
        if purpose == "research_before"
        else content.preparation.research_during
    )
    if not enabled:
        refuse("training_research_disabled")
    previous = latest_research(content, purpose)
    digest = research_input_digest(content, draft)
    if (
        previous is not None
        and previous.status != "unavailable"
        and previous.input_digest == digest
    ):
        refuse("training_research_already_completed")
    content.research_input = ResearchInput(purpose=purpose, draft=draft)


def require_prior_research(content: AttemptContent) -> None:
    """Starting cannot silently skip opted-in preparation research or its failure."""
    if not content.preparation.research_before:
        return
    previous = latest_research(content, "research_before")
    if previous is None or previous.status == "unavailable":
        refuse("training_research_required")


def require_reply_research(content: AttemptContent, draft: str | None) -> None:
    """An actor cannot reuse lookup for another draft or an earlier dialogue turn."""
    if not content.preparation.research_during:
        return
    previous = latest_research(content, "research_during")
    if (
        previous is None
        or previous.status == "unavailable"
        or previous.input_digest != research_input_digest(content, draft)
    ):
        refuse("training_research_required")
