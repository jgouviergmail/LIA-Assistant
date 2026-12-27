"""The heartbeat's work, offered at boot (2026-12-26).

``heartbeat`` imports nothing of ``agents``, so the agents OFFER the work through the shared
port (``domains/shared/proactive_work``): their module installs its worker when imported,
the boot imports it, then refuses a deployment that switched the work on with nobody to do
it (``HEARTBEAT_WORK_ENABLED``) — a switch that silently changes nothing is how a feature
dies unseen (ADR-085).
"""

from __future__ import annotations

from src.infrastructure.startup.errors import StartupCompletenessError


def install_proactive_work() -> None:
    """Install the agents' work and check the deployment's switch has someone behind it.

    Raises:
        StartupCompletenessError: The work is switched on and no worker is installed.
    """
    import src.domains.agents.services.proactive_work  # noqa: F401 — installs the worker
    from src.core.config import settings
    from src.domains.shared.proactive_work import assert_proactive_worker

    try:
        assert_proactive_worker(settings.heartbeat_work_enabled)
    except RuntimeError as exc:
        raise StartupCompletenessError(f"Heartbeat work switched on: {exc}") from exc


__all__ = ["install_proactive_work"]
