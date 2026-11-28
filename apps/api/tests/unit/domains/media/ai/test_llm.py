"""One structured call of the Media AI: refused before paying when it cannot fit, else asked once.

What must hold (lot H spec, ADR-372's room check, ADR-285): the whole request — the prompt,
the schema as the door sends it and the slot's output budget — must fit the slot's window, or
the click is refused before any client is built; a fitting call asks the run's slot with a
short answer's configuration, its config (the capture) and the account.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.exceptions import BaseAPIException
from src.domains.media.ai import llm
from src.domains.media.ai.answers import WorkBrief
from src.domains.media.ai.door import MediaAIRun
from src.domains.media.ai.errors import MEDIA_AI_TOO_LARGE

pytestmark = pytest.mark.unit

RUN = MediaAIRun(
    user_id=uuid.uuid4(), language="fr", slot="media_curator", config=RunnableConfig(tags=["x"])
)


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    sizes = {"window": 100_000, "output": 4_000}

    class Config:
        provider = "anthropic"

        @property
        def max_tokens(self) -> int:
            return sizes["output"]

    monkeypatch.setattr(llm, "get_effective_context_window_for_slot", lambda slot: sizes["window"])
    monkeypatch.setattr(llm, "get_llm_config_for_agent", lambda settings, slot: Config())
    return sizes


def test_a_request_and_its_answer_that_fit_the_window_fit(window: dict[str, int]) -> None:
    assert llm.fits_the_slot("media_curator", "facts " * 100, WorkBrief) is True


def test_the_output_budget_counts_against_the_window(window: dict[str, int]) -> None:
    window["window"] = 4_300

    assert llm.fits_the_slot("media_curator", "facts " * 100, WorkBrief) is False


async def test_a_request_that_cannot_fit_is_refused_before_any_client(
    window: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    window["window"] = 10

    def no_client(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a client was built for a request that cannot fit")

    monkeypatch.setattr(llm, "get_llm", no_client)

    with pytest.raises(BaseAPIException) as refused:
        await llm.ask_media_slot(RUN, "facts", WorkBrief)

    assert refused.value.status_code == 413
    assert refused.value.detail == {"code": MEDIA_AI_TOO_LARGE}


async def test_a_fitting_call_asks_the_run_s_slot_once_billed_to_the_account(
    window: dict[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: dict[str, Any] = {}

    def get_llm(slot: str, *, config_override: Any) -> str:
        asked["slot"] = slot
        asked["override"] = config_override
        return "client"

    async def structured(client: Any, messages: Any, schema: Any, provider: str, **kw: Any) -> Any:
        asked.update(client=client, schema=schema, provider=provider, **kw)
        return WorkBrief(brief="ok")

    monkeypatch.setattr(llm, "get_llm", get_llm)
    monkeypatch.setattr(llm, "short_answer_config", lambda slot: f"short:{slot}")
    monkeypatch.setattr(llm, "get_structured_output", structured)

    answer = await llm.ask_media_slot(RUN, "rules\n--- DYNAMIC CONTEXT\nfacts", WorkBrief)

    assert answer.brief == "ok"
    assert (asked["slot"], asked["override"]) == ("media_curator", "short:media_curator")
    assert (asked["schema"], asked["provider"], asked["node_name"]) == (
        WorkBrief,
        "anthropic",
        "media_curator",
    )
    assert asked["user_id"] == str(RUN.user_id)
    assert asked["config"] is RUN.config
