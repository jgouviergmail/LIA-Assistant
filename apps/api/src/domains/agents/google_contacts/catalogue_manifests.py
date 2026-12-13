"""
Catalogue manifests for Google Contacts tools.
Optimized for orchestration efficiency.

Architecture Simplification (2026-01):
- get_contacts_tool replaces search_contacts_tool + list_contacts_tool + get_contact_details_tool
- Always returns full contact content (all fields)
- Supports query mode (search) OR ID mode (direct fetch)
"""

from src.core.config import settings
from src.core.constants import GOOGLE_CONTACTS_SCOPES
from src.core.field_names import FIELD_QUERY, FIELD_RESOURCE_NAME
from src.domains.agents.google_contacts.common_mappings import get_contacts_field_mappings
from src.domains.agents.google_contacts.group_manifests import (
    get_contact_group_members_catalogue_manifest,
    list_contact_groups_catalogue_manifest,
)
from src.domains.agents.google_contacts.input_contracts import (
    CONTACT_ADD_TO_GROUPS,
    CONTACT_DETAIL_PARAMETERS,
    CONTACT_REMOVE_FROM_GROUPS,
)
from src.domains.agents.google_contacts.value_descriptions import (
    CONTACT_ADDRESS_DESCRIPTION,
    CONTACT_CLEAR_BIRTHDAY_DESCRIPTION,
    CONTACT_EMAIL_DESCRIPTION,
    CONTACT_PHONE_DESCRIPTION,
)
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.consumer_roles import CHAIN_AN_EMAIL, EMAIL, PLACE
from src.domains.agents.registry.output_declarations import (
    collection_output,
    count_output,
    outcome_output,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    BEHAVIOUR_SWITCH,
    FREE_QUERY,
    RESULT_BOUND,
)

# ============================================================================
# 1. GET CONTACTS (Unified - replaces search + list + details)
# ============================================================================
_get_contacts_desc = (
    "**Tool: get_contacts_tool** - Get contacts with full details.\n"
    "\n"
    "**USAGE**:\n"
    "- Search by name/phone/email: use `query` parameter\n"
    "- Fetch by ID (from $steps or CONTEXT only): use `resource_name` or `resource_names`\n"
    "- List all contacts: omit all parameters\n"
    "\n"
    "**SEARCHABLE FIELDS** (query parameter):\n"
    "- names, family names, emails, phone numbers, organizations ONLY\n"
    "- Other fields (addresses, cities, regions): Response LLM filters results\n"
    "\n"
    "**COMMON USE CASES**:\n"
    "- 'find Jean Dupont' → query='Jean Dupont'\n"
    "- 'who is 06 12 34 56 78' → query='06 12 34 56 78'\n"
    "- 'show my contacts' → query='' (empty, returns all)\n"
    "- 'details of this contact' → resource_name=ID from $steps or CONTEXT\n"
    "\n"
    "**RETURNS**: Full contact info (names, emails, phones, addresses, organizations, etc.)."
)

get_contacts_catalogue_manifest = ToolManifest(
    name="get_contacts_tool",
    tool_category="search",
    concurrency_safe=True,
    result_reuse_ttl_seconds=60,
    agent="contact_agent",
    description=_get_contacts_desc,
    # Discriminant phrases - Personal contact operations
    semantic_keywords=[
        # Contact lookup by identifier
        "find person in my address book by name",
        "lookup contact phone number from contacts",
        "get email address of someone I know",
        "who is this person in my contacts",
        # Contact search
        "search my personal contacts for someone",
        "find contact by phone number reverse lookup",
        "whose email address is this in contacts",
        "person named in my address book",
        # Contact listing
        "show all contacts in my address book",
        "list people in my personal contacts",
        "browse my saved contact entries",
        # Contact details
        "full details of contact from address book",
        "home address of person in my contacts",
        "birthday and organization of contact",
        "complete profile of someone I know",
        # Family and groups
        "family members in my contacts list",
        "colleagues saved in address book",
        "all relatives contact information",
    ],
    parameters=[
        # Query mode parameter
        ParameterSchema(
            name=FIELD_QUERY,
            type="string",
            required=False,
            description="Query (name, email, phone). Optional - empty for all contacts.",
            constraints=[],
            semantic_disposition=FREE_QUERY,
        ),
        # ID mode parameters
        ParameterSchema(
            name=FIELD_RESOURCE_NAME,
            type="string",
            required=False,
            description="Contact ID from $steps or CONTEXT for direct fetch.",
            semantic_type="contact_id",
        ),
        ParameterSchema(
            name="resource_names",
            schema={"type": "array", "items": {"type": "string", "x-semantic-type": "contact_id"}},
            type="array",
            required=False,
            description="Multiple contact IDs from $steps or CONTEXT for batch fetch.",
            semantic_type="contact_id",
        ),
        # Common options
        ParameterSchema(
            name="fields",
            type="array",
            required=False,
            description="Provider contact fields to retrieve; omitted uses the operation's default projection.",
            schema={
                "type": "array",
                "x-semantic-disposition": {
                    "category": "control",
                    "reason": "Requested provider field projection",
                },
                "items": {
                    "type": "string",
                    "x-semantic-disposition": {
                        "category": "control",
                        "reason": "Provider field selector normalized by the contact reader",
                    },
                },
            },
        ),
        ParameterSchema(
            name="force_refresh",
            type="boolean",
            required=False,
            description="Bypass the contact provider cache for this read.",
            schema={
                "type": "boolean",
                "default": False,
                "x-semantic-disposition": {
                    "category": "control",
                    "reason": "Explicit provider-cache bypass requested for this invocation",
                },
            },
        ),
        ParameterSchema(
            name="max_results",
            type="integer",
            required=False,
            description=f"Max results (def: {settings.contacts_tool_default_limit}, max: {settings.contacts_tool_default_max_results})",
            constraints=[
                ParameterConstraint(
                    kind="maximum", value=settings.contacts_tool_default_max_results
                )
            ],
            semantic_disposition=RESULT_BOUND,
        ),
    ],
    outputs=[
        # Full contact outputs (merged from all tools)
        collection_output("contacts", "List of contacts with full details"),
        OutputFieldSchema(
            path="contacts[].resource_name",
            type="string",
            description="Contact ID",
            semantic_type="contact_id",
        ),
        OutputFieldSchema(
            path="contacts[].name",
            type="string",
            description="Full Name",
            semantic_type="person_name",  # For cross-domain: can identify a person
        ),
        collection_output("contacts[].emailAddresses", "Email addresses (Google API format)"),
        OutputFieldSchema(
            path="contacts[].emailAddresses[].value",
            type="string",
            description="Email address value",
            semantic_type="email_address",  # For cross-domain: can send emails, invite attendees
        ),
        collection_output("contacts[].phoneNumbers", "Phone numbers (Google API format)"),
        OutputFieldSchema(
            path="contacts[].phoneNumbers[].value",
            type="string",
            description="Phone number value",
            semantic_type="phone_number",  # For cross-domain: can call/SMS
        ),
        collection_output("contacts[].addresses", "Physical addresses"),
        OutputFieldSchema(
            path="contacts[].addresses[].formattedValue",
            type="string",
            description="Full formatted postal address (street, city, postal code, country)",
            semantic_type="physical_address",  # For cross-domain: routes.destination, places
        ),
        collection_output("contacts[].organizations", "Organizations"),
        OutputFieldSchema(
            path="contacts[].organizations[].name",
            type="string",
            nullable=True,
            description="Organization name",
            semantic_type="organization_name",
        ),
        OutputFieldSchema(
            path="contacts[].addresses[].city",
            type="string",
            nullable=True,
            description="City",
            semantic_type="locality",
        ),
        OutputFieldSchema(
            path="contacts[].addresses[].postalCode",
            type="string",
            nullable=True,
            description="Postal code",
            semantic_type="postal_code",
        ),
        OutputFieldSchema(
            path="contacts[].addresses[].countryCode",
            type="string",
            nullable=True,
            description="ISO country code",
            semantic_type="country_code",
        ),
        collection_output("contacts[].birthdays", "Birthdays"),
        OutputFieldSchema(
            path="contacts[].birthdays[].date",
            type="object",
            nullable=True,
            description="Partial birthday: year (optional), month and day; not an ISO date",
            semantic_disposition=SemanticDisposition(
                "description",
                "The birthday as the provider gives it: a day, a month, a year when known",
            ),
        ),
        collection_output("contacts[].biographies", "Biographies/Notes"),
        OutputFieldSchema(
            path="contacts[].biographies[].value",
            type="string",
            nullable=True,
            description="Biography or contact notes",
            semantic_type="biography",
        ),
        count_output("count", "Total count"),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=900, est_cost_usd=0.002, est_latency_ms=600),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CONTACTS_SCOPES,
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    reference_fields=["resource_name", "name", "emailAddresses", "phoneNumbers", "addresses"],
    context_key="contacts",
    # context_save_mode set dynamically by tool (LIST for search, DETAILS for ID fetch)
    field_mappings=get_contacts_field_mappings(),
    reference_examples=[
        "contacts[0].resource_name",
        "contacts[0].name",
        "contacts[0].emailAddresses[0].value",
        "contacts[0].phoneNumbers[0].value",
        "contacts[0].addresses[0].formattedValue",  # physical_address for routes
        "count",
    ],
    version="2.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="👤", i18n_key="get_contacts", visible=True, category="tool"),
)


# ============================================================================
# 2. CREATE CONTACT
# ============================================================================
_create_desc = "**Tool: create_contact_tool** - Create new contact. **REQUIRES HITL**."
create_contact_catalogue_manifest = ToolManifest(
    name="create_contact_tool",
    result_class="Contact",
    tool_category="create",
    mutation_policy="draft",
    agent="contact_agent",
    description=_create_desc,
    semantic_keywords=[
        "create new entry in my address book",
        "add person to my personal contacts",
        "save phone number to contacts list",
        "store email address in address book",
        "add someone new to my contacts",
    ],
    parameters=[
        ParameterSchema(
            name="name",
            type="string",
            required=True,
            description="Full Name",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_type="person_name",
        ),
        ParameterSchema(
            name="email",
            type="string",
            required=False,
            description=f"Email. {CHAIN_AN_EMAIL}",
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        ParameterSchema(
            name="phone",
            type="string",
            required=False,
            description="Phone",
            semantic_type="phone_number",
        ),
        ParameterSchema(
            name="organization",
            type="string",
            required=False,
            description="Company",
            semantic_type="organization_name",
        ),
        ParameterSchema(
            name="notes",
            type="string",
            required=False,
            description="Notes",
            semantic_type="biography",
        ),
        *CONTACT_DETAIL_PARAMETERS,
        CONTACT_ADD_TO_GROUPS,
    ],
    outputs=[
        OutputFieldSchema(
            path="resource_name",
            type="string",
            description="Created ID",
            semantic_type="contact_id",
        ),
        OutputFieldSchema(
            path="name", type="string", description="Name", semantic_type="person_name"
        ),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=100, est_cost_usd=0.005, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CONTACTS_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before creation)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="contacts",
    field_mappings=get_contacts_field_mappings(),
    reference_examples=["resource_name", "name"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="➕", i18n_key="create_contact", visible=True, category="tool"),
)

# ============================================================================
# 5. UPDATE CONTACT
# ============================================================================
_update_desc = "**Tool: update_contact_tool** - Update existing contact (name, email, phone, address, etc.). **REQUIRES HITL**."
update_contact_catalogue_manifest = ToolManifest(
    name="update_contact_tool",
    result_class="Contact",
    tool_category="update",
    mutation_policy="draft",
    agent="contact_agent",
    description=_update_desc,
    semantic_keywords=[
        "update contact details in address book",
        "edit phone number of existing contact",
        "change email address in my contacts",
        "modify contact information entry",
        "correct address of person in contacts",
    ],
    parameters=[
        ParameterSchema(
            name="resource_name",
            type="string",
            required=True,
            description="Contact ID from $steps or CONTEXT",
            semantic_type="contact_id",
        ),
        ParameterSchema(
            name="name",
            type="string",
            required=False,
            description="New Name",
            semantic_type="person_name",
        ),
        ParameterSchema(
            name="email",
            type="string",
            required=False,
            description=CONTACT_EMAIL_DESCRIPTION,
            semantic_type="email_address",
            semantic_role=EMAIL,
        ),
        ParameterSchema(
            name="phone",
            type="string",
            required=False,
            description=CONTACT_PHONE_DESCRIPTION,
            semantic_type="phone_number",
        ),
        ParameterSchema(
            name="organization",
            type="string",
            required=False,
            description="New Org",
            semantic_type="organization_name",
        ),
        ParameterSchema(
            name="notes",
            type="string",
            required=False,
            description="New Notes",
            semantic_type="biography",
        ),
        ParameterSchema(
            name="address",
            type="string",
            required=False,
            description=CONTACT_ADDRESS_DESCRIPTION,
            semantic_type="physical_address",
            semantic_role=PLACE,
        ),
        *CONTACT_DETAIL_PARAMETERS,
        ParameterSchema(
            name="clear_birthday",
            type="boolean",
            required=False,
            description=CONTACT_CLEAR_BIRTHDAY_DESCRIPTION,
            semantic_disposition=BEHAVIOUR_SWITCH,
        ),
        CONTACT_ADD_TO_GROUPS,
        CONTACT_REMOVE_FROM_GROUPS,
    ],
    outputs=[
        OutputFieldSchema(
            path="resource_name", type="string", description="ID", semantic_type="contact_id"
        ),
        OutputFieldSchema(
            path="name", type="string", description="Name", semantic_type="person_name"
        ),
    ],
    cost=CostProfile(est_tokens_in=150, est_tokens_out=100, est_cost_usd=0.005, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CONTACTS_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before modification)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="contacts",
    field_mappings=get_contacts_field_mappings(),
    reference_examples=["resource_name"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="✏️", i18n_key="update_contact", visible=True, category="tool"),
)

# ============================================================================
# 6. DELETE CONTACT
# ============================================================================
_delete_desc = "**Tool: delete_contact_tool** - Delete contact. **REQUIRES HITL**. Irreversible."
delete_contact_catalogue_manifest = ToolManifest(
    name="delete_contact_tool",
    result_class="Contact",
    tool_category="delete",
    mutation_policy="draft",
    agent="contact_agent",
    description=_delete_desc,
    semantic_keywords=[
        "delete contact from my address book",
        "remove person from contacts list",
        "erase contact entry permanently",
        "clean up old contacts from address book",
    ],
    parameters=[
        ParameterSchema(
            name="resource_name",
            type="string",
            required=True,
            description="Contact ID to delete (from $steps or CONTEXT)",
            semantic_type="contact_id",
        ),
    ],
    outputs=[
        outcome_output("Success"),
        OutputFieldSchema(
            path="resource_name",
            type="string",
            description="Deleted ID",
            semantic_type="contact_id",
        ),
    ],
    cost=CostProfile(est_tokens_in=100, est_tokens_out=50, est_cost_usd=0.003, est_latency_ms=400),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CONTACTS_SCOPES,
        # hitl_required=False: HITL is handled by draft_critique (preview before deletion)
        # Avoids double HITL: approval_gate (plan) + draft_critique (content)
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=False,
    context_key="contacts",
    field_mappings=get_contacts_field_mappings(),
    reference_examples=["success", "resource_name"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(emoji="🗑️", i18n_key="delete_contact", visible=True, category="tool"),
)

# ============================================================================
# OTHER CONTACTS (lot C, 2026-08 — Google only)
# ============================================================================

search_other_contacts_catalogue_manifest = ToolManifest(
    name="search_other_contacts_tool",
    tool_category="search",
    agent="contact_agent",
    description=(
        "**Tool: search_other_contacts_tool** - Search 'other contacts': "
        "people the user has interacted with (email correspondents, meeting "
        "attendees) but never saved as contacts. Use when get_contacts_tool "
        "finds nobody for a person the user clearly knows. Google only."
    ),
    semantic_keywords=[
        "find person I emailed but never saved as contact",
        "search correspondents not in my contacts",
        "who is this person I exchanged emails with",
        "other contacts suggested people search",
    ],
    parameters=[
        ParameterSchema(
            name=FIELD_QUERY,
            type="string",
            required=True,
            description="Name, email or phone prefix of the person to find",
            constraints=[ParameterConstraint(kind="min_length", value=1)],
            semantic_disposition=FREE_QUERY,
        ),
    ],
    outputs=[
        collection_output("contacts", "Matches"),
        OutputFieldSchema(
            path="contacts[].name", type="string", description="Name", semantic_type="person_name"
        ),
        OutputFieldSchema(
            path="contacts[].emails",
            type="array",
            description="Email addresses",
            semantic_type="email_address",
        ),
        OutputFieldSchema(
            path="contacts[].emails[]",
            type="string",
            description="One email address",
            semantic_type="email_address",
        ),
        count_output("total", "Match count"),
    ],
    cost=CostProfile(est_tokens_in=60, est_tokens_out=200, est_cost_usd=0.003, est_latency_ms=500),
    permissions=PermissionProfile(
        required_scopes=GOOGLE_CONTACTS_SCOPES,
        hitl_required=False,
        data_classification="CONFIDENTIAL",
    ),
    max_iterations=1,
    supports_dry_run=True,
    context_key="contacts",
    reference_examples=["contacts[0].name", "contacts[0].emails", "total"],
    version="1.0.0",
    maintainer="Team Agents",
    display=DisplayMetadata(
        emoji="🔎", i18n_key="search_other_contacts", visible=True, category="tool"
    ),
)

# Registration collection for the catalogue loader (order inside the family
# does not matter; agents are registered before any tool manifest).
ALL_CONTACTS_TOOL_MANIFESTS: tuple[ToolManifest, ...] = (
    get_contacts_catalogue_manifest,  # Unified (v2.0)
    create_contact_catalogue_manifest,
    update_contact_catalogue_manifest,
    delete_contact_catalogue_manifest,
    list_contact_groups_catalogue_manifest,
    get_contact_group_members_catalogue_manifest,
    search_other_contacts_catalogue_manifest,
)

__all__ = [
    # Unified tool (v2.0 - replaces search + list + details)
    "get_contacts_catalogue_manifest",
    # Action tools
    "create_contact_catalogue_manifest",
    "update_contact_catalogue_manifest",
    "delete_contact_catalogue_manifest",
    # Groups & other contacts (lot C)
    "list_contact_groups_catalogue_manifest",
    "get_contact_group_members_catalogue_manifest",
    "search_other_contacts_catalogue_manifest",
    # Loader collection
    "ALL_CONTACTS_TOOL_MANIFESTS",
]
