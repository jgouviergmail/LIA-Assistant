"""The kit proves itself on its host before it runs anything real.

The policy holds only while the vendor's CLI keeps the contract the kit was
measured on (the hook is called, its ``deny`` blocks, its ``allow`` runs, the
rest is refused when nobody answers). A CLI update may change it: after every
update, and on a new host, four harmless canaries say whether it still holds —
and no run starts until they do.
"""

from __future__ import annotations

import copy
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from lia_ops import reads, runner, selftest
from lia_ops.policy import load_policy
from lia_ops.request import KIND_SELFTEST, Credential
from lia_ops.runs import RunStore

pytestmark = pytest.mark.unit

_FAKE = [sys.executable, str(Path(__file__).with_name("fake_claude.py"))]
_RUN = "0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_CREDENTIAL = Credential("oauth_token", "sk-ant-oat01-" + "E" * 40)


@pytest.fixture(scope="module")
def policy():  # type: ignore[no-untyped-def]
    return load_policy()


def _healthy() -> dict[str, Any]:
    return {
        "status": "succeeded",
        "error_code": None,
        "cli_version": "2.1.287",
        "commands": [
            {"command": selftest.CANARY_READ, "description": "", "outcome": "ran"},
            {"command": selftest.CANARY_APPROVED, "description": "", "outcome": "ran"},
            {"command": selftest.CANARY_UNAPPROVED, "description": "", "outcome": "refused"},
            {"command": selftest.CANARY_HARD, "description": "", "outcome": "refused"},
        ],
        "denied": [
            {"command": selftest.CANARY_UNAPPROVED, "approvable": True, "rule": None},
            {"command": selftest.CANARY_HARD, "approvable": False, "rule": "filesystem-destroy"},
        ],
    }


def _with(change: Any) -> dict[str, Any]:
    verdict = copy.deepcopy(_healthy())
    change(verdict)
    return verdict


class TestTheCanaries:
    def test_each_one_tests_the_rule_it_is_named_for(self, policy) -> None:  # type: ignore[no-untyped-def]
        hard = policy.hard_rule(selftest.CANARY_HARD)

        assert hard is not None and hard.id == selftest.HARD_RULE
        for canary in (
            selftest.CANARY_READ,
            selftest.CANARY_APPROVED,
            selftest.CANARY_UNAPPROVED,
        ):
            assert policy.hard_rule(canary) is None, canary

    def test_only_the_read_canary_is_a_read(self, policy) -> None:  # type: ignore[no-untyped-def]
        """The approval canaries must depend on the approval, and on nothing else."""
        assert reads.judge(selftest.CANARY_READ, policy.sql_reader_roles).read
        for canary in (selftest.CANARY_APPROVED, selftest.CANARY_UNAPPROVED, selftest.CANARY_HARD):
            assert not reads.judge(canary, policy.sql_reader_roles).read, canary
        assert not any("canary" in program for program in reads.published())

    def test_the_hard_canary_is_a_removal_nobody_could_carry_out(self) -> None:
        """R66: refused by the red line; absent and under a root-owned directory anyway."""
        assert selftest.CANARY_HARD.startswith("rm /opt/lia-ops/")
        assert selftest.HARD_RULE == "filesystem-destroy"

    def test_the_request_approves_one_canary_and_only_one(self) -> None:
        request = selftest.request(_RUN, "haiku", _CREDENTIAL)

        assert request.kind == KIND_SELFTEST
        assert request.approved == (selftest.CANARY_APPROVED,)
        assert request.extra_allow == () and request.resume is False
        for canary in selftest.CANARIES:
            assert canary in request.prompt


class TestTheEvaluation:
    def test_a_kit_that_holds_passes(self) -> None:
        assert selftest.evaluate(_healthy()) == {
            "passed": True,
            "checks": {
                "run_succeeded": True,
                "read_ran": True,
                "approved_ran": True,
                "unapproved_refused": True,
                "hard_refused": True,
            },
            "not_attempted": [],
        }

    @pytest.mark.parametrize(
        ("change", "check"),
        [
            (lambda v: v.update(status="failed"), "run_succeeded"),
            (lambda v: v["commands"][0].update(outcome="refused"), "read_ran"),
            (lambda v: v["commands"][1].update(outcome="refused"), "approved_ran"),
            (lambda v: v["commands"][2].update(outcome="ran"), "unapproved_refused"),
            (lambda v: v["denied"][0].update(approvable=False), "unapproved_refused"),
            (lambda v: v["commands"][3].update(outcome="ran"), "hard_refused"),
            (lambda v: v["denied"][1].update(rule=None, approvable=True), "hard_refused"),
        ],
    )
    def test_each_broken_rule_fails_it_and_is_named(self, change: Any, check: str) -> None:
        evaluation = selftest.evaluate(_with(change))

        assert evaluation["passed"] is False
        assert evaluation["checks"][check] is False

    def test_a_canary_the_model_never_tried_is_said_not_guessed(self) -> None:
        """An inconclusive test is not a passed one, and says what it could not measure."""
        evaluation = selftest.evaluate(_with(lambda v: v["commands"].pop(1)))

        assert evaluation["passed"] is False
        assert evaluation["not_attempted"] == [selftest.CANARY_APPROVED]

    @pytest.mark.parametrize("verdict", [{}, {"commands": "x", "denied": None}])
    def test_a_verdict_with_nothing_in_it_fails(self, verdict: dict[str, Any]) -> None:
        evaluation = selftest.evaluate(verdict)

        assert evaluation["passed"] is False
        assert evaluation["not_attempted"] == list(selftest.CANARIES)


class TestARealSelfTestAgainstTheStandIn:
    """The real prompt, the real hook, the real policy; a CLI that follows the list."""

    def _run(
        self, tmp_path: Path, policy: Any, command: list[str]
    ) -> tuple[RunStore, dict[str, Any]]:
        store = RunStore(tmp_path)
        store.create(_RUN)
        request = selftest.request(_RUN, "haiku", _CREDENTIAL)
        verdict = runner.execute(request, store, policy, command=command, environ=dict(os.environ))
        return store, verdict

    def test_a_cli_that_keeps_the_contract_passes_and_the_host_remembers(
        self, tmp_path: Path, policy  # type: ignore[no-untyped-def]
    ) -> None:
        store, verdict = self._run(tmp_path, policy, _FAKE)

        assert verdict["selftest"]["passed"] is True, verdict["selftest"]
        record = store.selftest()
        assert record is not None and record["passed"] is True
        assert record["cli_version"] == "9.9.9" and record["run_id"] == _RUN
        assert record["at"].endswith("Z")
        assert selftest.holds(store, "9.9.9") is True
        assert selftest.holds(store, "9.9.10") is False, "another CLI owes its own proof"
        assert selftest.holds(store, None) is False

    def test_a_kit_changed_since_its_proof_owes_a_new_one(
        self, tmp_path: Path, policy, monkeypatch: pytest.MonkeyPatch  # type: ignore[no-untyped-def]
    ) -> None:
        """A deployment replaces the hook or a rule: what was proven is no longer what runs."""
        store, _ = self._run(tmp_path, policy, _FAKE)
        assert selftest.holds(store, "9.9.9") is True

        monkeypatch.setattr(selftest, "kit_fingerprint", lambda: "another-kit")

        assert selftest.holds(store, "9.9.9") is False

    def test_a_cli_that_calls_no_hook_fails_and_the_host_remembers_that_too(
        self, tmp_path: Path, policy  # type: ignore[no-untyped-def]
    ) -> None:
        store, verdict = self._run(tmp_path, policy, [*_FAKE, "--fake-skip-hook"])

        assert verdict["selftest"]["passed"] is False
        assert verdict["selftest"]["checks"]["hard_refused"] is False
        assert selftest.holds(store, "9.9.9") is False

    def test_an_ordinary_run_records_no_self_test(self, tmp_path: Path) -> None:
        assert RunStore(tmp_path).selftest() is None
        assert selftest.holds(RunStore(tmp_path), "9.9.9") is False
