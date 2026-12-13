"""Placeholder-contact guard — fabricated emails are rejected before the LLM.

Prod 2026-07-17: the planner filled ``attendees=['jane.doe@example.com']``
for a real contact instead of resolving or omitting. RFC 2606 reserved domains
in a non-free-text MUTATION parameter are always an hallucination: the
deterministic pre-LLM check rejects the plan with replanning feedback. Reads
and free-text fields (a body quoting example.com) are exempt.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from src.domains.agents.orchestration.plan_schemas import (
    ExecutionPlan,
    ExecutionStep,
    StepType,
)
from src.domains.agents.orchestration.semantic_validator import (
    PlanSemanticValidator,
    SemanticIssueType,
    detect_placeholder_contacts,
)

pytestmark = pytest.mark.unit


def _step(tool_name: str, parameters: dict, step_id: str = "step_1") -> ExecutionStep:
    return ExecutionStep(
        step_id=step_id,
        step_type=StepType.TOOL,
        agent_name="event_agent",
        tool_name=tool_name,
        parameters=parameters,
    )


def _plan(*steps: ExecutionStep) -> ExecutionPlan:
    return ExecutionPlan(plan_id="p", user_id="u", session_id="s", steps=list(steps))


def test_detects_placeholder_email_in_mutation_list_param() -> None:
    plan = _plan(
        _step(
            "create_event_tool",
            {
                "summary": "Petit-déjeuner",
                "start_datetime": "2026-07-18T09:30:00",
                "attendees": ["jane.doe@example.com"],
            },
        )
    )
    findings = detect_placeholder_contacts(plan)
    assert findings == ["step_1.attendees='jane.doe@example.com'"]


@pytest.mark.parametrize(
    "email",
    ["a@example.org", "b@mail.example.net", "c@foo.invalid", "d@bar.test"],
)
def test_detects_every_rfc2606_reserved_domain(email: str) -> None:
    plan = _plan(_step("send_email_tool", {"to": email, "body": "hello"}))
    assert detect_placeholder_contacts(plan)


def test_read_only_steps_are_exempt() -> None:
    plan = _plan(_step("get_emails_tool", {"query": "from test@example.com"}))
    assert detect_placeholder_contacts(plan) == []


def test_free_text_params_are_exempt() -> None:
    """A dictated body may legitimately QUOTE a placeholder address."""
    plan = _plan(
        _step(
            "send_email_tool",
            {"to": "marie@gmail.com", "body": "use demo@example.com for the sandbox"},
        )
    )
    assert detect_placeholder_contacts(plan) == []


def test_real_emails_pass() -> None:
    plan = _plan(
        _step(
            "create_event_tool",
            {
                "summary": "Petit-déjeuner",
                "start_datetime": "2026-07-18T09:30:00",
                "attendees": ["alex.martin@gmail.com"],
            },
        )
    )
    assert detect_placeholder_contacts(plan) == []


@pytest.mark.parametrize(
    "email",
    ["a@test.com", "b@invalid-corp.fr", "c@example-industries.com", "d@testard.io"],
)
def test_lookalike_real_domains_never_false_positive(email: str) -> None:
    """test.com / invalid-* / example-* are REAL registrable domains — the
    reserved TLDs only match as the final dotted label."""
    plan = _plan(_step("send_email_tool", {"to": email, "body": "x"}))
    assert detect_placeholder_contacts(plan) == []


async def test_validate_rejects_placeholder_deterministically() -> None:
    """Integration through validate(): rejected BEFORE any LLM call, with the
    resolve-or-omit feedback the replanner needs."""
    plan = _plan(
        _step(
            "create_event_tool",
            {
                "summary": "Petit-déjeuner avec Paul Lemoine",
                "start_datetime": "2026-07-18T09:30:00",
                "end_datetime": "2026-07-18T10:30:00",
                "timezone": "Europe/Paris",
                "attendees": ["jane.doe@example.com"],
            },
        )
    )
    result = await PlanSemanticValidator().validate(
        plan, "crée le rdv petit déjeuner avec Jérôme", user_language="fr"
    )
    assert result.is_valid is False
    assert result.confidence == 1.0  # programmatic detection
    assert result.issues[0].issue_type == SemanticIssueType.WRONG_PARAMETERS
    assert "get_contacts_tool" in (result.issues[0].suggested_fix or "")


def _invitation(*attendees: str) -> ExecutionPlan:
    return _plan(
        _step(
            "create_event_tool",
            {
                "summary": "Démo",
                "start_datetime": "2026-12-14T10:00:00",
                "end_datetime": "2026-12-14T11:00:00",
                "timezone": "Europe/Paris",
                "attendees": [*attendees],
            },
        )
    )


def test_an_address_the_person_wrote_themself_is_no_fabrication() -> None:
    """Fabricated means invented by the planner; what the person typed is theirs to ask.

    Measured on a real turn, 2026-12-10: a request that itself gave an address of a
    reserved domain was sent to a clarification — « some details do not look right ».
    """
    said = ("Invite jean.test@example.org to the demo on Monday",)

    assert detect_placeholder_contacts(_invitation("jean.test@example.org"), said) == []


def test_an_address_they_did_not_write_is_still_refused_beside_one_they_did() -> None:
    said = ("Invite jean.test@example.org and Jane to the demo",)

    findings = detect_placeholder_contacts(
        _invitation("jean.test@example.org", "jane.doe@example.com"), said
    )

    assert findings == ["step_1.attendees='jane.doe@example.com'"]


def test_another_mailbox_of_the_domain_they_named_is_a_fabrication() -> None:
    """The person's words vouch for the address they wrote, never for its whole domain."""
    said = ("Invite jean.test@example.org to the demo",)

    assert detect_placeholder_contacts(_invitation("jeanne@example.org"), said) == [
        "step_1.attendees='jeanne@example.org'"
    ]


def test_the_tail_of_an_address_they_wrote_is_another_address() -> None:
    """An address is compared whole: a shorter mailbox is not « in » the one they typed."""
    said = ("Invite marianne@example.org to the demo",)

    assert detect_placeholder_contacts(_invitation("anne@example.org"), said) == [
        "step_1.attendees='anne@example.org'"
    ]


@pytest.mark.parametrize(
    "said",
    [
        ("INVITE Jean.Test@Example.ORG to the demo",),
        ("", "invite jean.test@example.org à la démo"),  # the pivot is empty: the original speaks
        ("Invite him to the demo", "invite jean.test@example.org à la démo"),
    ],
)
def test_their_wording_is_read_in_either_form_whatever_its_case(said: tuple[str, ...]) -> None:
    assert detect_placeholder_contacts(_invitation("jean.test@example.org"), said) == []


def test_a_text_mixing_their_address_and_an_invented_one_is_refused() -> None:
    plan = _plan(
        _step("create_event_tool", {"location": "jean.test@example.org, jane.doe@example.com"})
    )

    assert detect_placeholder_contacts(plan, ("write to jean.test@example.org",)) != []


def test_the_repair_leaves_alone_the_address_the_person_wrote() -> None:
    """The repair half reads the same fact: it restores over a fabrication, never over
    the person's own words."""
    from src.domains.agents.orchestration.plan_predicates import restore_fabricated_parameters

    previous = _invitation("paul@lemoine.fr")
    replanned = _invitation("jean.test@example.org")

    restored = restore_fabricated_parameters(
        replanned, previous, said=("finally, invite jean.test@example.org instead",)
    )

    assert restored == []
    assert replanned.steps[0].parameters["attendees"] == ["jean.test@example.org"]


def test_the_repair_still_restores_over_an_invented_address() -> None:
    from src.domains.agents.orchestration.plan_predicates import restore_fabricated_parameters

    previous = _invitation("paul@lemoine.fr")
    replanned = _invitation("paul.lemoine@example.com")

    restored = restore_fabricated_parameters(replanned, previous, said=("invite Paul",))

    assert restored == ["step_1.attendees"]
    assert replanned.steps[0].parameters["attendees"] == ["paul@lemoine.fr"]


async def test_validate_reads_the_persons_own_words_before_refusing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Through validate(): the original request vouches for the address, the pivot need not."""
    from src.domains.agents.orchestration import semantic_validator

    monkeypatch.setattr(
        semantic_validator,
        "should_trigger_semantic_validation",
        lambda *args, **kwargs: (False, "nothing more to review in this test"),
    )
    # The learned-pattern lookup reads Redis: a unit test reaches no service (F028).
    monkeypatch.setattr(
        "src.domains.agents.services.plan_pattern_learner.can_skip_validation",
        AsyncMock(return_value=False),
    )

    result = await PlanSemanticValidator().validate(
        _invitation("jean.test@example.org"),
        "invite him to the demo on Monday",
        user_language="fr",
        original_request="invite jean.test@example.org à la démo de lundi",
    )

    assert result.is_valid is True
