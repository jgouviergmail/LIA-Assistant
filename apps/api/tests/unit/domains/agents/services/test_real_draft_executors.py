"""A test that wants the product's own executors leaves the registry as it found it.

``ensure_executors_registered`` reads a registry that holds anything as « already
registered ». A test scope that emptied the registry on its way out met ``monkeypatch``,
which undoes after the fixtures that used it: the one executor it put back was then the
whole registry for the rest of the process, and every later confirmed draft of another type
found no executor — far from the test that caused it.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch
from uuid import UUID

import pytest

from src.domains.agents.drafts.models import DraftType
from src.domains.agents.services.draft_executor_registry import (
    assert_draft_source_completeness,
    ensure_executors_registered,
)
from src.domains.agents.services.draft_executor_types import EXECUTOR_REGISTRY
from tests.helpers.draft_executors import real_draft_executors

pytestmark = pytest.mark.unit


async def _stand_in(content: dict[str, Any], user_id: UUID, deps: Any) -> dict[str, Any]:
    """An executor a test installs in place of the product's."""
    return {"success": True}


def test_inside_the_scope_the_executors_are_the_products_own() -> None:
    left_by_an_earlier_test = {DraftType.TOOL_CALL.value: _stand_in}
    with patch.dict(EXECUTOR_REGISTRY, left_by_an_earlier_test, clear=True):
        with real_draft_executors():
            assert EXECUTOR_REGISTRY[DraftType.TOOL_CALL.value] is not _stand_in
            assert_draft_source_completeness()


def test_leaving_the_scope_gives_back_what_stood_so_a_later_undo_breaks_nothing() -> None:
    commitment = DraftType.BROWSER_COMMITMENT.value
    with patch.dict(EXECUTOR_REGISTRY, clear=True):  # leaves the process as it found it
        ensure_executors_registered()
        with pytest.MonkeyPatch.context() as earlier_fixture:
            earlier_fixture.setitem(EXECUTOR_REGISTRY, commitment, _stand_in)
            with real_draft_executors():
                assert EXECUTOR_REGISTRY[commitment] is not _stand_in
            assert EXECUTOR_REGISTRY.get(commitment) is _stand_in, "what stood is given back"
        # The earlier fixture is undone last, as pytest undoes ``monkeypatch``.

        ensure_executors_registered()
        assert_draft_source_completeness()
