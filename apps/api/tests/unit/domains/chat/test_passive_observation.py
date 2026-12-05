"""Observation reads the priced record without altering accounting or adding provider work."""

from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest

from src.domains.chat.service import TrackingContext
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


async def test_visible_and_hidden_record_the_same_paid_failure_with_all_cache_counts() -> None:
    records = []
    with observing() as observer:
        for visible in (False, True):
            observer.visible = visible
            tracker = TrackingContext("run", uuid4(), "session", None, auto_commit=False)
            await tracker.record_node_tokens(
                "response",
                "reported-model",
                1000,
                100,
                200,
                cost_usd=0.01,
                cost_eur=0.009,
                usd_to_eur_rate=Decimal("0.9"),
                duration_ms=100.0,
                started_at=1800000000.0,
                status="error",
                failure_kind="provider_error",
                cache_write_tokens=300,
                cache_write_extended_tokens=200,
                requested_model="requested-alias",
            )
            records.append(tracker._node_records[0])
            if not visible:
                assert observer.events == []
        assert records[0] == records[1]
        event = observer.events[0]
        assert event.kind == "llm" and event.status == "error"
        assert event.data["tokens_in"] == 1000
        assert event.data["tokens_cache_write"] == 300
        assert event.data["tokens_cache_write_extended"] == 200
        assert event.data["cost_eur"] == "0.009"
        assert event.data["settled"] is False
        assert event.data["requested_model"] == "requested-alias"
    TrackingContext.cleanup_run_records("run")


def test_image_metadata_is_observed_without_retaining_its_prompt() -> None:
    with (
        observing() as observer,
        patch(
            "src.domains.image_generation.pricing_service.ImageGenerationPricingService.cost_of_call",
            return_value=(Decimal("0.04"), Decimal("0.036"), Decimal("0.9")),
        ),
    ):
        tracker = TrackingContext("run", uuid4(), "session", None, auto_commit=False)
        tracker.record_image_generation_call(
            model="image",
            quality="high",
            size="1024x1024",
            image_count=1,
            prompt_preview="PRIVATE PROMPT",
            duration_ms=200.0,
            input_image_count=2,
        )
        assert len(tracker._image_generation_records) == 1
        assert len(observer.events) == 1
        assert "PRIVATE PROMPT" not in observer.bodies[0]
        assert observer.events[0].data["input_image_count"] == 2
    TrackingContext.cleanup_run_records("run")


async def test_acknowledgement_keeps_no_diagnostic_copy_when_hidden() -> None:
    from src.domains.chat import run_records
    from src.domains.chat.tracking_persistence import acknowledge_usage, freeze_usage

    tracker = TrackingContext("run", uuid4(), "session", None, auto_commit=False)
    await tracker.record_node_tokens(
        "response",
        "model",
        100,
        10,
        0,
        cost_usd=0.01,
        cost_eur=0.009,
        usd_to_eur_rate=Decimal("0.9"),
    )
    acknowledge_usage(tracker, freeze_usage(tracker))
    assert not getattr(run_records, "_run_records", {}).get("run")
    assert not getattr(tracker, "_committed_records_copy", [])
    assert tracker._node_records == []
    assert tracker._total_committed_records == 1
    TrackingContext.cleanup_run_records("run")
