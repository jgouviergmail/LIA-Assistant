"""How LIA starts Chromium, wherever it runs (ADR-059 amendment 2026-12-06 (h)).

Two places launch the engine. The browser service (``server.py``) launches ONE Chromium, with
its own sandbox and its traffic through the egress proxy, and binds it for every API worker.
A worker that runs without the service (the real-browser tests, a development run without it)
launches its own, inside the API container, where Chromium has no sandbox. Both start the
same engine — the images' Debian package, ``BROWSER_CHROMIUM_EXECUTABLE`` — with the same
flags: only the sandbox and the way out differ, and both are said by the caller.

This module reads no configuration: the service runs without the API's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Browser, Playwright

#: Every launch's flags: no GPU, shared memory on disk, no extension, no automation tell.
_FLAGS = (
    "--disable-gpu",
    "--disable-dev-shm-usage",
    "--disable-extensions",
    # Anti-detection: reduce headless browser fingerprint
    "--disable-blink-features=AutomationControlled",
    "--disable-infobars",
    "--window-size=1280,720",
)


async def launch_chromium(
    playwright: Playwright, *, executable: str | None, sandbox: bool, proxy: str | None
) -> Browser:
    """Launch the deployment's Chromium.

    Args:
        playwright: The started Playwright driver.
        executable: The engine's binary (the images' Debian package); None starts the build
            Playwright bundles.
        sandbox: Whether Chromium builds its own sandbox. It needs user namespaces the
            container's seccomp profile allows: the browser service has one, the API
            container does not (Playwright then passes ``--no-sandbox``).
        proxy: The egress proxy every request leaves through; None reaches out directly.

    Returns:
        The launched browser.
    """
    return await playwright.chromium.launch(
        headless=True,
        executable_path=executable,
        chromium_sandbox=sandbox,
        args=list(_FLAGS),
        proxy={"server": proxy} if proxy else None,
    )


__all__ = ["launch_chromium"]
