"""Scripts are observed only by visible administrators, never checkpointed for diagnostics."""

import pytest

from src.domains.agents.tools import python_sandbox_tools
from src.domains.skills.executor import ScriptResult
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("visible,admin", [(False, True), (True, False), (True, True)])
def test_admin_script_capture_is_lazy_and_does_not_store_a_second_history(
    visible: bool,
    admin: bool,
) -> None:
    python_sandbox_tools.reset_turn_budget()
    with observing() as observer:
        observer.visible, observer.admin = visible, admin
        python_sandbox_tools._record_script(
            code="print(7)",
            purpose="sum",
            result=ScriptResult(
                success=True,
                output="7",
                execution_started=True,
            ),
        )
        assert len(observer.events) == int(visible and admin)
        if visible and admin:
            assert observer.events[0].data["code"] == "print(7)"
        assert not hasattr(python_sandbox_tools, "_turn_scripts")
