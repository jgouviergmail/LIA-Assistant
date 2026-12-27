"""A promised database that is unavailable fails the job, it does not skip (F019).

The CI integration/migration jobs provision PostgreSQL and export
``LIA_REQUIRE_DB=1``. In that context an unreachable DB or a Testcontainers error
is a real infrastructure failure and must fail loudly; silently skipping whole
DB-backed test groups turns an outage into invisible zero coverage. Locally
(no promise) it must still degrade to a readable skip.
"""

from __future__ import annotations

import pytest

from tests._repo_paths import repo_root_or_skip
from tests.conftest import EXPLICIT_TEST_INPUTS, _db_unavailable


def test_the_promise_survives_the_developer_scrub() -> None:
    """The conftest drops every key the root ``.env`` declares, and that file is a copy of
    the template, which declares ``LIA_REQUIRE_DB``: unless the promise is kept as an
    explicit test input, a local `task test:backend:integration` loses it and a Docker
    hiccup skips the whole suite in green (measured 2026-12-27)."""
    template = repo_root_or_skip() / ".env.example"
    declared = {
        line.split("=", 1)[0].strip()
        for line in template.read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    assert "LIA_REQUIRE_DB" in declared, "the premise moved: re-read why this test exists"
    assert "LIA_REQUIRE_DB" in EXPLICIT_TEST_INPUTS


def test_fails_when_a_database_is_promised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIA_REQUIRE_DB", "1")
    with pytest.raises(pytest.fail.Exception):
        _db_unavailable("simulated Testcontainers/Docker outage")


def test_skips_when_no_database_is_promised(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LIA_REQUIRE_DB", raising=False)
    with pytest.raises(pytest.skip.Exception):
        _db_unavailable("no local test database")
