"""The Pipeline's dependency section names only the tools its planner is offered.

Review 2026-11-25 §9 and plan lot 6: ReAct already writes the section from the tools it
binds, while the Pipeline wrote it from every tool of the request's domains, then gave its
planner a narrower catalogue. A tool cited there but absent from the menu invites a step the
plan cannot hold. The section is now written from the catalogue the planner receives, so a
revision, which receives its own catalogue, follows the same rule.
"""

import pytest

from src.domains.agents.emails.catalogue_manifests import send_email_catalogue_manifest
from src.domains.agents.emails.settings_catalogue_manifests import (
    get_mailbox_settings_catalogue_manifest,
)
from src.domains.agents.google_contacts.catalogue_manifests import (
    create_contact_catalogue_manifest,
    get_contacts_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.planner_links import catalogue_dependencies
from tests.helpers.semantic_links import offered

pytestmark = pytest.mark.unit

REQUEST = (
    get_contacts_catalogue_manifest,
    send_email_catalogue_manifest,
    get_mailbox_settings_catalogue_manifest,
    create_contact_catalogue_manifest,
)
DOMAINS = ["contact", "email"]


def _section(menu: tuple[ToolManifest, ...]) -> str:
    with offered(*REQUEST):
        return catalogue_dependencies(
            DOMAINS, {manifest.name for manifest in menu}, wanted=True, existing_plan=None
        )


def test_a_tool_the_menu_lacks_is_never_cited() -> None:
    section = _section((get_contacts_catalogue_manifest, get_mailbox_settings_catalogue_manifest))
    assert send_email_catalogue_manifest.name not in section
    assert create_contact_catalogue_manifest.name not in section


def test_a_tool_the_menu_holds_is_cited_with_its_source() -> None:
    section = _section((get_contacts_catalogue_manifest, send_email_catalogue_manifest))
    assert send_email_catalogue_manifest.name in section
    assert "$steps.get_contacts." in section


def test_no_section_is_written_when_the_turn_does_not_want_one() -> None:
    with offered(*REQUEST):
        assert (
            catalogue_dependencies(
                DOMAINS, {manifest.name for manifest in REQUEST}, wanted=False, existing_plan=None
            )
            == ""
        )


def test_a_revision_keeps_its_menu_and_appends_the_plan_s_own_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A revision receives its own catalogue: the same scope, then the plan's sources."""
    from src.core.config import settings
    from src.domains.agents.orchestration.plan_schemas import (
        ExecutionPlan,
        ExecutionStep,
        StepType,
    )

    monkeypatch.setattr(settings, "semantic_linking_enabled", True)
    plan = ExecutionPlan(
        user_id="owner",
        steps=[
            ExecutionStep(
                step_id="contacts",
                step_type=StepType.TOOL,
                tool_name=get_contacts_catalogue_manifest.name,
                agent_name="contact_agent",
            ),
            ExecutionStep(
                step_id="send",
                step_type=StepType.TOOL,
                tool_name=send_email_catalogue_manifest.name,
                agent_name="email_agent",
                depends_on=["contacts"],
                parameters={},
            ),
        ],
    )
    menu = {get_contacts_catalogue_manifest.name, send_email_catalogue_manifest.name}
    with offered(*REQUEST):
        section = catalogue_dependencies(DOMAINS, menu, wanted=True, existing_plan=plan)
    assert create_contact_catalogue_manifest.name not in section
    assert '"plan_parameter_sources"' in section
    assert "$steps.contacts." in section.split('"plan_parameter_sources"', 1)[1]
