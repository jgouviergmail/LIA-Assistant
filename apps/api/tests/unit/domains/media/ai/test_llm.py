"""One structured call of the Media AI: refused before paying when it cannot fit, else asked once.

What must hold (lot H spec, ADR-372's room check, ADR-285): the whole request — the prompt,
the schema as the door sends it and the slot's output budget — must fit the slot's window, or
the click is refused before any client is built; a fitting call asks the run's slot with a
short answer's configuration, its config (the capture) and the account.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig

from src.core.constants import MEDIA_AI_PROMPT_OVERHEAD_TOKENS
from src.core.exceptions import BaseAPIException
from src.core.llm_agent_config import LLMAgentConfig
from src.core.token_budget import count_external_tokens
from src.domains.feature_switches import guard
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.ai import llm
from src.domains.media.ai.answers import WorkBrief
from src.domains.media.ai.door import MediaAIRun
from src.domains.media.ai.errors import MEDIA_AI_TOO_LARGE
from src.domains.media.ai.request_context import RequestOwner, request_config, request_scope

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

    async def enabled(capability: PlatformCapability) -> bool:
        return True

    monkeypatch.setattr(guard, "is_capability_enabled", enabled)
    return sizes


def test_a_request_and_its_answer_that_fit_the_window_fit(window: dict[str, int]) -> None:
    assert llm.fits_the_slot("media_curator", "facts " * 100, WorkBrief) is True


def test_the_output_budget_counts_against_the_window(window: dict[str, int]) -> None:
    window["window"] = 4_300

    assert llm.fits_the_slot("media_curator", "facts " * 100, WorkBrief) is False


@pytest.mark.parametrize("prompt", ["Facts " * 2000, "漢字🙂🚀" * 2000], ids=["latin", "cjk_emoji"])
def test_frozen_window_admits_exact_boundary_and_refuses_one_token_over(prompt: str) -> None:
    config = request_config("why")
    needed = (
        count_external_tokens(prompt)
        + count_external_tokens(json.dumps(WorkBrief.model_json_schema(), ensure_ascii=False))
        + config.llm.max_tokens
        + MEDIA_AI_PROMPT_OVERHEAD_TOKENS
    )
    owner = RequestOwner(
        RUN.user_id,
        uuid.uuid4(),
        uuid.uuid4(),
        "media-proof",
        replace(config, window=needed),
        datetime.now(UTC),
    )
    with request_scope(owner):
        assert llm.fits_the_slot(RUN.slot, prompt, WorkBrief)
    with request_scope(replace(owner, config=replace(config, window=needed - 1))):
        assert not llm.fits_the_slot(RUN.slot, prompt, WorkBrief)


async def test_context_cannot_spend_for_another_account(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = RequestOwner(
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        "media-proof",
        request_config("why"),
        datetime.now(UTC),
    )
    with request_scope(owner), pytest.raises(BaseAPIException) as refused:
        await llm.ask_media_slot(RUN, "facts", WorkBrief)
    assert refused.value.status_code == 409


@pytest.mark.parametrize("disabled", [PlatformCapability.MEDIA, PlatformCapability.MEDIA_AI])
async def test_capability_is_rechecked_before_building_the_paid_client(
    window: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
    disabled: PlatformCapability,
) -> None:
    def forbidden_client(*args: object, **kwargs: object) -> None:
        raise AssertionError("A switched-off feature built a model client")

    monkeypatch.setattr(llm, "get_llm", forbidden_client)

    async def enabled(capability: PlatformCapability) -> bool:
        return capability is not disabled

    monkeypatch.setattr(guard, "is_capability_enabled", enabled)
    with pytest.raises(BaseAPIException) as refused:
        await llm.ask_media_slot(RUN, "facts", WorkBrief)
    assert refused.value.status_code == 403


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
    configuration = LLMAgentConfig(
        provider="anthropic",
        model="test",
        temperature=0,
        top_p=1,
        frequency_penalty=0,
        presence_penalty=0,
        max_tokens=4000,
    )
    monkeypatch.setattr(llm, "short_answer_config", lambda slot: configuration)
    monkeypatch.setattr(llm, "get_structured_output", structured)

    answer = await llm.ask_media_slot(RUN, "rules\n--- DYNAMIC CONTEXT\nfacts", WorkBrief)

    assert answer.brief == "ok"
    assert (asked["slot"], asked["override"]) == ("media_curator", configuration)
    assert (asked["schema"], asked["provider"], asked["node_name"]) == (
        WorkBrief,
        "anthropic",
        "media_curator",
    )
    assert asked["user_id"] == str(RUN.user_id)
    assert asked["config"] is RUN.config
