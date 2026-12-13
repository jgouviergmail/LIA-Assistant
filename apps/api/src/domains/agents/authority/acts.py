"""Which act a draft performs and which targets it reaches (ADR-418).

An ACT is what the person recognises (« write by e-mail »). It covers every draft type that
does it: a new mail, a reply and a forward to the same address are one act. A TARGET is what
the act reaches, read from the draft the card would show — never from the tool's arguments,
which may still name a person the tool has yet to resolve: an e-mail address, a phone line,
or the person's own space when the act reaches nobody else.

Every draft type is declared here, dispensable with its reader or never dispensed with its
reason, and the boot refuses one that is not (ADR-085 pattern). An application operation
shares ONE draft type with every other operation, so it is dispensable only when it is named
here: an operation nobody named asks. One normaliser per target kind serves the readers and
what the person types in the settings, so a grant typed by hand matches the draft it is for.

A reader answers ``None`` whenever one target names nothing it can read: a recipient that is
no address, a line that is no number. Doubt asks.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from email.utils import getaddresses
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final

from src.domains.agents.drafts.models import DraftType
from src.domains.telephony.phone_numbers import to_e164
from src.domains.vault.sites import normalize_site


class Act(StrEnum):
    """What the person may stop being asked about, as they recognise it."""

    MAIL = "mail"
    SMS = "sms"
    CALL = "call"
    EVENT = "event"
    TASK = "task"
    CONTACT = "contact"
    ROUTINE = "routine"
    REMINDER = "reminder"
    #: LIA signs in to a site with a login the person kept in their vault (ADR-419).
    SIGN_IN = "sign_in"


class TargetKind(StrEnum):
    """What a target is, and therefore how it is read and typed."""

    ADDRESS = "address"
    PHONE = "phone"
    OWN = "own"
    #: A site, as the vault names it: an https host, without « www. » (``vault/sites``).
    SITE = "site"


@dataclass(frozen=True)
class Target:
    """One thing an act reaches, in the form a grant matches.

    Attributes:
        kind: What it is.
        key: Its normalised form: a lowercase address, an E.164 line, ``own``, or a site
            (an https host without « www. »).
    """

    kind: TargetKind
    key: str


#: The person's own space: what an act reaches when it reaches nobody else.
OWN_SPACE: Final = Target(TargetKind.OWN, "own")


@dataclass(frozen=True)
class ActReach:
    """The act a draft performs and every target it reaches, each once, in order."""

    act: Act
    targets: tuple[Target, ...]


TargetReader = Callable[[Mapping[str, Any]], tuple[Target, ...] | None]


@dataclass(frozen=True)
class Dispensable:
    """A draft type (or an operation) the person may stop being asked about.

    Attributes:
        act: The act it performs.
        kinds: The target kinds its reader yields — what the settings offer to type.
        read: Reads its targets from the draft's content; None when one names nothing.
        builders: The tools that build such a draft. A routine, which nobody answers, lets a
            tool build its draft only when it is one of these and the account holds a grant
            of the act (``effects/standing_unattended``): any other tool stays refused there
            before it runs. Checked at boot against the registered draft tools.
    """

    act: Act
    kinds: frozenset[TargetKind]
    read: TargetReader
    builders: frozenset[str]


@dataclass(frozen=True)
class NeverDispensed:
    """A draft type that always asks, and why."""

    reason: str


@dataclass(frozen=True)
class ByOperation:
    """The application draft: its operation decides (``_OPERATION_ACTS``)."""


#: An address as a mailbox names it: one ``@``, a dot in the domain, no separator.
_ADDRESS: Final = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


def _valid_address(address: str) -> Target | None:
    """The target an address names, or None when it is no address."""
    key = address.strip().lower()
    return Target(TargetKind.ADDRESS, key) if _ADDRESS.match(key) else None


def _typed_address(raw: str) -> Target | None:
    """One address the person typed, with or without a name around it."""
    pairs = getaddresses([raw]) if raw.strip() else []
    return _valid_address(pairs[0][1]) if len(pairs) == 1 else None


def _phone(raw: str) -> Target | None:
    """The line a number names, in E.164; None when it is none."""
    line = to_e164(raw)
    return Target(TargetKind.PHONE, line) if line else None


def _own(_raw: str) -> Target:
    """The own space, whatever was typed: it has one form."""
    return OWN_SPACE


def _site(raw: str) -> Target | None:
    """The site a typed host or address names, as the vault names it; None when none."""
    site = normalize_site(raw)
    return Target(TargetKind.SITE, site) if site else None


_NORMALISERS: Final[Mapping[TargetKind, Callable[[str], Target | None]]] = MappingProxyType(
    {
        TargetKind.ADDRESS: _typed_address,
        TargetKind.PHONE: _phone,
        TargetKind.OWN: _own,
        TargetKind.SITE: _site,
    }
)


def normalize_target(kind: TargetKind, raw: str) -> Target | None:
    """The target the person typed, in the form a draft's reader yields.

    Args:
        kind: What the person said it is.
        raw: What they typed.

    Returns:
        The target, or None when what was typed names none of that kind.
    """
    return _NORMALISERS[kind](raw)


def _all_or_nothing(targets: Iterable[Target | None]) -> tuple[Target, ...] | None:
    """Every target read, each once and in order — or None when one names nothing."""
    seen: dict[Target, None] = {}
    for target in targets:
        if target is None:
            return None
        seen.setdefault(target, None)
    return tuple(seen) or None


def _recipients(*fields: str) -> TargetReader:
    """A mail's recipients: every address its fields list, as the card shows them."""

    def read(content: Mapping[str, Any]) -> tuple[Target, ...] | None:
        values = [str(content.get(field) or "") for field in fields]
        pairs = getaddresses([value for value in values if value.strip()])
        return _all_or_nothing(_valid_address(address) for _name, address in pairs)

    return read


def _sms_lines(content: Mapping[str, Any]) -> tuple[Target, ...] | None:
    """The lines an SMS goes to, resolved before the card is shown."""
    recipients = content.get("recipients")
    if not isinstance(recipients, list):
        return None
    return _all_or_nothing(
        _phone(str(recipient.get("line") or "")) if isinstance(recipient, Mapping) else None
        for recipient in recipients
    )


def _callee(content: Mapping[str, Any]) -> tuple[Target, ...] | None:
    """The number a call dials."""
    return _all_or_nothing([_phone(str(content.get("callee_phone") or ""))])


def _guests_or_own(content: Mapping[str, Any]) -> tuple[Target, ...] | None:
    """An event's guests, who are invited; the own space when it invites nobody.

    An event put in a calendar the draft names, rather than the person's default one, asks:
    a named calendar may be shared, and whom it reaches is not read here.
    """
    attendees = content.get("attendees") or []
    if content.get("calendar_id") or not isinstance(attendees, list):
        return None
    if not attendees:
        return (OWN_SPACE,)
    return _all_or_nothing(_valid_address(str(attendee)) for attendee in attendees)


def _own_space(_content: Mapping[str, Any]) -> tuple[Target, ...]:
    """What reaches nobody else reaches the person's own space."""
    return (OWN_SPACE,)


def _kept_site(content: Mapping[str, Any]) -> tuple[Target, ...] | None:
    """The site a sign-in with a kept login reaches (ADR-419)."""
    return _all_or_nothing([_site(str(content.get("site") or ""))])


_ADDRESSES: Final = frozenset({TargetKind.ADDRESS})
_PHONES: Final = frozenset({TargetKind.PHONE})
_OWN: Final = frozenset({TargetKind.OWN})

_DELETION: Final = NeverDispensed("A deletion is never dispensed (owner's rule).")
_NOT_READ_YET: Final = NeverDispensed(
    "Its reach is not read yet: it asks until a reader declares what it reaches."
)

#: Every draft type, dispensable or not, and why. Completeness is asserted at boot.
_DRAFT_ACTS: Mapping[DraftType, Dispensable | NeverDispensed | ByOperation] = MappingProxyType(
    {
        DraftType.EMAIL: Dispensable(
            Act.MAIL,
            _ADDRESSES,
            _recipients("to", "cc", "bcc"),
            frozenset({"send_email_tool"}),
        ),
        DraftType.EMAIL_REPLY: Dispensable(
            Act.MAIL, _ADDRESSES, _recipients("to", "cc"), frozenset({"reply_email_tool"})
        ),
        DraftType.EMAIL_FORWARD: Dispensable(
            Act.MAIL, _ADDRESSES, _recipients("to", "cc"), frozenset({"forward_email_tool"})
        ),
        DraftType.MAILBOX_DRAFT_SEND: Dispensable(
            Act.MAIL,
            _ADDRESSES,
            _recipients("to", "cc", "bcc"),
            frozenset({"send_mailbox_draft_tool"}),
        ),
        DraftType.SMS: Dispensable(
            Act.SMS, _PHONES, _sms_lines, frozenset({"send_sms_tool", "reply_sms_tool"})
        ),
        DraftType.PHONE_CALL: Dispensable(
            Act.CALL, _PHONES, _callee, frozenset({"place_phone_call_tool"})
        ),
        DraftType.EVENT: Dispensable(
            Act.EVENT,
            frozenset({TargetKind.ADDRESS, TargetKind.OWN}),
            _guests_or_own,
            frozenset({"create_event_tool"}),
        ),
        DraftType.TASK: Dispensable(Act.TASK, _OWN, _own_space, frozenset({"create_task_tool"})),
        DraftType.CONTACT: Dispensable(
            Act.CONTACT, _OWN, _own_space, frozenset({"create_contact_tool"})
        ),
        DraftType.SCHEDULED_ACTION: Dispensable(
            Act.ROUTINE, _OWN, _own_space, frozenset({"create_scheduled_action_tool"})
        ),
        DraftType.BROWSER_COMMITMENT: NeverDispensed(
            "A form a site receives may commit money, which nothing reads apart yet, and a "
            "payment is never dispensed (owner's rule)."
        ),
        DraftType.APPLICATION_ACTION: ByOperation(),
        DraftType.EMAIL_DELETE: _DELETION,
        DraftType.EVENT_DELETE: _DELETION,
        DraftType.CONTACT_DELETE: _DELETION,
        DraftType.TASK_DELETE: _DELETION,
        DraftType.FILE_DELETE: _DELETION,
        DraftType.LABEL_DELETE: _DELETION,
        DraftType.REMINDER_DELETE: _DELETION,
        DraftType.EMAIL_FILTER_DELETE: _DELETION,
        DraftType.TICKET_DELETE: _DELETION,
        DraftType.DEVOPS_TASK: NeverDispensed(
            "A command on a host is reviewed as written (ADR-408)."
        ),
        DraftType.SANDBOX_EGRESS: NeverDispensed(
            "A script's hosts keep their own durable grants (ADR-298)."
        ),
        DraftType.TOOL_CALL: NeverDispensed(
            "A connected tool keeps its own « never ask » choice (ADR-368)."
        ),
        DraftType.BROWSER_TAKEOVER: NeverDispensed("The person's own act, never LIA's (ADR-403)."),
        # No draft tool builds it: the browsing task hands it up as it ends (ADR-419). The gate
        # never refuses that task, so a routine's asks only once a grant covers the site, and
        # stamps what it asks (``tools/browser_sign_in``).
        DraftType.BROWSER_SIGN_IN: Dispensable(
            Act.SIGN_IN, frozenset({TargetKind.SITE}), _kept_site, frozenset()
        ),
        DraftType.EVENT_UPDATE: _NOT_READ_YET,
        DraftType.EVENT_ANSWER: _NOT_READ_YET,
        DraftType.CONTACT_UPDATE: _NOT_READ_YET,
        DraftType.TASK_UPDATE: _NOT_READ_YET,
        DraftType.FILE_SHARE: _NOT_READ_YET,
        DraftType.PEER_MESSAGE: _NOT_READ_YET,
        DraftType.VACATION_RESPONDER: _NOT_READ_YET,
        DraftType.EMAIL_FILTER: _NOT_READ_YET,
        DraftType.SPREADSHEET_WRITE: _NOT_READ_YET,
        DraftType.DOCUMENT_APPEND: _NOT_READ_YET,
        DraftType.DOCUMENT_REPLACE: _NOT_READ_YET,
    }
)

#: The application operations the person may stop being asked about; any other asks.
_OPERATION_ACTS: Mapping[str, Dispensable] = MappingProxyType(
    {
        "reminder.create": Dispensable(
            Act.REMINDER,
            _OWN,
            _own_space,
            frozenset({"create_reminder_tool", "create_lia_reminder_tool"}),
        )
    }
)


def _declaration(draft_type: str, content: Mapping[str, Any]) -> Dispensable | None:
    """The dispensable declaration a draft falls under, None when it always asks."""
    try:
        declared = _DRAFT_ACTS[DraftType(draft_type)]
    except KeyError, ValueError:
        return None
    if isinstance(declared, ByOperation):
        return _OPERATION_ACTS.get(str(content.get("operation_id") or ""))
    return declared if isinstance(declared, Dispensable) else None


def act_reach(draft_type: str, draft_content: Mapping[str, Any]) -> ActReach | None:
    """The act a draft performs and every target it reaches.

    Args:
        draft_type: The draft's type, as the card carries it.
        draft_content: What the card shows.

    Returns:
        The reach, or None when the draft always asks: never dispensed, an operation
        nobody declared, or one target that names nothing readable.
    """
    declared = _declaration(draft_type, draft_content)
    if declared is None:
        return None
    targets = declared.read(draft_content)
    return ActReach(declared.act, targets) if targets else None


def _kinds_by_act() -> dict[Act, frozenset[TargetKind]]:
    """Every act with the target kinds its declarations yield, derived, never written."""
    kinds: dict[Act, set[TargetKind]] = {}
    declarations = [*_DRAFT_ACTS.values(), *_OPERATION_ACTS.values()]
    for declared in declarations:
        if isinstance(declared, Dispensable):
            kinds.setdefault(declared.act, set()).update(declared.kinds)
    return {act: frozenset(found) for act, found in kinds.items()}


#: What each act takes as a target — what the settings screen offers to type.
ACT_TARGET_KINDS: Final[Mapping[Act, frozenset[TargetKind]]] = MappingProxyType(_kinds_by_act())


def _acts_by_builder() -> dict[str, frozenset[Act]]:
    """Every declared builder with the acts it may build, derived, never written."""
    acts: dict[str, set[Act]] = {}
    for declared in [*_DRAFT_ACTS.values(), *_OPERATION_ACTS.values()]:
        if isinstance(declared, Dispensable):
            for builder in declared.builders:
                acts.setdefault(builder, set()).add(declared.act)
    return {builder: frozenset(found) for builder, found in acts.items()}


#: The tools a routine may let build a dispensable draft, with the acts each may build.
ACTS_BY_BUILDER: Final[Mapping[str, frozenset[Act]]] = MappingProxyType(_acts_by_builder())


def assert_act_builders_registered(manifests: Iterable[Any]) -> None:
    """Refuse the boot when a registered builder is no draft tool.

    A builder that is not a draft tool would let a routine RUN a tool whose effect is no
    draft. A builder this instance does not register (its feature is off) builds nothing
    here; that every builder names a declared tool is held by
    ``tests/unit/domains/agents/authority/test_acts.py``.

    Args:
        manifests: Every registered tool manifest.

    Raises:
        AssertionError: Naming every registered builder that is no draft tool.
    """
    policies = {
        str(getattr(manifest, "name", "")): getattr(manifest, "mutation_policy", None)
        for manifest in manifests
    }
    problems = [
        f"{builder}: not a draft tool"
        for builder in sorted(ACTS_BY_BUILDER)
        if builder in policies and policies[builder] != "draft"
    ]
    if problems:
        raise AssertionError(
            f"{len(problems)} act builder problem(s): "
            + "; ".join(problems)
            + " — see src/domains/agents/authority/acts.py."
        )


def assert_act_registry_completeness() -> None:
    """Refuse the boot when a draft type is undeclared or an act is produced by nothing.

    Raises:
        AssertionError: Naming every undeclared draft type and every orphan act.
    """
    problems = [
        f"undeclared draft type {kind.value}" for kind in DraftType if kind not in _DRAFT_ACTS
    ]
    problems += [
        f"act {act.value} is produced by no draft" for act in Act if act not in _kinds_by_act()
    ]
    if problems:
        raise AssertionError(
            f"{len(problems)} act registry problem(s): "
            + "; ".join(sorted(problems))
            + " — see src/domains/agents/authority/acts.py."
        )
