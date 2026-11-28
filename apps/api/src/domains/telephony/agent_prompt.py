"""Builder for the configuration of the agent LIA controls at the vendor.

The agent's guardrails are fixed here; only per-call context varies (injected as
dynamic variables at call time). The agent presents itself as the user's
assistant and may only ever share free/busy availability — never meeting details.

The fixed guardrail system prompt is a versioned file in the CENTRAL prompt
store (``src/domains/agents/prompts/v1/telephony_agent_system_prompt.txt``,
read path-only via ``telephony.prompts.loader`` — no agents import, T2). The
first message is a SHORT localized greeting (identity only) spoken the instant
the call connects — an empty one caused a silent standoff at pickup; the LLM
then continues with objective + first question at the person's first response
(the prompt's Opening mandate). Per-call context ({{objective}},
{{callee_name}}, {{availability_summary}}, {{recording_disclosure}}) is
injected as the VENDOR's dynamic variables: the file is a ``str.format``
template, so each one is written with four braces there and reaches the vendor
with two.

What the prompt says of the agent's SYSTEM tools — the one that hangs up, the
one that hands a voicemail over where the vendor has one — is the vendor's
vocabulary (``agent_toolbox``, ADR-393): a prompt names only a tool the call
can run (ADR-284).

The config is baked into the vendor agent at ACTIVATION, but
``TelephonyService._sync_agent_config`` re-PATCHes the agent lazily on the next
call whenever the config fingerprint (see ``agent_config_fingerprint``) drifts —
a prompt or greeting edit no longer requires a connector deactivate/reactivate.

What is NOT here is as deliberate as what is (owner decision, 2026-09-16): the
model, the language, the voice, the audio format and the duration cap are
administered on the ElevenLabs portal, for the agent, and changed there without
restarting the application. LIA passes only what is its own — prompts, greeting,
tools, context, data contract.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from src.core.i18n_telephony import get_greeting_first_message
from src.domains.telephony.agent_toolbox import AgentToolbox, toolbox_words
from src.domains.telephony.client import agent_prompt_settings, override_permissions
from src.domains.telephony.prompts.loader import load_telephony_prompt

# Structured data the agent must collect during the call. The identifiers MUST
# match the keys read by return_synthesis._extract_structured / StructuredCallData
# — this is the contract that lets the post-call webhook populate structured_data.
# Without this, the agent collects nothing and structured_data stays empty.
# spike(P2.0): confirm the exact ElevenLabs data-collection config path in the
# create-agent body (see client.create_agent).
_DATA_COLLECTION: list[dict[str, str]] = [
    {
        "identifier": "agreed",
        "type": "boolean",
        "description": "True if the callee agreed to the objective, false if they declined.",
    },
    {
        "identifier": "proposed_datetime",
        "type": "string",
        "description": "Any date/time proposed or agreed during the call (ISO-8601 if possible).",
    },
    {
        "identifier": "location",
        "type": "string",
        "description": "Any location proposed or agreed during the call.",
    },
    {
        "identifier": "notes",
        "type": "string",
        "description": (
            "The answer to any question asked, and any other useful outcome "
            "(information obtained, commitment, refusal reason), minimized."
        ),
    },
    {
        "identifier": "additional_costs",
        "type": "string",
        "description": (
            "Any extra cost, surcharge, price change or fee mentioned on the call, "
            "with its amount (e.g. 'extra cheese +3€'). Empty if none was discussed."
        ),
    },
    {
        "identifier": "pending_user_decision",
        "type": "string",
        "description": (
            "Anything left UNCONFIRMED for the user to decide — an option, upsell, "
            "surcharge or new information outside the mandate that you did NOT accept "
            "and flagged for a call-back. Empty if nothing was deferred."
        ),
    },
    # Owner mandate (lot 4). The collection is PER AGENT, and one agent serves
    # both mandates, so these ride along on every call; on a third-party call
    # they simply come back empty. Contract: SelfCallData.model_fields.
    {
        "identifier": "owner_confirmed",
        "type": "boolean",
        "description": (
            "True only when the person on the line confirmed being the account holder "
            "the assistant was calling. False for a wrong number, a refusal, a voicemail, "
            "or a call where the identity was never confirmed."
        ),
    },
    {
        "identifier": "requests",
        "type": "string",
        "description": (
            "On a call with the account holder: everything they asked for, told or decided, "
            "as a faithful list in their own words. Empty on any other call."
        ),
    },
]


@dataclass(frozen=True)
class AgentConfig:
    """Config to create the LIA-controlled ElevenLabs agent."""

    name: str
    system_prompt: str
    first_message: str
    data_collection: list[dict[str, str]]  # fields the agent extracts (contract w/ webhook)


def build_agent_config(user_language: str, user_name: str, toolbox: AgentToolbox) -> AgentConfig:
    """Build the create-agent config for a user's telephony connector.

    Args:
        user_language: The user's app language code (e.g. 'fr', 'zh-CN') —
            it localizes the greeting; the agent's spoken language is the
            portal's.
        user_name: Display name used in the agent's name (never the raw phone).
        toolbox: The system tools the vendor's agent holds — what the prompt
            names when it tells the agent to hang up or to handle a voicemail.

    Returns:
        The immutable :class:`AgentConfig`.
    """
    words = toolbox_words(toolbox)
    return AgentConfig(
        name=f"LIA telephony — {user_name}",
        system_prompt=load_telephony_prompt("telephony_agent_system_prompt", "v1").format(
            hang_up_tool=words.hang_up_tool,
            voicemail_handling=words.voicemail_handling,
            voicemail_tool_line=words.voicemail_tool_line,
            voicemail_example=words.voicemail_example,
        ),
        # SHORT greeting spoken the instant the call connects. An EMPTY first
        # message caused a multi-second silent standoff at pickup (agent waited
        # for speech, callee waited for the caller); the old LONG disclosure
        # (identity + objective) made the agent stall after it. Identity plays
        # instantly, then the LLM continues with objective + first question at
        # the person's first response (Opening mandate in the prompt).
        first_message=get_greeting_first_message(user_language),
        data_collection=_DATA_COLLECTION,
    )


def agent_config_fingerprint(cfg: AgentConfig) -> str:
    """Stable fingerprint of everything baked into the vendor agent.

    Stored in ``connector_metadata`` at activation and compared on every call:
    a mismatch (prompt edit, greeting change, new deployment) triggers a lazy
    in-place ``update_agent`` — no connector deactivation needed. Covers exactly
    the fields ``client._agent_config_body`` sends, and therefore nothing the
    portal administers: a portal change never triggers a sync, and a sync
    never overwrites the portal.
    """
    payload = {
        "name": cfg.name,
        "system_prompt": cfg.system_prompt,
        "first_message": cfg.first_message,
        "data_collection": cfg.data_collection,
        # The per-call override permission (lot 2) is part of the body, so a
        # connector provisioned before it drifts and is re-synced before the
        # owner is dialled — without it the vendor refuses the override.
        "overrides": override_permissions(),
        # The vendor's default persona dropped (ADR-373): same rule, same drift.
        "prompt_settings": agent_prompt_settings(),
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
