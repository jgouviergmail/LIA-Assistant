"""Offer SMS tools only under their live conditions (spec 2026-11-18, § 5.8).

Reading — and an answer, which reads the thread it answers — needs the person's SMS assistant
consent, checked against the live source. Sending — a new SMS or an answer — needs the
operator's switches, the person's own activation in Settings › SMS, and an active mail
connector: the e-mail is what carries the SMS to the iPhone. Each condition is read now, without
opening any mailbox; whatever cannot be read withholds the tools it guards (fail closed).
Settings stay independently usable.
"""

from collections.abc import Collection, Sequence
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError

from src.core.exceptions import AuthorizationError
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.connectors.models import CONNECTOR_FUNCTIONAL_CATEGORIES
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.sms.read_authority import require_read
from src.domains.sms.sending_settings import sending_row
from src.infrastructure.database.session import get_db_context

#: The tools that send: they are offered only while sending holds.
SENDING_TOOLS = frozenset({"send_sms_tool", "reply_sms_tool"})
#: The one SMS tool that reads no archive: a new SMS.
_READS_NOTHING = frozenset({"send_sms_tool"})
_MAIL_TYPES = frozenset(str(kind.value) for kind in CONNECTOR_FUNCTIONAL_CATEGORIES["email"])


async def _consented(owner: UUID) -> bool:
    """Whether the person's SMS assistant consent holds now."""
    try:
        async with get_db_context() as db:
            await require_read(db, owner, assistant=True)
    except AuthorizationError, SQLAlchemyError, OSError, TimeoutError:
        return False
    return True


async def _sending(owner: UUID, active_connector_types: Collection[str] | None) -> bool:
    """Whether sending holds now: a mail connector, both switches, the person's activation.

    Args:
        owner: Whose sending.
        active_connector_types: The turn's active connectors; None outside a request, where
            nothing is claimed about them (the door decides when a draft runs).
    """
    if active_connector_types is not None and not (
        {str(kind) for kind in active_connector_types} & _MAIL_TYPES
    ):
        return False
    try:
        if not await is_capability_enabled(PlatformCapability.SMS):
            return False
        if not await is_capability_enabled(PlatformCapability.SMS_SENDING):
            return False
        async with get_db_context() as db:
            row = await sending_row(db, owner)
    except SQLAlchemyError, OSError, TimeoutError:
        return False
    return bool(row is not None and row.enabled)


async def without_unconsented_sms(
    manifests: Sequence[ToolManifest],
    owner: UUID,
    active_connector_types: Collection[str] | None = None,
) -> list[ToolManifest]:
    """The turn's manifests, the SMS tools whose conditions do not hold withheld.

    Args:
        manifests: What the turn would offer.
        owner: Whose turn.
        active_connector_types: The turn's active connectors (None: not known).

    Returns:
        The manifests, minus the SMS reads without consent and the sending without its
        conditions.
    """
    names = {manifest.name for manifest in manifests if manifest.agent == "sms_agent"}
    if not names:
        return list(manifests)
    # Each condition is read only when a tool it guards is on offer.
    consented = await _consented(owner) if names - _READS_NOTHING else True
    sending = await _sending(owner, active_connector_types) if names & SENDING_TOOLS else True

    def withheld(manifest: ToolManifest) -> bool:
        if manifest.agent != "sms_agent":
            return False
        if not consented and manifest.name not in _READS_NOTHING:
            return True
        return manifest.name in SENDING_TOOLS and not sending

    return [manifest for manifest in manifests if not withheld(manifest)]
