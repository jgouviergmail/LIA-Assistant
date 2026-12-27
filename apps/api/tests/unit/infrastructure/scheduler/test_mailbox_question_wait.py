"""The wait a question's e-mail states is one somebody keeps.

A question LIA asks by e-mail tells the person how long an answer can still confirm what it
asks (``mailbox_turn_run.answer_wait_seconds``): the shorter of the wait the engine keeps and
the validity an application act states on its own card, in the same e-mail. The first is only
true while every store of pending questions is built with the same setting: one built with
another lifetime would make the e-mail state a wait nobody keeps.
"""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.core.config import settings
from src.core.hitl_question import AskedDraft, drafts_asked
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.infrastructure.scheduler.mailbox_turn_run import (
    answer_wait_seconds,
    question_wait_seconds,
)
from tests.unit.domains.agents.application.cards.drafts import reminder_creation

pytestmark = pytest.mark.unit

SRC = Path(__file__).resolve().parents[4] / "src"
#: The one lifetime a pending question is given, as its source spells it.
THE_SETTING = "settings.hitl_pending_data_ttl_seconds"
NOW = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)


def _called(call: ast.Call) -> str | None:
    """The name a call is made under, whatever it is reached through."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    return func.attr if isinstance(func, ast.Attribute) else None


def _lifetime(call: ast.Call) -> ast.expr | None:
    """The lifetime a store is built with: its second argument, by place or by name."""
    for keyword in call.keywords:
        if keyword.arg == "ttl_seconds":
            return keyword.value
    return call.args[1] if len(call.args) > 1 else None


def stores_built(source: str) -> tuple[int, list[int]]:
    """How many stores of pending questions a source builds, and the lines of those built
    with another lifetime than the setting's."""
    built, another = 0, []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and _called(node) == "HITLStore"):
            continue
        built += 1
        lifetime = _lifetime(node)
        if lifetime is None or ast.unparse(lifetime) != THE_SETTING:
            another.append(node.lineno)
    return built, another


def test_the_wait_an_e_mail_states_is_the_engine_s_own(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "hitl_pending_data_ttl_seconds", 7_200)

    assert question_wait_seconds() == 7_200


def _act(left: timedelta) -> AskedDraft:
    """An application act that can be confirmed that long from now."""
    return AskedDraft("application_action", {"expires_at": (NOW + left).isoformat()})


@pytest.mark.parametrize(
    ("asked", "wait"),
    [
        pytest.param((), 3_600, id="a question that asks no act"),
        pytest.param((AskedDraft("event", {}),), 3_600, id="an act that states none"),
        pytest.param((_act(timedelta(hours=2)),), 3_600, id="the question ends first"),
        pytest.param((_act(timedelta(minutes=15)),), 900, id="the act ends first"),
        pytest.param(
            (_act(timedelta(minutes=40)), _act(timedelta(minutes=10))),
            600,
            id="the first act to end",
        ),
        # What the turn took to ask is no shorter wait: a minute begun is counted whole.
        pytest.param((_act(timedelta(minutes=15, seconds=-3)),), 900, id="seconds later"),
        pytest.param((_act(timedelta(seconds=40)),), 60, id="less than a minute"),
        pytest.param((_act(timedelta(0)),), 0, id="over as it is asked"),
        pytest.param((_act(timedelta(minutes=-5)),), 0, id="over before it is asked"),
    ],
)
def test_an_answer_is_awaited_no_longer_than_what_is_asked_can_be_confirmed(
    monkeypatch: pytest.MonkeyPatch, asked: tuple[AskedDraft, ...], wait: int
) -> None:
    monkeypatch.setattr(settings, "hitl_pending_data_ttl_seconds", 3_600)

    assert answer_wait_seconds(asked, now=NOW) == wait


def test_the_validity_it_reads_is_the_one_an_act_carries_into_its_question() -> None:
    """A real envelope, as a question carries it: a renamed field would be read as none."""
    content = reminder_creation()
    asked = drafts_asked(
        {"type": "draft_critique", "draft_type": "application_action", "draft_content": content}
    )
    until = ApplicationActionDraftContent.model_validate(content).expires_at

    assert answer_wait_seconds(asked, now=until - timedelta(minutes=5)) == 300


@pytest.mark.parametrize(
    "built_with",
    [
        "HITLStore(redis, 60)",
        "HITLStore(redis_client=redis, ttl_seconds=A_WAIT_OF_ITS_OWN)",
        "utils.HITLStore(redis, settings.some_other_seconds)",
        "HITLStore(redis)",
    ],
)
def test_a_store_built_with_another_lifetime_is_found(built_with: str) -> None:
    assert stores_built(f"store = {built_with}\n") == (1, [1])


@pytest.mark.parametrize(
    "built_with",
    [
        "HITLStore(redis, settings.hitl_pending_data_ttl_seconds)",
        "HITLStore(redis_client=redis, ttl_seconds=settings.hitl_pending_data_ttl_seconds)",
        "await HITLStore(ttl_seconds=settings.hitl_pending_data_ttl_seconds, redis_client=r).get(x)",
    ],
)
def test_a_store_built_with_the_setting_is_left_alone(built_with: str) -> None:
    assert stores_built(f"async def read():\n    return {built_with}\n") == (1, [])


def test_every_store_of_pending_questions_is_built_with_the_wait_the_e_mail_states() -> None:
    seen = 0
    another: dict[str, list[int]] = {}
    for path in sorted(SRC.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if "HITLStore(" not in source:
            continue
        built, lines = stores_built(source)
        seen += built
        if lines:
            another[path.relative_to(SRC).as_posix()] = lines

    # The engine does build such stores: a guard that reads none would hold nothing.
    assert seen > 0
    assert another == {}, (
        "a pending question kept for another time than "
        f"{THE_SETTING}: the e-mail of a question would state a wait nobody keeps"
    )
