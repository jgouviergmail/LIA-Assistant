"""Passive classification explanations; cached results never masquerade as paid calls."""

from functools import partial

from src.core.content_classification import ContentClassification
from src.core.debug_observation import observation_active, observe
from src.domains.agents.services.qualification.batches import ClassificationBatch
from src.domains.agents.services.qualification.contracts import ClassificationObservation
from src.infrastructure.llm.jev_debug_models import TRACE_LABEL_CHARACTERS


def _title(value: ClassificationObservation) -> str:
    """Use the source's own title, never generate a description or expose an opaque id."""
    field = "summary" if value.kind == "event" else "subject"
    title = value.evidence.get(field)
    return title[:TRACE_LABEL_CHARACTERS] if isinstance(title, str) else ""


def decision_labels(batch: ClassificationBatch) -> dict[str, str]:
    """Called by the native trace's lazy factory only while capture is active."""
    titles = {f"i{index}": _title(value) for index, value in enumerate(batch.members)}
    return {key: title for key in batch.questions if (title := titles.get(key.partition("_")[0]))}


def _cached_fact(
    usage: str, value: ClassificationObservation, annotation: ContentClassification
) -> dict[str, object]:
    """Copy only after the observer accepts this fact's factory."""
    return {
        "usage": usage,
        "source": "cache",
        "name": _title(value),
        "tokens_in": 0,
        "tokens_out": 0,
        "cost_eur": "0",
        "result": annotation.model_dump(mode="json"),
        "input": value.evidence,
    }


def observe_cached(
    run_id: str,
    usage: str,
    values: list[ClassificationObservation],
    cached: dict[str, ContentClassification],
) -> None:
    """Report the final cache read once, before any remaining native work starts.

    This describes a read, not publication or successful execution of the enclosing
    tool. No evidence is traversed, copied or serialized while the panel is hidden.
    """
    if not cached or not observation_active(run_id):
        return
    for value in values:
        annotation = cached.get(value.identity)
        if annotation is None:
            continue
        observe(
            "snapshot",
            "jev_classification_cache",
            partial(_cached_fact, usage, value, annotation),
            run_id=run_id,
            status="completed",
        )
