"""Live read-only tools on an owner call — the agents half (lots 7-8).

During a call with the account holder, the vendor's voice agent may look
something up in LIA through a **webhook tool** that calls this API back. This
module owns what the telephony half (``domains/telephony/live_tools.py``)
cannot without importing ``agents``:

- the **rule** that derives the tool set from the catalogue (lot 8, owner
  decision 2026-09-16: the phone reads everything the chat reads): every
  tool that only reads — a ``search`` tool or an explicit ``read`` policy,
  never the ``readonly`` inference fallback where the sandbox sits
  (ADR-263) — that is not a ``system`` tool (those answer inside a turn, and
  a call has none), runs outside the pipeline's executor, belongs to a domain
  the voice offers (``shared/domain_surfaces``), and whose required parameters a
  voice can speak (``voice_parameters``: an identifier nobody can say hides its
  parameter, a request object is offered as its speakable fields, and a tool
  with no speakable required parameter is left out);
- the **native lookups**: the person's memories, read through the chat's own
  profile builder, and the spoken adapters that stand for catalogue tools
  (``LiveToolSpec.stands_for``), which the rule never derives beside them;
- what the PERSON's own conditions withhold, asked of the turn catalogue's one
  door (:func:`available_live_tools`): a voice never offers a person what
  their turn would withhold from them;
- the **boot guard**: every derived entry files under a section BOTH voice
  surfaces declare and can be described to the vendor; every native lookup
  has its own voice line;
- the **vendor bodies** of the set (:func:`vendor_bodies`), which
  ``live_provisioning.py`` makes the workspace hold exactly — created once per
  connector (concurrently, under a bound), replaced when anything drifts, and
  held against the workspace before every owner call (owner decision
  2026-11-11): a set that cannot be made exact refuses the call;
- **execution** on a synthetic runtime: the registered tool runs for the
  person with its arguments validated through its own schema, under a bound
  shorter than the vendor's timeout, and its result is projected the way the
  ReAct loop projects one (items under a token budget, the cut stated).

The execution serves TWO voice surfaces through one :class:`VoiceToolHost`
(ADR-300 wave 4): the owner call, where the vendor calls this API back through
a webhook tool, and the DIRECT live session, where the browser posts the
provider's function call on the person's own session (``POST
/live/sessions/{id}/tools``). The host names where the lookup is FILED — the
consultation surface, the run id the spend lands under, the thread the tool
saves context under — and nothing else differs: same rule, same projection,
same bound.

Every line the voice agent reads besides the data lives in
``telephony_live_tool_lines.txt``; a tool's vendor description is its voice
line in ``telephony_live_tools.txt`` when one exists, else its catalogue
manifest's own words.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final
from uuid import UUID

import structlog
from pydantic import BaseModel, ValidationError

from src.core.config import settings
from src.core.constants import (
    EXECUTION_MODE_REACT,
    TELEPHONY_LIVE_TOOL_DESCRIPTION_MAX_CHARS,
    TELEPHONY_LIVE_TOOL_INNER_MARGIN_SECONDS,
    TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY,
)
from src.core.field_names import FIELD_RUN_ID
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.tool_context_scope import VoiceContextSurface, voice_context_id
from src.core.tool_outcome import explicit_success
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.context.store import get_tool_context_store
from src.domains.agents.dependencies import ToolDependencies
from src.domains.agents.effects.treatment_labels import treatment_domain
from src.domains.agents.effects.treatment_recorder import treatment_recorder
from src.domains.agents.expressivity.activity import observe_read
from src.domains.agents.registry.catalogue import (
    POLICY_EXEMPT_CATEGORIES,
    get_tool_category,
    manifest_allows_mode,
)
from src.domains.agents.telephony.live_specs import (
    NATIVE_LOOKUPS,
    LiveToolSpec,
)
from src.domains.agents.telephony.live_specs import (
    NATIVE_PARAMETERS as _NATIVE_PARAMETERS,
)
from src.domains.agents.telephony.sms_output import read_sms_voice
from src.domains.agents.telephony.voice_parameters import (
    exposed_parameter_names,
    nested_parameters,
    projected_parameter,
    voice_shape,
)
from src.domains.agents.telephony.voice_projection import compact_items
from src.domains.agents.tools.connector_requirements import active_connector_types_of
from src.domains.agents.tools.react_tool_wrapper import extract_data_block
from src.domains.agents.tools.tool_registry import get_tool
from src.domains.chat.service import TrackingContext
from src.domains.shared.consultation_surfaces import (
    CONSULTATION_SURFACES,
    record_surface_consultations,
)
from src.domains.shared.phone_domains import is_phone_domain, publish_served_phone_domains
from src.domains.telephony.live_tools import live_tool_url
from src.domains.telephony.spend import phone_call_run_id
from src.domains.telephony.tool_wire import ARRAY_ITEM_DESCRIPTION, LiveToolParameter
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata
from src.infrastructure.observability.callbacks import TokenTrackingCallback
from src.infrastructure.observability.metrics_telephony import (
    telephony_live_tool_calls_total,
    telephony_live_tool_duration_seconds,
)
from src.infrastructure.owner_identity_reader import load_owner_identity

if TYPE_CHECKING:

    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.telephony.vendor import TelephonyVendor

logger = structlog.get_logger(__name__)

#: The consultation surface the PHONE's live lookups file under — the dial path's own.
SURFACE: Final = "phone_call"
#: The consultation surface a DIRECT live session's lookups file under.
LIVE_SESSION_SURFACE: Final = "live_session"
#: The node names a lookup's model spend is filed under in ``token_usage_logs``.
_SPEND_NODE: Final = "telephony_live_tool"
_LIVE_SPEND_NODE: Final = "live_session_tool"
#: Metadata keys on the telephony connector.
METADATA_IDS: Final = "live_tool_ids"
METADATA_HASH: Final = "live_tools_hash"
#: Re-exported constants the tests and the docs read from here.
LIVE_TOOL_DESCRIPTION_MAX_CHARS: Final = TELEPHONY_LIVE_TOOL_DESCRIPTION_MAX_CHARS
LIVE_TOOL_PROVISIONING_CONCURRENCY: Final = TELEPHONY_LIVE_TOOL_PROVISIONING_CONCURRENCY
#: The category of the context tools: they answer inside a turn only.
_SYSTEM_CATEGORY: Final = "system"


@dataclass(frozen=True, slots=True)
class VoiceToolHost:
    """Where a live lookup is FILED: one host per voice surface (ADR-300 wave 4).

    Attributes:
        surface: The consultation surface (``phone_call`` or ``live_session``).
        key: The host's own id — the call id or the session id — the thread
            the tool saves context under and the label of the log line.
        spend_run_id: The run id the lookup's model spend is filed under
            (the call's, the session's).
        consultation_run_id: The run id the consultation rows are filed under
            (the phone files them under the call id, the session under its run).
        spend_node: The node name the spend is filed under in ``token_usage_logs``.
        conversation_id: The discussion pinned to a browser session's bill.
    """

    surface: VoiceContextSurface
    key: str
    spend_run_id: str
    consultation_run_id: str
    spend_node: str
    conversation_id: UUID | None = None

    @classmethod
    def phone_call(cls, call_id: UUID) -> VoiceToolHost:
        """The owner call's host: the dial path's own surface and run id."""
        return cls(
            surface=SURFACE,
            key=str(call_id),
            spend_run_id=phone_call_run_id(call_id),
            consultation_run_id=str(call_id),
            spend_node=_SPEND_NODE,
        )

    @classmethod
    def live_session(
        cls, session_id: str, run_id: str, *, conversation_id: UUID | None = None
    ) -> VoiceToolHost:
        """A direct live session's host: everything under the session's run id."""
        return cls(
            surface=LIVE_SESSION_SURFACE,
            key=session_id,
            spend_run_id=run_id,
            consultation_run_id=run_id,
            spend_node=_LIVE_SPEND_NODE,
            conversation_id=conversation_id,
        )


#: The derived list, filled at boot by the completeness guard and lazily by
#: the first reader; tests set it directly.
_SPECS: tuple[LiveToolSpec, ...] | None = None


# ---------------------------------------------------------------------------
# Thin doors the tests replace (lazy imports: the registry and the capability
# filter load the whole catalogue, which this module must not import at
# module level).
# ---------------------------------------------------------------------------


def get_global_registry() -> AgentRegistry:
    """The process-wide agent registry."""
    from src.domains.agents.registry import get_global_registry as _get

    return _get()


async def tools_hidden_by_capabilities(registry: AgentRegistry) -> set[str]:
    """Tool names the capability switches currently hide."""
    from src.domains.agents.services.planner_capability_filter import (
        tools_hidden_by_capabilities as _hidden,
    )

    return await _hidden(registry)


async def without_person_withdrawals(
    manifests: Sequence[ToolManifest], user_id: UUID
) -> list[ToolManifest]:
    """The manifests the person's own conditions leave: the turn catalogue's one door.

    A connector the account lacks, an SMS consent not given, an inbox analysis switched
    off: whatever a turn withholds from this person, their voice withholds too. The voice
    surfaces have no turn context, so the account's active connectors are read here.
    """
    from src.domains.agents.services.turn_catalogue import (
        without_person_withdrawals as _without,
    )

    return await _without(manifests, user_id, await active_connector_types_of(user_id))


async def build_psychological_profile(user_id: str, query: str) -> Any:
    """The chat's own memory briefing RANKED on the question (the native lookup's reader).

    Handed no vector, the chat's builder served the ten most recent memories
    whatever was asked; the lookup door embeds the question first (ADR-313).
    """
    from src.domains.agents.middleware.memory_injection import build_profile_for_lookup

    return await build_profile_for_lookup(user_id, query)


# ---------------------------------------------------------------------------
# The rule
# ---------------------------------------------------------------------------


def tool_descriptions() -> dict[str, str]:
    """The voice line of each tool that has one, from the lines file."""
    return dict(parse_prompt_sections(read_prompt_file("telephony_live_tools"), 2))


def result_lines() -> dict[str, str]:
    """What a lookup answers besides its data, from the lines file."""
    return dict(parse_prompt_sections(read_prompt_file("telephony_live_tool_lines"), 2))


def _reads_only(manifest: ToolManifest) -> bool:
    """A search tool, or an explicit ``read`` policy — never the fallback."""
    policy = getattr(manifest, "mutation_policy", None)
    if policy == "read":
        return True
    if policy is not None:
        return False
    try:
        return str(get_tool_category(manifest)) in POLICY_EXEMPT_CATEGORIES
    except Exception:  # noqa: BLE001 — an unreadable category is not a read tool
        return False


def _is_system(manifest: ToolManifest) -> bool:
    try:
        return str(get_tool_category(manifest)) == _SYSTEM_CATEGORY
    except Exception:  # noqa: BLE001 — an unreadable category is not a system tool
        return False


def domain_of(manifest: ToolManifest, registry: AgentRegistry | None = None) -> str:
    """The domain a tool reads as, in the register's vocabulary.

    Args:
        manifest: The tool's catalogue manifest.
        registry: The registry to read, or None for the global one.

    Returns:
        A domain key (``unknown`` at worst).
    """
    return treatment_domain(str(manifest.name), registry)


def derive_live_tool_specs(
    manifests: Iterable[ToolManifest],
    *,
    domain_of: Callable[[ToolManifest], str] | None = None,
) -> tuple[LiveToolSpec, ...]:
    """Apply the rule to a catalogue.

    Args:
        manifests: The registered tool manifests.
        domain_of: Resolves a manifest to its domain (the global resolver by
            default; tests pass their own).

    Returns:
        The derived specs, by name, then the native lookups a mounted tool calls for.
    """
    resolve = domain_of or globals()["domain_of"]
    manifests = list(manifests)
    natives = _mounted_natives({str(manifest.name) for manifest in manifests})
    # A catalogue tool a native lookup answers in its place is that lookup's own.
    stood_for = {name for native in natives for name in native.stands_for}
    derived: list[LiveToolSpec] = []
    for manifest in manifests:
        if str(manifest.name) in stood_for or not _read_outside_a_turn(manifest):
            continue
        domain = resolve(manifest)
        shape = voice_shape(manifest) if is_phone_domain(domain) else None
        if shape is None:
            continue
        derived.append(
            LiveToolSpec(
                str(manifest.name), domain, domain, shape.names, nested_under=shape.nested_under
            )
        )
    derived.sort(key=lambda spec: spec.name)
    return (*derived, *natives)


def _mounted_natives(mounted: set[str]) -> tuple[LiveToolSpec, ...]:
    """The native lookups a mounted catalogue tool calls for.

    A lookup that stands for catalogue tools exists while one of them is mounted: a
    family the deployment does not mount leaves its adapter nothing to stand for.
    """
    return tuple(
        native
        for native in NATIVE_LOOKUPS
        if not native.stands_for or any(name in mounted for name in native.stands_for)
    )


def _read_outside_a_turn(manifest: ToolManifest) -> bool:
    """Whether a tool only reads, and can run where a voice looks things up.

    A ``system`` tool answers inside a turn, and a call has none; a tool the pipeline's
    executor alone can run (it injects the data) runs in no lookup.
    """
    return (
        _reads_only(manifest)
        and not _is_system(manifest)
        and manifest_allows_mode(manifest, EXECUTION_MODE_REACT)
    )


def live_tool_specs() -> tuple[LiveToolSpec, ...]:
    """The derived list, from the global registry (memoised after boot)."""
    global _SPECS  # noqa: PLW0603 — one derivation per process
    if _SPECS is None:
        _SPECS = derive_live_tool_specs(get_global_registry().list_tool_manifests())
    return _SPECS


def spec_for(name: str) -> LiveToolSpec | None:
    """The derived entry of a tool name, or None.

    Args:
        name: A route segment or tool name.

    Returns:
        The spec, or None when the phone does not offer it.
    """
    return next((spec for spec in live_tool_specs() if spec.name == name), None)


def live_tool_description(spec: LiveToolSpec, manifest: ToolManifest | None) -> str:
    """What the vendor's model reads to decide when to call a tool.

    The voice line wins; without one, the catalogue's own words, cut at the
    first paragraph and at :data:`LIVE_TOOL_DESCRIPTION_MAX_CHARS` (the vendor
    reads every description on every turn of the call).

    Args:
        spec: The derived entry.
        manifest: Its manifest, or None for a native lookup.

    Returns:
        The description; empty when nothing describes the tool.
    """
    line = tool_descriptions().get(spec.name)
    if line:
        return line
    text = str(getattr(manifest, "description", "") or "").strip()
    first = text.split("\n\n", 1)[0].strip()
    return first[:LIVE_TOOL_DESCRIPTION_MAX_CHARS]


def assert_live_tools_completeness(
    manifests: Iterable[ToolManifest], *, registry: AgentRegistry | None = None
) -> None:
    """Derive the list at boot and refuse an entry nobody could serve.

    Args:
        manifests: The registered tool manifests.
        registry: The registry the domains are resolved on (the global one
            when None — the boot hands its own).

    Raises:
        RuntimeError: Listing every offending entry and rule.
    """
    global _SPECS  # noqa: PLW0603 — the boot fills what the readers memoise
    manifests = list(manifests)
    by_name = {str(getattr(m, "name", "")): m for m in manifests}
    # A lookup files under the surface of its HOST: both must declare its section.
    surfaces = {
        surface: CONSULTATION_SURFACES[surface].domains
        for surface in (SURFACE, LIVE_SESSION_SURFACE)
    }
    specs = derive_live_tool_specs(manifests, domain_of=lambda m: domain_of(m, registry))
    # Whether every phone domain is SERVED is not checked here: a domain's
    # only read tool may register behind a feature flag (telephony's own
    # calls list), and a boot with that flag off is a legitimate boot. The
    # unit test over the full catalogue holds that line instead.
    problems: list[str] = []
    for spec in specs:
        manifest = by_name.get(spec.name)
        if spec.native:
            if spec.name not in _NATIVE_PARAMETERS:
                problems.append(f"{spec.name}: native lookup without parameters")
            if spec.name not in tool_descriptions():
                problems.append(f"{spec.name}: no description line in telephony_live_tools.txt")
        elif manifest is None:
            problems.append(f"{spec.name}: not in the catalogue")
        elif not live_tool_description(spec, manifest):
            problems.append(f"{spec.name}: nothing describes it to the vendor")
        problems.extend(
            f"{spec.name}: section {spec.section!r} is not on the {surface} surface"
            for surface, sections in surfaces.items()
            if spec.section not in sections
        )
    if problems:
        raise RuntimeError("Live tools list incomplete: " + "; ".join(problems))
    _SPECS = specs
    # What the person's settings may offer a switch for: the domains a lookup reads here.
    publish_served_phone_domains(spec.domain for spec in specs)


def live_tool_parameters(
    spec: LiveToolSpec, manifest: ToolManifest | None
) -> tuple[LiveToolParameter, ...]:
    """Project the exposed parameters for the vendor schema.

    A numeric bound the tool enforces reaches the model in the description,
    since the vendor schema carries none (ADR-184); an enum travels as one; an
    array carries the type of its items.

    Args:
        spec: The derived entry.
        manifest: The tool's catalogue manifest, or None for a native lookup.

    Returns:
        The exposed parameters, in the spec's order.
    """
    if spec.native:
        return _NATIVE_PARAMETERS.get(spec.name, ())
    by_name = {p.name: p for p in getattr(manifest, "parameters", [])}
    if spec.nested_under is not None:
        return nested_parameters(by_name[spec.nested_under], spec.parameters)
    return tuple(projected_parameter(by_name[name]) for name in spec.parameters)


def _manifest_of(name: str) -> ToolManifest:
    return get_global_registry().get_tool_manifest(name)


def exposed_parameters(spec: LiveToolSpec) -> tuple[LiveToolParameter, ...]:
    """The parameters a derived tool exposes to a voice, as every vendor is sent them.

    The declaration a vendor wrote its tool body from — and the one a call-back
    door hands back to that vendor to read the arguments off its wire.

    Args:
        spec: The derived entry.
    """
    return live_tool_parameters(spec, None if spec.native else _manifest_of(spec.name))


def function_declaration(spec: LiveToolSpec) -> dict[str, Any]:
    """One derived tool as a provider-neutral function declaration (ADR-300 wave 4).

    The OpenAPI-subset shape every live provider's function calling reads
    (``name``, ``description``, ``parameters`` as a JSON-schema object) —
    the same projection the vendor webhook bodies use, without the vendor
    envelope. A result is awaited (no ``NON_BLOCKING``): the voice reads it
    back before it goes on.

    Args:
        spec: The derived entry.

    Returns:
        The declaration.
    """
    manifest = None if spec.native else _manifest_of(spec.name)
    properties: dict[str, Any] = {}
    required: list[str] = []
    for parameter in live_tool_parameters(spec, manifest):
        prop: dict[str, Any] = {"type": parameter.type, "description": parameter.description}
        if parameter.enum:
            prop["enum"] = list(parameter.enum)
        if parameter.type == "array":
            # The items carry a description too: measured 2026-09-16 on the
            # phone and again 2026-09-19 on a live session, the vendor refuses
            # an array whose items have none (422), and a description costs
            # nothing on a wire that does not require it.
            prop["items"] = {
                "type": parameter.items_type or "string",
                "description": ARRAY_ITEM_DESCRIPTION,
            }
        properties[parameter.name] = prop
        if parameter.required:
            required.append(parameter.name)
    return {
        "name": spec.name,
        "description": live_tool_description(spec, manifest),
        "parameters": {"type": "object", "properties": properties, "required": required},
    }


def vendor_bodies(
    specs: Iterable[LiveToolSpec], *, token: str, vendor: TelephonyVendor
) -> list[dict[str, Any]]:
    """The vendor tool bodies of a set of specs.

    Args:
        specs: The tools to provision.
        token: The derived call-back token.
        vendor: The vendor whose workspace holds the tools — it writes each
            declaration on its own wire.

    Returns:
        One body per spec, in order.
    """
    bodies: list[dict[str, Any]] = []
    for spec in specs:
        manifest = None if spec.native else _manifest_of(spec.name)
        bodies.append(
            vendor.tool_body(
                name=spec.name,
                description=live_tool_description(spec, manifest),
                url=live_tool_url(spec.name),
                token=token,
                parameters=live_tool_parameters(spec, manifest),
                timeout_seconds=settings.telephony_live_tool_timeout_seconds,
            )
        )
    return bodies


async def available_live_tools(
    *,
    disabled_domains: frozenset[str] = frozenset(),
    feature_enabled: bool | None = None,
    user_id: UUID | None = None,
) -> tuple[LiveToolSpec, ...]:
    """The derived list minus what the flag, the capabilities and the person hide.

    Args:
        disabled_domains: The domains the person switched off for their voice.
        feature_enabled: The gate of the CALLER's feature — the telephony
            live-tools flag by default; a direct live session (ADR-300 wave 4)
            is gated by the live capability and passes True.
        user_id: The account whose voice it is: what a turn would withhold from
            it — a tool of a provider it has not connected (RC2.1), a consent
            not given, an analysis left off — is not offered. None for the
            provisioning, where the vendor holds the whole set and each call
            attaches its own.

    Returns:
        The specs a voice may hold right now; empty when the feature is off.
    """
    gate = settings.telephony_live_tools_enabled if feature_enabled is None else feature_enabled
    if not gate:
        return ()
    registry = get_global_registry()
    hidden = await tools_hidden_by_capabilities(registry)
    specs = tuple(
        spec
        for spec in live_tool_specs()
        if spec.name not in hidden and spec.domain not in disabled_domains
    )
    if user_id is None:
        return specs
    return await _left_to_the_person(specs, user_id, registry)


def _answers_for(spec: LiveToolSpec) -> tuple[str, ...]:
    """The catalogue tools a spec answers for: itself, or those a native lookup stands for."""
    return spec.stands_for if spec.native else (spec.name,)


async def _left_to_the_person(
    specs: tuple[LiveToolSpec, ...], user_id: UUID, registry: AgentRegistry
) -> tuple[LiveToolSpec, ...]:
    """The specs this person's own conditions leave, asked of the turn's one door.

    A spec stays while a catalogue tool it answers for is left to the person. A native
    lookup that stands for none (the memories) is not the turn's to withhold: the
    person's own switch decides it.

    Args:
        specs: What the instance and the person's switches offer.
        user_id: The account whose voice it is.
        registry: The registry the specs were derived from.

    Returns:
        The specs the person may hold, in the same order.
    """
    wanted = {name for spec in specs for name in _answers_for(spec)}
    manifests = [m for m in registry.list_tool_manifests() if m.name in wanted]
    left = {str(m.name) for m in await without_person_withdrawals(manifests, user_id)}
    return tuple(
        spec
        for spec in specs
        if not (names := _answers_for(spec)) or any(name in left for name in names)
    )


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


async def _synthetic_runtime(
    *,
    user_id: UUID,
    language: str,
    timezone: str,
    display_name: str,
    host: VoiceToolHost,
    deps: ToolDependencies,
    callbacks: list[Any],
) -> Any:
    """A ``ToolRuntime`` for a tool run outside any graph, for the person.

    Mirrors the executor's hand-built runtime: no graph state, the shared
    store, a null stream writer, and a run context naming the person and
    carrying the dependency container a connector tool reads its clients
    through (measured on Docker dev 2026-09-16: without it the calendar tool
    answers « Tool dependencies not injected »). The thread is the call's
    own, so whatever the tool saves as context is filed under the call and
    never under a conversation. The config carries the call's tracking
    callback (lot 8): a tool's own model calls travel on the runtime's
    config, and a structured door handed no config builds a fresh one the
    tracker never sees (measured 2026-09-15 on the e-mail digests). It carries
    the host's run id where a turn's config carries its own (ADR-231): a tool
    that asks its run who it is — a title search keys its read on it — was
    refused by every voice lookup until 2026-12-15 (measured: ``run_id_of`` read
    nothing on this runtime).
    """
    from langchain.tools import ToolRuntime
    from langchain_core.runnables import RunnableConfig

    from src.domains.agents.orchestration.parallel_executor import NullStreamWriter

    thread_id = voice_context_id(host.surface, host.key)
    context = LiaRuntimeContext(
        user_id=user_id,
        thread_id=thread_id,
        conversation_id=thread_id,
        store=await get_tool_context_store(),
        language=language,
        timezone=timezone,
        display_name=display_name,
        deps=deps,
        # Who the person is (ADR-412): a mail tool says which messages they wrote, by
        # voice as in the chat.
        owner_identity=await load_owner_identity(user_id),
    )
    config: RunnableConfig = enrich_config_with_node_metadata(
        RunnableConfig(
            configurable={"thread_id": thread_id, "user_id": str(user_id)},
            callbacks=callbacks,
            metadata={FIELD_RUN_ID: host.spend_run_id},
        ),
        node_name=host.spend_node,
    )
    return ToolRuntime(
        state=None,
        config=config,
        context=context,
        store=context.store,
        stream_writer=NullStreamWriter(),
        tool_call_id=None,
    )


def _validated_args(tool: Any, args: dict[str, Any], spec: LiveToolSpec) -> dict[str, Any] | None:
    """Coerce the vendor's arguments through the tool's OWN call schema.

    The call schema is the tool's input schema minus its injected arguments
    (LangChain builds it that way), so unknown keys are dropped and scalars
    coerced exactly as a model's tool call would be. A tool offered as the
    fields of its request object gets them nested back under it first — only
    the fields the voice was offered, so nothing hidden is filled from outside.
    Each value is handed over as the schema validated it (LangChain's own
    reading): a request object reaches its tool as the model it declares.

    Args:
        tool: The registered ``StructuredTool``.
        args: What the vendor posted, minus the call id.
        spec: The derived entry the vendor called.

    Returns:
        The validated arguments, or None when they cannot be read.
    """
    schema = tool.tool_call_schema
    if not (isinstance(schema, type) and issubclass(schema, BaseModel)):
        return None
    if spec.nested_under is not None:
        args = {spec.nested_under: {name: args[name] for name in spec.parameters if name in args}}
    try:
        validated = schema.model_validate(args)
    except ValidationError:
        return None
    return {name: getattr(validated, name) for name in validated.model_fields_set}


def _native_args(spec: LiveToolSpec, args: dict[str, Any]) -> dict[str, str] | None:
    """The declared parameters of a native lookup, as strings; None if one is missing."""
    validated: dict[str, str] = {}
    for parameter in _NATIVE_PARAMETERS.get(spec.name, ()):
        value = args.get(parameter.name)
        if value is None or (isinstance(value, str) and not value.strip()):
            if parameter.required:
                return None
            continue
        validated[parameter.name] = str(value).strip()
    return validated


async def _recall_memories(user_id: UUID, args: dict[str, str]) -> str:
    """The native memories lookup: the chat's briefing lines, as plain text."""
    profile, _state, _debug = await build_psychological_profile(str(user_id), args["query"])
    return "\n".join(line for line in str(profile or "").splitlines() if line.strip())


async def _sms_for_voice(user_id: UUID, args: dict[str, str]) -> str:
    return _project(await read_sms_voice(user_id, args), "list_sms_tool", result_lines())


_NATIVE_RUNNERS: Final[dict[str, Callable[[UUID, dict[str, str]], Any]]] = {
    "recall_memories": _recall_memories,
    "list_sms_tool": _sms_for_voice,
}


def _project(result: Any, tool_name: str, lines: dict[str, str]) -> str:
    """The result as the voice agent reads it: message, items, the cut stated."""
    message = str(getattr(result, "message", "") or "")
    block = extract_data_block(
        result, settings.telephony_live_tool_result_max_tokens, reshape=compact_items
    )
    if block is None:
        return message
    text = f"{message}\n\n{block.text}" if message else block.text
    if block.truncated:
        text = f"{text}\n{lines['result_cut'].format(shown=block.shown, total=block.total)}"
    return text


async def _run_registry_tool(
    spec: LiveToolSpec,
    validated: dict[str, Any],
    *,
    coroutine: Any,
    bound: float,
    user_id: UUID,
    language: str,
    timezone: str,
    display_name: str,
    host: VoiceToolHost,
    db: Any,
    callbacks: list[Any],
) -> Any:
    """Run a catalogue tool for the person on a synthetic runtime (deps closed here)."""
    # One dependency container for the run, owned here and closed here: the
    # container caches the connector clients a tool opens, and their sockets
    # must not outlive the lookup (ADR-283).
    deps = ToolDependencies(db_session=db)
    try:
        runtime = await _synthetic_runtime(
            user_id=user_id,
            language=language,
            timezone=timezone,
            display_name=display_name,
            host=host,
            deps=deps,
            callbacks=callbacks,
        )
        return await asyncio.wait_for(coroutine(runtime=runtime, **validated), timeout=bound)
    finally:
        await deps.aclose()


async def run_live_tool(
    spec: LiveToolSpec,
    args: dict[str, Any],
    *,
    user_id: UUID,
    language: str,
    timezone: str,
    display_name: str,
    host: VoiceToolHost,
) -> str:
    """Run one derived tool — or native lookup — for the person, in plain text.

    The arguments are validated through the tool's OWN call schema (unknown
    keys dropped, scalars coerced), the run is bounded under the vendor's
    timeout, and whatever happens the voice gets a sentence it can say.
    The consultation is filed on the HOST's surface like the dial path's own
    reads — under a collector THIS function opens, because a call-back runs
    in no turn and a row nobody collects is a row nobody writes (ADR-263);
    the outcome is counted per tool and surface. What the lookup SPENDS (a
    digest, an embedding search, a Maps request) is recorded under the
    host's own run id (lot 8): a tracker opened here, its callback on the
    runtime config, the ambient tracker for the clients that read it.

    Args:
        spec: The derived entry.
        args: What the voice asked, minus the host's own id.
        user_id: The person.
        language: Their backend-canonical language.
        timezone: Their IANA zone.
        display_name: What the tools may sign as.
        host: Where the lookup is filed — the owner call or the live session.

    Returns:
        The text handed back to the voice.
    """
    lines = result_lines()
    tool = None if spec.native else get_tool(spec.name)
    # ``getattr`` already answers None for a missing tool, so the extra
    # ``if tool is not None`` it used to carry tested nothing.
    coroutine = getattr(tool, "coroutine", None)
    if not spec.native and coroutine is None:
        telephony_live_tool_calls_total.labels(
            tool=spec.name, outcome="failed", surface=host.surface
        ).inc()
        logger.error("telephony_live_tool_unregistered", tool=spec.name)
        return lines["failed"].format(tool=spec.name)
    validated = _native_args(spec, args) if spec.native else _validated_args(tool, args, spec)
    if validated is None:
        telephony_live_tool_calls_total.labels(
            tool=spec.name, outcome="failed", surface=host.surface
        ).inc()
        logger.info("telephony_live_tool_invalid_arguments", tool=spec.name)
        return lines["failed"].format(tool=spec.name)

    bound = max(
        1.0, settings.telephony_live_tool_timeout_seconds - TELEPHONY_LIVE_TOOL_INNER_MARGIN_SECONDS
    )
    started = time.monotonic()
    succeeded = False
    run_id = host.spend_run_id
    async with (
        get_db_context() as db,
        treatment_recorder(run_id=host.consultation_run_id),
        TrackingContext(
            run_id, user_id, f"{host.surface}_{host.key}", host.conversation_id
        ) as tracker,
    ):
        callbacks: list[Any] = [TokenTrackingCallback(tracker, run_id)]
        try:
            if spec.native:
                text = str(
                    await asyncio.wait_for(
                        observe_read(spec.name, _NATIVE_RUNNERS[spec.name](user_id, validated)),
                        timeout=bound,
                    )
                )
                succeeded = True
            else:
                result = await _run_registry_tool(
                    spec,
                    validated,
                    coroutine=coroutine,
                    bound=bound,
                    user_id=user_id,
                    language=language,
                    timezone=timezone,
                    display_name=display_name,
                    host=host,
                    db=db,
                    callbacks=callbacks,
                )
                succeeded = explicit_success(result)
                text = _project(result, spec.name, lines)
            # ADR-303: ONE verdict for both authorities. ``succeeded`` fed the
            # consultation register while ``outcome`` stayed "ok" unless an
            # exception fired — so a tool that failed by RETURNING was « failed »
            # in the register and « ok » on the dashboard an operator watches.
            outcome = "ok" if succeeded else "failed"
        except TimeoutError:
            outcome = "timeout"
            text = lines["timeout"].format(tool=spec.name)
        except Exception:  # noqa: BLE001 — the agent must hear a sentence, never a traceback
            outcome = "failed"
            logger.exception("telephony_live_tool_failed", tool=spec.name)
            text = lines["failed"].format(tool=spec.name)
        duration_ms = int((time.monotonic() - started) * 1000)
        record_surface_consultations(
            surface=host.surface,
            user_id=user_id,
            opened=[spec.section],
            failed=[] if succeeded else [spec.section],
            duration_ms=duration_ms,
            run_id=host.consultation_run_id,
        )
    telephony_live_tool_duration_seconds.labels(tool=spec.name, surface=host.surface).observe(
        duration_ms / 1000
    )
    telephony_live_tool_calls_total.labels(
        tool=spec.name, outcome=outcome, surface=host.surface
    ).inc()
    logger.info(
        "telephony_live_tool_ran",
        tool=spec.name,
        outcome=outcome,
        duration_ms=duration_ms,
        surface=host.surface,
        host=host.key,
    )
    return text


__all__ = [
    "LIVE_SESSION_SURFACE",
    "LIVE_TOOL_DESCRIPTION_MAX_CHARS",
    "LIVE_TOOL_PROVISIONING_CONCURRENCY",
    "METADATA_HASH",
    "METADATA_IDS",
    "NATIVE_LOOKUPS",
    "SURFACE",
    "LiveToolSpec",
    "VoiceToolHost",
    "assert_live_tools_completeness",
    "available_live_tools",
    "derive_live_tool_specs",
    "domain_of",
    "exposed_parameters",
    "function_declaration",
    "exposed_parameter_names",
    "live_tool_description",
    "live_tool_parameters",
    "live_tool_specs",
    "result_lines",
    "run_live_tool",
    "spec_for",
    "tool_descriptions",
    "vendor_bodies",
]
