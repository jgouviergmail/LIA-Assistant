"""What the initiative evaluator's prompts promise, held to what the code and tools do.

The prompt (ADR-062, restored to its enrichment role on 2026-11-08) asks the evaluator to
complete an answer with read-only checks in other domains: a route's weather, an
appointment's journey and the time to leave. Since the amendment (b) of 2026-12-26 it reasons
from what the person will need next, and both prompts are judged on the production slot's
model. Each promise here is one the code keeps, or one a measurement paid for.
"""

import re

import pytest

from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.routes.catalogue_manifests import get_route_catalogue_manifest

pytestmark = pytest.mark.unit

PROMPT = load_prompt("initiative_prompt", version="v1")
STATIC = PROMPT.split(DYNAMIC_CONTEXT_MARKER, 1)[0]
#: The follow-up chips, written beside the answer since the amendment of 2026-12-26.
CHIPS = load_prompt("initiative_followups_prompt", version="v1")
CHIPS_STATIC = CHIPS.split(DYNAMIC_CONTEXT_MARKER, 1)[0]


def test_the_decision_asks_for_nothing_the_answer_never_reads() -> None:
    # Chips and motivation leave the blocking call (measured: 2.0 s earlier at the median);
    # a turn without an action still gets them, from the call that runs beside the answer.
    assert "followup_suggestions" not in PROMPT
    assert "<Motivation>" not in PROMPT
    assert '"followup_suggestions"' in CHIPS_STATIC
    assert '"motivation"' in CHIPS_STATIC


def test_the_chips_are_told_what_is_under_way_so_as_never_to_repeat_it() -> None:
    # Measured 2026-12-26: told the checks the evaluation started, the chips stopped
    # proposing them again (« show me my agenda that day » beside a calendar check).
    dynamic = CHIPS.split(DYNAMIC_CONTEXT_MARKER, 1)[1]
    assert "{checks_under_way}" in dynamic and "{suggestion}" in dynamic
    assert "what a check under way will already tell" in CHIPS_STATIC


def test_the_chips_are_written_in_the_person_s_voice() -> None:
    assert "write it in THEIR" in CHIPS_STATIC
    assert "0 to 3" in CHIPS_STATIC


def test_the_journey_check_asks_for_an_arrival_time_the_route_tool_takes() -> None:
    # « leave at 8:20 to be on time »: the route tool computes the departure from it. The
    # examples that said it too left on 2026-12-26; the parameter rule says it alone, and
    # every journey of the bench kept its arrival time.
    assert "or the arrival time of a journey" in STATIC
    assert "arrival_time" in {
        parameter.name for parameter in get_route_catalogue_manifest.parameters
    }


def _section(text: str, tag: str) -> str:
    found = re.search(rf"<{tag}>(.*?)</{tag}>", text, flags=re.DOTALL)
    assert found is not None, f"<{tag}> is missing"
    return found.group(1)


def test_the_suggestion_asks_for_an_act_never_offers_work() -> None:
    # Measured 2026-12-26 on the production slot's model, in the same alternated round: the
    # former wording, whose own example was « drafting a reply », offered work in 4 of its 6
    # suggestions (« shall I check your agenda before you answer Julie? »); naming the act
    # left 7 suggestions, all acts (« shall I add 'Budget review' on Thursday at 15:00? »).
    suggestion = _section(STATIC, "Suggestion")
    assert "Never offer to look, check, search, compare, draft or prepare" in suggestion
    assert "A check you could make is never a suggestion" in suggestion


def test_a_departure_is_reached_before_it() -> None:
    # Measured 2026-12-26 (same alternated round): asked with the departure as its arrival
    # time, the journey reached a train, a flight and a coach as they left (1 of 9 early
    # enough); told the margin a departure needs, 9 of 9 arrived before it.
    precision = _section(STATIC, "ParameterPrecision")
    assert "A departure the person must not miss" in precision
    assert "with the margin such a departure needs" in precision


def test_what_must_be_ready_comes_before_the_weather() -> None:
    # Measured 2026-12-26: the reasoning frame alone added the weather to indoor meetings (28
    # weather checks in 54 decisions, 14 once told when it counts), and a committee's working
    # document, sent by a colleague, was read once in three instead of three in three.
    logic = _section(STATIC, "DecisionLogic")
    assert "what they must read or have ready (a document," in logic
    assert "will be outdoors (an outdoor event, a trip on foot or by bike)" in logic


def test_the_suggestion_category_is_asked_without_saying_what_is_missing() -> None:
    # Measured 2026-12-26: told which category was unserved, the model named another one to keep
    # its suggestion (1 in 7); asked the category alone, it named it honestly (16 in 16) and the
    # node withheld every « add it to your agenda » with no calendar connected (9 in 9).
    fragment = load_prompt("initiative_suggestion_category", version="v1")
    assert set(re.findall(r"\{(\w+)\}", fragment)) == {"categories"}
    assert "{suggestion_category_block}" in PROMPT.split(DYNAMIC_CONTEXT_MARKER, 1)[1]


def test_a_plain_lookup_calls_for_no_check() -> None:
    # Measured 2026-12-26: after a forecast, the reasoning frame alone read the agenda; a fact
    # nothing in the results bears on is answered without a check, and without its wait.
    assert "the request asked for one fact" in _section(STATIC, "DecisionLogic")


def test_the_decision_names_only_the_context_it_is_given() -> None:
    # ADR-284: the measured frame, taken from the heartbeat's work, spoke of a portrait this
    # prompt never receives; it names the memories and the interests its producer fills.
    assert "portrait" not in PROMPT.lower()
    dynamic = PROMPT.split(DYNAMIC_CONTEXT_MARKER, 1)[1]
    assert "{memory_facts}" in dynamic and "{user_interests}" in dynamic


def test_a_chip_never_creates_what_the_results_do_not_name() -> None:
    # Measured 2026-12-26 (forty alternated turns per arm): « add butter to my shopping list »
    # under a list holding none, « add a task: call the doctor tomorrow » under tasks naming no
    # doctor, 22 chips against 5 once judged on what a chip would ADD. A rule naming the
    # grounding alone (« built on a date that appeared ») let both through: the list and
    # « tomorrow » appeared.
    rules = _section(CHIPS_STATIC, "FollowUpChips")
    assert "what it would add" in rules
    assert "one tap would create it" in rules


def test_what_grounds_a_chip_is_what_its_motivation_may_name() -> None:
    # The motivation names « the result, memory or interest behind them »: the check that
    # drops an ungrounded chip accepts the same three.
    assert "the results, the memories or the interests" in _section(CHIPS_STATIC, "FollowUpChips")
    assert "result, memory or interest behind them" in _section(CHIPS_STATIC, "Motivation")


def test_it_names_no_parameter_the_tools_do_not_take() -> None:
    # The 2026-09-15 text required a ``target_timestamp`` no tool declares.
    assert "target_timestamp" not in PROMPT


@pytest.mark.parametrize("text", [PROMPT, CHIPS], ids=["decision", "chips"])
def test_its_examples_are_english_only(text: str) -> None:
    # Prompts stay generic; illustrations are English (owner rule 2026-09-15).
    assert re.findall(r"[àâäéèêëîïôöùûüçœÀÂÄÉÈÊËÎÏÔÖÙÛÜÇŒ]", text) == []


def test_memory_and_interests_personalize_without_gating() -> None:
    # A route's weather needs no stored interest: context sets priorities, never a filter.
    assert "never required for one" in STATIC


@pytest.mark.parametrize("static", [STATIC, CHIPS_STATIC], ids=["suggestion", "motivation"])
def test_assistant_voice_addresses_the_person_informally(static: str) -> None:
    # Measured 2026-11-08: without the rule, the motivation shown verbatim switched between
    # the familiar and the formal form of address from one turn to the next.
    assert "address them informally" in static
