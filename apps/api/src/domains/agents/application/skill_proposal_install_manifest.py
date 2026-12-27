"""Installing a skill LIA proposed in the chat, where its card's button is not there."""

from src.domains.agents.application.output_contracts import pending_application_output_fields
from src.domains.agents.application.skill_proposal_install_schemas import (
    SkillProposalInstallInput,
)
from src.domains.agents.application.skill_proposal_install_spec import (
    SKILL_PROPOSAL_INSTALL_OPERATION,
)
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_dispositions import CONFIRMATION_ENVELOPE

SKILL_PROPOSAL_INSTALL_MANIFEST = ToolManifest(
    name=SKILL_PROPOSAL_INSTALL_OPERATION.tool_name,
    agent="setting_agent",
    description="Prepare mandatory exact confirmation to install ONE skill LIA proposed in this account's chat and that is still pending (import_user_skill never installs: the proposal's own card does, at a click). Use it when the person asks to install a proposed skill, in particular where no card shows an Install button (a messaging channel, a device's key). Select proposal_id from get_lia_skill_proposals_tool. The confirmation names the skill, its description, each file with its size and, when it replaces one of the person's own skills, what it adds, changes and removes; a file's text is never shown here, the proposal's card in the application shows it. The approval is bound to the package's fingerprint: a proposal that expired, or whose package or replaced skill changed since, installs nothing and needs a new proposal; a proposal already installed answers as already done and nothing runs twice; an install whose outcome is unknown is never replayed. Refused where the operator switched off skills written in the chat. No skill execution, model, network or other account.",
    parameters=[
        ParameterSchema(
            name="request",
            type="object",
            required=True,
            description="Exact pending proposal id",
            schema=SkillProposalInstallInput.model_json_schema(),
        )
    ],
    outputs=pending_application_output_fields(CONFIRMATION_ENVELOPE),
    cost=CostProfile(),
    permissions=PermissionProfile(data_classification="CONFIDENTIAL"),
    binding_unit="lia_skills",
    tool_category="create",
    mutation_policy="draft",
    initiative_eligible=False,
    semantic_keywords=[
        "install the skill you proposed",
        "install the proposed skill",
        "add the skill you wrote to my skills",
        "yes install that skill",
    ],
    display=DisplayMetadata(emoji="🧩", i18n_key="install_lia_skill_proposal", category="tool"),
)
