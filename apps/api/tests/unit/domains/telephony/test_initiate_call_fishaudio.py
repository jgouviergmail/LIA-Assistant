"""The dial path through the SECOND vendor of the seam, end to end without a network (ADR-393).

``TelephonyService.initiate_call`` is the same code for every vendor; this
suite runs it on the real Fish Audio binding against the stateful fake of the
Agents API. What it proves is what the seam exists for: the one dial path
places a call through a vendor whose agent runs a PUBLISHED version, arms the
owner's tools by publication, and — where only the PERSON can make the agent
ready — refuses the call in words they can act on, having dialled nothing.

No real call was placed for it (the test account holds no number): the
vendor's own answers are the fake's, reproduced from measurements and from the
documentation where no measurement was possible.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from src.core.config import settings
from src.core.user_display import resolve_user_display_name
from src.domains.connectors.models import ConnectorType
from src.domains.telephony.agent_prompt import build_agent_config
from src.domains.telephony.fishaudio_vendor import FISHAUDIO_TOOLBOX, FishAudioTelephony
from src.domains.telephony.live_tools import LiveToolBinding
from src.domains.telephony.models import CallKind, PhoneCallStatus
from src.domains.telephony.service import TelephonyService
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor
from tests.unit.domains.telephony.test_initiate_call import (
    _call,
    _FakeDB,
    _install_fakes,
    _owner_call,
    _user,
    _verification_call,
)

pytestmark = pytest.mark.unit

KEY = "sk-xxx"  # the key the dial tests' connector double hands out
SECRET = "whsec"


@pytest.fixture(autouse=True)
def _public_callback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "api_url", "https://lia-back.example.org")
    monkeypatch.setattr(settings, "telephony_callback_base_url", "", raising=False)


class _Line:
    """A Fish Audio connector provisioned against the in-memory vendor."""

    def __init__(self) -> None:
        self.vendor = FishAudioVendor(api_key=KEY)
        self.telephony = FishAudioTelephony(
            client_factory=lambda key: FishAudioAgentsClient(
                key, transport=httpx.MockTransport(self.vendor)
            )
        )
        self.connector: Any = None
        self.agent_id = ""

    async def provision(self, user: Any) -> None:
        config = build_agent_config(
            "fr", resolve_user_display_name(user.full_name, user.email), FISHAUDIO_TOOLBOX
        )
        self.agent_id = await self.telephony.provision_agent(KEY, config, webhook_secret=SECRET)
        self.vendor.add_phone_number("pn_1", "+33123456789", provider="sip")
        self.connector = SimpleNamespace(
            connector_type=ConnectorType.FISHAUDIO_TELEPHONY,
            connector_metadata={
                "agent_id": self.agent_id,
                "agent_phone_number_id": "pn_1",
                "agent_config_hash": self.telephony.agent_fingerprint(
                    config, webhook_secret=SECRET
                ),
            },
        )

    def service(self, db: Any) -> TelephonyService:
        return TelephonyService(db, vendor_of=lambda _connector_type: self.telephony)

    @property
    def versions(self) -> int:
        return len(self.vendor.agents[self.agent_id]["versions"])

    @property
    def dials(self) -> list[dict[str, Any]]:
        return [body for method, path, body in self.vendor.calls if path.endswith("/phone-calls")]

    def tool(self, name: str) -> str:
        return self.vendor.add_tool({"name": name, "tool_type": "webhook"})

    def leave_an_unpublished_edit(self) -> None:
        """The person changed the voice on the portal, and did not publish it."""
        self.vendor.agents[self.agent_id]["draft"]["voice"] = {"voice_id": "theirs"}


async def _arranged(monkeypatch: pytest.MonkeyPatch) -> tuple[_Line, dict, Any]:
    user = _user()
    line = _Line()
    await line.provision(user)
    captured, _elevenlabs_client = _install_fakes(monkeypatch, connector=line.connector)
    return line, captured, _FakeDB(user)


# -- a call leaves ---------------------------------------------------------------------------


async def test_a_third_party_call_is_dispatched_on_the_baked_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, captured, db = await _arranged(monkeypatch)
    versions = line.versions

    result = await _call(line.service(db))

    assert result.status == "placed"
    [dial] = line.dials
    assert dial["agent_id"] == line.agent_id and dial["phone_number_id"] == "pn_1"
    assert dial["to_number"] == "+33612345678"
    # The baked mandate: no override, the per-call context as the vendor's variables.
    assert "overrides" not in dial
    assert dial["dynamic_variables"]["objective"] == "Lui demander si elle est libre mardi"
    assert dial["dynamic_variables"]["callee_name"] == "Marie"
    # The row exists BEFORE the dial and names itself to the vendor twice.
    call_id = str(result.call_id)
    assert dial["dynamic_variables"]["call_id"] == call_id
    assert dial["metadata"] == {"call_id": call_id}
    assert captured["create_data"]["status"] is PhoneCallStatus.DIALING
    # The vendor's session is what a zombie probe will ask about.
    assert captured["conversation_id"] in line.vendor.sessions
    # Nothing drifted, nothing to arm: the agent was not published again.
    assert line.versions == versions


async def test_an_owner_call_travels_under_its_mandate_as_the_two_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, captured, db = await _arranged(monkeypatch)

    result = await _owner_call(line.service(db))

    assert result.status == "placed"
    [dial] = line.dials
    assert set(dial["overrides"]) == {"system_prompt", "first_message"}
    prompt = dial["overrides"]["system_prompt"]
    assert "10:00 dentist" in prompt
    # The frame names the tool THIS vendor's agent holds, and no other.
    assert "`_end_call`" in prompt
    assert "`end_call`" not in prompt and "voicemail_detection" not in prompt
    assert "<voice_cues>" not in prompt  # no cue the engine could perform
    assert captured["create_data"]["call_kind"] is CallKind.SELF


async def test_a_verification_call_reads_its_code_under_the_vendors_own_tool_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, _captured, db = await _arranged(monkeypatch)

    result = await _verification_call(line.service(db))

    assert result.status == "placed"
    prompt = line.dials[0]["overrides"]["system_prompt"]
    assert "4 7 1 9" in prompt and "`_end_call`" in prompt
    assert "voicemail_detection" not in prompt


async def test_the_owners_tools_are_armed_by_one_publication_before_the_dial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, _captured, db = await _arranged(monkeypatch)
    tools = [
        LiveToolBinding("get_events_tool", line.tool("get_events_tool"), "event"),
        LiveToolBinding("get_tasks_tool", line.tool("get_tasks_tool"), "task"),
    ]
    versions = line.versions

    result = await _owner_call(line.service(db), live_tools=tools)

    assert result.status == "placed"
    assert line.vendor.live_config(line.agent_id)["tools"]["tool_ids"] == [
        binding.vendor_id for binding in tools
    ]
    assert line.versions == versions + 1
    assert line.connector.connector_metadata["live_tools_attached"] is True
    assert "Calendar, Tasks" in line.dials[0]["overrides"]["system_prompt"]


async def test_a_stranger_is_never_dialled_by_an_agent_still_carrying_the_owners_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, _captured, db = await _arranged(monkeypatch)
    tool_id = line.tool("get_events_tool")
    await line.telephony.set_agent_tools(
        SimpleNamespace(agent_id=line.agent_id, api_key=KEY),  # type: ignore[arg-type]
        [tool_id],
    )
    line.connector.connector_metadata = {
        **line.connector.connector_metadata,
        "live_tools_attached": True,
    }

    result = await _call(line.service(db))

    # The version calls run is READ, then published without the tools, then dialled.
    assert result.status == "placed"
    assert line.vendor.live_config(line.agent_id)["tools"]["tool_ids"] == []
    assert line.connector.connector_metadata["live_tools_attached"] is False


async def test_a_drifted_configuration_is_published_before_the_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, _captured, db = await _arranged(monkeypatch)
    # The agent was provisioned by an earlier LIA, whose greeting was another:
    # what it runs and what the connector remembers are both out of date.
    agent = line.vendor.agents[line.agent_id]
    agent["draft"]["prompt"]["first_message"] = "An older greeting."
    line.vendor._publish(agent, title="LIA")
    line.connector.connector_metadata = {
        **line.connector.connector_metadata,
        "agent_config_hash": "stale",
    }
    versions = line.versions

    result = await _call(line.service(db))

    assert result.status == "placed"
    assert line.versions == versions + 1
    greeting = line.vendor.live_config(line.agent_id)["prompt"]["first_message"]
    assert greeting != "An older greeting." and "{{user_name}}" in greeting
    # The connector remembers what the agent now holds: the next call syncs nothing.
    user = db._user
    config = build_agent_config(
        "fr", resolve_user_display_name(user.full_name, user.email), FISHAUDIO_TOOLBOX
    )
    assert line.connector.connector_metadata["agent_config_hash"] == (
        line.telephony.agent_fingerprint(config, webhook_secret=SECRET)
    )


# -- only the person can make the agent ready ---------------------------------------------------


async def test_pending_edits_never_block_a_strangers_call_nor_are_published_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, _captured, db = await _arranged(monkeypatch)
    line.connector.connector_metadata = {
        **line.connector.connector_metadata,
        "agent_config_hash": "stale",
    }
    line.leave_an_unpublished_edit()
    versions = line.versions

    result = await _call(line.service(db))

    # The call runs on the version already published; the sync waits for the person.
    assert result.status == "placed"
    assert line.versions == versions
    assert line.connector.connector_metadata["agent_config_hash"] == "stale"
    assert line.vendor.agents[line.agent_id]["draft"]["voice"] == {"voice_id": "theirs"}


async def test_an_owner_call_whose_tools_need_a_publication_waits_for_the_persons_edits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, captured, db = await _arranged(monkeypatch)
    tools = [LiveToolBinding("get_events_tool", line.tool("get_events_tool"), "event")]
    line.leave_an_unpublished_edit()
    versions = line.versions

    result = await _owner_call(line.service(db), live_tools=tools)

    assert result.status == "agent_draft_pending"
    # Nothing was published for them, nothing dialled, no row left to close.
    assert line.versions == versions
    assert line.dials == []
    assert "create_data" not in captured


async def test_a_mandate_that_needs_a_sync_waits_for_the_persons_edits_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, captured, db = await _arranged(monkeypatch)
    line.connector.connector_metadata = {
        **line.connector.connector_metadata,
        "agent_config_hash": "stale",
    }
    line.leave_an_unpublished_edit()

    result = await _verification_call(line.service(db))

    assert result.status == "agent_draft_pending"
    assert line.dials == [] and "create_data" not in captured


async def test_an_agent_that_was_never_published_cannot_phone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, captured, db = await _arranged(monkeypatch)
    line.vendor.agents[line.agent_id]["versions"].clear()

    result = await _call(line.service(db))

    assert result.status == "agent_unpublished"
    assert line.dials == [] and "create_data" not in captured


# -- the vendor refuses --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "expected", "error"),
    [
        (401, "auth_failed", "initiate_auth_failed:401"),
        # Out of credit, a destination the vendor does not allow: no passing incident.
        (402, "refused", "initiate_refused:402"),
        (422, "refused", "initiate_refused:422"),
        (503, "failed", "initiate_failed:503"),
    ],
)
async def test_a_refused_dial_closes_the_row_and_says_whether_retrying_can_help(
    monkeypatch: pytest.MonkeyPatch, status: int, expected: str, error: str
) -> None:
    line, captured, db = await _arranged(monkeypatch)
    line.vendor.refusals[("POST", "/phone-calls")] = status

    result = await _call(line.service(db))

    assert result.status == expected
    assert captured["dial_failed_error"] == error


async def test_a_dial_accepted_without_a_session_stays_placed_and_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The vendor took the dial and its answer names no session: the call may be
    ringing. It is PLACED — the row stays active, unprobeable — and never
    closed as failed, which would tell the person to try again and let a second
    call ring the same phone."""
    line, captured, db = await _arranged(monkeypatch)
    line.vendor.nameless_dials = True

    result = await _call(line.service(db))

    assert result.status == "placed"
    assert "dial_failed_error" not in captured
    assert captured["conversation_id"] is None
    assert len(line.vendor.sessions) == 1  # the call exists at the vendor


async def test_a_dial_whose_answer_was_lost_stays_open_and_is_never_placed_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    line, captured, db = await _arranged(monkeypatch)
    line.vendor.transport_failures[("POST", "/phone-calls")] = httpx.ReadTimeout

    result = await _call(line.service(db))

    # The call may be ringing: the outcome is said to be unknown, never guessed.
    assert result.status == "unknown"
    assert "dial_failed_error" not in captured
