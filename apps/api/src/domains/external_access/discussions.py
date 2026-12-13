"""Which discussion a device's message goes to: Main, an annex by its id, or an annex by name.

A device names a discussion the way a person would say it: case, width and spacing never
matter, accents do (« Été » is not « Ete »). An annex still waiting for its first message's
title is reachable by its id alone. Two annexes answering to one name are never guessed
between: the refusal lists them. Creating a missing annex goes through the catalogue's own
door, idempotent on the request's id.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from uuid import UUID

from fastapi import status
from pydantic import ValidationError

from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.exceptions import ForbiddenError
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import (
    ConversationCatalogueService,
    conversation_ref,
)
from src.domains.conversations.models import Conversation
from src.domains.external_access import errors
from src.domains.external_access.views import DiscussionView
from src.infrastructure.database.session import get_db_context


@dataclass(frozen=True, slots=True)
class ResolvedDiscussion:
    """The target a turn runs in, and how it is named back."""

    ref: ConversationRef
    view: DiscussionView


def normalize_discussion_title(text: str) -> str:
    """The form two names of one discussion share.

    Args:
        text: A title, as stored or as a device sent it.

    Returns:
        The title with compatibility forms folded, case folded and spaces collapsed;
        accents kept.
    """
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _resolved(row: Conversation) -> ResolvedDiscussion:
    title = row.title if row.kind == ConversationKind.SECONDARY and not row.title_auto else None
    return ResolvedDiscussion(
        ref=conversation_ref(row),
        view=DiscussionView(id=row.id, kind=row.kind, title=title),
    )


def _as_uuid(text: str) -> UUID | None:
    try:
        return UUID(text)
    except ValueError:
        return None


async def resolve_discussion(
    owner_id: UUID,
    reference: str | None,
    *,
    create_if_missing: bool,
    request_id: UUID,
) -> ResolvedDiscussion:
    """Resolve the discussion a device's message names, in one short session.

    Args:
        owner_id: The account the key belongs to.
        reference: Nothing for Main, an id, or a name.
        create_if_missing: Make the annex when no discussion carries the name.
        request_id: The request's stable id; a retry creates nothing twice.

    Returns:
        The discussion's frozen identity and its view.

    Raises:
        BaseAPIException: 404 ``discussion_not_found``; 409 ``discussion_ambiguous``
            (with the candidates); 422 ``external_access_request_invalid`` for a name the
            catalogue's grammar refuses; 403 ``discussion_creation_closed``.
    """
    text = (reference or "").strip()
    async with get_db_context() as db:
        catalogue = ConversationCatalogueService(db)
        if not text:
            return _resolved(await catalogue.ensure_primary_row(owner_id))
        identity = _as_uuid(text)
        if identity is not None:
            row = await catalogue.repo.get_owned(owner_id, identity)
            if row is None:
                errors.raise_external_access_refused(
                    errors.DISCUSSION_NOT_FOUND, status.HTTP_404_NOT_FOUND
                )
            return _resolved(row)
        wanted = normalize_discussion_title(text)
        matches = [
            row
            for row in await catalogue.repo.list_titled_secondaries(owner_id)
            if row.title is not None and normalize_discussion_title(row.title) == wanted
        ]
        if len(matches) > 1:
            errors.raise_external_access_refused(
                errors.DISCUSSION_AMBIGUOUS,
                status.HTTP_409_CONFLICT,
                candidates=[{"id": str(row.id), "title": row.title} for row in matches],
            )
        if matches:
            return _resolved(matches[0])
        if not create_if_missing:
            errors.raise_external_access_refused(
                errors.DISCUSSION_NOT_FOUND, status.HTTP_404_NOT_FOUND
            )
        return await _create(catalogue, owner_id, text, request_id)


async def _create(
    catalogue: ConversationCatalogueService, owner_id: UUID, title: str, request_id: UUID
) -> ResolvedDiscussion:
    try:
        request = ConversationCreateRequest(request_id=request_id, title=title)
    except ValidationError:
        errors.raise_external_access_refused(errors.REQUEST_INVALID)
    try:
        created = await catalogue.create_secondary(owner_id, request)
    except ForbiddenError:
        errors.raise_external_access_refused(
            errors.DISCUSSION_CREATION_CLOSED, status.HTTP_403_FORBIDDEN
        )
    row = await catalogue.repo.get_owned(owner_id, created.conversation.id)
    if row is None:
        # A replayed creation whose annex was deleted since: the name no longer exists.
        errors.raise_external_access_refused(errors.DISCUSSION_NOT_FOUND, status.HTTP_404_NOT_FOUND)
    return _resolved(row)
