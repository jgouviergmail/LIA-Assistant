"""An action envelope cannot silently accept a read or a future unhandled schema.

It also states until when what it asks can be confirmed. That is a setting — except by e-mail,
where the person answers when they read it: an act that ended before the question asking for
it would leave them a card, a question still waiting and an answer that confirms nothing.
"""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from src.core.config import settings
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface_ctx
from src.domains.agents.application import action_preparation
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.operation_spec import OperationKind
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.application.schemas import PreferencePatch

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)
#: How long the engine keeps a question, and an act its validity, in these tests.
QUESTION, ACT = 3_600, 900


@pytest.fixture
def on_surface(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The envelope is written at :data:`NOW`, and the surface a test declares is undone."""
    monkeypatch.setattr(action_preparation, "datetime", SimpleNamespace(now=lambda zone: NOW))
    monkeypatch.setattr(settings, "hitl_pending_data_ttl_seconds", QUESTION)
    monkeypatch.setattr(settings, "application_command_ttl_seconds", ACT)
    declared = answer_surface_ctx.set(None)
    yield
    answer_surface_ctx.reset(declared)


def _holds(kind: OperationKind = OperationKind.ACTION) -> timedelta:
    """How long an act prepared now can be confirmed."""
    spec = replace(APPLICATION_OPERATIONS.get("preferences.update"), kind=kind)
    content = build_action_content(
        uuid4(), spec, PreferencePatch(font_size=17), {"font_size": 16}, {"font_size": 17}
    )
    return content.expires_at - NOW


@pytest.mark.usefixtures("on_surface")
class TestHowLongAnActHolds:
    @pytest.mark.parametrize(
        "surface", [None, *(s for s in AnswerSurface if s is not AnswerSurface.EMAIL)]
    )
    def test_the_setting_decides_wherever_the_person_answers_at_once(
        self, surface: AnswerSurface | None
    ) -> None:
        answer_surface_ctx.set(surface)

        assert _holds() == timedelta(seconds=ACT)

    def test_by_e_mail_it_holds_as_long_as_the_question_that_asks_it(self) -> None:
        answer_surface_ctx.set(AnswerSurface.EMAIL)

        assert _holds() == timedelta(seconds=QUESTION)

    def test_by_e_mail_a_longer_setting_is_never_shortened(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(settings, "application_command_ttl_seconds", 7_200)
        answer_surface_ctx.set(AnswerSurface.EMAIL)

        assert _holds() == timedelta(seconds=7_200)

    @pytest.mark.parametrize("kind", [OperationKind.SECURE_HANDOFF, OperationKind.DEVICE])
    def test_what_the_person_finishes_in_the_app_keeps_the_setting(
        self, kind: OperationKind
    ) -> None:
        # No reply finishes a private form or an upload: its short validity is its protection.
        answer_surface_ctx.set(AnswerSurface.EMAIL)

        assert _holds(kind) == timedelta(seconds=ACT)


@pytest.mark.parametrize("fault", ["read", "schema"])
def test_action_envelope_refuses_incompatible_catalogue_contracts(fault: str) -> None:
    spec = APPLICATION_OPERATIONS.get("preferences.update")
    changed = (
        replace(spec, kind=OperationKind.READ)
        if fault == "read"
        else replace(spec, version=spec.version + 1)
    )
    with pytest.raises(ValueError):
        build_action_content(
            uuid4(), changed, PreferencePatch(font_size=17), {"font_size": 16}, {"font_size": 17}
        )
