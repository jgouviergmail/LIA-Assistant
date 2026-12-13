"""The Operations screen words every member of the vocabularies the API states (ADR-408).

The administration screen shows a run's state, its kind, how a command ended,
what a decision came to. Each is a closed vocabulary of the API, and the screen
words a member by a locale key; one it does not know is shown as its raw word.
TypeScript cannot import a Python vocabulary, so nothing but this guard notices
a member added on one side: it holds each family of keys of the reference
locale EQUAL to its vocabulary (the five other languages follow by key parity),
and the two places where the web decides on a member's name.
"""

from __future__ import annotations

import json
import re
import typing
from pathlib import Path
from typing import Any

import pytest

from src.domains.devops import servers
from src.domains.devops.admin_service import CliUpdateState, SelfTestState
from src.domains.devops.credentials import CredentialKind, CredentialSource
from src.domains.devops.models import UNSETTLED_STATUSES, DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.recovery import OperatorClose
from src.domains.devops.verdict import CommandEnd
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

WEB = repo_root_or_skip() / "apps" / "web"


def _operations() -> dict[str, Any]:
    locale = json.loads((WEB / "locales" / "en" / "translation.json").read_text(encoding="utf-8"))
    block = locale["settings"]["admin"]["operations"]
    assert isinstance(block, dict)
    return block


def _keys(*path: str) -> set[str]:
    node: Any = _operations()
    for part in path:
        node = node[part]
    assert isinstance(node, dict), path
    return set(node)


def _members(literal: Any) -> set[str]:
    return set(typing.get_args(literal))


def _source(relative: str) -> str:
    path: Path = WEB / "src" / relative
    return path.read_text(encoding="utf-8")


def test_every_state_and_kind_of_a_run_has_its_word() -> None:
    assert _keys("journal", "status") == {status.value for status in DevOpsRunStatus}
    assert _keys("journal", "kind") == {kind.value for kind in DevOpsRunKind}


def test_every_end_of_a_command_has_its_word() -> None:
    assert _keys("journal", "detail", "outcome") == _members(CommandEnd)


def test_every_outcome_of_a_decision_to_close_has_its_word() -> None:
    assert _keys("journal", "close", "outcome") == {outcome.value for outcome in OperatorClose}


def test_every_state_of_a_self_test_and_of_an_update_has_its_word() -> None:
    assert _keys("hosts", "selftest") == _members(SelfTestState)
    assert _members(CliUpdateState) <= _keys("hosts", "update")


def test_every_defect_of_the_declaration_has_its_word() -> None:
    defects = {value for name, value in vars(servers).items() if name.startswith("DEFECT_")}

    assert len(defects) == 3 and _keys("declaration", "defects") == defects


def test_every_kind_and_source_of_the_credential_has_its_word() -> None:
    assert _keys("credential", "kind") == _members(CredentialKind)
    # « none » is the screen's own: no credential is set.
    assert _keys("credential", "state") == _members(CredentialSource) | {"none"}


def test_the_screen_calls_open_the_runs_the_api_calls_unsettled() -> None:
    """`isOpenRun` decides whether « Close this run » is offered at all."""
    body = re.search(
        r"export function isOpenRun\([^)]*\): boolean \{(.*?)\n\}",
        _source("lib/operations.ts"),
        re.S,
    )

    assert body is not None
    assert set(re.findall(r"'([a-z_]+)'", body.group(1))) == set(UNSETTLED_STATUSES)


def _declared_set(name: str) -> set[str]:
    """The members of a set the run's screen declares by that name."""
    declared = re.search(
        rf"const {name} = new Set\(\[(.*?)\]\)",
        _source("components/settings/operations/OperationsRun.tsx"),
    )
    assert declared is not None, name
    return set(re.findall(r"'([a-z_]+)'", declared.group(1)))


def test_the_screen_calls_closed_the_two_decisions_that_closed_the_run() -> None:
    """The others left the run open: said as information, never as a success."""
    assert _declared_set("CLOSED_IT") == {
        OperatorClose.CLOSED.value,
        OperatorClose.ABANDONED.value,
    }


def test_the_screen_keeps_the_button_of_the_two_decisions_that_left_the_run_open() -> None:
    """Every other decision finds the run closed: its button leaves and what was said
    takes its place. A decision added to the API is in one set or the other."""
    left_open = _declared_set("LEFT_OPEN")

    assert left_open == {OperatorClose.RUNNING.value, OperatorClose.FOLLOWED.value}
    assert left_open | _declared_set("CLOSED_IT") | {OperatorClose.NOT_OPEN.value} == {
        outcome.value for outcome in OperatorClose
    }
