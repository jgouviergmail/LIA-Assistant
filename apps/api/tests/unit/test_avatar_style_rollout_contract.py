"""An operator campaign cannot silently become a universal installation default."""

from __future__ import annotations

import re

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit
REPO_ROOT = repo_root_or_skip()
# The campaign's marker, and the style it selects (ADR-342 amendment 2026-12-19).
VARIABLES = ("AVATAR_STYLE_ROLLOUT_ID", "AVATAR_STYLE_ROLLOUT_STYLE")


@pytest.mark.parametrize("variable", VARIABLES)
@pytest.mark.parametrize("filename", [".env.example", ".env.prod.example"])
def test_operator_campaign_examples_are_disabled(filename: str, variable: str) -> None:
    body = (REPO_ROOT / filename).read_text(encoding="utf-8")
    assert re.search(rf"^{variable}=\s*$", body, re.M)


@pytest.mark.parametrize("variable", VARIABLES)
def test_campaign_is_runtime_web_only_and_empty_by_default(variable: str) -> None:
    body = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    parts = re.split(r"\n  ([a-z][a-z0-9-]*):\n", body)
    services = {parts[i]: parts[i + 1] for i in range(1, len(parts) - 1, 2)}
    assert f"- {variable}=${{{variable}:-}}" in services["web"]
    assert variable not in services["web"].split("environment:", 1)[0]
    assert variable not in services["api"]


@pytest.mark.parametrize("variable", VARIABLES)
def test_installer_and_backend_do_not_activate_a_browser_campaign(variable: str) -> None:
    # The local display preference is not an account database column, backend
    # Settings value or wizard decision. An ordinary install must stay inert.
    for path in (REPO_ROOT / "scripts/install").glob("*.py"):
        assert variable not in path.read_text(encoding="utf-8"), path
    for path in (REPO_ROOT / "apps/api/src/core/config").glob("*.py"):
        assert variable not in path.read_text(encoding="utf-8"), path
