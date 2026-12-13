"""What the person may dispense LIA from asking, read from the draft the card shows (ADR-418)."""

import importlib
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.domains.agents.authority import acts
from src.domains.agents.authority.acts import (
    OWN_SPACE,
    Act,
    ActReach,
    Target,
    TargetKind,
    act_reach,
    assert_act_registry_completeness,
    normalize_target,
)
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.registry.catalogue import ToolManifest

pytestmark = pytest.mark.unit

#: The agents' source, where every tool manifest is declared.
SOURCE = Path(__file__).resolve().parents[5] / "src" / "domains" / "agents"
#: A module that declares manifests, by its file name.
MANIFEST_MODULE = re.compile(r"(catalogue|manifest)")


def _declared_tool_manifests() -> list[ToolManifest]:
    """Every tool manifest the agents' manifest modules declare, registered or not.

    A manifest built by a function (the SMS tools) is read as the module holds it: a
    constant, or a tuple or list of them.
    """
    found: dict[str, ToolManifest] = {}
    for path in sorted(SOURCE.rglob("*.py")):
        if not MANIFEST_MODULE.search(path.stem):
            continue
        relative = path.relative_to(SOURCE.parents[2]).with_suffix("")
        module = importlib.import_module(".".join(relative.parts))
        for value in vars(module).values():
            members = value if isinstance(value, (list, tuple)) else (value,)
            for member in members:
                if isinstance(member, ToolManifest):
                    found.setdefault(member.name, member)
    return list(found.values())


def _address(value: str) -> Target:
    return Target(TargetKind.ADDRESS, value)


def _reach(draft_type: DraftType, content: dict[str, Any]) -> ActReach | None:
    return act_reach(draft_type.value, content)


class TestEveryDraftTypeIsDeclared:
    def test_the_registry_holds_every_draft_type(self) -> None:
        assert_act_registry_completeness()

    def test_a_missing_draft_type_refuses_the_boot(self, monkeypatch: pytest.MonkeyPatch) -> None:
        declared = dict(acts._DRAFT_ACTS)
        del declared[DraftType.SMS]
        monkeypatch.setattr(acts, "_DRAFT_ACTS", declared)

        with pytest.raises(AssertionError, match="sms"):
            assert_act_registry_completeness()

    def test_no_deletion_is_ever_dispensed(self) -> None:
        deletions = [kind for kind in DraftType if kind.value.endswith("_delete")]

        assert deletions
        for kind in deletions:
            assert isinstance(acts._DRAFT_ACTS[kind], acts.NeverDispensed), kind
            assert act_reach(kind.value, {"to": "someone@example.com"}) is None


class TestAMailReachesEveryRecipient:
    def test_each_recipient_once_as_its_address(self) -> None:
        reach = _reach(
            DraftType.EMAIL,
            {"to": "Alice <Alice@Example.com>, bob@example.com", "cc": "bob@example.com"},
        )

        assert reach == ActReach(
            Act.MAIL, (_address("alice@example.com"), _address("bob@example.com"))
        )

    def test_a_blind_copy_is_a_recipient(self) -> None:
        reach = _reach(DraftType.EMAIL, {"to": "a@example.com", "bcc": "hidden@example.com"})

        assert reach is not None
        assert _address("hidden@example.com") in reach.targets

    @pytest.mark.parametrize(
        "draft_type",
        [DraftType.EMAIL_REPLY, DraftType.EMAIL_FORWARD, DraftType.MAILBOX_DRAFT_SEND],
    )
    def test_a_reply_a_forward_and_a_kept_draft_are_the_same_act(
        self, draft_type: DraftType
    ) -> None:
        reach = _reach(draft_type, {"to": "alice@example.com", "cc": ""})

        assert reach == ActReach(Act.MAIL, (_address("alice@example.com"),))

    @pytest.mark.parametrize("to", ["Alice", "", "alice@", "not an address, bob@example.com"])
    def test_a_recipient_that_is_no_address_makes_the_card_ask(self, to: str) -> None:
        assert _reach(DraftType.EMAIL, {"to": to}) is None


class TestOtherReaches:
    def test_an_sms_reaches_its_lines(self) -> None:
        reach = _reach(
            DraftType.SMS,
            {"recipients": [{"name": "A", "line": "+33 6 12 34 56 78"}], "body": "hi"},
        )

        assert reach == ActReach(Act.SMS, (Target(TargetKind.PHONE, "+33612345678"),))

    def test_an_sms_line_that_is_no_number_makes_the_card_ask(self) -> None:
        assert _reach(DraftType.SMS, {"recipients": [{"name": "A", "line": "abc"}]}) is None

    def test_a_call_reaches_its_number(self) -> None:
        reach = _reach(DraftType.PHONE_CALL, {"callee_phone": "+14155550100"})

        assert reach == ActReach(Act.CALL, (Target(TargetKind.PHONE, "+14155550100"),))

    def test_an_event_without_guests_reaches_the_own_space_alone(self) -> None:
        assert _reach(DraftType.EVENT, {"attendees": []}) == ActReach(Act.EVENT, (OWN_SPACE,))

    def test_an_event_reaches_its_guests(self) -> None:
        reach = _reach(DraftType.EVENT, {"attendees": ["Guest@Example.com"]})

        assert reach == ActReach(Act.EVENT, (_address("guest@example.com"),))

    @pytest.mark.parametrize("attendees", [[], ["guest@example.com"]])
    def test_an_event_in_a_calendar_the_draft_names_asks(self, attendees: list[str]) -> None:
        """A named calendar may be shared: whom it reaches is not read."""
        assert _reach(DraftType.EVENT, {"attendees": attendees, "calendar_id": "team"}) is None

    @pytest.mark.parametrize(
        ("draft_type", "act"),
        [
            (DraftType.TASK, Act.TASK),
            (DraftType.CONTACT, Act.CONTACT),
            (DraftType.SCHEDULED_ACTION, Act.ROUTINE),
        ],
    )
    def test_what_reaches_nobody_else_reaches_the_own_space(
        self, draft_type: DraftType, act: Act
    ) -> None:
        assert _reach(draft_type, {"title": "anything"}) == ActReach(act, (OWN_SPACE,))

    def test_a_form_sent_on_a_site_always_asks(self) -> None:
        """It may commit money, which nothing reads apart yet: a payment is never dispensed."""
        declared = acts._DRAFT_ACTS[DraftType.BROWSER_COMMITMENT]

        assert isinstance(declared, acts.NeverDispensed) and "payment" in declared.reason
        assert (
            _reach(DraftType.BROWSER_COMMITMENT, {"site": "example.com", "label": "Send"}) is None
        )


class TestAnApplicationOperationIsDispensableOnlyWhenDeclared:
    def test_a_reminder_s_creation_reaches_the_own_space(self) -> None:
        reach = _reach(DraftType.APPLICATION_ACTION, {"operation_id": "reminder.create"})

        assert reach == ActReach(Act.REMINDER, (OWN_SPACE,))

    @pytest.mark.parametrize("operation", ["reminder.delete", "preferences.update", "", None])
    def test_any_other_operation_asks(self, operation: str | None) -> None:
        assert _reach(DraftType.APPLICATION_ACTION, {"operation_id": operation}) is None


class TestTheTypedTargetSpeaksTheReadersVocabulary:
    def test_an_address_typed_with_a_name(self) -> None:
        assert normalize_target(TargetKind.ADDRESS, " Alice <ALICE@example.com> ") == _address(
            "alice@example.com"
        )

    def test_a_number_typed_with_spaces(self) -> None:
        assert normalize_target(TargetKind.PHONE, "+33 6 12 34 56 78") == Target(
            TargetKind.PHONE, "+33612345678"
        )

    def test_the_own_space_whatever_is_typed(self) -> None:
        assert normalize_target(TargetKind.OWN, "anything") == OWN_SPACE

    @pytest.mark.parametrize(
        ("kind", "raw"),
        [
            (TargetKind.ADDRESS, "alice"),
            (TargetKind.ADDRESS, "a@b@c.com"),
            (TargetKind.ADDRESS, ""),
            (TargetKind.PHONE, "call me"),
            (TargetKind.PHONE, ""),
        ],
    )
    def test_what_names_no_target_is_refused(self, kind: TargetKind, raw: str) -> None:
        assert normalize_target(kind, raw) is None

    def test_each_act_says_which_targets_it_takes(self) -> None:
        assert acts.ACT_TARGET_KINDS[Act.MAIL] == frozenset({TargetKind.ADDRESS})
        assert acts.ACT_TARGET_KINDS[Act.EVENT] == frozenset({TargetKind.ADDRESS, TargetKind.OWN})
        assert acts.ACT_TARGET_KINDS[Act.REMINDER] == frozenset({TargetKind.OWN})
        assert set(acts.ACT_TARGET_KINDS) == set(Act)


class TestTheBuildersARoutineMayRun:
    """A routine runs a draft tool only when it is a declared builder of a granted act."""

    def test_every_builder_names_a_tool_declared_as_a_draft_tool(self) -> None:
        """Read from every manifest module, whatever the instance registers: a typo fails."""
        declared = {
            manifest.name: manifest.mutation_policy for manifest in _declared_tool_manifests()
        }
        builders = sorted(acts.ACTS_BY_BUILDER)

        assert builders
        assert {builder: declared.get(builder) for builder in builders} == dict.fromkeys(
            builders, "draft"
        )

    def test_a_registered_builder_that_is_no_draft_tool_refuses_the_boot(self) -> None:
        manifests = [SimpleNamespace(name="send_email_tool", mutation_policy="reversible")]

        with pytest.raises(AssertionError, match="send_email_tool: not a draft tool"):
            acts.assert_act_builders_registered(manifests)

    def test_a_builder_this_instance_does_not_register_builds_nothing_and_passes(self) -> None:
        acts.assert_act_builders_registered([])

    def test_a_tool_builds_the_acts_it_is_declared_for_alone(self) -> None:
        assert acts.ACTS_BY_BUILDER["reply_email_tool"] == frozenset({Act.MAIL})
        assert acts.ACTS_BY_BUILDER["create_lia_reminder_tool"] == frozenset({Act.REMINDER})
        assert "delete_email_tool" not in acts.ACTS_BY_BUILDER
        assert "browser_act_tool" not in acts.ACTS_BY_BUILDER
