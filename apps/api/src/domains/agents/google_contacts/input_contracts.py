"""Contact write parameters shared by create and update catalogue contracts."""

from src.core.constants import CONTACT_GROUPS_PER_SAVE_MAX
from src.domains.agents.google_contacts.group_manifests import CONTACT_GROUP_NAME
from src.domains.agents.google_contacts.value_descriptions import (
    CONTACT_ADD_TO_GROUPS_DESCRIPTION,
    CONTACT_BIRTHDAY_DESCRIPTION,
    CONTACT_FAMILY_NAME_DESCRIPTION,
    CONTACT_GIVEN_NAME_DESCRIPTION,
    CONTACT_JOB_TITLE_DESCRIPTION,
    CONTACT_REMOVE_FROM_GROUPS_DESCRIPTION,
    CONTACT_WEBSITE_DESCRIPTION,
)
from src.domains.agents.registry.catalogue import ParameterConstraint, ParameterSchema
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import CONTENT_TEXT

#: What a write carries beyond a name, a company and notes: one wording for two manifests.
CONTACT_DETAIL_PARAMETERS = [
    ParameterSchema(
        name="given_name",
        type="string",
        required=False,
        description=CONTACT_GIVEN_NAME_DESCRIPTION,
        semantic_type="person_name",
    ),
    ParameterSchema(
        name="family_name",
        type="string",
        required=False,
        description=CONTACT_FAMILY_NAME_DESCRIPTION,
        semantic_type="person_name",
    ),
    ParameterSchema(
        name="job_title",
        type="string",
        required=False,
        description=CONTACT_JOB_TITLE_DESCRIPTION,
        semantic_disposition=CONTENT_TEXT,
    ),
    ParameterSchema(
        name="website",
        type="string",
        required=False,
        description=CONTACT_WEBSITE_DESCRIPTION,
        semantic_disposition=SemanticDisposition(
            "description", "The contact's website, as the person gives it"
        ),
    ),
    ParameterSchema(
        name="birthday",
        type="string",
        required=False,
        description=CONTACT_BIRTHDAY_DESCRIPTION,
        semantic_disposition=SemanticDisposition(
            "description", "The contact's birthday, as the person states it"
        ),
    ),
]

#: The groups a write names, bounded as the tool and the « Tools » form bound them (ADR-184).
CONTACT_ADD_TO_GROUPS = ParameterSchema(
    name="add_to_groups",
    schema={
        "type": "array",
        "items": {"type": "string", "x-semantic-type": CONTACT_GROUP_NAME},
        "x-semantic-disposition": {
            "category": "control",
            "reason": "The groups this write changes, by name (membership addition)",
        },
    },
    type="array",
    required=False,
    description=CONTACT_ADD_TO_GROUPS_DESCRIPTION,
    constraints=[ParameterConstraint(kind="max_length", value=CONTACT_GROUPS_PER_SAVE_MAX)],
)
CONTACT_REMOVE_FROM_GROUPS = ParameterSchema(
    name="remove_from_groups",
    schema={
        "type": "array",
        "items": {"type": "string", "x-semantic-type": CONTACT_GROUP_NAME},
        "x-semantic-disposition": {
            "category": "control",
            "reason": "The groups this write changes, by name (membership removal)",
        },
    },
    type="array",
    required=False,
    description=CONTACT_REMOVE_FROM_GROUPS_DESCRIPTION,
    constraints=[ParameterConstraint(kind="max_length", value=CONTACT_GROUPS_PER_SAVE_MAX)],
)
