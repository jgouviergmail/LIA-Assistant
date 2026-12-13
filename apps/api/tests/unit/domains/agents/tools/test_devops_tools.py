"""The two operations tools: one reads with no confirmation, one acts only once confirmed (ADR-408).

``claude_server_inspect_tool`` starts a run in which NOTHING is approved: the
host lets reads through and refuses the rest, which comes back as commands the
administrator may approve. ``claude_server_act_tool`` never runs anything: it
builds the confirmation that shows the exact commands, and the executor runs
them — and only them — once the administrator said yes.

The run service and the host are stand-ins here (each is proven on its own):
what is pinned is what the tools ask of them, and what they tell the model and
the person whatever comes back.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.core.constants import (
    DEVOPS_ACT_COMMANDS_MAX,
    DEVOPS_COMMAND_MAX_CHARS,
    DEVOPS_TASK_MAX_CHARS,
)
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.nodes.react_drafts import extract_drafts
from src.domains.agents.orchestration.step_results import drafts_of
from src.domains.agents.tools import devops_tools
from src.domains.agents.tools.devops_tools import (
    DevOpsExecutionError,
    claude_server_act_tool,
    claude_server_inspect_tool,
    execute_devops_task_draft,
)
from src.domains.devops.models import DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.service import RunNotStarted, RunOutcome
from src.domains.devops.verdict import CommandOutcome, DeniedCommand
from src.infrastructure.devops.gate import GateRefusal, GateUnreachable
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

_SERVERS = json.dumps(
    [
        {"name": "prod", "transport": "local", "command": ["gate"]},
        {"name": "staging", "transport": "local", "command": ["gate"]},
    ]
)
_RUN = UUID("0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01")
_SESSION = UUID("6f0f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01")


def _outcome(**changes: Any) -> RunOutcome:
    fields: dict[str, Any] = {
        "run_id": _RUN,
        "settled": True,
        "status": DevOpsRunStatus.SUCCEEDED,
        "report": "All 21 containers are running.",
        "commands": (CommandOutcome(command="docker ps -a", description="List", outcome="ran"),),
        "session_id": _SESSION,
    }
    fields.update(changes)
    return RunOutcome(**fields)


class _Service:
    """A stand-in run service: what it was asked, and what it answers."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.asks: list[Any] = []
        self.progress: Any = None

    async def run(self, ask: Any, on_progress: Any = None) -> RunOutcome:
        self.asks.append(ask)
        self.progress = on_progress
        if isinstance(self.answer, Exception):
            raise self.answer
        if on_progress is not None:
            on_progress({"t": "command", "command": "docker ps -a"})
            on_progress({"t": "command", "command": "df -h"})
        return self.answer  # type: ignore[no-any-return]


class _Gate:
    """A stand-in gate answering ``check``."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.asked: list[dict[str, Any]] = []

    async def ask(self, *words: str, body: Any = None) -> dict[str, Any]:
        self.asked.append({"words": words, "body": body})
        if isinstance(self.answer, Exception):
            raise self.answer
        return dict(self.answer)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """An administrator, two declared hosts, a run service and a gate to script."""
    state = SimpleNamespace(
        service=_Service(_outcome()),
        gate=_Gate({"t": "checked", "commands": [{"hard": None}], "extra_allow_valid": True}),
        queue=MagicMock(),
        admin=True,
    )
    settings = SimpleNamespace(
        devops_servers=_SERVERS,
        devops_claude_tool_timeout_seconds=120.0,
        devops_command_timeout=300,
        devops_rate_limit_calls=5,
        devops_rate_limit_window=600,
        default_language="en",
    )
    monkeypatch.setattr(devops_tools, "get_settings", lambda: settings)
    monkeypatch.setattr("src.domains.devops.servers.get_settings", lambda: settings)
    monkeypatch.setattr(
        devops_tools, "user_is_superuser", AsyncMock(side_effect=lambda _: state.admin)
    )
    monkeypatch.setattr(devops_tools, "get_user_language_safe", AsyncMock(return_value="fr"))
    monkeypatch.setattr(devops_tools, "DevOpsRunService", lambda: state.service)
    monkeypatch.setattr(devops_tools, "gate_of", lambda server: state.gate)
    monkeypatch.setattr(devops_tools, "get_current_side_channel_queue", lambda: state.queue)
    state.runtime = make_tool_runtime(
        user_id=uuid4(), thread_id=str(uuid4()), side_channel_queue=state.queue, store=MagicMock()
    )
    yield state


async def _inspect(world: SimpleNamespace, **arguments: Any) -> Any:
    arguments.setdefault("task", "Are all containers healthy?")
    return await claude_server_inspect_tool.coroutine(runtime=world.runtime, **arguments)  # type: ignore[misc]


async def _act(world: SimpleNamespace, **arguments: Any) -> Any:
    arguments.setdefault("commands", ["docker restart lia-web-prod"])
    arguments.setdefault("task", "The web container is stuck: restart it.")
    return await claude_server_act_tool.coroutine(runtime=world.runtime, **arguments)  # type: ignore[misc]


def _content(result: Any) -> dict[str, Any]:
    """The content of the draft a tool result carries."""
    (item,) = result.registry_updates.values()
    return dict(item.payload["content"])


def _draft_content(**changes: Any) -> dict[str, Any]:
    content: dict[str, Any] = {
        "server": "prod",
        "task": "The web container is stuck: restart it.",
        "commands": ["docker restart lia-web-prod"],
        "resume_session": str(_SESSION),
        "user_language": "en",
    }
    content.update(changes)
    return content


class TestInspecting:
    async def test_a_read_run_starts_at_once_with_nothing_approved(
        self, world: SimpleNamespace
    ) -> None:
        """Owner decision 2026-12-08: an inspection asks no confirmation."""
        result = await _inspect(world)

        (ask,) = world.service.asks
        assert ask.kind is DevOpsRunKind.INSPECT and ask.approved == ()
        assert ask.server.name == "prod" and ask.session_id is None
        assert ask.task == "Are all containers healthy?"
        assert "Are all containers healthy?" in ask.prompt and "French" in ask.prompt
        assert 0 < ask.wait_seconds < 120, "it answers before its step is cut"
        assert result.success is True
        assert "requires_confirmation" not in result.metadata

    async def test_what_the_host_found_reaches_the_answer_through_the_data(
        self, world: SimpleNamespace
    ) -> None:
        result = await _inspect(world)

        data = result.structured_data
        assert data["status"] == "succeeded" and data["server"] == "prod"
        assert data["report"] == "All 21 containers are running."
        assert data["report_window"]["complete"] is True
        assert data["commands_run"] == [{"command": "docker ps -a", "outcome": "ran"}]
        assert data["commands_total"] == 1
        assert data["session_id"] == str(_SESSION) and data["run_id"] == str(_RUN)
        assert data["needs_approval"] == [] and data["refused_for_good"] == []
        assert data["to_propose_again"] == []

    async def test_a_long_list_of_commands_is_cut_and_the_cut_is_stated(
        self, world: SimpleNamespace
    ) -> None:
        """The exact count travels beside the commands shown (ADR-185)."""
        commands = tuple(
            CommandOutcome(command=f"docker logs c{index} --tail 5", outcome="ran")
            for index in range(120)
        )
        world.service.answer = _outcome(commands=commands)

        data = (await _inspect(world)).structured_data

        assert data["commands_total"] == 120 and 0 < len(data["commands_run"]) < 120

    async def test_a_command_to_write_again_is_told_apart_from_one_refused_for_good(
        self, world: SimpleNamespace
    ) -> None:
        """Two lines typed as one command cannot be approved as typed; one per line, they can.
        Filed « refused for good », the person's request would be dropped."""
        world.service.answer = _outcome(
            denied=(
                DeniedCommand(
                    command="docker restart a\ndocker restart b",
                    approvable=False,
                    rule="not-one-line",
                    why="An approval is one line of visible characters.",
                ),
                DeniedCommand(
                    command="docker volume rm lia_data",
                    approvable=False,
                    rule="data-volume-destroy",
                    why="Removing Docker volumes destroys the instance's data.",
                ),
            )
        )

        result = await _inspect(world)

        data = result.structured_data
        assert [entry["rule"] for entry in data["to_propose_again"]] == ["not-one-line"]
        assert [entry["rule"] for entry in data["refused_for_good"]] == ["data-volume-destroy"]
        assert "to_propose_again" in result.message and "claude_server_act_tool" in result.message

    async def test_commands_to_approve_come_back_on_their_card_in_either_engine(
        self, world: SimpleNamespace
    ) -> None:
        """R65 (2026-12-09): the pipeline cannot chain the act tool after a step, and the
        loop's model need not obey « propose them »: the inspection returns the card itself,
        read by the one draft reader both engines share. Measured 2026-12-08 23:37: the
        approval was asked in words, and the « yes » started another inspection."""
        world.service.answer = _outcome(
            denied=(
                DeniedCommand(
                    command="docker restart lia-web-prod",
                    description="Restart the web container",
                    approvable=True,
                ),
                DeniedCommand(
                    command="docker volume rm lia_data",
                    approvable=False,
                    rule="data-volume-destroy",
                    why="Removing Docker volumes destroys the instance's data.",
                ),
            )
        )

        result = await _inspect(world)

        assert result.metadata["requires_confirmation"] is True
        assert result.metadata["draft_type"] == DraftType.DEVOPS_TASK.value
        assert _content(result) == _draft_content(
            task="Are all containers healthy?", user_language="fr"
        )
        (pipeline,) = drafts_of(result, devops_tools.INSPECT_TOOL_NAME, "step_1")
        (loop,) = extract_drafts(result, devops_tools.INSPECT_TOOL_NAME)
        assert pipeline["draft_content"]["commands"] == ["docker restart lia-web-prod"]
        assert loop["draft_id"] == pipeline["draft_id"]
        # What the host found still reaches the answer, the refusal for good with it.
        assert result.structured_data["report"] == "All 21 containers are running."
        assert result.structured_data["needs_approval"] == [
            {"command": "docker restart lia-web-prod", "description": "Restart the web container"}
        ]
        assert result.structured_data["refused_for_good"] == [
            {
                "command": "docker volume rm lia_data",
                "rule": "data-volume-destroy",
                "why": "Removing Docker volumes destroys the instance's data.",
            }
        ]
        assert "claude_server_act_tool" not in result.message

    async def test_a_command_the_run_attempted_twice_is_on_its_card_once(
        self, world: SimpleNamespace
    ) -> None:
        """The card holds the commands as the act tool would take them: once each."""
        world.service.answer = _outcome(
            denied=(
                DeniedCommand(command="docker restart lia-web-prod", approvable=True),
                DeniedCommand(command="docker restart lia-web-prod", approvable=True),
            )
        )

        result = await _inspect(world)

        assert _content(result)["commands"] == ["docker restart lia-web-prod"]

    async def test_more_commands_than_one_card_holds_are_left_to_the_act_tool(
        self, world: SimpleNamespace
    ) -> None:
        commands = tuple(
            DeniedCommand(command=f"docker restart lia-c{index}", approvable=True)
            for index in range(DEVOPS_ACT_COMMANDS_MAX + 1)
        )
        world.service.answer = _outcome(denied=commands)

        result = await _inspect(world)

        assert "requires_confirmation" not in result.metadata
        assert len(result.structured_data["needs_approval"]) == DEVOPS_ACT_COMMANDS_MAX + 1
        assert "claude_server_act_tool" in result.message

    async def test_each_command_the_cli_starts_is_one_live_step(
        self, world: SimpleNamespace
    ) -> None:
        """Counts, never words: the step carries no command."""
        await _inspect(world)

        chunks = [call.args[0] for call in world.queue.put_nowait.call_args_list]
        keys = [chunk.metadata["step_key"] for chunk in chunks]
        assert len(chunks) == 2 and len(set(keys)) == 2
        assert all(chunk.type == "execution_step" and chunk.content == "" for chunk in chunks)
        assert "docker ps" not in repr([chunk.metadata for chunk in chunks])

    async def test_a_long_report_is_read_through_a_stated_window(
        self, world: SimpleNamespace
    ) -> None:
        world.service.answer = _outcome(report="line of the report\n" * 40_000)

        result = await _inspect(world)

        window = result.structured_data["report_window"]
        assert window["complete"] is False and window["end"] < window["total_chars"]
        assert len(result.structured_data["report"]) == window["end"]

    async def test_an_earlier_session_is_resumed_and_another_host_is_named(
        self, world: SimpleNamespace
    ) -> None:
        await _inspect(world, server="staging", resume_session=str(_SESSION))

        (ask,) = world.service.asks
        assert ask.server.name == "staging" and ask.session_id == _SESSION

    async def test_a_run_still_going_says_its_answer_will_come_and_is_no_failure(
        self, world: SimpleNamespace
    ) -> None:
        world.service.answer = RunOutcome(run_id=_RUN, settled=False)

        result = await _inspect(world)

        assert result.success is True and result.structured_data["status"] == "pending"
        assert "do not start it again" in result.message.lower()

    @pytest.mark.parametrize(
        ("code", "tool_code"),
        [
            ("auth", "CONFIGURATION_ERROR"),
            ("rate_limited", "RATE_LIMIT_EXCEEDED"),
            ("timeout", "TIMEOUT"),
            ("busy", "CONFLICT"),
            ("host_unreachable", "EXTERNAL_API_ERROR"),
            ("a_code_nobody_listed", "EXTERNAL_API_ERROR"),
        ],
    )
    async def test_a_failed_run_is_returned_as_a_failure_with_its_code(
        self, world: SimpleNamespace, code: str, tool_code: str
    ) -> None:
        """A tool fails by RETURNING: the code travels, never a traceback (ADR-303)."""
        world.service.answer = _outcome(status=DevOpsRunStatus.FAILED, error_code=code, report="")

        result = await _inspect(world)

        assert result.success is False and result.error_code == tool_code
        assert code in result.message and result.metadata["devops_error_code"] == code

    async def test_no_credential_is_a_configuration_failure(self, world: SimpleNamespace) -> None:
        world.service.answer = RunNotStarted("no_credential")

        result = await _inspect(world)

        assert result.success is False and result.error_code == "CONFIGURATION_ERROR"


class TestWhoMayAskAndOfWhichHost:
    @pytest.mark.parametrize("tool", [_inspect, _act])
    async def test_an_ordinary_account_reaches_no_host(
        self, world: SimpleNamespace, tool: Any
    ) -> None:
        world.admin = False

        result = await tool(world)

        assert result.success is False and result.error_code == "FORBIDDEN"
        assert world.service.asks == [] and world.gate.asked == []

    @pytest.mark.parametrize("tool", [_inspect, _act])
    async def test_a_host_nobody_declared_is_refused_with_the_declared_ones(
        self, world: SimpleNamespace, tool: Any
    ) -> None:
        result = await tool(world, server="elsewhere")

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert result.metadata["devops_error_code"] == "unknown_server"
        assert "prod" in result.message and "staging" in result.message
        assert world.service.asks == []

    @pytest.mark.parametrize("tool", [_inspect, _act])
    async def test_with_no_host_declared_it_is_a_configuration_failure(
        self, world: SimpleNamespace, tool: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        nothing = SimpleNamespace(devops_servers="[]")
        monkeypatch.setattr("src.domains.devops.servers.get_settings", lambda: nothing)

        result = await tool(world)

        assert result.success is False and result.error_code == "CONFIGURATION_ERROR"
        assert result.metadata["devops_error_code"] == "no_server"
        assert world.service.asks == [] and world.gate.asked == []

    @pytest.mark.parametrize("tool", [_inspect, _act])
    async def test_a_declaration_set_aside_is_a_configuration_failure(
        self, world: SimpleNamespace, tool: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        broken = SimpleNamespace(devops_servers='[{"name": "prod", "ssh_key_path": "/keys/id"}]')
        monkeypatch.setattr("src.domains.devops.servers.get_settings", lambda: broken)

        result = await tool(world)

        assert result.success is False and result.error_code == "CONFIGURATION_ERROR"
        assert "/keys/id" not in result.message, "a defect names fields, never values"

    @pytest.mark.parametrize("tool", [_inspect, _act])
    async def test_a_session_that_is_no_session_id_is_refused_not_replaced(
        self, world: SimpleNamespace, tool: Any
    ) -> None:
        result = await tool(world, resume_session="the last one")

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert world.service.asks == []


class TestProposingAnAction:
    async def test_it_builds_the_confirmation_and_runs_nothing(
        self, world: SimpleNamespace
    ) -> None:
        result = await _act(world, resume_session=str(_SESSION))

        assert world.service.asks == [], "nothing runs before the person said yes"
        assert result.metadata["requires_confirmation"] is True
        assert result.metadata["draft_type"] == DraftType.DEVOPS_TASK.value
        content = _content(result)
        assert content["server"] == "prod"
        assert content["commands"] == ["docker restart lia-web-prod"]
        assert content["task"] == "The web container is stuck: restart it."
        assert content["resume_session"] == str(_SESSION) and content["user_language"] == "fr"

    async def test_the_host_judges_the_commands_before_the_person_is_asked(
        self, world: SimpleNamespace
    ) -> None:
        await _act(world, commands=["docker restart lia-web-prod", "docker restart lia-api-prod"])

        (asked,) = world.gate.asked
        assert asked["words"] == ("check",)
        assert asked["body"]["commands"] == [
            "docker restart lia-web-prod",
            "docker restart lia-api-prod",
        ]

    async def test_a_command_the_host_refuses_for_good_is_never_shown_for_approval(
        self, world: SimpleNamespace
    ) -> None:
        world.gate.answer = {
            "t": "checked",
            "commands": [
                {"hard": None},
                {
                    "hard": {
                        "id": "data-volume-destroy",
                        "why": "Removing Docker volumes destroys the instance's data.",
                    }
                },
            ],
        }

        result = await _act(world, commands=["docker restart lia-web-prod", "docker volume rm x"])

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert "data-volume-destroy" in result.message and "command 2" in result.message.lower()
        assert "requires_confirmation" not in result.metadata

    @pytest.mark.parametrize(
        "commands",
        [
            [],
            [""],
            ["  "],
            ["x" * (DEVOPS_COMMAND_MAX_CHARS + 1)],
            ["true"] * 0 + [f"echo {index}" for index in range(DEVOPS_ACT_COMMANDS_MAX + 1)],
        ],
    )
    async def test_commands_out_of_their_bounds_are_refused(
        self, world: SimpleNamespace, commands: list[str]
    ) -> None:
        result = await _act(world, commands=commands)

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert world.gate.asked == []

    @pytest.mark.parametrize(
        "command",
        [
            "docker restart lia-web-prod\ndocker stop lia-api-prod",
            "docker restart\tlia-web-prod",
            "docker restart lia-web-prod​",
            "docker restart lia-web-prod ‮dorp-ipa-ail",
        ],
        ids=["line-break", "tab", "zero-width", "bidi-override"],
    )
    async def test_a_command_the_card_could_not_show_whole_is_refused(
        self, world: SimpleNamespace, command: str
    ) -> None:
        """What runs is the string the person reads: nothing in it may be invisible."""
        result = await _act(world, commands=["docker ps", command])

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert "one line" in result.message
        assert world.gate.asked == [] and "requires_confirmation" not in result.metadata

    @pytest.mark.parametrize("tool", [_inspect, _act])
    @pytest.mark.parametrize("task", ["", "   ", "x" * (DEVOPS_TASK_MAX_CHARS + 1)])
    async def test_a_task_that_says_nothing_or_too_much_is_refused(
        self, world: SimpleNamespace, tool: Any, task: str
    ) -> None:
        result = await tool(world, task=task)

        assert result.success is False and result.error_code == "INVALID_INPUT"
        assert world.service.asks == [] and world.gate.asked == []

    async def test_commands_given_as_json_text_are_read_and_repeats_dropped(
        self, world: SimpleNamespace
    ) -> None:
        world.gate.answer = {"t": "checked", "commands": [{"hard": None}, {"hard": None}]}

        result = await _act(
            world, commands='["docker stop a", " docker stop a ", "docker start a"]'
        )

        assert _content(result)["commands"] == ["docker stop a", "docker start a"]

    @pytest.mark.parametrize(
        "failure", [GateUnreachable("host_unreachable"), GateRefusal("protocol_mismatch")]
    )
    async def test_a_host_that_cannot_judge_them_asks_the_person_nothing(
        self, world: SimpleNamespace, failure: Exception
    ) -> None:
        world.gate.answer = failure

        result = await _act(world)

        assert result.success is False and "requires_confirmation" not in result.metadata


class TestCarryingOutAConfirmedAction:
    async def test_the_approved_commands_and_no_other_are_handed_to_the_run(
        self, world: SimpleNamespace
    ) -> None:
        user_id = uuid4()

        result = await execute_devops_task_draft(_draft_content(), user_id, object())

        (ask,) = world.service.asks
        assert ask.kind is DevOpsRunKind.ACT and ask.user_id == user_id
        assert ask.approved == ("docker restart lia-web-prod",)
        assert ask.session_id == _SESSION and ask.server.name == "prod"
        assert "1. docker restart lia-web-prod" in ask.prompt and "English" in ask.prompt
        assert ask.wait_seconds >= 300, "the person waits for as long as the run may take"
        assert result["success"] is True and result["server"] == "prod"
        assert result["session_id"] == str(_SESSION) and result["run_id"] == str(_RUN)

    async def test_what_came_back_is_the_answer_shown_under_the_card(
        self, world: SimpleNamespace
    ) -> None:
        world.service.answer = _outcome(
            report="Restarted; healthy again.",
            denied=(DeniedCommand(command="docker restart lia-api-prod", approvable=True),),
        )

        result = await execute_devops_task_draft(_draft_content(), uuid4(), object())

        assert "Restarted; healthy again." in result["output"]
        assert "```\ndocker restart lia-api-prod\n```" in result["output"]

    async def test_progress_reaches_the_person_while_it_runs(self, world: SimpleNamespace) -> None:
        await execute_devops_task_draft(_draft_content(), uuid4(), object())

        assert world.queue.put_nowait.call_count == 2

    async def test_a_run_that_outlives_the_wait_says_its_answer_will_come(
        self, world: SimpleNamespace
    ) -> None:
        """The action may have restarted LIA itself: this is an outcome, not a failure."""
        world.service.answer = RunOutcome(run_id=_RUN, settled=False)

        result = await execute_devops_task_draft(_draft_content(), uuid4(), object())

        assert result["success"] is True and result["pending"] is True
        assert "prod" in result["output"]

    async def test_a_failed_run_says_why_in_the_persons_language(
        self, world: SimpleNamespace
    ) -> None:
        world.service.answer = _outcome(status=DevOpsRunStatus.FAILED, error_code="rate_limited")

        with pytest.raises(DevOpsExecutionError) as failure:
            await execute_devops_task_draft(_draft_content(user_language="fr"), uuid4(), object())

        assert "limite d'utilisation" in str(failure.value)

    async def test_rights_lost_since_the_card_was_shown_stop_it(
        self, world: SimpleNamespace
    ) -> None:
        """The privilege must hold when the host is touched, not when the request was phrased."""
        world.admin = False

        with pytest.raises(DevOpsExecutionError):
            await execute_devops_task_draft(_draft_content(), uuid4(), object())

        assert world.service.asks == []

    @pytest.mark.parametrize(
        "changes",
        [
            {"commands": None},
            {"commands": []},
            {"commands": ["ok", 3]},
            {"commands": "docker ps"},
            {"commands": ["docker ps\ndocker stop lia-api-prod"]},
            {"commands": [f"echo {index}" for index in range(DEVOPS_ACT_COMMANDS_MAX + 1)]},
            {"server": "elsewhere"},
            {"resume_session": "not-a-session"},
        ],
    )
    async def test_a_confirmation_that_is_not_one_runs_nothing(
        self, world: SimpleNamespace, changes: dict[str, Any]
    ) -> None:
        """A card of an earlier shape, or one tampered with, is refused whole."""
        with pytest.raises(DevOpsExecutionError):
            await execute_devops_task_draft(_draft_content(**changes), uuid4(), object())

        assert world.service.asks == []

    async def test_no_credential_is_said_in_words(self, world: SimpleNamespace) -> None:
        world.service.answer = RunNotStarted("no_credential")

        with pytest.raises(DevOpsExecutionError) as failure:
            await execute_devops_task_draft(_draft_content(), uuid4(), object())

        assert "Administration" in str(failure.value)
