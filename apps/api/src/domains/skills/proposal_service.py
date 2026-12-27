"""Proposing a skill written in the chat, and installing it at the person's word (ADR-327).

Two acts, two authors:

- :func:`propose` is the chat tool's: it validates the package exactly as the
  import would (``SkillImportService.validate_files``), writes nothing, states
  what a replacement changes, keeps the package for the day and queues its
  card under the answer;
- :func:`install` is the person's, from the card's button: one install at a
  time per proposal (an owner-token claim), refused when the skill it
  replaces changed since the card described it, then the ordinary chat import
  — recorded as an action of the person's (``shared/action_sink``), claimed
  after every refusal.

Where no card is drawn (a messaging channel, a device's key) the person gives
the same word through a confirmed command (amendment 2026-12-24,
``agents/application/skill_proposal_install``): :func:`pending` says what
waits, and :func:`install` is handed that command's :class:`CommandApproval` —
the package it described, checked under the proposal's claim; how long it
holds; and, the command being the act's claim already, no row of the door's
own, so one executed install stays one row of the register.

No database session is held across a Redis call (ADR-304): the proposal's
validation opens its own, and the install runs on the caller's, which the
door commits before it reads or claims and ends again before it settles a
refused attempt or gives its claim back (``proposal_attempt.end_transaction``).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import SKILL_PROPOSAL_CLAIM_KEY_PREFIX, SKILL_PROPOSAL_CLAIM_TTL_SECONDS
from src.core.exceptions import AuthorizationError, BaseAPIException
from src.core.run_authority import require_runtime_authority
from src.domains.agents.application.skill_read import require_skill_access
from src.domains.shared.action_sink import SKILL_PROPOSAL_INSTALL_CAPABILITY, recorded_action
from src.domains.skills.exceptions import ImportRefusalKind, import_refusal_kind
from src.domains.skills.import_hooks import AfterSkillCommit, BeforeSkillSwap
from src.domains.skills.import_service import SkillImportService
from src.domains.skills.proposal_attempt import (
    ProposalAttempt,
    begin_proposal_attempt,
    end_transaction,
    execute_proposal_attempt,
)
from src.domains.skills.proposal_errors import (
    BUSY,
    COMPLETION_UNKNOWN,
    DISABLED,
    INVALID,
    NAME_TAKEN,
    NOT_FOUND,
    QUOTA_REACHED,
    STALE,
    UNAVAILABLE,
    ProposalRefusal,
)
from src.domains.skills.proposals import (
    ProposalStore,
    SkillProposal,
    describe_changes,
    package_fingerprint,
    queue_proposal_card,
    read_text_package,
)
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.locks.redis_claim import release_claim, try_claim
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: What an import refusal becomes on the card.
_INSTALL_REFUSALS: Final[dict[ImportRefusalKind, str]] = {
    "name_taken": NAME_TAKEN,
    "quota_reached": QUOTA_REACHED,
    "invalid": INVALID,
}


def _claim_key(owner_id: str, proposal_id: str) -> str:
    """The one install of a proposal in flight."""
    return f"{SKILL_PROPOSAL_CLAIM_KEY_PREFIX}:{owner_id}:{proposal_id}"


async def _installed_package(owner_id: str, name: str) -> dict[str, str] | None:
    """The text files of the person's own skill of that name, or None when they have none."""
    from src.domains.skills.cache import SkillsCache

    own = SkillsCache.get_exact(name, owner_id)
    if own is None:
        return None
    return await asyncio.to_thread(read_text_package, Path(own["source_path"]).parent)


async def propose(
    files: dict[str, str],
    *,
    owner_id: UUID,
    runtime_id: UUID,
    now: datetime | None = None,
    redis: Any = None,
) -> tuple[SkillProposal, int]:
    """Validate a package, keep it for the day and show its card under the answer.

    The caller has already refused what a chat edit may not touch (a system
    skill, a managed one, a disabled one — ``tools._resolve_edit_target``).

    Args:
        files: Relative path → text content, as the model sent them.
        owner_id: The account the skill is for.
        runtime_id: The admitted root runtime the card shows in.
        now: The current instant (a test's clock).
        redis: The cache client (a test's double); the application's by default.

    Returns:
        The saved proposal, and how many older ones made room for it.

    Raises:
        BaseAPIException: The import checks refused the package — its detail
            says why, for the model to fix the files.
        Exception: The proposal could not be kept (the cache failed): nothing
            was offered.
    """
    require_runtime_authority(owner_id, runtime_id)
    now = now or datetime.now(UTC)
    async with get_db_context() as db:
        await require_skill_access(db, owner_id)
        skill = await SkillImportService(db).validate_files(files, owner_id=owner_id)
    name = str(skill["name"])
    current = await _installed_package(str(owner_id), name)
    ttl = settings.skill_proposal_ttl_seconds
    proposal = SkillProposal(
        id=uuid.uuid4().hex,
        owner_id=str(owner_id),
        name=name,
        description=str(skill.get("description") or ""),
        files=dict(files),
        sizes={path: len(text.encode("utf-8")) for path, text in files.items()},
        created_at=now.isoformat(),
        expires_at=(now + timedelta(seconds=ttl)).isoformat(),
        replaces=None if current is None else package_fingerprint(current),
        changes=None if current is None else describe_changes(current, files),
        runtime_id=str(runtime_id),
    )
    store = ProposalStore(redis if redis is not None else await get_redis_cache())
    displaced = await store.save(
        proposal,
        ttl_seconds=ttl,
        max_per_owner=settings.skill_proposals_max_per_user,
        now=now.timestamp(),
    )
    queue_proposal_card(str(runtime_id), proposal)
    logger.info(
        "skill_proposed",
        proposal_id=proposal.id,
        skill_name_length=len(name),
        replaces=proposal.replaces is not None,
        files=len(files),
        superseded=displaced.superseded,
        evicted=displaced.evicted,
    )
    return proposal, sum(displaced)


async def read(owner_id: UUID, proposal_id: str, *, redis: Any = None) -> SkillProposal:
    """One of the account's proposals, as the card asks for it.

    Args:
        owner_id: The account asking.
        proposal_id: The proposal's id.
        redis: The cache client (a test's double).

    Returns:
        The proposal.

    Raises:
        ProposalRefusal: ``not_found`` or ``unavailable``.
    """
    try:
        store = ProposalStore(redis if redis is not None else await get_redis_cache())
        proposal = await store.load(str(owner_id), proposal_id)
    except Exception as exc:  # noqa: BLE001 — the cache failing is a refusal the card names
        logger.warning("skill_proposal_read_failed", error_type=type(exc).__name__)
        raise ProposalRefusal(UNAVAILABLE) from exc
    if proposal is None:
        raise ProposalRefusal(NOT_FOUND)
    return proposal


async def pending(owner_id: UUID, *, redis: Any = None) -> list[SkillProposal]:
    """The account's proposals still waiting for the person, newest first.

    What the assistant reads where no card is drawn, to say what can be
    installed by asking (ADR-327 amendment 2026-12-24).

    Args:
        owner_id: The account asking.
        redis: The cache client (a test's double).

    Returns:
        Every pending proposal of the account, whole: an account keeps at most
        ``skill_proposals_max_per_user``.

    Raises:
        ProposalRefusal: ``unavailable`` — a cache that does not answer is
            said, never read as « nothing is waiting ».
    """
    try:
        store = ProposalStore(redis if redis is not None else await get_redis_cache())
        return await store.pending(str(owner_id))
    except Exception as exc:  # noqa: BLE001 — the cache failing is a refusal the caller names
        logger.warning("skill_proposals_listing_failed", error_type=type(exc).__name__)
        raise ProposalRefusal(UNAVAILABLE) from exc


async def _already_installed(proposal: SkillProposal) -> bool:
    """Whether the person's skill already IS this proposal; refuse it when it moved.

    The installed text files equal the proposal's exactly once it was installed
    — by an earlier click whose record could not be updated, say: that is done,
    never a conflict. Anything else must be the version the card described.

    Raises:
        ProposalRefusal: ``stale`` when the skill it replaces changed since, or a
            skill of that name appeared.
    """
    current = await _installed_package(proposal.owner_id, proposal.name)
    installed = None if current is None else package_fingerprint(current)
    if installed is not None and installed == package_fingerprint(proposal.files):
        return True
    if installed != proposal.replaces:
        raise ProposalRefusal(STALE)
    return False


def recorded_as_installed(proposal: SkillProposal) -> bool:
    """Whether a proposal's own record says it is installed: nothing is left to run.

    The one reading of a proposal's status for whoever is about to install it —
    this door, and the confirmation prepared where no card is drawn.

    Args:
        proposal: The proposal as just read.

    Returns:
        True when it is installed; False while it waits for the person.

    Raises:
        ProposalRefusal: ``completion_unknown`` — an install was attempted and
            its outcome never learnt: it is never replayed.
    """
    if proposal.status in {"installing", "unknown"}:
        raise ProposalRefusal(COMPLETION_UNKNOWN)
    return proposal.status == "installed"


@dataclass(frozen=True, slots=True)
class CommandApproval:
    """The person's word given on a confirmed command, in place of the card's click.

    Where no card is drawn the person approves a command whose own card
    described the package. That command is the act's claim in the effect
    register, so the door files no row of its own beside it — one executed
    install is one row — and holds the install to what the approval covers.
    The three travel together: an install filing no row is always one a
    command claims, and such a command always names its package.

    Attributes:
        package: ``package_fingerprint`` of the package the approval described;
            a proposal that keeps another one is refused ``stale``.
        still_holds: Raises when the approval no longer holds (it expired);
            awaited with the door's own last checks, before the files are
            swapped in and before the commit.
        after_commit: Told, with the registered skill, the moment the import's
            commit is acknowledged — never for a proposal installed already.
    """

    package: str
    still_holds: BeforeSkillSwap
    after_commit: AfterSkillCommit


async def install(
    db: AsyncSession,
    owner_id: UUID,
    proposal_id: str,
    *,
    redis: Any = None,
    approval: CommandApproval | None = None,
) -> SkillProposal:
    """Install a proposal at the person's word: the card's click, or a confirmed command.

    Installing twice answers what the first install did: the proposal says it
    is installed, and nothing runs again.

    Args:
        db: The caller's session (the import registers the skill on it); it is
            committed before the proposal's claim is taken.
        owner_id: The person installing.
        proposal_id: The proposal's id.
        redis: The cache client (a test's double).
        approval: The confirmed command installing it; None at the card's
            click, which shows the very proposal it installs and is filed as
            an action of the person's own.

    Returns:
        The installed proposal.

    Raises:
        ProposalRefusal: ``disabled``, ``not_found``, ``busy``, ``stale``,
            ``name_taken``, ``quota_reached``, ``invalid``, ``unavailable`` or
            ``completion_unknown``.
        Exception: Whatever ``approval.still_holds`` raises — nothing was
            installed, and the proposal waits again.
    """
    if not settings.skills_chat_import_enabled:
        raise ProposalRefusal(DISABLED)
    # End the fresh authority read before taking a Redis claim. The caller's
    # import session is used only after that claim, with final checks below.
    async with get_db_context() as authority_db:
        await require_skill_access(authority_db, owner_id)
    await db.commit()
    client = redis if redis is not None else await get_redis_cache()
    proposal = await read(owner_id, proposal_id, redis=client)
    if recorded_as_installed(proposal):
        return proposal

    owner = str(owner_id)
    token = uuid.uuid4().hex
    key = _claim_key(owner, proposal_id)
    try:
        claimed = await try_claim(client, key, token, ttl_seconds=SKILL_PROPOSAL_CLAIM_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001 — no claim, no install
        raise ProposalRefusal(UNAVAILABLE) from exc
    if not claimed:
        raise ProposalRefusal(BUSY)
    try:
        # Read again under the claim: an install that finished between the
        # first read and the claim answers as done, never runs twice.
        proposal = await read(owner_id, proposal_id, redis=client)
        if recorded_as_installed(proposal):
            return proposal
        if approval is not None and package_fingerprint(proposal.files) != approval.package:
            # The approval described another package than the one kept here.
            raise ProposalRefusal(STALE)
        return await _install_claimed(db, owner_id, proposal, ProposalStore(client), approval)
    finally:
        # Whatever the way out — a refusal of the import's checks leaves what
        # they read open — the claim is given back with no transaction waiting
        # on the cache, and given back whatever becomes of that rollback.
        try:
            await end_transaction(db)
        finally:
            await release_claim(client, key, token)


async def _still_allowed(
    session: AsyncSession, owner_id: UUID, approval: CommandApproval | None
) -> None:
    """The last checks before an effect: the account's authority, the switch, the approval.

    Raises:
        AuthorizationError: Skills are no longer the account's to use.
        ProposalRefusal: ``disabled`` — skills written in the chat were switched off.
        Exception: Whatever ``approval.still_holds`` raises.
    """
    await require_skill_access(session, owner_id)
    if not settings.skills_chat_import_enabled:
        raise ProposalRefusal(DISABLED)
    if approval is not None:
        await approval.still_holds(session)


@asynccontextmanager
async def _claimed_act(
    owner_id: UUID, proposal: SkillProposal, attempt: ProposalAttempt, *, record: bool
) -> AsyncIterator[None]:
    """The install's own row in the effect register, closed from the attempt's commit.

    Claimed before the import runs and settled from what it did (ADR-263).
    Nothing is filed when a confirmed command already claims the act.
    """
    if not record:
        yield
        return
    async with recorded_action(
        user_id=owner_id,
        capability=SKILL_PROPOSAL_INSTALL_CAPABILITY,
        arguments={"target": proposal.name},
    ) as act:
        try:
            yield
        finally:
            act.succeeded = attempt.committed


async def _install_claimed(
    db: AsyncSession,
    owner_id: UUID,
    proposal: SkillProposal,
    store: ProposalStore,
    approval: CommandApproval | None,
) -> SkillProposal:
    """The install itself, under the proposal's claim."""
    if await _already_installed(proposal):
        await _mark(store, proposal)
        return proposal.installed()
    service = SkillImportService(db)
    try:
        # Every refusal BEFORE the act is claimed (ADR-263 amendment): the
        # register records an install that was attempted, never one refused.
        await service.validate_files(proposal.files, owner_id=owner_id)
    except BaseAPIException as exc:
        raise ProposalRefusal(_INSTALL_REFUSALS[import_refusal_kind(exc)]) from exc

    started = time.perf_counter()
    await db.commit()
    attempt = await begin_proposal_attempt(store, proposal)

    async def before_swap(session: AsyncSession) -> None:
        await _still_allowed(session, owner_id, approval)
        if await _already_installed(proposal):
            raise ProposalRefusal(STALE)

    async def before_commit(session: AsyncSession) -> None:
        await _still_allowed(session, owner_id, approval)

    # A confirmed command is the act's claim already: the door files its own
    # row for the card's click alone.
    async with _claimed_act(owner_id, proposal, attempt, record=approval is None):
        try:
            installed = await execute_proposal_attempt(
                service,
                attempt,
                owner_id=owner_id,
                before_swap=before_swap,
                before_commit=before_commit,
                after_commit=None if approval is None else approval.after_commit,
            )
        except AuthorizationError:
            raise
        except BaseAPIException as exc:
            # Lost to a concurrent change between the check and the write.
            raise ProposalRefusal(_INSTALL_REFUSALS[import_refusal_kind(exc)]) from exc

    logger.info(
        "skill_proposal_installed",
        proposal_id=proposal.id,
        skill_name_length=len(proposal.name),
        replaced=proposal.replaces is not None,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )
    return installed


async def _mark(store: ProposalStore, proposal: SkillProposal) -> None:
    """Record the install on the proposal — best effort: the skill IS installed.

    A record that could not be updated leaves the next click to find the
    installed skill equal to the proposal (``_already_installed``).
    """
    try:
        await store.mark_installed(proposal)
    except Exception as exc:  # noqa: BLE001 — see the docstring
        logger.warning("skill_proposal_mark_failed", error_type=type(exc).__name__)
