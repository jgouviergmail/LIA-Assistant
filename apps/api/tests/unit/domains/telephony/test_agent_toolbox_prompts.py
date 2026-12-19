"""The phone prompts name the agent's own tools by the vendor's words (ADR-393).

A vendor's agent holds SYSTEM tools the prompts call by name — the one that
hangs up, and (where the vendor has one) the one that hands an answering
machine over to the vendor. Those names are the vendor's, so the four phone
prompts take them from its declaration.

Two oracles:

- **ElevenLabs reads what it read before** — frozen digests of the four
  renderings, taken on 2026-11-18 from the prompts as they stood. The baked
  agent prompt is fingerprinted (``agent_config_fingerprint``): one changed
  byte would re-sync every provisioned agent.
- **A vendor without a voicemail tool is never told to call one** — and is told
  what to do instead with the one tool it holds.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

import pytest

from src.domains.telephony.agent_prompt import build_agent_config
from src.domains.telephony.agent_toolbox import AgentToolbox, toolbox_words
from src.domains.telephony.elevenlabs_vendor import ELEVENLABS_TOOLBOX
from src.domains.telephony.mandates import MandateInputs, build_override
from src.domains.telephony.models import CallKind

pytestmark = pytest.mark.unit

#: What the four prompts rendered for ElevenLabs before they took a vendor's
#: words (sha256 of the text, fixed inputs below).
ELEVENLABS_BEFORE = {
    "agent": "84ae906e5aa6cbc3c4107f3cb6cf51e4bdae4944e6ce5e3d6bfc88e9f06a2bfc",
    # 2026-12-17: the shared personality block names the familiar form of address
    # (owner request); proven the only change — removed, the 2026-11-18 digests return.
    "self_direct": "bcaba5aa8342b98af8617496d1c2932b1201f107f8658be171dcab7b08a0907e",
    "self_live": "60e9100720f87b67172bea91c3e026911c458b0f2d95bae7c41bb25beedbb650",
    "verification": "2fdd7eb47b158c672fab890099c754e14f0c32a82ad36d2e2331a01dd416d466",
}
#: A vendor whose agent holds one system tool: it hangs up, and nothing else.
HANG_UP_ONLY = AgentToolbox(hang_up="_end_call", voicemail=None)
#: The one sentence the verification frame moved to a line of its own, so that
#: it stands whether or not a voicemail tool is signed above it.
_VERIFICATION_RULE = "Never read the verification code to an answering machine."
#: A name written as a tool: between backticks.
_TOOL_NAME = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)`")


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _inputs(toolbox: AgentToolbox) -> MandateInputs:
    return MandateInputs(
        language="fr",
        user_name="Alex",
        objective="go over the week's plan",
        user_context="10:00 dentist",
        availability_summary="Busy: 10:00-11:00",
        now=datetime(2026, 11, 18, 9, 30, tzinfo=UTC),
        timezone="Europe/Paris",
        toolbox=toolbox,
        verification_code="4719",
        live_tool_domains=("event", "task"),
        personality="warm and brisk",
        result_budget_tokens=800,
    )


def _rendered(toolbox: AgentToolbox) -> dict[str, str]:
    inputs = _inputs(toolbox)
    direct = build_override(CallKind.SELF, inputs)
    live = build_override(CallKind.SELF, inputs, mode="delegated")
    verification = build_override(CallKind.VERIFICATION, inputs)
    assert direct is not None and live is not None and verification is not None
    return {
        "agent": build_agent_config("fr", "Alex", toolbox).system_prompt,
        "self_direct": direct.prompt,
        "self_live": live.prompt,
        "verification": verification.prompt,
    }


# -- ElevenLabs: nothing moved -------------------------------------------------------------


@pytest.mark.parametrize("frame", ["agent", "self_direct", "self_live"])
def test_elevenlabs_reads_the_prompt_it_read_before_byte_for_byte(frame: str) -> None:
    assert _digest(_rendered(ELEVENLABS_TOOLBOX)[frame]) == ELEVENLABS_BEFORE[frame]


def test_the_verification_frame_differs_from_before_by_one_sentence_on_its_own_line() -> None:
    rendered = _rendered(ELEVENLABS_TOOLBOX)["verification"]

    # The rule used to end the voicemail tool's line; it is now a line of the
    # contract in its own right. Put back where it was, the text is the old one.
    assert f"\n- {_VERIFICATION_RULE}\n" in rendered
    as_before = rendered.replace(f"\n- {_VERIFICATION_RULE}\n", f" {_VERIFICATION_RULE}\n")
    assert _digest(as_before) == ELEVENLABS_BEFORE["verification"]


@pytest.mark.parametrize("toolbox", [ELEVENLABS_TOOLBOX, HANG_UP_ONLY], ids=["both", "one"])
def test_the_baked_prompt_hands_the_vendor_its_own_variables_and_nothing_unrendered(
    toolbox: AgentToolbox,
) -> None:
    prompt = build_agent_config("fr", "Alex", toolbox).system_prompt

    # The vendor fills these at call time: two braces reach it, never four.
    for variable in (
        "personality_profile",
        "user_name",
        "current_datetime",
        "callee_name",
        "objective",
        "availability_summary",
        "recording_disclosure",
    ):
        assert f"{{{{{variable}}}}}" in prompt
    assert "{{{" not in prompt and "}}}" not in prompt
    # Every placeholder of LIA's own was produced.
    assert not re.search(r"(?<!\{)\{[a-z_]+\}(?!\})", prompt)


# -- a vendor that holds one tool ----------------------------------------------------------


@pytest.mark.parametrize("frame", ["agent", "self_direct", "self_live", "verification"])
def test_a_frame_names_no_tool_the_agent_does_not_hold(frame: str) -> None:
    prompt = _rendered(HANG_UP_ONLY)[frame]
    named = set(_TOOL_NAME.findall(prompt))

    # ADR-284: a prompt promises only what the call can run.
    assert "voicemail_detection" not in named
    assert "end_call" not in named
    assert "_end_call" in named


@pytest.mark.parametrize("frame", ["agent", "self_direct", "self_live", "verification"])
def test_an_agent_without_a_voicemail_tool_is_told_to_hang_up_and_leave_no_message(
    frame: str,
) -> None:
    prompt = _rendered(HANG_UP_ONLY)[frame]
    block = prompt.split("<voicemail_handling>\n")[1].split("\n</voicemail_handling>")[0]

    assert block == toolbox_words(HANG_UP_ONLY).voicemail_handling
    assert "`_end_call`" in block
    assert "No message is ever left" in block
    # The one rule a voicemail must never break, whatever the vendor.
    assert "verification code" in block


def test_the_tool_contract_signs_exactly_the_tools_the_agent_holds() -> None:
    held_both = _rendered(ELEVENLABS_TOOLBOX)["agent"]
    held_one = _rendered(HANG_UP_ONLY)["agent"]

    def _signed(prompt: str) -> list[str]:
        contract = prompt.split("<tool_orchestration_contract>")[1].split("Invocation Criteria:")[0]
        return [line.split("`")[1] for line in contract.splitlines() if line.startswith("- `")]

    assert _signed(held_both) == ["end_call", "voicemail_detection"]
    assert _signed(held_one) == ["_end_call"]
    # No hole where the absent tool's line stood: one blank line, as before.
    assert "immediately.\n\nInvocation Criteria:" in held_one


def test_the_verification_rule_stands_whether_or_not_a_voicemail_tool_is_signed() -> None:
    for toolbox in (ELEVENLABS_TOOLBOX, HANG_UP_ONLY):
        assert f"\n- {_VERIFICATION_RULE}\n" in _rendered(toolbox)["verification"]


def test_the_voicemail_example_shows_the_tool_the_agent_holds() -> None:
    assert "one call to the `voicemail_detection` tool" in _rendered(ELEVENLABS_TOOLBOX)["agent"]
    one = _rendered(HANG_UP_ONLY)
    for frame in ("agent", "verification"):
        assert (
            "Nothing is spoken: the whole turn is one call to the `_end_call` tool." in one[frame]
        )


# -- the words themselves --------------------------------------------------------------------


def test_the_words_of_a_toolbox_are_its_tools_names_and_three_lines_of_handling() -> None:
    both, one = toolbox_words(ELEVENLABS_TOOLBOX), toolbox_words(HANG_UP_ONLY)

    assert (both.hang_up_tool, one.hang_up_tool) == ("end_call", "_end_call")
    assert both.voicemail_handling.count("\n") == one.voicemail_handling.count("\n") == 2
    # The signature line carries its own line break, or is nothing at all.
    assert both.voicemail_tool_line.startswith("- `voicemail_detection`")
    assert both.voicemail_tool_line.endswith(".\n")
    assert one.voicemail_tool_line == ""
    for words in (both, one):
        rendered = "\n".join(
            (words.voicemail_handling, words.voicemail_tool_line, words.voicemail_example)
        )
        assert "{" not in rendered and "}" not in rendered
