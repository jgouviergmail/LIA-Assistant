"""What LIA's API may ask of the kit: validated on the host, whatever the caller checked.

The kit is the last authority before the CLI: it trusts neither the shape nor
the bounds of what arrives, because the caller it defends against is a
compromised or mistaken API. A refused request names its field, never its
content.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from lia_ops import PROTOCOL
from lia_ops.policy import load_policy
from lia_ops.request import (
    LIMITS,
    Credential,
    RequestError,
    parse_request,
    parse_selftest_request,
)

pytestmark = pytest.mark.unit

_RUN = "0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_SESSION = "6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_TOKEN = "sk-ant-oat01-" + "B" * 40


@pytest.fixture(scope="module")
def policy():  # type: ignore[no-untyped-def]
    return load_policy()


def _body(**changes: Any) -> str:
    body: dict[str, Any] = {
        "protocol": PROTOCOL,
        "run_id": _RUN,
        "prompt": "Check that every container is healthy.",
        "model": "sonnet",
        "effort": "medium",
        "timeout_seconds": 300,
        "approved": [],
        "extra_allow": [],
        "session": {"id": _SESSION, "resume": False},
        "credential": {"kind": "oauth_token", "value": _TOKEN},
    }
    body.update(changes)
    return json.dumps({key: value for key, value in body.items() if value is not ...})


class TestAValidRequest:
    def test_it_is_read_whole(self, policy) -> None:  # type: ignore[no-untyped-def]
        request = parse_request(
            _body(
                approved=["  docker restart lia-web-prod "],
                extra_allow=["Bash(sensors *)"],
                session={"id": _SESSION, "resume": True},
            ),
            policy,
        )

        assert request.run_id == _RUN and request.kind == "task"
        assert request.prompt == "Check that every container is healthy."
        assert (request.model, request.effort, request.timeout_seconds) == ("sonnet", "medium", 300)
        assert request.approved == ("docker restart lia-web-prod",)
        assert request.extra_allow == ("Bash(sensors *)",)
        assert (request.session_id, request.resume) == (_SESSION, True)
        assert request.credential == Credential("oauth_token", _TOKEN)

    def test_no_effort_means_the_clis_own(self, policy) -> None:  # type: ignore[no-untyped-def]
        assert parse_request(_body(effort=None), policy).effort is None

    def test_a_credential_never_shows_in_a_representation(self, policy) -> None:  # type: ignore[no-untyped-def]
        """A request that reaches a log or a traceback must not carry the secret."""
        request = parse_request(_body(), policy)

        assert _TOKEN not in repr(request) and _TOKEN not in repr(request.credential)

    def test_each_credential_kind_names_the_variable_the_cli_reads(self) -> None:
        assert Credential("oauth_token", _TOKEN).env_name == "CLAUDE_CODE_OAUTH_TOKEN"
        assert Credential("api_key", _TOKEN).env_name == "ANTHROPIC_API_KEY"


class TestARefusedRequest:
    @pytest.mark.parametrize(
        ("changes", "field"),
        [
            ({"run_id": "../../etc"}, "run_id"),
            ({"run_id": 12}, "run_id"),
            ({"prompt": ""}, "prompt"),
            ({"prompt": "   "}, "prompt"),
            ({"prompt": "x" * (LIMITS["prompt_max_chars"] + 1)}, "prompt"),
            ({"prompt": ["a"]}, "prompt"),
            ({"model": "sonnet; rm -rf /"}, "model"),
            ({"model": "--dangerously-skip-permissions"}, "model"),
            ({"model": ""}, "model"),
            ({"effort": "extreme"}, "effort"),
            ({"timeout_seconds": LIMITS["timeout_min_seconds"] - 1}, "timeout_seconds"),
            ({"timeout_seconds": LIMITS["timeout_max_seconds"] + 1}, "timeout_seconds"),
            ({"timeout_seconds": "300"}, "timeout_seconds"),
            ({"timeout_seconds": True}, "timeout_seconds"),
            ({"approved": "docker ps"}, "approved"),
            ({"approved": ["ok", 3]}, "approved"),
            ({"approved": [""]}, "approved"),
            ({"approved": ["x" * (LIMITS["command_max_chars"] + 1)]}, "approved"),
            ({"approved": ["true"] * (LIMITS["approved_max"] + 1)}, "approved"),
            ({"extra_allow": ["Bash(*)"]}, "extra_allow"),
            ({"extra_allow": "Bash(sensors *)"}, "extra_allow"),
            ({"extra_allow": ["Bash(a)"] * (LIMITS["extra_allow_max"] + 1)}, "extra_allow"),
            ({"session": {"id": "not-a-uuid", "resume": False}}, "session"),
            ({"session": {"id": _SESSION, "resume": "yes"}}, "session"),
            ({"session": _SESSION}, "session"),
            ({"credential": {"kind": "password", "value": _TOKEN}}, "credential"),
            ({"credential": {"kind": "oauth_token", "value": ""}}, "credential"),
            ({"credential": {"kind": "oauth_token", "value": "a\nb" + "c" * 30}}, "credential"),
            ({"credential": {"kind": "oauth_token", "value": 'a"b\\' + "c" * 30}}, "credential"),
            ({"credential": {"kind": "oauth_token", "value": "short"}}, "credential"),
            ({"credential": _TOKEN}, "credential"),
        ],
    )
    def test_a_field_out_of_its_contract_is_named(
        self, policy, changes: dict[str, Any], field: str  # type: ignore[no-untyped-def]
    ) -> None:
        with pytest.raises(RequestError) as refusal:
            parse_request(_body(**changes), policy)

        assert refusal.value.code == "invalid_request"
        assert refusal.value.field == field
        assert _TOKEN not in str(refusal.value)

    @pytest.mark.parametrize(
        "missing", ["run_id", "prompt", "model", "timeout_seconds", "session", "credential"]
    )
    def test_a_missing_field_is_named(self, policy, missing: str) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(RequestError) as refusal:
            parse_request(_body(**{missing: ...}), policy)

        assert refusal.value.field == missing

    def test_an_approved_command_the_hard_list_refuses_stops_the_request(self, policy) -> None:  # type: ignore[no-untyped-def]
        """Approved by mistake: said before anything starts, not discovered mid-run."""
        with pytest.raises(RequestError) as refusal:
            parse_request(_body(approved=["docker ps", "docker volume rm lia_data"]), policy)

        assert refusal.value.field == "approved"
        assert "data-volume-destroy" in str(refusal.value)
        assert "lia_data" not in str(refusal.value), "a refusal names the rule, never the content"

    @pytest.mark.parametrize(
        "command",
        [
            "docker restart lia-web-prod\ndocker stop lia-api-prod",
            "echo ok\rdocker stop lia-api-prod",
            "docker restart\tlia-web-prod",
            "docker restart lia-web-prod​",
            "docker restart lia web-prod",
            "docker restart lia-web-prod ‮dorp-ipa-ail",
        ],
        ids=[
            "line-break",
            "carriage-return",
            "tab",
            "zero-width",
            "no-break-space",
            "bidi-override",
        ],
    )
    def test_an_approved_command_is_one_line_of_characters_a_person_can_see(
        self, policy, command: str  # type: ignore[no-untyped-def]
    ) -> None:
        """What runs is the string that was shown: nothing in it may be invisible."""
        with pytest.raises(RequestError) as refusal:
            parse_request(_body(approved=[command]), policy)

        assert refusal.value.code == "invalid_request"
        assert refusal.value.field == "approved"

    def test_an_approved_command_may_be_written_in_any_script(self, policy) -> None:  # type: ignore[no-untyped-def]
        """Visible is not ASCII: an accented or a Chinese name is a name."""
        command = "docker restart café-日志"

        assert parse_request(_body(approved=[command]), policy).approved == (command,)

    @pytest.mark.parametrize("text", ["", "not json", "[]", '"a string"'])
    def test_a_body_that_is_no_object_is_refused(self, policy, text: str) -> None:  # type: ignore[no-untyped-def]
        with pytest.raises(RequestError) as refusal:
            parse_request(text, policy)

        assert refusal.value.code == "invalid_request"

    @pytest.mark.parametrize("protocol", [PROTOCOL + 1, 0, "1", None])
    def test_another_protocol_is_refused_before_anything_is_read(
        self, policy, protocol: Any  # type: ignore[no-untyped-def]
    ) -> None:
        with pytest.raises(RequestError) as refusal:
            parse_request(_body(protocol=protocol, prompt=""), policy)

        assert refusal.value.code == "protocol_mismatch"


class TestASelfTestRequest:
    """The API chooses the model and brings the credential; the kit owns everything else."""

    def test_it_carries_only_what_the_api_decides(self) -> None:
        body = json.dumps(
            {
                "protocol": PROTOCOL,
                "run_id": _RUN,
                "model": "haiku",
                "credential": {"kind": "api_key", "value": _TOKEN},
            }
        )

        run_id, model, credential = parse_selftest_request(body)

        assert (run_id, model, credential) == (_RUN, "haiku", Credential("api_key", _TOKEN))

    def test_its_fields_are_held_to_the_same_contract(self) -> None:
        body = json.dumps(
            {
                "protocol": PROTOCOL,
                "run_id": _RUN,
                "model": "haiku --verbose",
                "credential": {"kind": "api_key", "value": _TOKEN},
            }
        )

        with pytest.raises(RequestError) as refusal:
            parse_selftest_request(body)

        assert refusal.value.field == "model"
