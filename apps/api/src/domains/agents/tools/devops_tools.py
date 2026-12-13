"""Operations tools: the Claude CLI on a host, to read or to act (ADR-408).

Two tools, two authorities — both an administrator's alone:

- ``claude_server_inspect_tool`` READS, with no confirmation (owner decision
  2026-12-08). Nothing is approved for its run, so on the host only commands a
  read rule allows run; whatever would change the system is refused there and
  comes back as a command the administrator may approve.
- ``claude_server_act_tool`` ACTS, and never runs anything itself: it builds
  the confirmation that shows the exact commands. ``execute_devops_task_draft``
  runs them once the administrator said yes — the host's hook allowing those
  exact strings and no other.

Neither tool talks to the CLI. A run is recorded, started, followed and closed
by ``domains.devops.service``; a run that outlives its follower is closed and
told afterwards by the recovery pass. What these tools own is what the model
and the person are told, whatever comes back: a failure is returned with its
code (ADR-303), a run still going says its answer will come.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import count
from typing import Annotated, Any
from uuid import UUID, uuid4

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.config import get_settings
from src.core.constants import (
    DEVOPS_ACT_COMMANDS_MAX,
    DEVOPS_ACT_WAIT_MARGIN_SECONDS,
    DEVOPS_AGENT_NAME,
    DEVOPS_COMMAND_MAX_CHARS,
    DEVOPS_GATE_PROTOCOL,
    DEVOPS_TASK_MAX_CHARS,
    DEVOPS_TOOL_RETURN_MARGIN_SECONDS,
)
from src.core.conversation_source import current_origin
from src.core.i18n import resolve_language
from src.core.i18n_devops import get_failure_reason, get_late_delivery_phrases
from src.core.i18n_drafts import get_draft_error_message
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.devops.outcome_text import what_came_back
from src.domains.agents.devops.prompts import act_prompt, inspect_prompt
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.tools.admin_gate import user_is_superuser
from src.domains.agents.tools.common import ToolErrorCode, safe_parse_json
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import (
    emit_side_channel_chunk,
    get_user_language_safe,
    validate_runtime_config,
)
from src.domains.agents.tools.text_window import read_window_budget, window_of
from src.domains.agents.tools.tool_registry import registered_tool
from src.domains.agents.utils.rate_limiting import rate_limit
from src.domains.devops.models import DevOpsRunKind, DevOpsRunStatus
from src.domains.devops.servers import (
    CODE_NO_SERVER,
    CODE_SERVERS_INVALID,
    CODE_UNKNOWN_SERVER,
    DevOpsServer,
    configured_servers,
)
from src.domains.devops.service import (
    DevOpsRunService,
    Progress,
    RunAsk,
    RunNotStarted,
    RunOutcome,
    gate_of,
)
from src.domains.devops.verdict import REWRITE_RULES
from src.infrastructure.devops.gate import GateError
from src.infrastructure.observability.decorators import track_tool_metrics
from src.infrastructure.observability.metrics_agents import (
    agent_tool_duration_seconds,
    agent_tool_invocations,
)

logger = structlog.get_logger(__name__)

__all__ = [
    "DevOpsExecutionError",
    "claude_server_act_tool",
    "claude_server_inspect_tool",
    "execute_devops_task_draft",
]

INSPECT_TOOL_NAME = "claude_server_inspect_tool"
ACT_TOOL_NAME = "claude_server_act_tool"

#: A failure of the operations chain, as the tool taxonomy files it. A code nobody
#: listed is the host's or the provider's: an external failure.
_TOOL_ERROR_OF: Mapping[str, ToolErrorCode] = {
    "auth": ToolErrorCode.CONFIGURATION_ERROR,
    "no_credential": ToolErrorCode.CONFIGURATION_ERROR,
    CODE_NO_SERVER: ToolErrorCode.CONFIGURATION_ERROR,
    CODE_SERVERS_INVALID: ToolErrorCode.CONFIGURATION_ERROR,
    CODE_UNKNOWN_SERVER: ToolErrorCode.INVALID_INPUT,
    "cli_missing": ToolErrorCode.CONFIGURATION_ERROR,
    "gate_configuration": ToolErrorCode.CONFIGURATION_ERROR,
    "host_key": ToolErrorCode.CONFIGURATION_ERROR,
    "host_auth": ToolErrorCode.CONFIGURATION_ERROR,
    "protocol_mismatch": ToolErrorCode.CONFIGURATION_ERROR,
    "selftest_required": ToolErrorCode.DEPENDENCY_ERROR,
    "selftest_failed": ToolErrorCode.DEPENDENCY_ERROR,
    "rate_limited": ToolErrorCode.RATE_LIMIT_EXCEEDED,
    "timeout": ToolErrorCode.TIMEOUT,
    "gate_timeout": ToolErrorCode.TIMEOUT,
    "busy": ToolErrorCode.CONFLICT,
    "unknown_run": ToolErrorCode.NOT_FOUND,
}

#: How many commands of a run the model is given back; the report tells the rest.
_COMMANDS_SHOWN_MAX = 50


class DevOpsExecutionError(Exception):
    """Raised by the draft executor to surface a localized, non-crashing failure.

    The draft-executor framework catches this and renders ``str(self)`` as the
    user-facing message, so the text MUST already be localized — no traceback
    and no raw CLI output reach the user.
    """


@dataclass(frozen=True, slots=True)
class _Ready:
    """An administrator's call: what is asked, of which host, in which session."""

    user_id: UUID
    task: str
    server: DevOpsServer
    language: str
    session_id: UUID | None


def get_current_side_channel_queue() -> Any | None:
    """The live queue of the turn a confirmed draft runs in.

    A seam of this module: the draft executor imports the tool registry, which
    imports this module — a module-level import would close that cycle.
    """
    from src.domains.agents.services.draft_executor import (
        get_current_side_channel_queue as current,
    )

    return current()


def _failure(code: str, *, detail: str = "") -> UnifiedToolOutput:
    """A failure of the operations chain, returned with its code and what it means."""
    reason = get_failure_reason(code, "en")
    return UnifiedToolOutput.failure(
        message=f"Operations task failed ({code}): {reason}{detail}",
        error_code=_TOOL_ERROR_OF.get(code, ToolErrorCode.EXTERNAL_API_ERROR).value,
        metadata={"devops_error_code": code},
    )


def _server(name: str) -> DevOpsServer | UnifiedToolOutput:
    """The declared host a call names; the first one for no name."""
    registry = configured_servers()
    if registry.defect is not None:
        fields = ", ".join(registry.fields) or "the whole value"
        return _failure(CODE_SERVERS_INVALID, detail=f" Defect: {registry.defect} ({fields}).")
    if not registry.servers:
        return _failure(CODE_NO_SERVER)
    server = registry.named(name)
    if server is None:
        declared = ", ".join(server.name for server in registry.servers)
        return _failure(CODE_UNKNOWN_SERVER, detail=f" Declared servers: {declared}.")
    return server


def _session(resume_session: str) -> UUID | None | UnifiedToolOutput:
    """The CLI session to resume. A value that is no session id is refused, never replaced."""
    if not resume_session.strip():
        return None
    try:
        return UUID(resume_session.strip())
    except ValueError:
        return UnifiedToolOutput.failure(
            message=(
                "`resume_session` must be the `session_id` a previous operations result "
                "gave (a UUID). Leave it empty to start a new session."
            ),
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )


def _task(task: object) -> str | UnifiedToolOutput:
    """What is asked, in plain words: said, and within the bound the manifest states."""
    said = task.strip() if isinstance(task, str) else ""
    if not 1 <= len(said) <= DEVOPS_TASK_MAX_CHARS:
        return UnifiedToolOutput.failure(
            message=(
                "`task` must say what is wanted, in plain words and in at most "
                f"{DEVOPS_TASK_MAX_CHARS} characters."
            ),
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )
    return said


async def _ready(
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    tool_name: str,
    task: object,
    server_name: str,
    resume_session: str,
) -> _Ready | UnifiedToolOutput:
    """Check who asks what, of which host and in which session, before anything else happens."""
    validated = validate_runtime_config(runtime, tool_name)
    if isinstance(validated, UnifiedToolOutput):
        return validated
    if not await user_is_superuser(str(validated.user_id)):
        return UnifiedToolOutput.failure(
            message="This feature is restricted to administrators.",
            error_code=ToolErrorCode.FORBIDDEN.value,
        )
    said = _task(task)
    if isinstance(said, UnifiedToolOutput):
        return said
    server = _server(server_name)
    if isinstance(server, UnifiedToolOutput):
        return server
    session_id = _session(resume_session)
    if isinstance(session_id, UnifiedToolOutput):
        return session_id
    language = await get_user_language_safe(runtime)
    return _Ready(UUID(str(validated.user_id)), said, server, language, session_id)


def _progress(emit: Callable[[Any], None], tool_name: str) -> Progress:
    """One live step per command the CLI starts: counts, never words (the trace is kept)."""
    numbers, key = count(1), uuid4().hex[:12]

    def tell(event: Mapping[str, Any]) -> None:
        # Imported here: the streaming module imports the tool package this
        # module belongs to.
        from src.domains.agents.services.streaming.tool_step_outcomes import tool_step

        emit(tool_step(tool_name, status="started", step_key=f"{key}:{next(numbers)}"))

    return tell


def _still_running(outcome: RunOutcome, server: DevOpsServer) -> UnifiedToolOutput:
    """A run that outlived this call: no failure, and its answer will come."""
    return UnifiedToolOutput.data_success(
        message=(
            "The task is still running on the host. Its result will be posted in this "
            "discussion when it ends: tell the person so, and do not start it again."
        ),
        structured_data={"run_id": str(outcome.run_id), "server": server.name, "status": "pending"},
    )


def _refusals(outcome: RunOutcome) -> dict[str, list[dict[str, Any]]]:
    """The refused commands, by what can be done about each.

    Returns:
        ``needs_approval`` (the administrator's approval of the exact text runs
        it), ``to_propose_again`` (no approval could carry it as typed — several
        lines, too long: the same commands, one per entry, can be proposed) and
        ``refused_for_good`` (a rule of the host that nothing lifts).
    """
    refused = [
        {"command": entry.command, "rule": entry.rule, "why": entry.why}
        for entry in outcome.denied
        if not entry.approvable
    ]
    return {
        "needs_approval": [
            {"command": entry.command, "description": entry.description}
            for entry in outcome.denied
            if entry.approvable
        ],
        "to_propose_again": [entry for entry in refused if entry["rule"] in REWRITE_RULES],
        "refused_for_good": [entry for entry in refused if entry["rule"] not in REWRITE_RULES],
    }


def _header(
    outcome: RunOutcome, server: DevOpsServer, waiting: int, again: int, *, carded: bool
) -> str:
    """The tool message: a header, and what the model is to do with what was refused."""
    header = f"Inspection of '{server.name}' done: {len(outcome.commands)} command(s) attempted."
    if waiting and carded:
        header += (
            f" {waiting} command(s) were refused and wait for the administrator's approval: "
            "their card is shown to the administrator with this result. Do not propose them "
            "again; say what each one would do."
        )
    elif waiting:
        header += (
            f" {waiting} command(s) were refused and wait for the administrator's approval: "
            f"propose them with {ACT_TOOL_NAME}, exactly as given in `needs_approval`, at most "
            f"{DEVOPS_ACT_COMMANDS_MAX} per proposal."
        )
    if again:
        header += (
            f" {again} command(s) in `to_propose_again` cannot be approved as typed: "
            f"propose them with {ACT_TOOL_NAME} as single-line commands, one action each."
        )
    return header


def _card(outcome: RunOutcome, ready: _Ready, commands: list[str]) -> UnifiedToolOutput:
    """The card of the commands an inspection's run asked the administrator to approve (R65).

    The same card the act tool builds, its commands exactly as the host refused them (as
    ``_commands`` validated them), the inspection's session to resume: confirmed, the run
    goes on where it stopped.
    """
    # Imported here, as in the act tool: `drafts.service` imports this package.
    from src.domains.agents.drafts.service import DraftService

    return DraftService().create_draft(
        draft_type=DraftType.DEVOPS_TASK,
        content={
            "server": ready.server.name,
            "task": ready.task,
            "commands": commands,
            "resume_session": str(outcome.session_id) if outcome.session_id else "",
            "user_language": ready.language,
        },
        source_tool=INSPECT_TOOL_NAME,
        user_language=ready.language,
    )


def _inspection(outcome: RunOutcome, ready: _Ready) -> UnifiedToolOutput:
    """What an inspection found, as the answer's model reads it: facts in the data block.

    Commands the run asked the administrator to approve come back on their card, in
    either engine (R65): the one draft reader both share sees it on this result, where
    the pipeline could not chain the act tool after the step. More than one card holds
    — or a command no card could show whole — is left to the act tool.
    """
    server = ready.server
    if not outcome.settled:
        return _still_running(outcome, server)
    if outcome.status is not DevOpsRunStatus.SUCCEEDED:
        return _failure(outcome.error_code or "cli_error")
    window = window_of(outcome.report, 0, read_window_budget())
    refusals = _refusals(outcome)
    waiting = refusals["needs_approval"]
    proposed = _commands([entry["command"] for entry in waiting]) if waiting else None
    message = _header(
        outcome,
        server,
        len(waiting),
        len(refusals["to_propose_again"]),
        carded=isinstance(proposed, list),
    )
    data: dict[str, Any] = {
        "run_id": str(outcome.run_id),
        "server": server.name,
        "status": "succeeded",
        "session_id": str(outcome.session_id) if outcome.session_id else None,
        "report": window.content,
        "report_window": {
            "offset": window.offset,
            "end": window.end,
            "total_chars": window.total_chars,
            "complete": window.next_offset is None,
        },
        # The exact count beside what is shown: a cut is stated (ADR-185).
        "commands_total": len(outcome.commands),
        "commands_run": [
            {"command": entry.command, "outcome": entry.outcome}
            for entry in outcome.commands[:_COMMANDS_SHOWN_MAX]
        ],
        **refusals,
    }
    if not isinstance(proposed, list):
        return UnifiedToolOutput.data_success(message=message, structured_data=data)
    card = _card(outcome, ready, proposed)
    return UnifiedToolOutput.data_success(
        message=f"{message}\n\n{card.message}",
        structured_data={**data, **card.structured_data},
        registry_updates=card.registry_updates,
        metadata=card.metadata,
    )


@registered_tool
@track_tool_metrics(
    tool_name="claude_server_inspect",
    agent_name=DEVOPS_AGENT_NAME,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: get_settings().devops_rate_limit_calls,
    window_seconds=lambda: get_settings().devops_rate_limit_window,
    scope="user",
)
async def claude_server_inspect_tool(
    task: Annotated[
        str,
        "What to find out on the host, in plain words and as precisely as known "
        f"(at most {DEVOPS_TASK_MAX_CHARS} characters)",
    ],
    server: Annotated[str, "Declared server name. Empty for the default server."] = "",
    resume_session: Annotated[
        str, "`session_id` of a previous operations result, to continue that investigation"
    ] = "",
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Inspect a host through the Claude CLI: logs, containers, health, metrics. Reads only.

    Runs at once, with no confirmation: reads and credentials are free (R60). A command
    that would change the system is refused on the host and comes back on its card for
    the administrator's approval (R65); one that destroys never runs.

    Args:
        task: What to find out.
        server: The declared host; the default one when empty.
        resume_session: A previous session to continue.
        runtime: LangChain tool runtime (injected).

    Returns:
        The report and the commands in the data block; a failure with its code;
        or « still running » when the run outlives this call.
    """
    ready = await _ready(runtime, INSPECT_TOOL_NAME, task, server, resume_session)
    if isinstance(ready, UnifiedToolOutput):
        return ready
    settings = get_settings()
    wait = max(
        DEVOPS_TOOL_RETURN_MARGIN_SECONDS,
        settings.devops_claude_tool_timeout_seconds - DEVOPS_TOOL_RETURN_MARGIN_SECONDS,
    )
    ask = RunAsk(
        user_id=ready.user_id,
        origin=current_origin(),
        server=ready.server,
        kind=DevOpsRunKind.INSPECT,
        task=ready.task,
        prompt=inspect_prompt(ready.task, ready.language),
        wait_seconds=wait,
        session_id=ready.session_id,
    )
    try:
        outcome = await DevOpsRunService().run(
            ask,
            on_progress=_progress(
                lambda chunk: emit_side_channel_chunk(runtime, chunk), INSPECT_TOOL_NAME
            ),
        )
    except RunNotStarted as refusal:
        return _failure(refusal.code)
    return _inspection(outcome, ready)


def _commands(raw: object) -> list[str] | UnifiedToolOutput:
    """The commands of a proposal: each one a bounded line, once, in the order given."""
    given: object = raw
    if isinstance(raw, str):
        # A planner may hand a list as its JSON text.
        try:
            given = safe_parse_json(raw, context="commands")
        except ValueError:
            given = []
    if not isinstance(given, list) or not all(isinstance(item, str) for item in given):
        given = []
    commands = list(dict.fromkeys(item.strip() for item in given if item.strip()))
    if not 1 <= len(commands) <= DEVOPS_ACT_COMMANDS_MAX or any(
        len(command) > DEVOPS_COMMAND_MAX_CHARS for command in commands
    ):
        return UnifiedToolOutput.failure(
            message=(
                f"`commands` must hold 1 to {DEVOPS_ACT_COMMANDS_MAX} shell commands, each of "
                f"at most {DEVOPS_COMMAND_MAX_CHARS} characters."
            ),
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )
    # The host runs the strings the person approved: a line break, a tab or an
    # invisible character is one the card could not show (the kit refuses it too).
    unseen = [index for index, command in enumerate(commands, start=1) if not command.isprintable()]
    if unseen:
        return UnifiedToolOutput.failure(
            message=(
                "Each command must be one line of visible characters, with no line break, tab "
                f"or invisible character (command {', '.join(map(str, unseen))}). Give a script "
                "as its commands, one per entry."
            ),
            error_code=ToolErrorCode.INVALID_INPUT.value,
        )
    return commands


async def _refused_for_good(server: DevOpsServer, commands: list[str]) -> UnifiedToolOutput | None:
    """Ask the host which of the commands it would never run, before the person is asked."""
    try:
        answer = await gate_of(server).ask(
            "check", body={"protocol": DEVOPS_GATE_PROTOCOL, "commands": commands}
        )
    except GateError as failure:
        return _failure(failure.code)
    judged = answer.get("commands")
    if not isinstance(judged, list) or len(judged) != len(commands):
        return _failure("gate_protocol")
    refused = [
        f"command {index} ({entry['hard'].get('id')}: {entry['hard'].get('why')})"
        for index, entry in enumerate(judged, start=1)
        if isinstance(entry, dict) and isinstance(entry.get("hard"), dict)
    ]
    if not refused:
        return None
    return UnifiedToolOutput.failure(
        message=(
            "The host never runs: " + "; ".join(refused) + ". No approval lifts these rules: "
            "leave those commands out, and tell the person what cannot be done from here."
        ),
        error_code=ToolErrorCode.INVALID_INPUT.value,
    )


@registered_tool
@track_tool_metrics(
    tool_name="claude_server_act",
    agent_name=DEVOPS_AGENT_NAME,
    duration_metric=agent_tool_duration_seconds,
    counter_metric=agent_tool_invocations,
)
@rate_limit(
    max_calls=lambda: get_settings().devops_rate_limit_calls,
    window_seconds=lambda: get_settings().devops_rate_limit_window,
    scope="user",
)
async def claude_server_act_tool(
    commands: Annotated[
        list[str],
        f"The exact shell commands to run, in order (1 to {DEVOPS_ACT_COMMANDS_MAX}, each at "
        f"most {DEVOPS_COMMAND_MAX_CHARS} characters): one action per command, written plainly",
    ],
    task: Annotated[
        str,
        "What the administrator wants from these commands, in plain words "
        f"(at most {DEVOPS_TASK_MAX_CHARS} characters)",
    ],
    server: Annotated[str, "Declared server name. Empty for the default server."] = "",
    resume_session: Annotated[
        str, "`session_id` of the inspection these commands come from, to continue it"
    ] = "",
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Propose commands that change a host: restart, stop, start, clean, reboot.

    Runs nothing. It returns the confirmation that shows the administrator each
    exact command; they run — those strings and no other — once approved.

    Args:
        commands: The exact commands, in order.
        task: What the administrator wants from them.
        server: The declared host; the default one when empty.
        resume_session: The session these commands come from.
        runtime: LangChain tool runtime (injected).

    Returns:
        A DEVOPS_TASK draft awaiting confirmation, or a failure naming what the
        host would never run.
    """
    ready = await _ready(runtime, ACT_TOOL_NAME, task, server, resume_session)
    if isinstance(ready, UnifiedToolOutput):
        return ready
    exact = _commands(commands)
    if isinstance(exact, UnifiedToolOutput):
        return exact
    refused = await _refused_for_good(ready.server, exact)
    if refused is not None:
        return refused
    # Imported here, not at module level: `drafts.service` imports
    # `agents.tools.output`, which runs `agents/tools/__init__.py`, which
    # conditionally imports THIS module — a module-level import closes that
    # cycle and silently drops the whole operations tool family at boot.
    from src.domains.agents.drafts.service import DraftService

    logger.info(
        "devops_action_proposed",
        user_id=str(ready.user_id),
        server=ready.server.name,
        commands_count=len(exact),
        resumed=ready.session_id is not None,
    )
    return DraftService().create_draft(
        draft_type=DraftType.DEVOPS_TASK,
        content={
            "server": ready.server.name,
            "task": ready.task,
            "commands": exact,
            "resume_session": str(ready.session_id) if ready.session_id else "",
            "user_language": ready.language,
        },
        source_tool=ACT_TOOL_NAME,
        user_language=ready.language,
    )


@dataclass(frozen=True, slots=True)
class _Confirmed:
    """What a confirmed card asks: the host, the request, the exact commands, the session."""

    server: DevOpsServer
    task: str
    commands: list[str]
    session_id: UUID | None


def _confirmed(draft_content: dict[str, Any]) -> _Confirmed | None:
    """What a confirmed draft asks, or None when it is not a confirmation this version made."""
    registry = configured_servers()
    name = draft_content.get("server")
    server = registry.named(name) if isinstance(name, str) and name else None
    given = draft_content.get("commands")
    # The card held a list: held to the rules it was built under, by the same doors.
    commands = _commands(given) if isinstance(given, list) else None
    task = _task(draft_content.get("task"))
    session = _session(str(draft_content.get("resume_session") or ""))
    if (
        server is None
        or not isinstance(commands, list)
        or isinstance(task, UnifiedToolOutput)
        or isinstance(session, UnifiedToolOutput)
    ):
        return None
    return _Confirmed(server, task, commands, session)


async def execute_devops_task_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: object,
) -> dict[str, Any]:
    """Run a confirmed DEVOPS_TASK draft: the approved commands, on the host.

    Registered in ``draft_executor.ensure_executors_registered()``.

    The administrator check is repeated here on purpose: it ran when the draft
    was BUILT, an arbitrary delay separates that from the confirmation, and the
    privilege must hold when the host is touched, not when the request was
    phrased.

    Args:
        draft_content: The draft's content (server, task, commands, session).
        user_id: The person who confirmed — recorded with the run, and checked.
        deps: ToolDependencies — unused, the run service opens what it needs.

    Returns:
        The result the card shows: what came back under ``output``, the server,
        the CLI session and the run. ``pending`` when the run outlived the wait:
        its answer will be told in the discussion.

    Raises:
        DevOpsExecutionError: Rights lost, a confirmation of another shape, or a
            failed run — rendered as a localized message, never a traceback.
    """
    language = resolve_language(draft_content.get("user_language"))
    if not await user_is_superuser(str(user_id)):
        logger.warning("devops_action_privileges_lost", user_id=str(user_id))
        raise DevOpsExecutionError(get_draft_error_message(language))
    confirmed = _confirmed(draft_content)
    if confirmed is None:
        logger.warning("devops_action_not_a_confirmation", user_id=str(user_id))
        raise DevOpsExecutionError(get_draft_error_message(language))
    server = confirmed.server
    queue = get_current_side_channel_queue()
    ask = RunAsk(
        user_id=user_id,
        origin=current_origin(),
        server=server,
        kind=DevOpsRunKind.ACT,
        task=confirmed.task,
        prompt=act_prompt(confirmed.commands, confirmed.task, language),
        wait_seconds=get_settings().devops_command_timeout + DEVOPS_ACT_WAIT_MARGIN_SECONDS,
        approved=tuple(confirmed.commands),
        session_id=confirmed.session_id,
    )
    emit = queue.put_nowait if queue is not None else (lambda chunk: None)
    try:
        outcome = await DevOpsRunService().run(ask, on_progress=_progress(emit, ACT_TOOL_NAME))
    except RunNotStarted as refusal:
        raise DevOpsExecutionError(get_failure_reason(refusal.code, language)) from refusal
    if not outcome.settled:
        return {
            "success": True,
            "pending": True,
            "output": get_late_delivery_phrases(language)["pending"].format(server=server.name),
            "server": server.name,
            "run_id": str(outcome.run_id),
        }
    if outcome.status is not DevOpsRunStatus.SUCCEEDED:
        raise DevOpsExecutionError(get_failure_reason(outcome.error_code, language))
    returned = {
        "report": outcome.report,
        "denied": [entry.model_dump() for entry in outcome.denied],
    }
    return {
        "success": True,
        "output": what_came_back(returned, language),
        "server": server.name,
        "session_id": str(outcome.session_id) if outcome.session_id else None,
        "run_id": str(outcome.run_id),
        "duration_ms": outcome.duration_ms,
    }
