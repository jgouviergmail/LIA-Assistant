"""A proposed skill may be installed on a confirmation, where no card is clicked (ADR-327)."""

from src.domains.agents.application.operation_spec import ApplicationOperationSpec, OperationKind
from src.domains.agents.application.outcomes import ApplicationExecutionOutcome
from src.domains.agents.application.skill_proposal_install_schemas import (
    SkillProposalInstallPatch,
)
from src.domains.feature_switches.registry import PlatformCapability

SKILL_PROPOSAL_INSTALL_OPERATION = ApplicationOperationSpec(
    operation_id="skill_proposal.install",
    tool_name="install_lia_skill_proposal_tool",
    sections=("skills",),
    input_model=SkillProposalInstallPatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
    required_capabilities=(PlatformCapability.SKILLS,),
)
