"""Passive billing facts, copied from the accounting record without pricing another call."""

from functools import partial

from src.core.debug_observation import (
    ObservationStatus,
    billing_operation_id,
    observation_active,
    observe,
)
from src.domains.chat.tracking_records import (
    GoogleApiRecord,
    ImageGenerationRecord,
    TokenUsageRecord,
    TTSUsageRecord,
    breakdown_entry,
)
from src.infrastructure.observability.debug_graph import graph_task_id
from src.infrastructure.observability.debug_model import ObservedModel

BillingRecord = TokenUsageRecord | GoogleApiRecord | ImageGenerationRecord | TTSUsageRecord


def _billing_data(record: BillingRecord, model: ObservedModel | None) -> dict[str, object]:
    """Amounts are what accounting recorded; pending never claims durable settlement."""
    if isinstance(record, TokenUsageRecord):
        fields: dict[str, object] = {
            **breakdown_entry(record),
            "cost_eur": str(record.cost_eur),
            "tokens_cache_write": record.cache_write_tokens,
            "tokens_cache_write_extended": record.cache_write_extended_tokens,
            "billing_started_at": record.created_at.isoformat() if record.created_at else None,
            "settled": False,
            "billing_record": True,
        }
        if task := graph_task_id():
            fields["graph_task_id"] = task
        if model:
            fields.update({k: v for k, v in model.fields().items() if not fields.get(k)})
        return fields
    # NamedTuple fields are a fixed, typed accounting vocabulary, not an arbitrary payload.
    fields = record._asdict()
    fields.pop("prompt_preview", None)
    fields.update(
        cost_eur=str(record.cost_eur),
        cost_usd=str(record.cost_usd),
        usd_to_eur_rate=str(record.usd_to_eur_rate),
        settled=False,
        billing_record=True,
    )
    return fields


def observe_billing_record(
    record: BillingRecord, run_id: str, model: ObservedModel | None = None
) -> None:
    """No formatting or record traversal happens until the optional sink accepts the factory."""
    if not observation_active(run_id):
        return
    status: ObservationStatus = "unknown"
    if isinstance(record, TokenUsageRecord):
        if record.status in {"success", "error"}:
            status = "success" if record.status == "success" else "error"
        phase = record.node_name
        duration = record.duration_ms
    elif isinstance(record, ImageGenerationRecord):
        phase, duration = "image_generation", record.duration_ms
    elif isinstance(record, TTSUsageRecord):
        phase, duration = "tts", record.duration_ms
    else:
        phase, duration = "google_api", 0.0
    observe(
        "llm" if isinstance(record, TokenUsageRecord) else "summary",
        phase,
        partial(_billing_data, record, model),
        run_id=run_id,
        status=status,
        operation_id=billing_operation_id(),
        elapsed_ms=duration if duration > 0 else None,
    )
