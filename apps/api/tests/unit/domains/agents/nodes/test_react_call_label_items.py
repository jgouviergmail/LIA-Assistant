"""A ReAct call publishes the turn's items to its effect label, as the pipeline does (ADR-367).

A label is built at claim time, inside the call, from the items « whoever runs the tools »
publishes. The pipeline's executor published them; the loop's did not, so a reply draft the
loop saved was registered as « a reply draft was saved » where the same act run by the
pipeline named the message it answered (dev, 2026-12-15: 7 named of 7 by the pipeline, 0
of 2 by the loop).
"""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import ToolCall
from langchain_core.tools import StructuredTool

from src.domains.agents.effects.label_targets import item_title
from src.domains.agents.nodes import react_call_execution as execution
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper

pytestmark = pytest.mark.unit

REGISTRY: dict[str, Any] = {
    "email_1": {
        "id": "email_1",
        "payload": {"id": "m-42", "message_id": "m-42", "subject": "Your March bill"},
        "meta": {"domain": "emails"},
    },
}


async def test_a_loop_call_reaches_the_items_its_ids_designate() -> None:
    seen: list[str | None] = []

    async def reply(message_id: str) -> UnifiedToolOutput:
        return UnifiedToolOutput(success=True, message="saved")

    tool = StructuredTool.from_function(
        coroutine=reply, name="create_mailbox_reply_draft_tool", description="test"
    )

    async def invoke(
        wrapper: ReactToolWrapper,
        injected: Any,
        *,
        timeout: float,
        state: Any,
        tool_name: str,
    ) -> UnifiedToolOutput:
        # What the gate's label builder reads at claim time, inside the call.
        seen.append(item_title(injected["message_id"]))
        return UnifiedToolOutput(success=True, message="saved")

    ports = execution.CallPorts(
        wrappers=lambda names, hitl: [ReactToolWrapper(tool)],
        invoke=invoke,
        runtime=lambda tool, args, config, store: dict(args),
        interrupt=lambda value: value,
        timeout=lambda name, default: 5.0,
        draft=lambda raw, name: [],
        result_budget=4_000,
        store=None,
    )
    call = ToolCall(name=tool.name, args={"message_id": "m-42"}, id="call-1")

    await execution._invoke(call, {"registry": REGISTRY}, {}, ports)

    assert seen == ["Your March bill"]
    # The items are the call's alone: nothing outlives it.
    assert item_title("m-42") is None
