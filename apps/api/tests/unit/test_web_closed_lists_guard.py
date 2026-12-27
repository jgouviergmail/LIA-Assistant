"""Every closed list the web validates with is held to the server vocabulary it mirrors.

The web parses what the API sends with zod, and a ``z.enum`` refuses the WHOLE answer
it rides in on one member it does not know: the request answers 200, the server logs
no error, and the page shows a failure. TypeScript cannot import a Python vocabulary,
so each list exists twice by construction, and a list nothing holds drifts the day its
source grows (measured 2026-12-08: no test read 76 of the web's 88 lists).

Declared, never inferred: each web module names the server vocabularies its lists
mirror. The guard reads EVERY ``z.enum`` of ``apps/web/src``, and every
``z.discriminatedUnion`` as the closed list of its variants' values; it refuses a list it
cannot read (a ``z.nativeEnum`` among them), a list in an undeclared module, a list no
declared source accepts, and a declaration no list uses. A refusal depends on
membership, so sets are compared; a page that also SHOWS a list in its own order keeps a
guard of its own for the order.

Repair: give the web list the member its source gained, or declare the new list's
module here. A list wider or narrower than its source says why; one that mirrors no
server vocabulary is ``PageOwned``, with its reason. Strict objects have a guard of
their own (``test_web_strict_objects_guard.py``); a lone ``z.literal`` and a plain
``z.union`` are outside both.
"""

from __future__ import annotations

import importlib
import re
import typing
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

import pytest
from pydantic import BaseModel

from tests.unit._web_source import (
    KEY,
    closing,
    comments_blanked,
    entries,
    named_objects,
    web_modules,
    without_comments,
)

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class Wider:
    """The page accepts all its source can send, and more.

    ``beside`` names what the schema accepts next to the list (a ``z.literal``).
    """

    source: str
    reason: str
    beside: tuple[str, ...] = ()


@dataclass(frozen=True)
class Narrower:
    """The page knows only ``members`` of its source; the reason says why the others never arrive.

    The members are declared: a list held to « part of its source » alone could lose
    one the server does send and still pass.
    """

    source: str
    members: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class PageOwned:
    """A list that mirrors no server vocabulary."""

    members: tuple[str, ...]
    reason: str


Declaration = str | Wider | Narrower | PageOwned
Vocabulary = Callable[[str], frozenset[str]]

#: Each web module (under ``apps/web/src``) that holds a closed list, and what its lists
#: mirror: ``module:Name`` (an Enum, a ``Literal`` alias, a constant),
#: ``module:Class.field`` (the closed type of one field) or ``module:Union.field`` (what
#: the models of a union hold that field to); several joined by `` | `` are read together.
WEB_CLOSED_LISTS: Mapping[str, tuple[Declaration, ...]] = {
    "components/debug/contract.ts": (
        "src.core.debug_observation:ObservationKind",
        "src.core.debug_observation:ObservationStatus",
        "src.core.debug_observation:ObservationEvent.availability",
    ),
    "components/debug/jev-live.ts": (
        "src.infrastructure.llm.jev_debug_models:JevResultOrigin",
        "src.infrastructure.llm.typesafe_client:InvalidResponseReason",
        "src.infrastructure.llm.jev_debug_models:JevAction",
    ),
    "components/eyes/activity.ts": (
        "src.domains.agents.expressivity.activity:ActivityFamily",
        "src.domains.agents.expressivity.activity:Activity.intent",
        "src.domains.agents.expressivity.activity:Activity.phase",
        "src.domains.agents.expressivity.activity:ActivityOutcome",
    ),
    "features/world/WorldPeerPanel.tsx": ("src.domains.world.presence:PeerPresenceStatus",),
    "features/world/avatar-protocol.ts": (
        "src.domains.world.avatar:AvatarSkin",
        "src.domains.world.avatar:AvatarHair",
        "src.domains.world.avatar:AvatarColor",
        "src.domains.world.avatar:AvatarAppearance.outfit",
        "src.domains.world.avatar:AvatarAppearance.headwear",
    ),
    "features/world/experience-protocol.ts": (
        "src.domains.world.experience:ExperienceLayout.season_mode",
        "src.domains.world.experience:ExperienceLayout.hemisphere",
    ),
    "features/world/game-protocol.ts": (
        "src.domains.world.game_models:CabinetId",
        "src.domains.world.game_models:GameMove.game",
        "src.domains.world.game_models:GamePosition.game",
        "src.domains.world.game_models:GameResult",
        "src.domains.world.game_views:CabinetView.availability",
        "src.domains.world.game_state:GamePhase",
        "src.domains.world.game_state:GameEndReason",
        "src.domains.world.receipt_models:GameOutcomeKind",
    ),
    "features/world/home-protocol.ts": (
        "src.domains.world.home:Palette",
        "src.domains.world.home:HomeTone",
    ),
    "features/world/message-protocol.ts": (
        Wider(
            "src.core.i18n_types:Language",
            "The list is the interface's six languages; the server's own code for "
            "Chinese is accepted beside it.",
            beside=("zh-CN",),
        ),
        "src.domains.world.message_content:MessageStatus",
        "src.domains.world.message_results:MessageAccepted.status",
    ),
    "features/world/protocol.ts": (
        "src.domains.world.socket_models:EmoteKind",
        "src.domains.world.wire_models:PoseResult",
        "src.domains.world.receipt_models:EmoteReceipt.result",
        "src.domains.world.schemas:WorldView.status",
        "src.domains.world.receipt_models:CommandReceipt.kind",
        "src.domains.world.schemas:ReadyFrame.type | src.domains.world.schemas:WorldView.type",
    ),
    "features/world/public-message-protocol.ts": (
        Wider(
            "src.core.i18n_types:Language",
            "The list is the interface's six languages; the server's own code for "
            "Chinese is accepted beside it.",
            beside=("zh-CN",),
        ),
        "src.domains.world.message_content:MessageStatus",
    ),
    "lib/composio.ts": (
        "src.domains.user_mcp.composio.schemas:ToolkitState",
        "src.domains.user_mcp.composio.schemas:ToolkitConnectionKind",
        "src.domains.user_mcp.composio.schemas:ComposioConnectResponse.status",
    ),
    "hooks/useCapabilityRecipients.ts": (
        Narrower(
            "src.domains.peers.models:PeerConnectionStatus",
            ("pending", "accepted"),
            "GET /peers/connections lists accepted connections only: a declined or "
            "removed pair never rides it.",
        ),
    ),
    "hooks/useHabitProposals.ts": (
        "src.domains.habits.proposal_facts:AutomateNeedFacts.cadence",
        "src.domains.habits.proposal_facts:AutomateNeedFacts.part_of_day",
        "src.domains.habits.proposal_actions:ProposalRefusal",
        "src.domains.habits.models:ProposalKind",
    ),
    "hooks/useNotifications.ts": (
        Wider(
            "src.infrastructure.cache.user_channel:ChannelNotice",
            "Beside every notice a publisher sends, the page keeps its own default for a "
            "notice that names no type (system). The proactive family is matched by its "
            "prefix, outside the list.",
        ),
    ),
    "lib/answer-media.ts": ("src.domains.agents.data_registry.media:Medium.kind",),
    "lib/application-personal-mcp-configuration.ts": (
        "src.infrastructure.mcp.personal_metadata_contract:PersonalMCPReadItem.auth_type",
    ),
    "lib/application-plugin-file-upload.ts": (
        "src.domains.plugins.schemas:PluginIssueCode",
        "src.domains.plugins.schemas:PluginComponentKind",
        "src.domains.plugins.schemas:PluginComponentStatus",
    ),
    "lib/application-recording-device.ts": (
        "src.core.application_device_snapshot:RecordingPhase",
        "src.domains.agents.application.recording_device_schemas:RecordingAction",
    ),
    "lib/application-skill-file-upload.ts": (
        "src.domains.agents.application.skill_read_schemas:SkillReadItem.scope",
        "src.domains.skills.models:SkillProvenance",
    ),
    "lib/browser-takeover.ts": (
        "src.domains.agents.browser.takeover:TakeoverReason",
        "src.domains.agents.browser.takeover_live:LiveOutcome",
        "src.domains.agents.browser.takeover_live:LiveFrameMessage.type"
        " | src.domains.agents.browser.takeover_live:LiveDialogMessage.type"
        " | src.domains.agents.browser.takeover_live:LiveRefusedMessage.type"
        " | src.domains.agents.browser.takeover_live:LiveEndedMessage.type",
    ),
    "lib/capability-sharing.ts": (
        "src.domains.peers.capability_contracts:CapabilityKind",
        "src.domains.peers.capability_contracts:TransferStatus",
    ),
    "lib/content-classification.ts": (
        "src.core.content_classification:ClassificationVersion",
        "src.core.content_classification:EvidenceScope",
        "src.core.content_classification:EmailCategory",
        "src.core.content_classification:EmailPriority",
        "src.core.content_classification:EventCategory",
        "src.core.content_classification:ContentClassification.kind",
    ),
    "lib/feed/schemas.ts": (
        "src.domains.feed.constants:FeedKind",
        "src.domains.feed.constants:FeedGround",
        "src.domains.feed.schemas:IllustrationType",
        "src.domains.feed.schemas:TargetType",
        "src.domains.feed.schemas:SourceStatus",
        "src.domains.feed.schemas:SourceNote",
    ),
    "lib/mail-reply-state.ts": ("src.core.mail_reply_state:ReplyStatus",),
    "lib/mcp-known-servers.ts": ("src.infrastructure.mcp.known_servers:KnownServerAuth",),
    "lib/media/makers.ts": (
        "src.domains.media.makers_api:MakerWorkResponse.kind",
        "src.domains.media.makers_api:MakerResponse.role",
        "src.domains.media.makers_api:MakerResponse.status",
    ),
    "lib/memories/exchange-history.ts": (
        "src.domains.conversations.exchange_history_models:ExchangeAuthor",
    ),
    "lib/memories/memory-search.ts": ("src.domains.memories.models:MemoryCategory",),
    "lib/place-route-data.ts": (
        "src.domains.connectors.place_route_schemas:PlaceRouteResponse.origin_source",
        "src.domains.connectors.place_route_schemas:PlaceRouteResponse.travel_mode",
    ),
    "lib/selection-assist/contracts.ts": (
        "src.domains.tool_assists.selection:SelectionDestination",
        "src.domains.tool_assists.actions:REPEATS",
        "src.domains.memories.models:MemoryCategory",
        "src.core.recurrence.spec:RecurrenceFreq",
        "src.core.recurrence.spec:DailyTimes.mode",
        "src.core.recurrence.spec:SeriesEnd.kind",
        "src.domains.tool_assists.selection_research:ResearchProvider",
        "src.domains.tool_assists.selection:SelectionProposal.kind",
    ),
    "lib/sms/notification.ts": (
        PageOwned(("true", "false"), "A boolean spelled as text in a push payload."),
    ),
    "lib/workbench/card-target.ts": (
        "src.domains.workbench.card_targets:CardTargetKind",
        "src.domains.workbench.card_targets:CardTargetResponse.reason",
    ),
    "types/application-commands.ts": (
        "src.domains.agents.application.outcomes:ApplicationPhase",
        "src.core.application_interaction:PendingApplicationInteraction.kind",
    ),
    "types/application-state.ts": (
        "src.domains.agents.application.state_resources:ApplicationResource",
    ),
    "types/lia-mailbox.ts": (
        "src.domains.lia_mailbox.schemas:LiaMailboxView.state",
        "src.domains.lia_mailbox.schemas:LiaMailboxView.identity_check",
    ),
    "types/proactive-discussions.ts": (
        "src.domains.shared.discussion_sources:SourceKey",
        "src.domains.proactive_discussions.schemas:DiscussionFeedback",
        "src.domains.proactive_discussions.openings:OpeningView.state",
        "src.domains.shared.discussion_sources:SensitiveTopic",
        "src.domains.proactive_discussions.context_store.schemas:ContextKind",
        "src.domains.proactive_discussions.context_store.schemas:Qualification",
        "src.domains.proactive_discussions.api_schemas:RunKind",
        "src.domains.proactive_discussions.run_types:RunState",
        "src.domains.proactive_discussions.api_schemas:CeilingReached",
        "src.domains.proactive_discussions.api_schemas:DiscussionActivity.rebuild",
        "src.domains.proactive_discussions.api_schemas:RebuildObstacle",
    ),
    "types/residents.ts": (
        "src.domains.resident.vocabulary:ResidentState",
        "src.domains.resident.vocabulary:WakeTrigger",
        "src.domains.resident.vocabulary:SessionEnd",
    ),
    "types/sms.ts": (
        "src.domains.agents.application.sms_management_router:SmsUiRequest.operation_id",
    ),
}


@dataclass(frozen=True)
class ClosedList:
    """One closed list of the web: where it is, the members it accepts, how it is written."""

    module: str
    line: int
    members: tuple[str, ...]
    form: str = "z.enum"


_STRING = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_TUPLE = re.compile(r"\bconst\s+(\w+)\s*(?::[^=\n]+)?=\s*\[")
_ENUM = re.compile(r"\bz\s*\.enum\(")
_UNION = re.compile(r"\bz\s*\.\s*discriminatedUnion\(")
_NATIVE = re.compile(r"\bz\s*\.\s*nativeEnum\(")
_OBJECT = re.compile(r"z\s*\.\s*(?:object|strictObject)\(\s*\{")
_HELD = re.compile(r"z\s*\.\s*(?:literal|enum)\(")
_CALL = re.compile(r"([A-Za-z_$][\w$]*)\(")
_UNION_FORM = "z.discriminatedUnion"


def _strings(listing: str) -> tuple[str, ...]:
    """The quoted members of one TypeScript list, comments left out."""
    return tuple(single or double for single, double in _STRING.findall(without_comments(listing)))


def _held(body: str, key: str) -> tuple[str, ...]:
    """The strings an object body lets one key hold, written as a literal or an inline list."""
    for entry in entries(body):
        match = KEY.match(entry)
        if match and key == (match.group(1) or match.group(2) or match.group(3)):
            value = match.group(4).strip()
            head = _HELD.match(value)
            return _strings(value[head.end() : closing(value, head.end() - 1)]) if head else ()
    return ()


def _through_helper(call: re.Match[str], variant: str, key: str, text: str) -> tuple[str, ...]:
    """A variant built by a function of its module: the argument that function makes the key.

    The function is read, never trusted by its name: it must hold the key to one of its
    parameters, and the call must give that parameter a quoted string.
    """
    declared = re.search(rf"\bfunction\s+{re.escape(call.group(1))}\s*(?:<[^(]*>)?\s*\(", text)
    if declared is None:
        return ()
    closed = closing(text, declared.end() - 1)
    parameters = [
        re.split(r"[^\w$]", entry, maxsplit=1)[0]
        for entry in entries(text[declared.end() : closed])
    ]
    opened = text.find("{", closed)
    body = text[opened : closing(text, opened)] if opened != -1 else ""
    made = re.search(rf"\b{re.escape(key)}\s*:\s*z\s*\.\s*literal\(\s*([\w$]+)\s*\)", body)
    arguments = entries(variant[call.end() : closing(variant, call.end() - 1)])
    if made is None or made.group(1) not in parameters:
        return ()
    index = parameters.index(made.group(1))
    given = arguments[index] if index < len(arguments) else ""
    return _strings(given) if _QUOTED.fullmatch(given) else ()


def _union(match: re.Match[str], text: str, named: Mapping[str, str]) -> tuple[str, ...]:
    """The values the variants of one discriminated union hold their key to; none if one is unread."""
    arguments = entries(text[match.end() : closing(text, match.end() - 1)])
    listed = arguments[1] if len(arguments) > 1 and arguments[1].startswith("[") else ""
    if not (listed and _QUOTED.fullmatch(arguments[0])):
        return ()
    key = arguments[0][1:-1]
    members: list[str] = []
    for variant in entries(listed[1 : closing(listed, 0)]):
        if variant in named:
            held = _held(named[variant], key)
        elif head := _OBJECT.match(variant):
            held = _held(variant[head.end() : closing(variant, head.end() - 1)], key)
        elif call := _CALL.match(variant):
            held = _through_helper(call, variant, key, text)
        else:
            held = ()
        if not held:
            return ()
        members.extend(held)
    return tuple(members)


def _tuples(modules: Mapping[str, str]) -> dict[str, dict[str, tuple[str, ...]]]:
    """Every ``const NAME = [...]`` of strings, by name then by module."""
    found: dict[str, dict[str, tuple[str, ...]]] = {}
    for module, text in modules.items():
        for match in _TUPLE.finditer(text):
            members = _strings(text[match.end() : closing(text, match.end() - 1)])
            if members:
                found.setdefault(match.group(1), {})[module] = members
    return found


def closed_lists(modules: Mapping[str, str]) -> list[ClosedList]:
    """Read every ``z.enum`` and every ``z.discriminatedUnion`` of the given modules.

    A list written inline is read where it stands; one written as a name is read from
    the ``const`` of that name, in the same module first, else the only one there is.
    A discriminated union is the closed list of the values its variants hold its key to:
    a variant is an object written in place, one named in its module, or one a function
    of its module builds. A list that cannot be read keeps no member: it is reported,
    never skipped.

    Args:
        modules: Each module's path and text.

    Returns:
        The lists, by module then by line.
    """
    tuples = _tuples(modules)
    lists: list[ClosedList] = []
    for module, source in modules.items():
        text = comments_blanked(source)
        found: list[ClosedList] = []
        for match in _ENUM.finditer(text):
            opened = match.end() - 1
            argument = text[opened + 1 : closing(text, opened)].strip()
            if argument.startswith("["):
                members = _strings(argument)
            else:
                named = tuples.get(re.split(r"\W", argument, maxsplit=1)[0], {})
                members = named.get(module) or (
                    next(iter(named.values())) if len(named) == 1 else ()
                )
            found.append(ClosedList(module, text.count("\n", 0, match.start()) + 1, members))
        objects = named_objects(text)
        found.extend(
            ClosedList(
                module,
                text.count("\n", 0, match.start()) + 1,
                _union(match, text, objects),
                _UNION_FORM,
            )
            for match in _UNION.finditer(text)
        )
        # A closed list written a way the guard does not read is reported, never skipped.
        found.extend(
            ClosedList(module, text.count("\n", 0, match.start()) + 1, (), "z.nativeEnum")
            for match in _NATIVE.finditer(text)
        )
        lists.extend(sorted(found, key=lambda closed: closed.line))
    return lists


def _models(kind: object) -> list[type[BaseModel]]:
    """Every model a union is made of, through its alias and its annotations."""
    if isinstance(kind, type):
        return [kind] if issubclass(kind, BaseModel) else []
    if isinstance(kind, typing.TypeAliasType):
        return _models(kind.__value__)
    return [model for inner in typing.get_args(kind) for model in _models(inner)]


def _flatten(kind: object) -> set[str]:
    """Every string a closed type, an Enum or a constant can hold."""
    if isinstance(kind, type) and issubclass(kind, Enum):
        return {str(member.value) for member in kind}
    if isinstance(kind, Mapping):
        return {key for key in kind if isinstance(key, str)}
    if isinstance(kind, frozenset | set | tuple | list):
        return {item for item in kind if isinstance(item, str)}
    if isinstance(kind, typing.TypeAliasType):
        return _flatten(kind.__value__)
    if typing.get_origin(kind) is typing.Literal:
        return {member for member in typing.get_args(kind) if isinstance(member, str)}
    members: set[str] = set()
    for inner in typing.get_args(kind):
        members |= _flatten(inner)
    return members


def _vocabulary(source: str) -> set[str]:
    """The members of one ``module:Name`` or ``module:Owner.field``."""
    module_name, _, path = source.partition(":")
    owner_name, _, field = path.partition(".")
    owner = getattr(importlib.import_module(module_name), owner_name)
    if not field:
        members = _flatten(owner)
    elif isinstance(owner, type) and issubclass(owner, BaseModel):
        members = _flatten(owner.model_fields[field].annotation)
    elif models := _models(owner):
        members = set().union(*(_flatten(m.model_fields[field].annotation) for m in models))
    else:
        members = _flatten(typing.get_type_hints(owner)[field])
    assert members, f"{source} holds no member"
    return members


def server_vocabulary(source: str) -> frozenset[str]:
    """The members of one declared server vocabulary.

    Args:
        source: ``module:Name`` (an Enum, a ``Literal`` alias, a constant),
            ``module:Class.field`` (the closed type of one field) or ``module:Union.field``
            (what the models of a union hold that field to); several joined by `` | ``
            are read together.

    Returns:
        Its members.

    Raises:
        AssertionError: A source resolves to no member (a declaration that reads
            nothing would hold nothing).
    """
    return frozenset().union(*(_vocabulary(part.strip()) for part in source.split(" | ")))


def _accepts(declaration: Declaration, members: frozenset[str], vocabulary: Vocabulary) -> bool:
    """Whether one declaration accounts for a list's members."""
    if isinstance(declaration, PageOwned):
        return members == frozenset(declaration.members)
    if isinstance(declaration, Wider):
        source = vocabulary(declaration.source)
        return source != members and source <= members | frozenset(declaration.beside)
    if isinstance(declaration, Narrower):
        return members == frozenset(declaration.members) < vocabulary(declaration.source)
    return members == vocabulary(declaration)


def _nearest(
    declared: Sequence[Declaration], members: frozenset[str], vocabulary: Vocabulary
) -> str:
    """What separates a refused list from the declared source closest to it.

    Two sources of one module may be as close as each other (one a subset of the
    other): every closest one is named, since either may be the one that moved.
    """
    held = {
        d if isinstance(d, str) else d.source: vocabulary(d if isinstance(d, str) else d.source)
        for d in declared
        if not isinstance(d, PageOwned)
    }
    if not held:
        return "its module declares no server source"
    least = min(len(source ^ members) for source in held.values())
    return "; ".join(
        f"nearest {name}: server only {sorted(source - members)}, "
        f"page only {sorted(members - source)}"
        for name, source in held.items()
        if len(source ^ members) == least
    )


def _label(declaration: Declaration) -> str:
    """How a declaration is named in a sentence."""
    if isinstance(declaration, PageOwned):
        return f"the page-owned list {list(declaration.members)}"
    return declaration if isinstance(declaration, str) else declaration.source


def violations(
    lists: Sequence[ClosedList],
    registry: Mapping[str, tuple[Declaration, ...]],
    vocabulary: Vocabulary,
) -> list[str]:
    """Everything that separates the web's closed lists from their declared sources.

    Args:
        lists: The web's closed lists.
        registry: Each module's declared sources.
        vocabulary: Reads one declared server vocabulary.

    Returns:
        One sentence per unreadable list, undeclared module, list no source accepts
        and declaration no list uses; empty when the two sides agree.
    """
    problems: list[str] = []
    used: set[tuple[str, Declaration]] = set()
    for closed in lists:
        where = f"{closed.module}:{closed.line}"
        declared = registry.get(closed.module)
        members = frozenset(closed.members)
        if not members:
            problems.append(f"{where}: this {closed.form} could not be read")
        elif declared is None:
            problems.append(f"{where}: undeclared module, name what {sorted(members)} mirrors")
        else:
            accepting = [d for d in declared if _accepts(d, members, vocabulary)]
            used.update((closed.module, d) for d in accepting)
            if not accepting:
                problems.append(
                    f"{where}: no declared source accepts this list "
                    f"({_nearest(declared, members, vocabulary)})"
                )
    for module, declared in registry.items():
        problems.extend(
            f"{module}: stale declaration, no list uses {_label(d)}"
            for d in declared
            if (module, d) not in used
        )
    return problems


def test_every_closed_list_of_the_web_is_held_to_its_declared_source() -> None:
    problems = violations(closed_lists(web_modules()), WEB_CLOSED_LISTS, server_vocabulary)

    assert not problems, "\n".join(problems)


class TestTheReaderReadsEveryForm:
    def test_an_inline_list_is_read_with_its_line_and_without_its_comments(self) -> None:
        text = (
            "import { z } from '@/lib/zod';\n"
            "export const s = z.object({\n"
            "  state: z\n"
            "    .enum([\n"
            "      'open', // it's the default\n"
            '      "closed",\n'
            "      /* 'retired' left on purpose */\n"
            "    ])\n"
            "    .nullable(),\n"
            "});\n"
        )

        assert closed_lists({"a.ts": text}) == [ClosedList("a.ts", 3, ("open", "closed"))]

    def test_a_named_list_is_read_from_its_own_module_first(self) -> None:
        modules = {
            "a.ts": "export const KINDS = ['x', 'y'] as const;\nconst k = z.enum(KINDS);\n",
            "b.ts": "const KINDS = ['other'] as const;\nconst k = z.enum(KINDS).default('other');\n",
            "c.ts": "import { ONLY } from './d';\nconst k = z.enum(ONLY);\n",
            "d.ts": "export const ONLY: readonly string[] = ['one', 'two'];\n",
        }

        assert [found.members for found in closed_lists(modules)] == [
            ("x", "y"),
            ("other",),
            ("one", "two"),
        ]

    def test_a_list_it_cannot_read_keeps_no_member_and_is_reported(self) -> None:
        modules = {
            "a.ts": "const KINDS = ['x'] as const;\n",
            "b.ts": "const KINDS = ['y'] as const;\n",
            "c.ts": "const k = z.enum(KINDS);\nconst l = z.enum(build());\n",
        }
        lists = closed_lists(modules)

        assert [found.members for found in lists] == [(), ()]
        assert violations(lists, {}, server_vocabulary) == [
            "c.ts:1: this z.enum could not be read",
            "c.ts:2: this z.enum could not be read",
        ]

    def test_a_discriminated_union_is_the_closed_list_of_its_variants_values(self) -> None:
        text = (
            "const research = z.object({ kind: z.literal('research'), provider: z.string() });\n"
            "function proposalOf<K extends string, F extends z.ZodType>(kind: K, facts: F) {\n"
            "  return z.object({ id: z.string(), kind: z.literal(kind), facts });\n"
            "}\n"
            "const state = z.enum(['open', 'closed']);\n"
            "const answer = z.discriminatedUnion('kind', [\n"
            "  z.object({ kind: z.literal('text'), text: z.string() }), // the plain answer\n"
            "  research,\n"
            "  z\n"
            "    .object({ seq: z.number(), kind: z.literal(\"move\"), other: z.literal('never') })\n"
            "    .strict(),\n"
            "  proposalOf('automate', facts),\n"
            "  z.object({ kind: z.enum(['task', 'event']), at: z.string() }),\n"
            "]);\n"
        )

        assert closed_lists({"a.ts": text}) == [
            ClosedList("a.ts", 5, ("open", "closed")),
            ClosedList(
                "a.ts",
                6,
                ("text", "research", "move", "automate", "task", "event"),
                "z.discriminatedUnion",
            ),
            # A list written inside a variant is a list of its own as well.
            ClosedList("a.ts", 13, ("task", "event")),
        ]

    def test_a_union_with_one_variant_it_cannot_read_is_reported_whole(self) -> None:
        readable = "z.object({ kind: z.literal('a') })"
        helper = "function build(label: string, kind: string) { return z.object({ kind: z.string() }); }\n"
        modules = {
            "imported.ts": f"const u = z.discriminatedUnion('kind', [fromElsewhere, {readable}]);\n",
            "no-key.ts": "const u = z.discriminatedUnion('kind', [z.object({ other: z.literal('a') })]);\n",
            "open-key.ts": "const u = z.discriminatedUnion('kind', [z.object({ kind: z.string() })]);\n",
            "helper.ts": f"{helper}const u = z.discriminatedUnion('kind', [build('x', 'y'), {readable}]);\n",
            "computed.ts": (
                "function of(kind: string) { return z.object({ kind: z.literal(kind) }); }\n"
                "const u = z.discriminatedUnion('kind', [of(NAME)]);\n"
            ),
            "named.ts": "const u = z.discriminatedUnion('kind', VARIANTS);\n",
            "native.ts": "enum Kind {\n  A = 'a',\n}\nconst k = z.nativeEnum(Kind);\n",
        }
        lists = closed_lists(modules)

        assert [found.members for found in lists] == [(), (), (), (), (), (), ()]
        problems = violations(lists, {}, server_vocabulary)
        assert problems[0] == "imported.ts:1: this z.discriminatedUnion could not be read"
        assert problems[-1] == "native.ts:4: this z.nativeEnum could not be read"


class TestTheRuleRefusesEveryDrift:
    @staticmethod
    def _server(members: Sequence[str]) -> Vocabulary:
        return lambda source: frozenset(members)

    def test_two_sides_that_agree_raise_nothing(self) -> None:
        lists = [ClosedList("a.ts", 1, ("mail", "sms"))]

        assert violations(lists, {"a.ts": ("m:Source",)}, self._server(["sms", "mail"])) == []

    def test_a_member_the_server_gained_is_named(self) -> None:
        lists = [ClosedList("a.ts", 4, ("mail", "sms"))]

        assert violations(
            lists, {"a.ts": ("m:Source",)}, self._server(["mail", "sms", "focus"])
        ) == [
            "a.ts:4: no declared source accepts this list "
            "(nearest m:Source: server only ['focus'], page only [])",
            "a.ts: stale declaration, no list uses m:Source",
        ]

    def test_a_member_only_the_page_knows_is_named_too(self) -> None:
        lists = [ClosedList("a.ts", 4, ("mail", "sms", "fax"))]

        assert violations(lists, {"a.ts": ("m:Source",)}, self._server(["mail", "sms"]))[0] == (
            "a.ts:4: no declared source accepts this list "
            "(nearest m:Source: server only [], page only ['fax'])"
        )

    def test_a_list_in_a_module_nobody_declared_is_refused(self) -> None:
        lists = [ClosedList("new.ts", 2, ("a", "b"))]

        assert violations(lists, {}, self._server(["a", "b"])) == [
            "new.ts:2: undeclared module, name what ['a', 'b'] mirrors"
        ]

    def test_a_declaration_nothing_uses_is_stale(self) -> None:
        assert violations([], {"gone.ts": ("m:Source",)}, self._server(["a"])) == [
            "gone.ts: stale declaration, no list uses m:Source"
        ]

    def test_a_wider_page_covers_all_its_source_can_send(self) -> None:
        wider = Wider("m:Source", "why", beside=("zh-CN",))
        server = self._server(["fr", "en", "zh-CN"])

        assert (
            violations([ClosedList("a.ts", 1, ("fr", "en", "zh"))], {"a.ts": (wider,)}, server)
            == []
        )
        # The server's "en" is neither in the list nor beside it: the page would refuse it.
        assert violations([ClosedList("a.ts", 1, ("fr", "zh"))], {"a.ts": (wider,)}, server) != []

    def test_a_narrower_page_keeps_its_declared_members_inside_its_source(self) -> None:
        narrower = Narrower("m:Source", ("fr", "en"), "why")
        server = self._server(["fr", "en", "zh-CN"])

        def refused(*members: str) -> bool:
            return bool(violations([ClosedList("a.ts", 1, members)], {"a.ts": (narrower,)}, server))

        assert not refused("fr", "en")
        # A member lost, a member the source never held, a member gained: each is refused.
        assert refused("fr")
        assert refused("fr", "de")
        assert refused("fr", "en", "zh-CN")
        # Declared members the source does not hold are no part of it.
        stray = Narrower("m:Source", ("fr", "de"), "why")
        assert violations([ClosedList("a.ts", 1, ("fr", "de"))], {"a.ts": (stray,)}, server) != []

    def test_a_page_owned_list_is_held_to_what_was_declared(self) -> None:
        owned = PageOwned(("true", "false"), "why")

        assert (
            violations(
                [ClosedList("a.ts", 1, ("false", "true"))], {"a.ts": (owned,)}, self._server([])
            )
            == []
        )
        assert (
            violations(
                [ClosedList("a.ts", 1, ("true", "maybe"))], {"a.ts": (owned,)}, self._server([])
            )
            != []
        )


class TestAServerVocabularyIsReadInEveryShape:
    def test_an_enum_a_literal_a_union_a_constant_and_a_field(self) -> None:
        assert server_vocabulary("src.domains.shared.discussion_sources:SourceKey") >= {"calendar"}
        assert server_vocabulary("src.domains.shared.discussion_sources:SensitiveTopic") >= {
            "grief"
        }
        assert server_vocabulary("src.domains.proactive_discussions.run_types:RunReason") >= {
            "published",
            "failed",
        }
        assert server_vocabulary("src.domains.tool_assists.actions:REPEATS") >= {"none"}
        assert server_vocabulary(
            "src.domains.proactive_discussions.api_schemas:DiscussionActivity.rebuild"
        ) == {"idle", "requested", "running"}

    def test_a_union_of_models_by_what_they_hold_one_field_to(self) -> None:
        receipts = "src.domains.world.receipt_models:CommandReceipt.kind"
        ready = "src.domains.world.schemas:ReadyFrame.type"

        assert server_vocabulary(receipts) == {"pose", "emote", "move", "game"}
        # An optional union is read through its annotation, its `None` holding nothing.
        assert server_vocabulary("src.domains.world.game_models:OptionalGameMove.game") == {
            "tic_tac_toe",
            "four_in_row",
            "reversi",
        }
        assert server_vocabulary(f"{ready} | {receipts}") == {
            "ready",
            "pose",
            "emote",
            "move",
            "game",
        }

    def test_a_source_that_reads_nothing_is_refused(self) -> None:
        with pytest.raises(AssertionError, match="holds no member"):
            server_vocabulary("src.domains.proactive_discussions.api_schemas:RunUsage.cost_eur")
        # Joined to one that reads something, it is refused all the same.
        with pytest.raises(AssertionError, match="RunUsage.cost_eur holds no member"):
            server_vocabulary(
                "src.domains.habits.models:ProposalKind | "
                "src.domains.proactive_discussions.api_schemas:RunUsage.cost_eur"
            )
