"""Strict content-free Redis encoding for a private native Live destination."""

from collections.abc import Mapping
from dataclasses import asdict
from typing import Literal
from uuid import UUID

from src.core.conversation_execution import TrainingLiveTarget
from src.core.training import TrainingFeature


def encode_training_target(target: TrainingLiveTarget) -> dict[str, object]:
    """Keep coordinates only; private setup words remain in their encrypted SQL payload."""
    result: dict[str, object] = asdict(target)
    result["owner_id"] = str(target.owner_id)
    result["attempt_id"] = str(target.attempt_id)
    result["feature"] = target.feature.value
    return result


def _number(data: Mapping[str, object], key: str) -> int:
    """Refuse bool, text and absence instead of coercing authority coordinates."""
    value = data[key]
    if type(value) is not int:
        raise ValueError("Invalid training Live coordinate")
    return value


def decode_training_target(raw: object) -> TrainingLiveTarget:
    """Read exactly the declared shape; unknown fields cannot turn into hidden context."""
    if not isinstance(raw, dict) or set(raw) != {
        "owner_id",
        "feature",
        "attempt_id",
        "revision",
        "generation",
        "capability_revision",
        "source_revision",
        "live_capability_revision",
    }:
        raise ValueError("Invalid training Live binding")
    for key in ("owner_id", "attempt_id", "feature"):
        if not isinstance(raw[key], str):
            raise ValueError("Invalid training Live identity")
    return TrainingLiveTarget(
        owner_id=UUID(raw["owner_id"]),
        attempt_id=UUID(raw["attempt_id"]),
        feature=TrainingFeature(raw["feature"]),
        revision=_number(raw, "revision"),
        generation=_number(raw, "generation"),
        capability_revision=_number(raw, "capability_revision"),
        source_revision=None if raw["source_revision"] is None else _number(raw, "source_revision"),
        live_capability_revision=_number(raw, "live_capability_revision"),
    )


def stored_destination(
    payload: Mapping[str, object],
) -> tuple[Literal["ordinary", "training"], TrainingLiveTarget | None]:
    """Only a pre-purpose ordinary record may omit the discriminant."""
    if "purpose" not in payload and "training" in payload:
        raise ValueError("Unrecognized legacy Live purpose")
    purpose = payload.get("purpose", "ordinary")
    if purpose not in ("ordinary", "training"):
        raise ValueError("Unknown Live purpose")
    training = payload.get("training")
    return (
        "training" if purpose == "training" else "ordinary",
        decode_training_target(training) if training is not None else None,
    )


def validate_training_binding(
    target: TrainingLiveTarget | None,
    *,
    owner: UUID,
    activity: UUID | None,
    conversation: UUID | None,
    revision: int | None,
    setup_empty: bool,
    mode: str,
) -> None:
    """A training record holds no ordinary target or persistent prompt."""
    if (
        not isinstance(target, TrainingLiveTarget)
        or target.owner_id != owner
        or conversation is not None
        or revision is not None
        or not isinstance(activity, UUID)
        or not setup_empty
        or mode != "direct"
    ):
        raise ValueError("Invalid private Live binding")
