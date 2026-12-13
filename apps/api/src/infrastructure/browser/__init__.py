"""
Browser automation infrastructure.

Provides Playwright-based headless browser management with:
- Session pool with cross-worker recovery via Redis
- Page views built from Playwright's AI snapshot, acted on by reference
- Security policy (SSRF prevention, input sanitization) and the per-context network guard
- The browser service (``server.py``): one sandboxed Chromium bound for every API worker

The package imports nothing on purpose: the browser service runs without the API's
configuration (and its secrets), so importing one of its modules must not load the pool's
(ADR-059 amendment 2026-12-06 (h)). Import what you use from its module.

Phase: evolution F7 — Browser Control (Playwright)
Reference: docs/technical/BROWSER_CONTROL.md
"""
