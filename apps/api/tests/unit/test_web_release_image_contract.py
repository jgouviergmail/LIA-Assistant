"""Host-neutral Web release artifact contract (B03, ADR-215).

What must hold:
- the Web Dockerfile bakes NO deployment hostname: the API URL argument
  defaults to the explicit empty string (same-origin), the app-URL argument
  has no default, and the unused Google public client ID is gone;
- the release workflow builds the Web image with the explicit empty API URL;
- no source module keeps a hardcoded deployment-host fallback.
"""

from __future__ import annotations

import re

import pytest

from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit
ROOT = repo_root_or_skip()
WEB_DOCKERFILE = ROOT / "apps/web/Dockerfile.prod"
RELEASE_WORKFLOW = ROOT / ".github/workflows/release.yml"


def test_web_dockerfile_defaults_to_same_origin() -> None:
    body = WEB_DOCKERFILE.read_text(encoding="utf-8")
    assert "ARG NEXT_PUBLIC_API_URL=\n" in body or body.rstrip().endswith(
        "ARG NEXT_PUBLIC_API_URL="
    ), "the API URL build arg must default to the explicit empty string"
    assert "NEXT_PUBLIC_API_URL=http://localhost:8000" not in body
    assert "NEXT_PUBLIC_APP_URL=http://localhost:3000" not in body
    assert "NEXT_PUBLIC_GOOGLE_CLIENT_ID" not in body


def test_release_workflow_builds_web_same_origin() -> None:
    body = RELEASE_WORKFLOW.read_text(encoding="utf-8")
    assert re.search(
        r"NEXT_PUBLIC_API_URL=\s*$", body, flags=re.MULTILINE
    ), "the release Web build must pass the explicit empty NEXT_PUBLIC_API_URL"


@pytest.mark.parametrize(
    "path",
    [
        "apps/web/Dockerfile.prod",
        "docker-compose.prod.yml",
        ".github/workflows/release.yml",
        ".env.example",
        ".env.prod.example",
    ],
)
def test_no_build_bakes_the_retired_showroom_values(path: str) -> None:
    """The guided showroom is gone (ADR-432): no build path names its two values.

    Both were `NEXT_PUBLIC_*`, inlined at build time; a value still passed
    through an image, a compose file, the release or a template would read as a
    setting that changes something, and changes nothing.
    """
    body = (ROOT / path).read_text(encoding="utf-8")
    for variable in ("NEXT_PUBLIC_PUBLIC_SHOWROOM_VARIANT", "NEXT_PUBLIC_SHOWROOM_PROOF_SHA"):
        assert variable not in body, f"{path} still names {variable}"


# The project's own website is an attribution mark, not this deployment's origin
# (the World photo signature, an owner decision). It lives in ONE declared module
# and its readers are declared too, so it can never become a hostname fallback.
PROJECT_ATTRIBUTION = "apps/web/src/lib/project-attribution.ts"
ATTRIBUTION_READERS = {"apps/web/src/features/world/photo-renderer.ts"}


def _web_source_modules() -> list[tuple[str, str]]:
    """Return ``(repo-relative POSIX path, text)`` for every non-test web module."""
    modules: list[tuple[str, str]] = []
    for path in (ROOT / "apps/web/src").rglob("*.ts*"):
        if "__tests__" in path.parts or path.suffix not in {".ts", ".tsx"}:
            continue
        modules.append((path.relative_to(ROOT).as_posix(), path.read_text(encoding="utf-8")))
    return modules


def test_no_source_module_hardcodes_the_hosted_origin() -> None:
    offenders = [
        name
        for name, text in _web_source_modules()
        if name != PROJECT_ATTRIBUTION and "lia.jeyswork.com" in text
    ]
    assert offenders == [], (
        "hardcoded deployment hostnames must resolve through site-origin: " f"{offenders}"
    )


def test_the_project_attribution_is_read_only_where_declared() -> None:
    readers = {
        name
        for name, text in _web_source_modules()
        if name != PROJECT_ATTRIBUTION and "LIA_PROJECT_SITE_URL" in text
    }
    assert readers == ATTRIBUTION_READERS, (
        "the project's website is an attribution mark, never a deployment origin; "
        f"declare a new reader here with its reason: {sorted(readers)}"
    )
