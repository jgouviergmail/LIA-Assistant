"""Every strict object the web validates with is held to the server shape it mirrors.

A strict zod object refuses the WHOLE answer on one key it does not list: the request
answers 200, the server logs no error, and the page shows a failure or nothing at all.
A response model gains a field far more often than a vocabulary gains a member, and the
web's tests cannot see it: they fabricate the payload (measured 2026-12-08: no test held
any of the web's 93 strict objects, and one had refused every document upload scope
since a field was added to ``SpaceUpdateTarget``).

Declared, never inferred: each web module names the server shapes its strict objects
mirror. The guard reads EVERY strict object of ``apps/web/src`` and refuses one it cannot
read, one in an undeclared module, one no declared shape accepts, and a declaration no
object uses. Names are compared as they travel (the serialization schema: aliases and
computed fields included), and a field the server may send as ``null`` must be read by a
key that accepts it.

Repair: give the page's object the field its source gained, or declare the new object's
module here. An object that reads several shapes, or part of one, says so with its reason.
A payload the page reads strictly has a server model, built or read through on the server:
a ``dict`` written by hand is held by nothing, so there is no way to declare one. A field the
model leaves out when it holds None (``exclude_if``) is absent on the wire, never null. What
a key's TYPE accepts is outside this guard, and so is any object that is not strict: it
lets an unknown key pass.
"""

from __future__ import annotations

import importlib
import re
import typing
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import pytest
from pydantic import BaseModel, Field, computed_field

from tests.unit._web_source import (
    KEY,
    closing,
    comments_blanked,
    entries,
    named_objects,
    web_modules,
)

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class AnyOf:
    """One object of the page reads any of several server shapes: it lists all their fields."""

    sources: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Part:
    """The page reads one server shape in several objects; together they list all its fields."""

    source: str
    reason: str


@dataclass(frozen=True)
class Built:
    """The server builds the payload from a model, by hand: fields left out, constants added."""

    source: str
    reason: str
    without: tuple[str, ...] = ()
    added: tuple[str, ...] = ()


Declaration = str | AnyOf | Part | Built

_APPLICATION = "src.domains.agents.application"
_WORLD = "src.domains.world"
_OUTCOME = f"{_APPLICATION}.outcomes:ApplicationExecutionOutcome"
_MAILBOX = f"{_WORLD}.messaging:MailboxView"

#: Each web module (under ``apps/web/src``) that holds a strict object, and the server
#: shapes its objects mirror: ``module:Name``, a Pydantic model, a ``TypedDict`` or a
#: dataclass.
WEB_STRICT_OBJECTS: Mapping[str, tuple[Declaration, ...]] = {
    "components/chat/ApplicationIngestionTokenCard.tsx": (
        "src.domains.health_metrics.schemas:HealthMetricTokenCreateResponse",
        "src.domains.ingestion.schemas:IngestionTokenSecret",
    ),
    "components/chat/ApplicationInteractionCards.tsx": (
        f"{_APPLICATION}.interaction_metadata:ApplicationInteractionReference",
    ),
    "components/debug/contract.ts": ("src.core.debug_observation:ObservationEvent",),
    "components/debug/history.ts": (
        "src.domains.agents.api.debug_history:HistorySection",
        "src.domains.agents.api.debug_history:RunHistory",
    ),
    "components/debug/transport.ts": (
        "src.domains.agents.api.debug_schemas:ObservationReservation",
    ),
    "components/eyes/activity.ts": ("src.domains.agents.expressivity.activity:Activity",),
    "components/settings/connectors/hooks/useConnectorPreferences.ts": (
        AnyOf(
            (
                "src.domains.connectors.preferences.schemas:GoogleCalendarPreferences",
                "src.domains.connectors.preferences.schemas:GoogleTasksPreferences",
                "src.domains.connectors.preferences.schemas:AppleCalendarPreferences",
                "src.domains.connectors.preferences.schemas:MicrosoftCalendarPreferences",
                "src.domains.connectors.preferences.schemas:MicrosoftTasksPreferences",
            ),
            "The hook reads the preferences of the calendar and task connectors alone "
            "(CONNECTORS_WITH_PREFERENCES); a mailbox's signature never rides it.",
        ),
    ),
    "features/world/WorldPeerPanel.tsx": (
        f"{_WORLD}.peer_views:PeerProxy",
        f"{_WORLD}.peer_views:PeerPage",
    ),
    "features/world/avatar-protocol.ts": (
        f"{_WORLD}.avatar:AvatarAppearance",
        f"{_WORLD}.avatar:AvatarPreferences",
        f"{_WORLD}.avatar:AvatarView",
    ),
    "features/world/experience-protocol.ts": (
        f"{_WORLD}.experience:ExperiencePreferences",
        f"{_WORLD}.experience:ExperienceView",
    ),
    "features/world/game-protocol.ts": (
        f"{_WORLD}.game_models:TicTacToeMove",
        f"{_WORLD}.game_models:FourInRowMove",
        f"{_WORLD}.game_models:ReversiMove",
        f"{_WORLD}.game_models:TicTacToePosition",
        f"{_WORLD}.game_models:FourInRowPosition",
        f"{_WORLD}.game_models:ReversiPosition",
        f"{_WORLD}.game_views:CabinetView",
        f"{_WORLD}.game_views:GameWaitingView",
        f"{_WORLD}.game_views:GamePlayerView",
        f"{_WORLD}.game_views:GameRequestView",
        f"{_WORLD}.game_views:GameView",
        f"{_WORLD}.receipt_models:GameOutcome",
    ),
    "features/world/home-protocol.ts": (
        f"{_WORLD}.home:HomePreferences",
        f"{_WORLD}.home:DecoratedHome",
        f"{_WORLD}.home:HomeView",
    ),
    "features/world/message-protocol.ts": (
        f"{_WORLD}.message_content:MessageReceipt",
        f"{_WORLD}.message_content:MessageView",
        Part(
            _MAILBOX, "The private half of a mailbox; public-message-protocol.ts reads the other."
        ),
        f"{_WORLD}.message_results:MessageAccepted",
    ),
    "features/world/protocol.ts": (
        f"{_WORLD}.socket_models:EmoteState",
        f"{_WORLD}.receipt_models:GameReceipt",
        f"{_WORLD}.receipt_models:PoseReceipt",
        f"{_WORLD}.receipt_models:MoveReceipt",
        f"{_WORLD}.receipt_models:EmoteReceipt",
        f"{_WORLD}.schemas:Position",
        f"{_WORLD}.schemas:PublicActor",
        f"{_WORLD}.schemas:WorldView",
        f"{_WORLD}.schemas:ReadyFrame",
    ),
    "features/world/public-message-protocol.ts": (
        f"{_WORLD}.message_content:MessageReceipt",
        f"{_WORLD}.public_models:PublicMessageView",
        Part(_MAILBOX, "The public half of a mailbox; message-protocol.ts reads the other."),
    ),
    "lib/answer-media.ts": (
        "src.domains.agents.data_registry.media:Medium",
        "src.domains.agents.data_registry.media:MediaSet",
    ),
    "lib/application-document-upload.ts": (
        f"{_APPLICATION}.space_update_schemas:SpaceUpdateTarget",
        Built(
            f"{_APPLICATION}.document_upload_schemas:DocumentUploadSelection",
            "public_scope() keeps the private witness and states what the browser owes.",
            without=("state_digest",),
            added=(
                "browser_file_confirmation_required",
                "indexing_requested",
                "indexing_cost_may_apply",
            ),
        ),
        f"{_APPLICATION}.document_upload_schemas:DocumentUploadReceipt",
        _OUTCOME,
    ),
    "lib/application-personal-mcp-configuration.ts": (
        f"{_APPLICATION}.personal_mcp_configuration_schemas:PersonalMCPConfigurationAfter",
    ),
    "lib/application-personal-mcp-oauth.ts": (
        f"{_APPLICATION}.personal_mcp_oauth_service:PersonalMCPOAuthStartResponse",
    ),
    "lib/application-plugin-file-upload.ts": (
        AnyOf(
            (
                f"{_APPLICATION}.plugin_read_schemas:PluginReadItem",
                "src.domains.plugins.schemas:PluginResponse",
            ),
            "The upload scope sends the assistant's inventory item; the one object also "
            "reads the settings' plugin, whose two more fields it takes as optional.",
        ),
        f"{_APPLICATION}.plugin_file_upload_schemas:PluginFileUploadInput",
        Built(
            f"{_APPLICATION}.plugin_file_upload_schemas:PluginFileUploadSelection",
            "public_scope() keeps the private witness and states what the browser owes.",
            without=("state",),
            added=("allowed_extensions", "browser_file_confirmation_required"),
        ),
        "src.domains.plugins.schemas:PluginIssue",
        "src.domains.plugins.schemas:PluginComponentReport",
        "src.domains.plugins.schemas:PluginImportReport",
        f"{_APPLICATION}.plugin_file_upload_schemas:PluginFileUploadReceipt",
        _OUTCOME,
    ),
    "lib/application-recording-device.ts": (
        "src.core.application_device_snapshot:RecordingDeviceSnapshot",
        f"{_APPLICATION}.recording_device_schemas:RecordingDeviceIntent",
        f"{_APPLICATION}.recording_device_schemas:RecordingDeviceClaim",
    ),
    "lib/application-skill-file-upload.ts": (
        f"{_APPLICATION}.skill_read_schemas:SkillReadItem",
        f"{_APPLICATION}.skill_file_upload_schemas:SkillFileUploadInput",
        Built(
            f"{_APPLICATION}.skill_file_upload_schemas:SkillFileUploadSelection",
            "public_scope() keeps the private witness and states what the browser owes.",
            without=("state_digest",),
            added=("allowed_extensions", "browser_file_confirmation_required"),
        ),
        f"{_APPLICATION}.skill_file_upload_schemas:SkillFileUploadInstalled",
        f"{_APPLICATION}.skill_file_upload_schemas:SkillFileUploadReceipt",
        _OUTCOME,
    ),
    "lib/browser-takeover.ts": (
        "src.domains.agents.browser.takeover:TakeoverCard",
        "src.domains.agents.browser.takeover_live:LiveFrameMessage",
        "src.domains.agents.browser.takeover_live:LiveDialogMessage",
        "src.domains.agents.browser.takeover_live:LiveRefusedMessage",
        "src.domains.agents.browser.takeover_live:LiveEndedMessage",
    ),
    "lib/capability-sharing.ts": (
        "src.core.capability_origin:CapabilityOrigin",
        "src.core.capability_origin:CapabilityShare",
        "src.domains.peers.capability_contracts:CapabilityFileView",
        "src.domains.peers.capability_contracts:CapabilityComponentView",
        "src.domains.peers.capability_contracts:CapabilityTransferView",
    ),
    "lib/content-classification.ts": (
        "src.core.content_classification:EmailClassification",
        "src.core.content_classification:EventClassification",
    ),
    "lib/location-map-data.ts": (
        "src.domains.agents.display.components.location_map:LocationMapPoint",
        "src.domains.agents.display.components.location_map:LocationMapV1",
    ),
    "lib/news/notification.ts": ("src.domains.news.events:NewsChanged",),
    "lib/place-photos.ts": (
        "src.domains.agents.display.components.place_photo:PlacePhotoAuthor",
        "src.domains.agents.display.components.place_photo:PlacePhoto",
    ),
    "lib/place-position-data.ts": (
        "src.domains.agents.display.places_position:PositionPoint",
        "src.domains.agents.display.places_position:PositionPlaceDetails",
        "src.domains.agents.display.places_position:PositionPlace",
        "src.domains.agents.display.places_position:PositionMapV2",
    ),
    "lib/place-route-data.ts": ("src.domains.connectors.place_route_schemas:PlaceRouteResponse",),
    "lib/route-map-data.ts": (
        "src.domains.agents.display.components.route_map:RouteMapRoute",
        "src.domains.agents.display.components.route_map:RouteMapV1",
    ),
    "lib/selection-assist/transport.ts": (
        "src.domains.tool_assists.selection_routes:SelectionStreamResult",
        "src.domains.tool_assists.selection_routes:SelectionStreamError",
    ),
    "types/application-commands.ts": (
        "src.core.application_interaction:PendingApplicationInteraction",
        _OUTCOME,
        f"{_APPLICATION}.command_status:ApplicationCommandStatus",
    ),
    "types/application-state.ts": (f"{_APPLICATION}.state_changes:ApplicationStateChange",),
    "types/residents.ts": (
        "src.domains.resident.schemas:ResidentAdminRow",
        "src.domains.resident.schemas:ResidentAdminList",
        "src.domains.resident.schemas:ResidentSessionRow",
        "src.domains.resident.schemas:ResidentSessionPage",
        "src.domains.resident.schemas:ResidentSelf",
        "src.domains.resident.schemas:NotebookNote",
        "src.domains.resident.schemas:NotebookPage",
    ),
    "types/sms.ts": (
        f"{_APPLICATION}.sms_ui_commands:SmsUiProposal",
        "src.domains.sms.preferences:SmsPreferences",
    ),
}


Constants = tuple[tuple[str, object], ...]


@dataclass(frozen=True)
class StrictObject:
    """One strict object of the web: where it is and what it reads.

    ``accepts_null`` names the keys whose own chain accepts null, ``literals`` the keys
    that accept one constant alone. ``unread`` says why an object could not be read; it
    then lists no key.
    """

    module: str
    line: int
    keys: tuple[str, ...]
    accepts_null: frozenset[str] = frozenset()
    literals: Constants = ()
    unread: str = ""


@dataclass(frozen=True)
class Shape:
    """What one server shape puts on the wire.

    Its field names, those that may be null, and those that hold one constant alone (a
    discriminator): two shapes with the same fields are told apart by them.
    """

    fields: frozenset[str]
    nullable: frozenset[str] = frozenset()
    constants: Constants = ()


Shapes = Callable[[str], Shape]

_OBJECT = re.compile(r"\bz\s*\.\s*(object|strictObject)\(")
_EXTEND = re.compile(r"\b(\w+)\s*\.\s*extend\(")
_STRICT_NEXT = re.compile(r"\s*\.\s*strict\(\)")
_STRICT = re.compile(r"\.\s*strict\(\)")
_CATCHALL = re.compile(r"\.\s*catchall\(")
_NAME = re.compile(r"^[A-Za-z_$][\w$]*$")
_NULL = re.compile(r"\.\s*(?:nullable|nullish)\(\)|^\s*z\s*\.\s*(?:null|unknown|any)\(\)")
_LITERAL = re.compile(r"^z\s*\.\s*literal\(\s*(.+?)\s*\)", re.S)
_TYPED = re.compile(r"(?:satisfies|as)\b")
_BRACKETS = {"(": ")", "[": "]", "{": "}"}


def _constant(expression: str) -> tuple[object] | tuple[()]:
    """The one constant a key accepts, when it is written ``z.literal(<constant>)``."""
    match = _LITERAL.match(expression)
    raw = match.group(1) if match else ""
    if len(raw) >= 2 and raw[0] in "'\"" and raw[-1] == raw[0]:
        return (raw[1:-1],)
    if raw in {"true", "false"}:
        return (raw == "true",)
    return (int(raw),) if re.fullmatch(r"-?\d+", raw) else ()


def _outer(expression: str) -> str:
    """An expression with what its brackets hold left out: its own chain, not its arguments'."""
    kept: list[str] = []
    index = 0
    while index < len(expression):
        char = expression[index]
        if char in _BRACKETS:
            kept.append(char + _BRACKETS[char])
            index = closing(expression, index)
        else:
            kept.append(char)
        index += 1
    return "".join(kept)


def _merge(keys: dict[str, str], body: str, named: Mapping[str, str]) -> str:
    """Add the keys of one object body to ``keys``; say why when one entry cannot be read."""
    for entry in entries(body):
        if entry.startswith("..."):
            name = entry[3:].strip().removesuffix(".shape")
            if name not in named:
                return f"it spreads `{entry[3:].strip()}`, which is no object of its module"
            why = _merge(keys, named[name], named)
            if why:
                return why
        elif match := KEY.match(entry):
            keys[match.group(1) or match.group(2) or match.group(3)] = match.group(4).strip()
        elif _NAME.match(entry):
            keys[entry] = entry
        else:
            return f"one of its entries is no key: {entry[:40]!r}"
    return ""


def _read(
    module: str, line: int, argument: str, named: Mapping[str, str], base: str | None
) -> StrictObject:
    """Read one strict object from the argument of its call, on top of its base if it has one."""
    keys: dict[str, str] = {}
    body = argument.strip()
    end = closing(body, 0) if body.startswith("{") else -1
    # A type assertion after the object (`{...} satisfies Record<...>`) changes no key.
    typed = body[end + 1 :].strip() if end != -1 else ""
    if base is not None and base not in named:
        why = f"it extends `{base}`, which is no object of its module"
    elif end == -1 or (typed and not _TYPED.match(typed)):
        why = "it is not written as an object"
    else:
        why = (_merge(keys, named[base], named) if base is not None else "") or _merge(
            keys, body[1:end], named
        )
    if why:
        return StrictObject(module, line, (), unread=why)
    return StrictObject(
        module,
        line,
        tuple(keys),
        frozenset(key for key, value in keys.items() if _NULL.search(_outer(value))),
        tuple((key, found[0]) for key, value in keys.items() if (found := _constant(value))),
    )


def strict_objects(modules: Mapping[str, str]) -> list[StrictObject]:
    """Read every strict object of the given modules.

    Three spellings are read: ``z.object({...}).strict()``, ``z.strictObject({...})`` and
    ``NAME.extend({...}).strict()`` over an object of the same module. A key spread from an
    object of the same module is followed. Any other ``.strict()`` is reported as unread,
    never skipped.

    Args:
        modules: Each module's path and text.

    Returns:
        The objects, by module then by line.
    """
    found: list[StrictObject] = []
    for module, source in modules.items():
        text = comments_blanked(source)
        named = named_objects(text)
        read_suffixes: set[int] = set()
        calls = [(match, None) for match in _OBJECT.finditer(text)]
        calls += [(match, match.group(1)) for match in _EXTEND.finditer(text)]
        for match, base in calls:
            closed = closing(text, match.end() - 1)
            suffix = _STRICT_NEXT.match(text, closed + 1)
            if suffix is None and (base is not None or match.group(1) != "strictObject"):
                continue
            if suffix is not None:
                read_suffixes.add(suffix.end())
            line = text.count("\n", 0, match.start()) + 1
            found.append(_read(module, line, text[match.end() : closed], named, base))
        found.extend(
            StrictObject(
                module,
                text.count("\n", 0, match.start()) + 1,
                (),
                unread="its .strict() closes a form the guard does not read",
            )
            for match in _STRICT.finditer(text)
            if match.end() not in read_suffixes
        )
        # The other way to refuse an unknown key: reported until the guard reads it.
        found.extend(
            StrictObject(
                module,
                text.count("\n", 0, match.start()) + 1,
                (),
                unread="its .catchall() decides what an unknown key is, which the guard does not read",
            )
            for match in _CATCHALL.finditer(text)
        )
    return sorted(found, key=lambda strict: (strict.module, strict.line))


def _allows_null(schema: object) -> bool:
    """Whether one property of a JSON schema may be ``null``."""
    if not isinstance(schema, Mapping):
        return False
    options: list[object] = [schema]
    for alternatives in (schema.get("anyOf"), schema.get("oneOf")):
        if isinstance(alternatives, list):
            options.extend(alternatives)
    return any(isinstance(option, Mapping) and option.get("type") == "null" for option in options)


def _left_out_when_null(owner: type[BaseModel]) -> frozenset[str]:
    """The wire names of the fields a model leaves out when they hold None.

    Such a field is absent on the wire, never null: its JSON schema still says it may be
    null, which is what the model accepts, not what it sends.
    """
    names: set[str] = set()
    for name, field in owner.model_fields.items():
        exclude_if = field.exclude_if
        if exclude_if is None:
            continue
        # A predicate that cannot judge None keeps the null: the guard never assumes it away.
        try:
            left_out = exclude_if(None) is True
        except Exception:
            left_out = False
        if left_out:
            names.add(field.serialization_alias or field.alias or name)
    return frozenset(names)


def server_shape(source: str) -> Shape:
    """What one declared server shape puts on the wire.

    Args:
        source: ``module:Name``, a Pydantic model, a ``TypedDict`` or a dataclass.

    Returns:
        Its field names as they travel, and those that may be null.

    Raises:
        AssertionError: The source declares no field (a declaration that reads nothing
            would hold nothing).
    """
    module_name, _, name = source.partition(":")
    owner = getattr(importlib.import_module(module_name), name)
    if isinstance(owner, type) and issubclass(owner, BaseModel):
        properties = owner.model_json_schema(mode="serialization").get("properties", {})
        never_null = _left_out_when_null(owner)
        shape = Shape(
            frozenset(properties),
            frozenset(
                key
                for key, value in properties.items()
                if _allows_null(value) and key not in never_null
            ),
            tuple((key, value["const"]) for key, value in properties.items() if "const" in value),
        )
    else:
        hints = typing.get_type_hints(owner)
        shape = Shape(
            frozenset(hints),
            frozenset(key for key, hint in hints.items() if type(None) in typing.get_args(hint)),
        )
    assert shape.fields, f"{source} declares no field"
    return shape


def _sources(declaration: Declaration) -> tuple[str, ...]:
    """The server shapes one declaration names."""
    if isinstance(declaration, AnyOf):
        return declaration.sources
    return (declaration if isinstance(declaration, str) else declaration.source,)


def _fields(declaration: Declaration, shapes: Shapes) -> frozenset[str]:
    """The keys a declaration stands for (for a part, all those of its source)."""
    held = frozenset().union(*(shapes(source).fields for source in _sources(declaration)))
    if isinstance(declaration, Built):
        return (held - frozenset(declaration.without)) | frozenset(declaration.added)
    return held


def _other_constant(declaration: Declaration, strict: StrictObject, shapes: Shapes) -> str:
    """The first key the object holds to one constant and its one source to another."""
    sources = _sources(declaration)
    if len(sources) != 1:
        return ""
    served = dict(shapes(sources[0]).constants)
    return next(
        (
            f"{key!r} is {value!r} on the page and {served[key]!r} on the wire"
            for key, value in strict.literals
            if key in served and (type(served[key]), served[key]) != (type(value), value)
        ),
        "",
    )


def _accepts(declaration: Declaration, strict: StrictObject, shapes: Shapes) -> bool:
    """Whether one declaration accounts for an object: its keys, and its constants."""
    keys = frozenset(strict.keys)
    if isinstance(declaration, Part):
        listed = keys < _fields(declaration, shapes)
    else:
        listed = keys == _fields(declaration, shapes)
    return listed and not _other_constant(declaration, strict, shapes)


def _label(declaration: Declaration) -> str:
    """How a declaration is named in a sentence."""
    return " | ".join(_sources(declaration))


def _nearest(declared: Sequence[Declaration], strict: StrictObject, shapes: Shapes) -> str:
    """What separates a refused object from the declarations closest to it."""
    keys = frozenset(strict.keys)
    gaps: dict[str, tuple[int, str]] = {}
    for declaration in declared:
        fields = _fields(declaration, shapes)
        constant = _other_constant(declaration, strict, shapes)
        said = f"server only {sorted(fields - keys)}, page only {sorted(keys - fields)}"
        gaps[_label(declaration)] = (
            len(fields ^ keys) + bool(constant),
            constant if constant and fields == keys else said,
        )
    least = min(distance for distance, _ in gaps.values())
    return "; ".join(
        f"nearest {name}: {said}" for name, (distance, said) in gaps.items() if distance == least
    )


def _misbuilt(declaration: Declaration, shapes: Shapes) -> list[str]:
    """What a ``Built`` declaration says that its model contradicts."""
    if not isinstance(declaration, Built):
        return []
    held = shapes(declaration.source).fields
    return [
        f"{declaration.source} has no field {name!r} to leave out"
        for name in declaration.without
        if name not in held
    ] + [
        f"{declaration.source} already holds {name!r}, nothing adds it"
        for name in declaration.added
        if name in held
    ]


def violations(
    objects: Sequence[StrictObject],
    registry: Mapping[str, tuple[Declaration, ...]],
    shapes: Shapes,
) -> list[str]:
    """Everything that separates the web's strict objects from their declared shapes.

    Args:
        objects: The web's strict objects.
        registry: Each module's declared shapes.
        shapes: Reads one declared server shape.

    Returns:
        One sentence per unread object, undeclared module, object no declaration accepts
        (by its keys or by a constant it holds to another value), key that would refuse a
        null its source may send, declaration no object uses, contradicted ``Built`` and
        shape its parts do not cover; empty when the two sides agree.
    """
    problems: list[str] = []
    used: set[tuple[str, Declaration]] = set()
    parts: dict[str, set[str]] = {}
    for strict in objects:
        where = f"{strict.module}:{strict.line}"
        declared = registry.get(strict.module)
        keys = frozenset(strict.keys)
        if strict.unread:
            problems.append(f"{where}: this strict object could not be read: {strict.unread}")
            continue
        if declared is None:
            problems.append(f"{where}: undeclared module, name what {sorted(keys)} mirrors")
            continue
        accepting = [d for d in declared if _accepts(d, strict, shapes)]
        used.update((strict.module, d) for d in accepting)
        if not accepting:
            problems.append(
                f"{where}: no declared shape accepts this object "
                f"({_nearest(declared, strict, shapes)})"
            )
        may_be_null: set[str] = set()
        for declaration in accepting:
            if isinstance(declaration, Part):
                parts.setdefault(declaration.source, set()).update(keys)
            for source in _sources(declaration):
                may_be_null |= shapes(source).nullable & keys
        problems.extend(
            f"{where}: {key!r} may be null on the wire and its key does not accept null"
            for key in sorted(may_be_null - strict.accepts_null)
        )
    for module, declared in registry.items():
        for declaration in declared:
            problems.extend(f"{module}: {problem}" for problem in _misbuilt(declaration, shapes))
            if (module, declaration) not in used:
                problems.append(
                    f"{module}: stale declaration, no object uses {_label(declaration)}"
                )
    problems.extend(
        f"{source}: its parts read no {sorted(shapes(source).fields - read)}"
        for source, read in sorted(parts.items())
        if shapes(source).fields - read
    )
    return problems


def test_every_strict_object_of_the_web_is_held_to_its_declared_shape() -> None:
    problems = violations(strict_objects(web_modules()), WEB_STRICT_OBJECTS, server_shape)

    assert not problems, "\n".join(problems)


class TestTheReaderReadsEveryForm:
    def test_the_three_spellings_with_their_lines_and_without_their_comments(self) -> None:
        text = (
            "import { z } from '@/lib/zod';\n"
            "const inner = z.strictObject({ id: z.uuid(), 'spaced key': z.string() });\n"
            "export const outer = z\n"
            "  .object({\n"
            "    // a retired key: z.string(),\n"
            "    inner,\n"
            '    "label": z.string().max(80), /* trailing */\n'
            "    nested: z.object({ deep: z.number() }).strict(),\n"
            "  })\n"
            "  .strict();\n"
            "const more = inner.extend({ added: z.boolean() }).strict();\n"
            "const loose = z.object({ anything: z.string() });\n"
        )

        assert [(found.line, found.keys) for found in strict_objects({"a.ts": text})] == [
            (2, ("id", "spaced key")),
            (3, ("inner", "label", "nested")),
            (8, ("deep",)),
            (11, ("id", "spaced key", "added")),
        ]

    def test_a_spread_is_followed_into_an_object_of_the_same_module(self) -> None:
        text = (
            "const stamp = { version: z.literal(1), at: z.string() };\n"
            "const base = z.object({ id: z.uuid() });\n"
            "const a = z.object({ kind: z.literal('a'), ...stamp }).strict();\n"
            "const b = z.object({ ...base.shape, ...stamp, kind: z.literal('b') }).strict();\n"
        )

        assert [found.keys for found in strict_objects({"a.ts": text})] == [
            ("kind", "version", "at"),
            ("id", "version", "at", "kind"),
        ]

    def test_what_it_cannot_read_is_reported_with_its_reason_never_skipped(self) -> None:
        text = (
            "import { shared } from './elsewhere';\n"
            "const a = z.object(shape).strict();\n"
            "const b = z.object({ ...shared }).strict();\n"
            "const c = shared.extend({ more: z.string() }).strict();\n"
            "const d = z.object({ id: z.uuid() }).readonly().strict();\n"
            "const e = z.object({ id: z.uuid() }).catchall(z.never());\n"
        )

        assert [
            (found.line, found.keys, found.unread) for found in strict_objects({"a.ts": text})
        ] == [
            (2, (), "it is not written as an object"),
            (3, (), "it spreads `shared`, which is no object of its module"),
            (4, (), "it extends `shared`, which is no object of its module"),
            (5, (), "its .strict() closes a form the guard does not read"),
            (
                6,
                (),
                "its .catchall() decides what an unknown key is, which the guard does not read",
            ),
        ]

    def test_a_key_accepts_null_by_its_own_chain_never_by_what_it_holds(self) -> None:
        text = (
            "const o = z\n"
            "  .object({\n"
            "    a: z.string().nullable(),\n"
            "    b: other.nullish(),\n"
            "    c: z.null(),\n"
            "    d: z.unknown(),\n"
            "    e: z.array(z.string().nullable()),\n"
            "    f: z.string().optional(),\n"
            "    g,\n"
            "  })\n"
            "  .strict();\n"
        )

        assert strict_objects({"a.ts": text})[0].accepts_null == {"a", "b", "c", "d"}

    def test_the_one_constant_a_key_accepts_is_read_and_a_typed_object_too(self) -> None:
        text = (
            "const o = z\n"
            "  .object({\n"
            "    kind: z.literal('move'),\n"
            "    done: z.literal(true).optional(),\n"
            "    version: z.literal(2),\n"
            "    several: z.literal(['a', 'b']),\n"
            "    open: z.string(),\n"
            "  } satisfies Record<keyof Move, z.ZodType>)\n"
            "  .strict();\n"
        )

        (found,) = strict_objects({"a.ts": text})
        assert found.keys == ("kind", "done", "version", "several", "open")
        assert found.literals == (("kind", "move"), ("done", True), ("version", 2))


class TestTheRuleRefusesEveryDrift:
    @staticmethod
    def _server(**shapes: Shape | Sequence[str]) -> Shapes:
        held = {
            name: shape if isinstance(shape, Shape) else Shape(frozenset(shape))
            for name, shape in shapes.items()
        }
        return lambda source: held[source.partition(":")[2]]

    def test_two_sides_that_agree_raise_nothing(self) -> None:
        objects = [StrictObject("a.ts", 1, ("id", "name"))]

        assert violations(objects, {"a.ts": ("m:Row",)}, self._server(Row=["name", "id"])) == []

    def test_two_shapes_with_the_same_fields_are_told_apart_by_their_constant(self) -> None:
        fields = frozenset({"game", "cell"})
        server = self._server(
            Cross=Shape(fields, constants=(("game", "cross"),)),
            Disc=Shape(fields, frozenset({"cell"}), (("game", "disc"),)),
        )
        registry = {"a.ts": ("m:Cross", "m:Disc")}
        cross = StrictObject("a.ts", 1, ("game", "cell"), literals=(("game", "cross"),))
        disc = StrictObject("a.ts", 2, ("game", "cell"), frozenset({"cell"}), (("game", "disc"),))

        # The first never reads the other's null: each object is held to its own shape.
        assert violations([cross, disc], registry, server) == []
        # A variant the page no longer reads leaves its shape unused.
        assert violations([cross], registry, server) == [
            "a.ts: stale declaration, no object uses m:Disc"
        ]

    def test_a_constant_the_server_changed_is_named(self) -> None:
        server = self._server(Move=Shape(frozenset({"kind", "seq"}), constants=(("kind", "step"),)))
        objects = [StrictObject("a.ts", 3, ("kind", "seq"), literals=(("kind", "move"),))]

        assert violations(objects, {"a.ts": ("m:Move",)}, server) == [
            "a.ts:3: no declared shape accepts this object "
            "(nearest m:Move: 'kind' is 'move' on the page and 'step' on the wire)",
            "a.ts: stale declaration, no object uses m:Move",
        ]
        # A boolean is never read as the number it equals.
        truthy = self._server(Flag=Shape(frozenset({"ok"}), constants=(("ok", True),)))
        one = [StrictObject("a.ts", 1, ("ok",), literals=(("ok", 1),))]
        assert violations(one, {"a.ts": ("m:Flag",)}, truthy) != []

    def test_a_field_the_server_gained_is_named(self) -> None:
        objects = [StrictObject("a.ts", 7, ("id", "name"))]
        server = self._server(Row=["id", "name", "is_favorite"])

        assert violations(objects, {"a.ts": ("m:Row",)}, server) == [
            "a.ts:7: no declared shape accepts this object "
            "(nearest m:Row: server only ['is_favorite'], page only [])",
            "a.ts: stale declaration, no object uses m:Row",
        ]

    def test_a_key_only_the_page_lists_is_named_too(self) -> None:
        objects = [StrictObject("a.ts", 7, ("id", "name", "gone"))]

        assert violations(objects, {"a.ts": ("m:Row",)}, self._server(Row=["id", "name"]))[0] == (
            "a.ts:7: no declared shape accepts this object "
            "(nearest m:Row: server only [], page only ['gone'])"
        )

    def test_an_undeclared_module_an_unread_object_and_a_stale_declaration(self) -> None:
        objects = [
            StrictObject("new.ts", 2, ("a",)),
            StrictObject("odd.ts", 3, (), unread="it is not written as an object"),
        ]

        assert violations(objects, {"gone.ts": ("m:Row",)}, self._server(Row=["a"])) == [
            "new.ts:2: undeclared module, name what ['a'] mirrors",
            "odd.ts:3: this strict object could not be read: it is not written as an object",
            "gone.ts: stale declaration, no object uses m:Row",
        ]

    def test_an_object_that_reads_several_shapes_lists_all_their_fields(self) -> None:
        either = AnyOf(("m:Calendar", "m:Tasks"), "why")
        objects = [StrictObject("a.ts", 1, ("calendar", "list"))]

        assert (
            violations(
                objects, {"a.ts": (either,)}, self._server(Calendar=["calendar"], Tasks=["list"])
            )
            == []
        )
        grown = self._server(Calendar=["calendar"], Tasks=["list", "signature"])
        assert violations(objects, {"a.ts": (either,)}, grown) != []

    def test_the_parts_of_a_shape_cover_it_together_across_modules(self) -> None:
        registry = {"a.ts": (Part("m:Box", "why"),), "b.ts": (Part("m:Box", "why"),)}
        objects = [StrictObject("a.ts", 1, ("private",)), StrictObject("b.ts", 1, ("public",))]

        assert violations(objects, registry, self._server(Box=["private", "public"])) == []
        assert violations(objects, registry, self._server(Box=["private", "public", "new"])) == [
            "m:Box: its parts read no ['new']"
        ]
        # A part never lists a key its shape does not hold, and never the whole shape.
        stray = [StrictObject("a.ts", 1, ("private", "stray")), objects[1]]
        assert violations(stray, registry, self._server(Box=["private", "public"])) != []
        whole = [StrictObject("a.ts", 1, ("private", "public")), objects[1]]
        assert violations(whole, registry, self._server(Box=["private", "public"])) != []

    def test_a_payload_built_from_a_model_follows_the_model(self) -> None:
        built = Built("m:Scope", "why", without=("witness",), added=("confirm",))
        objects = [StrictObject("a.ts", 1, ("space", "confirm"))]

        assert (
            violations(objects, {"a.ts": (built,)}, self._server(Scope=["space", "witness"])) == []
        )
        grown = self._server(Scope=["space", "witness", "new"])
        assert violations(objects, {"a.ts": (built,)}, grown)[0].startswith(
            "a.ts:1: no declared shape accepts this object"
        )
        # What the declaration says of the model is held to the model.
        wrong = Built("m:Scope", "why", without=("absent",), added=("space",))
        assert violations([], {"a.ts": (wrong,)}, self._server(Scope=["space"]))[:2] == [
            "a.ts: m:Scope has no field 'absent' to leave out",
            "a.ts: m:Scope already holds 'space', nothing adds it",
        ]

    def test_a_field_that_may_be_null_needs_a_key_that_accepts_null(self) -> None:
        server = self._server(Row=Shape(frozenset({"id", "note"}), frozenset({"note"})))
        refusing = [StrictObject("a.ts", 4, ("id", "note"))]
        accepting = [StrictObject("a.ts", 4, ("id", "note"), frozenset({"note"}))]

        assert violations(refusing, {"a.ts": ("m:Row",)}, server) == [
            "a.ts:4: 'note' may be null on the wire and its key does not accept null"
        ]
        assert violations(accepting, {"a.ts": ("m:Row",)}, server) == []


class _Wire(BaseModel):
    """A model whose wire names differ from its attributes, for the reading below."""

    kind: typing.Literal["wire"] = "wire"
    plain: str
    renamed: int = Field(serialization_alias="wireName")
    maybe: str | None = None
    # Left out when it holds None: absent on the wire, never null.
    chosen: str | None = Field(default=None, exclude_if=lambda value: value is None)

    @computed_field
    @property
    def derived(self) -> int:
        return self.renamed


class _Point(typing.TypedDict):
    x: float
    label: str | None


class TestAServerShapeIsReadAsItTravels:
    def test_a_model_by_its_aliases_and_computed_fields_with_what_may_be_null(self) -> None:
        shape = server_shape(f"{__name__}:_Wire")

        assert shape.fields == {"kind", "plain", "wireName", "maybe", "chosen", "derived"}
        # A field left out when None is absent on the wire, never null: only `maybe` is.
        assert shape.nullable == {"maybe"}
        assert shape.constants == (("kind", "wire"),)

    def test_a_typed_dict_by_its_keys(self) -> None:
        assert server_shape(f"{__name__}:_Point") == Shape(
            frozenset({"x", "label"}), frozenset({"label"})
        )

    def test_a_source_that_declares_no_field_is_refused(self) -> None:
        with pytest.raises(AssertionError, match="declares no field"):
            server_shape(f"{__name__}:TestAServerShapeIsReadAsItTravels")
