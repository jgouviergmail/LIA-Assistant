"""A confirmed browser commitment is sent once, on the page its card showed (ADR-059, Q1).

The task held the act (``session.commitments``) and handed it up as a draft; the person
confirmed it; the executor sends the form on the same page, only while its fingerprint
(page, form, values, control) is what the card showed — otherwise nothing is sent.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from src.core.browser_scope import BrowserScope
from src.core.config import settings
from src.domains.agents.tools.browser_commitments import (
    drafts_for,
    execute_browser_commitment_draft,
)
from src.infrastructure.browser.pool import BrowserPool
from src.infrastructure.browser.session import BrowserSession
from tests.helpers.browser_harness import CorpusServer, ref_for
from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

pytestmark = pytest.mark.integration


@asynccontextmanager
async def _confirmed_run(pool: BrowserPool, scope: BrowserScope) -> AsyncIterator[None]:
    """The run the confirmation resumes: the discussion's scope, its browser pool."""
    context = make_runtime_context(
        user_id=scope.owner_id, thread_id=str(scope.runtime_id), runtime_id=scope.runtime_id
    )
    with (
        installed_runtime_context(context),
        patch("src.infrastructure.browser.pool.get_browser_pool", AsyncMock(return_value=pool)),
    ):
        yield


async def _held_contact(
    pool: BrowserPool, corpus: CorpusServer, *, enter: bool
) -> tuple[BrowserScope, BrowserSession, dict[str, Any]]:
    """The contact form filled, its sending held as the page tools hold it, drafted."""
    scope = BrowserScope(uuid4(), uuid4())
    session = await pool.acquire_session(scope)
    view = await session.navigate(corpus.public_url("/forms"))
    page = session.page
    assert page is not None
    for label, value in (("Nom", "Jean Martin"), ("E-mail", "jean@example.test")):
        await page.get_by_label(label, exact=True).fill(value)
    ref = ref_for(view.content, "Nom", "textbox") if enter else ref_for(view.content, "Envoyer")
    pending = await session.commitment(ref, enter=enter)
    assert pending is not None
    session.commitments.append((ref, pending))
    # The task hands its held acts up as it ends: they leave the session (browser_tools).
    held_acts, session.commitments = session.commitments, []
    session.await_person(settings.browser_commitment_hold_seconds)
    drafts, _items = drafts_for(held_acts, "fr")
    assert len(drafts) == 1 and drafts[0]["draft_type"] == "browser_commitment"
    return scope, session, drafts[0]["draft_content"]


async def test_a_confirmed_form_is_sent_once_on_its_page(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, content = await _held_contact(real_pool, corpus, enter=False)
    assert "POST /echo" not in corpus.public_hits

    async with _confirmed_run(real_pool, scope):
        result = await execute_browser_commitment_draft(content, scope.owner_id, None)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo") == 1
    assert session.awaiting_until == 0  # answered: the page waits no more
    # The site now holds a way to reach the person: the next send there is in their name.
    assert session.posts.stakes.under_account(corpus.public_url("/anything"))


async def test_a_form_changed_since_its_card_sends_nothing(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, session, content = await _held_contact(real_pool, corpus, enter=False)
    page = session.page
    assert page is not None
    await page.get_by_label("E-mail", exact=True).fill("autre@example.test")

    async with _confirmed_run(real_pool, scope):
        result = await execute_browser_commitment_draft(content, scope.owner_id, None)

    assert result["success"] is False
    assert "POST /echo" not in corpus.public_hits
    assert not session.posts.stakes.under_account(corpus.public_url("/"))  # nothing was sent


async def test_enter_confirmed_in_a_field_sends_its_form(
    real_pool: BrowserPool, corpus: CorpusServer
) -> None:
    scope, _session, content = await _held_contact(real_pool, corpus, enter=True)

    async with _confirmed_run(real_pool, scope):
        result = await execute_browser_commitment_draft(content, scope.owner_id, None)

    assert result["success"] is True
    assert corpus.public_hits.count("POST /echo") == 1
