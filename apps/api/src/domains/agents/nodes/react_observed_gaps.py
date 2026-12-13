"""Started reads remain observable when a final answer omits their failures."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.domains.agents.analysis.query_intelligence_helpers import get_qi_attr
from src.domains.agents.analysis.requested_outcomes import (
    GoalRequirement,
    anchored_requirements,
    parse_requirements,
)
from src.domains.agents.models import MessagesState
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.services.outcome_evidence import (
    GoalCoverage,
    coverage_has_gap,
    requested_outcome_coverage,
)
from src.domains.agents.tools.common import ToolErrorCode

#: Whether a started read that FAILED with this code leaves its turn something a
#: recovery pass can do (ADR-336 amendment 2026-12-12). A code the turn cannot change
#: forces no pass: the same source refuses again, and another source is the model's own
#: call — it can still declare the gap. Measured in production over 7 days: 27 passes,
#: none resolved; 9 of the 18 the code forced followed a refusal of LIA's own limiter,
#: whose window outlasts the pass (0 of 23 refused reads recovered). Declared for every
#: code and checked at boot (``assert_failed_read_verdicts_completeness``).
FAILED_READ_LEAVES_A_CHANCE: Final[Mapping[ToolErrorCode, bool]] = MappingProxyType(
    {
        # The call corrected — ADR-310's first rung.
        ToolErrorCode.INVALID_INPUT: True,
        ToolErrorCode.MISSING_REQUIRED_PARAM: True,
        ToolErrorCode.INVALID_PARAM_VALUE: True,
        ToolErrorCode.CONSTRAINT_VIOLATION: True,
        ToolErrorCode.CONFLICT: True,
        ToolErrorCode.STALE_STATE: True,
        ToolErrorCode.TEMPLATE_RECURSION_LIMIT: True,
        ToolErrorCode.TEMPLATE_EVALUATION_FAILED: True,
        # A transient failure: the same call may succeed again.
        ToolErrorCode.EXTERNAL_API_ERROR: True,
        ToolErrorCode.TIMEOUT: True,
        ToolErrorCode.INTERNAL_ERROR: True,
        ToolErrorCode.DEPENDENCY_ERROR: True,
        ToolErrorCode.INVALID_RESPONSE_FORMAT: True,
        # A window that outlasts the pass.
        ToolErrorCode.RATE_LIMIT_EXCEEDED: False,
        # Access, configuration and switches do not change within a turn.
        ToolErrorCode.UNAUTHORIZED: False,
        ToolErrorCode.FORBIDDEN: False,
        ToolErrorCode.CAPABILITY_DISABLED: False,
        ToolErrorCode.CONNECTOR_NOT_ACTIVATED: False,
        ToolErrorCode.CONFIGURATION_ERROR: False,
        ToolErrorCode.NOT_IMPLEMENTED: False,
        # The source has no such item, or nothing: an empty read can answer a question.
        ToolErrorCode.NOT_FOUND: False,
        ToolErrorCode.EMPTY_RESULT: False,
        ToolErrorCode.TEMPLATE_EMPTY_RESULT: False,
        # Only the person can choose.
        ToolErrorCode.DISAMBIGUATION_REQUIRED: False,
    }
)


def assert_failed_read_verdicts_completeness() -> None:
    """Assert every ``ToolErrorCode`` member says whether a failed read leaves a chance.

    Called from the startup fail-fast validations and from a unit test (ADR-085
    pattern): a code added to the taxonomy without a verdict would force or skip
    recovery passes in silence.

    Raises:
        AssertionError: Naming each code without a verdict.
    """
    missing = sorted(
        code.value for code in ToolErrorCode if code not in FAILED_READ_LEAVES_A_CHANCE
    )
    if missing:
        raise AssertionError(
            f"FAILED_READ_LEAVES_A_CHANCE is missing {len(missing)} code(s): "
            f"{', '.join(missing)}. Every ToolErrorCode must say whether a failed read leaves "
            "its turn a chance -- see src/domains/agents/nodes/react_observed_gaps.py."
        )


def failure_leaves_a_chance(code: object) -> bool:
    """Whether a failed read with this code leaves its turn something to do.

    Args:
        code: The failure's stored code: a ``ToolErrorCode`` value, a third party's own
            code, or nothing (an observation kept before the code was).

    Returns:
        The declared verdict; True for a code the taxonomy does not hold, or none —
        the turn keeps the pass it always had.
    """
    if not isinstance(code, str):
        return True
    try:
        member = ToolErrorCode(code)
    except ValueError:
        return True
    return FAILED_READ_LEAVES_A_CHANCE[member]


def _standing_failures(
    observations: Mapping[str, Mapping[str, object]],
) -> list[tuple[str, Mapping[str, object]]]:
    """The failed reads nothing answered since, whose code leaves the turn a chance.

    The observations keep the order the reads happened in (``react_execution._book_read``
    re-books a read at the end): a read of the same tool that did not fail, made LATER by
    ANOTHER model message, answered the failure — the call corrected, ADR-310's first
    rung, written once the model saw the failure. A sibling of the same message was asked
    beside it and corrects nothing; a read whose message was not recorded answers nothing.
    """
    standing: list[tuple[str, Mapping[str, object]]] = []
    later: dict[object, set[object]] = {}  # tool -> messages of its later reads that answered
    for signature, observation in reversed(observations.items()):
        tool, message = observation.get("tool_name"), observation.get("message_id")
        if observation.get("outcome") != "failed":
            if message is not None:
                later.setdefault(tool, set()).add(message)
            continue
        answered = bool(later.get(tool, set()) - {message})
        if not answered and failure_leaves_a_chance(observation.get("error_code")):
            standing.append((signature, observation))
    return standing[::-1]


def requested_requirements(state: MessagesState) -> tuple[GoalRequirement, ...]:
    """Only literal, current-request anchors become obligations."""
    requirements = parse_requirements(get_qi_attr(state, "requested_outcomes", default=()))
    query: object = get_qi_attr(state, "original_query", default="")
    domains: object = get_qi_attr(state, "domains", default=[])
    if not isinstance(query, str) or not isinstance(domains, list):
        return ()
    return anchored_requirements(
        requirements,
        query,
        [domain for domain in domains if isinstance(domain, str)],
        trusted_checkpoint=True,
    )


def requested_coverage(state: MessagesState) -> tuple[GoalCoverage, ...]:
    return requested_outcome_coverage(
        requested_requirements(state),
        state.get("requested_outcome_evidence") or [],
        timezone=state.get("user_timezone") or DEFAULT_USER_DISPLAY_TIMEZONE,
    )


def requested_outcome_block(state: MessagesState) -> str | None:
    """A versioned directive exposes proven coverage on every model call."""
    coverage = requested_coverage(state)
    if not coverage:
        return None
    return load_prompt("requested_outcome_directive").format(
        coverage="\n".join(f"- {item.requirement.label}: {item.status}" for item in coverage)
    )


def requested_final_report(state: MessagesState) -> dict[str, object]:
    coverage = requested_coverage(state)
    if not coverage:
        return {}
    return {"requested_outcomes": [item.model_dump(mode="json") for item in coverage]}


def proven_final_content(state: MessagesState, content: object) -> str:
    """A known missing result uses the response's factual synthesis path."""
    coverage = requested_coverage(state)
    if any(coverage_has_gap(item) for item in coverage):
        return ""
    return content if isinstance(content, str) else ""


def unprepared_actions(state: MessagesState, acts: int) -> int:
    """How many requested acts no call of the turn touched, when it asked for more than it carried.

    « Create the event, then send its link »: the model prepares the event alone — the mail
    needs it — and the turn ends on its card (ReAct audit 2026-12-12, lot 6's first step).
    An act no call touched has no evidence at all (``missing``); counted only when the
    request names more acts than the turn's calls could carry, so an act the analyzer placed
    in another domain than its tool's is not read as left undone.

    Args:
        state: The graph state.
        acts: How many calls of the turn may act.

    Returns:
        The number of requested acts left unprepared; 0 when the turn carried enough acts.
    """
    actions = [item for item in requested_coverage(state) if item.requirement.kind == "action"]
    if len(actions) <= acts:
        return 0
    return sum(1 for item in actions if item.status == "missing")


def observed_gaps(state: MessagesState) -> tuple[str, ...]:
    """The gaps the code observed, which a final answer may have left unsaid.

    A requested goal left missing, failed, or partial when the request demanded
    completeness (``requested_coverage``); and a started read that FAILED, while
    its code leaves the turn a chance (``FAILED_READ_LEAVES_A_CHANCE``) and no read of
    the same tool, made by a later model message, answered it. A read the tool cut at its cap —
    ``truncated``, a next page — is NOT a gap: it answered what it was asked and
    the cut is stated to the model (ADR-286). Counted as one, it forced a recovery
    pass the model could not resolve on every agenda or mail question whose list
    outgrew the cap — measured 2026-10-12: 4 dev turns of 4, 21 production turns
    of 65, 14 of them fruitless, two model calls and 10 to 15 s each. An empty
    read can answer a question.
    """
    observations = state.get("react_read_observations") or {}
    coverage = requested_coverage(state)
    goal_gaps = tuple(
        f"{item.requirement.label}: {item.status}" for item in coverage if coverage_has_gap(item)
    )
    started_gaps = tuple(
        f"{observation['tool_name']}: started read returned {observation['outcome']} "
        f"(observation {signature[:12]})"
        for signature, observation in _standing_failures(observations)
    )
    return (*goal_gaps, *started_gaps)


def observed_recovery_outcome(state: MessagesState, outcome: str | None) -> str | None:
    """Removing the model's declaration is not evidence that a failed read recovered."""
    if outcome != "resolved" or not observed_gaps(state):
        return outcome
    return "still_unresolved"
