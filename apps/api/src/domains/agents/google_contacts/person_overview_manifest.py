"""Catalogue manifest for the person-360 tool (P3, ADR-141).

The tool was rebuilt on the Relations services (2026-08-01): it reads the CRM
half as well as the connectors, queries mail/calendar by ADDRESS, and applies
the scope the user selected on the relationship card.

Registered through ``registry/program_manifests.py`` (frozen-loader budget).
Attached to contact_agent — person-centric home, cross-domain by construction.
"""

from datetime import UTC, datetime

from src.core.config import settings
from src.domains.agents.registry.catalogue import (
    CostProfile,
    DisplayMetadata,
    OutputFieldSchema,
    ParameterConstraint,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.agents.registry.value_dispositions import (
    EXACT_COUNT,
    RESULT_COLLECTION,
)

get_person_overview_catalogue_manifest = ToolManifest(
    name="get_person_overview_tool",
    agent="contact_agent",
    description=(
        "Cross-domain 360° overview of ONE person, in a single call: open "
        "commitments, recent calls, messages relayed through LIA, long-term "
        "memories, contact card, mail exchanged and meetings shared. Use for "
        "meeting/call preparation ('prepare my call with Marie', 'a 360° view "
        "of X') or 'tell me everything about X'. SELF-CONTAINED: never add a "
        "contacts, email or calendar lookup alongside it — this tool already "
        "queries them, by ADDRESS rather than by name. The user's own scope "
        "selection (which sections, which directions, how many items) is read "
        "server-side and applied; it is not a parameter to guess. Read-only; "
        "the overview states what it could not read."
    ),
    parameters=[
        ParameterSchema(
            name="person_name",
            type="string",
            required=True,
            description="Person name as the user says it (pre-resolved if aliased)",
            constraints=[
                ParameterConstraint(kind="min_length", value=2),
                ParameterConstraint(kind="max_length", value=120),
            ],
            semantic_disposition=SemanticDisposition(
                "control", "A person by the name the request gives, resolved by the tool"
            ),
        ),
    ],
    outputs=[
        OutputFieldSchema(
            path="person",
            type="string",
            description="Person the overview is about",
            semantic_type="person_name",
        ),
        OutputFieldSchema(
            path="identity_confidence",
            type="string",
            description="Name match: exact | normalized",
            semantic_type="identity_confidence",
        ),
        OutputFieldSchema(
            path="contact.display_name",
            type="string",
            nullable=True,
            description="Contact display name",
            semantic_type="person_name",
        ),
        OutputFieldSchema(
            path="contact.organization",
            type="string",
            nullable=True,
            description="Organization name",
            semantic_type="organization_name",
        ),
        OutputFieldSchema(
            path="contact.biography",
            type="string",
            nullable=True,
            description="Contact biography or notes",
            semantic_type="biography",
        ),
        OutputFieldSchema(
            path="contact.emails",
            type="array",
            nullable=True,
            description="Bare contact email addresses",
            semantic_type="email_address",
        ),
        OutputFieldSchema(
            path="contact.emails[]",
            type="string",
            description="One bare email address of the contact",
            semantic_type="email_address",
        ),
        OutputFieldSchema(
            path="contact.addresses",
            type="array",
            nullable=True,
            description="Bare postal addresses",
            semantic_type="physical_address",
        ),
        OutputFieldSchema(
            path="contact.addresses[]",
            type="string",
            description="One bare postal address",
            semantic_type="physical_address",
        ),
        OutputFieldSchema(
            path="contact.links",
            type="array",
            nullable=True,
            description="Contact website links",
            semantic_type="URL",
        ),
        OutputFieldSchema(
            path="peer_connection.connected_since",
            type="string",
            nullable=True,
            description="Connection acceptance instant",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="open_commitments[].subject",
            type="string",
            description="Commitment content",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="open_commitments[].due_hint",
            type="string",
            nullable=True,
            description="Captured deadline (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="recent_calls[].summary",
            type="string",
            nullable=True,
            description="Call summary",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="recent_calls[].occurred_at",
            type="string",
            description="Call instant (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="relayed_messages[].text",
            type="string",
            nullable=True,
            description="Retained relayed message",
            semantic_type="Text",
        ),
        OutputFieldSchema(
            path="relayed_messages[].occurred_at",
            type="string",
            description="Exchange instant (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="emails[].excerpt",
            type="string",
            nullable=True,
            description="Provider message preview",
            semantic_type="message_snippet",
        ),
        OutputFieldSchema(
            path="emails[].occurred_at",
            type="string",
            nullable=True,
            description="Mail instant (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="events[].starts_at",
            type="string",
            nullable=True,
            description="Shared meeting start (ISO 8601)",
            semantic_type="event_start_datetime",
        ),
        OutputFieldSchema(
            path="events[].ends_at",
            type="string",
            nullable=True,
            description="Shared meeting end (ISO 8601)",
            semantic_type="datetime",
        ),
        OutputFieldSchema(
            path="is_peer",
            type="boolean",
            description="Whether this person is a CONNECTED user of this LIA instance.",
            semantic_disposition=SemanticDisposition(
                "description", "Whether the person is a connected user of this LIA instance"
            ),
        ),
        OutputFieldSchema(
            path="peer_connection",
            type="object",
            description=(
                "The LIA connection behind this relationship, when there is "
                "one: `connected_since` and what each side shares "
                "(`shared_by_me`, `shared_with_me`, as `domain:level`). Absent "
                "when the two are not connected."
            ),
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="contact",
            type="object",
            description=(
                "Address-book entry, in full: name, nickname, organization, "
                "occupation, birthday, biography, emails, phones, postal "
                "addresses, family/professional relations, links, important "
                "dates, messaging handles. A block the address book does not "
                "hold is ABSENT from the object — never report it as empty."
            ),
            semantic_type="Contact",
        ),
        OutputFieldSchema(
            path="open_commitments",
            type="array",
            description=(
                "Open loops with this person: subject, direction, days open, "
                "and `due_hint` (the deadline) when one was captured — absent "
                "means none was, never assume a date. A PAGE: "
                "`open_commitments_total` holds the exact number that exist, "
                "so never count the rows to answer 'how many'."
            ),
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="open_commitments_total",
            type="integer",
            description="Exact number of open commitments (database aggregate).",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="recent_calls",
            type="array",
            description=(
                "Past calls: objective, outcome, summary and the instant "
                "they happened. A page — see the total."
            ),
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="recent_calls_total",
            type="integer",
            description="Exact number of calls with this person (database aggregate).",
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="relayed_messages",
            type="array",
            description="Messages relayed through LIA: direction, text, instant",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="relayed_messages_total",
            type="integer",
            description=(
                "Exact number of relayed messages — present ONLY when both "
                "directions were kept. Absent means the list was narrowed and "
                "no exact count describes it: do not state one."
            ),
            semantic_disposition=EXACT_COUNT,
        ),
        OutputFieldSchema(
            path="emails",
            type="array",
            description=(
                "Mail exchanged, by address: direction, subject, instant, and "
                f"an `excerpt` of at most {settings.relations_provider_email_excerpt_max_chars} "
                "characters — the provider's own preview, NOT the full body. A "
                "message whose provider returned no preview carries no "
                "`excerpt` key at all: say nothing about its content rather "
                "than infer it from the subject."
            ),
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="events",
            type="array",
            description="Shared meetings: summary, role, start and end instants",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="memories",
            type="array",
            description="Relevant long-term memories about the person",
            semantic_disposition=RESULT_COLLECTION,
        ),
        OutputFieldSchema(
            path="unavailable",
            type="array",
            description=(
                "Sections the user asked for that could NOT be read (no "
                "connector, no address, provider error, recall unavailable). "
                "Those sections carry NO key at all in the payload: a missing "
                "block means 'not looked at', an empty list means 'looked and "
                "found nothing'. Say which one it was."
            ),
            semantic_disposition=SemanticDisposition(
                "description", "The sources that could not be read, each named (ADR-292)"
            ),
        ),
    ],
    cost=CostProfile(
        est_tokens_in=80,
        est_tokens_out=500,
        est_cost_usd=0.0003,
        est_latency_ms=1500,
    ),
    permissions=PermissionProfile(
        required_scopes=[],
        data_classification="SENSITIVE",
        hitl_required=False,
    ),
    semantic_keywords=[
        "prepare my meeting or call with a person",
        "everything you know about this contact",
        "person overview across emails events memories",
        "who is this person and our recent exchanges",
        "brief me before I talk to someone",
    ],
    reference_examples=[],
    # Reachable from `peer` too (ADR-191). The analyzer prompt sends every
    # question about a CONNECTED USER to the `peer` domain — "their data is
    # reachable ONLY through the peer domain" — while this tool lives in
    # `contact`. Catalogue filtering drops out-of-domain manifests before
    # reading any score, so without this the 360° on a peer was structurally
    # impossible: measured absent from the planner catalogue at score 0.853,
    # the highest of the whole catalogue.
    serves_domains=["peer"],
    display=DisplayMetadata(
        emoji="👤",
        i18n_key="get_person_overview",
        visible=True,
        category="tool",
    ),
    tool_category="search",
    version="1.0.0",
    updated_at=datetime.now(UTC),
)
