"""A draft answered by the person's own act is attested by the SERVER, never by a word.

Some drafts ask nothing of LIA: the person takes a browser page, signs in with their own
hands and gives it back (``PERSONS_OWN_ACTS``, ADR-403). « Done » is then theirs to say BY
ACTING. A « yes » typed or spoken beside the card proves nothing — resuming on it told a
model the person had acted when they had not. ONE door says whether the server saw the act
(``person_acted``); it is read where the answer is admitted and where it is executed.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.core.constants import SUPPORTED_LANGUAGES
from src.core.i18n_drafts import get_draft_preview_labels
from src.domains.agents.browser import takeover
from src.domains.agents.drafts import own_acts
from src.domains.agents.drafts.models import PERSONS_OWN_ACTS, DraftType
from src.domains.agents.drafts.own_acts import person_acted

pytestmark = pytest.mark.unit


def test_every_own_act_declares_what_attests_it() -> None:
    """A draft declared the person's own with nothing to attest it could never be answered."""
    assert set(own_acts.ATTESTED_BY) == set(PERSONS_OWN_ACTS)


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
def test_every_own_act_says_how_it_is_answered_in_every_language(language: str) -> None:
    """The dispatch node reads both lines by the draft's type: a missing one would raise there."""
    labels = get_draft_preview_labels(language)

    for kind in PERSONS_OWN_ACTS:
        assert labels[f"{kind.value}_question"].strip(), "asked when the card is first shown"
        assert labels[f"{kind.value}_still_waits"].strip(), "said when a word is given for an act"
        assert labels[f"{kind.value}_still_waits"] != labels[f"{kind.value}_question"]


@pytest.mark.parametrize("seen", [True, False])
async def test_a_handed_page_is_attested_by_what_the_live_view_recorded(seen: bool) -> None:
    given_back = AsyncMock(return_value=seen)
    with patch.object(takeover, "given_back", given_back):
        attested = await person_acted(DraftType.BROWSER_TAKEOVER.value, {"takeover_id": "t-1"})

    assert attested is seen
    given_back.assert_awaited_once_with("t-1")


@pytest.mark.parametrize("draft_type", ["email", "browser_commitment", "no_such_type", ""])
async def test_a_draft_that_is_not_the_person_s_own_act_is_attested_by_nothing(
    draft_type: str,
) -> None:
    """Fail-closed: what nobody declared is never « done by the person »."""
    with patch.object(takeover, "given_back", AsyncMock(return_value=True)) as given_back:
        assert await person_acted(draft_type, {"takeover_id": "t-1"}) is False

    given_back.assert_not_awaited()


async def test_a_card_that_names_no_request_is_attested_by_nothing() -> None:
    with patch.object(takeover, "get_redis_cache", AsyncMock()) as store:
        assert await person_acted(DraftType.BROWSER_TAKEOVER.value, {}) is False

    store.assert_not_awaited()
