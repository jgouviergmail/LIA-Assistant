"""Memory diagnostics distinguish an unused extractor from an empty completed extraction."""

import pytest

from src.core.debug_observation import ObservationStatus
from src.domains.agents.services.memory_observation import observe_memory_result
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("enabled", "reason", "error", "status"),
    [
        (False, None, None, "not_used"),
        (True, "no_human_message", None, "not_used"),
        (True, None, None, "completed"),
        (True, None, RuntimeError("PRIVATE"), "error"),
    ],
)
def test_result_is_not_inferred_from_the_number_of_memories(
    enabled: bool, reason: str | None, error: Exception | None, status: ObservationStatus
) -> None:
    with observing() as observer:
        observe_memory_result("run", enabled=enabled, reason=reason, error=error)
        assert observer.events[0].status == status
        assert observer.events[0].data["extracted_memories"] == []
        assert "PRIVATE" not in observer.bodies[0]
        observer.visible = False
        observe_memory_result("run", enabled=enabled, reason=reason, error=error)
        assert len(observer.bodies) == 1


def test_result_without_its_own_run_is_never_attached_to_the_ambient_run() -> None:
    with observing() as observer:
        observe_memory_result(None)
        assert observer.bodies == []
