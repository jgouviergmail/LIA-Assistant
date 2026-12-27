"""What the user guide says a new account starts with is what it starts with.

The guide of the help centre (``apps/web/src/data/user-guide/text``) tells a newcomer which
functions wait for a switch, which run from the first day, and what the home page shows at
first. Those starting values live in the models and in the declaration every sign-up door
spreads, out of the web's sight: a default changed here would leave a false sentence in six
languages, and nothing would say so. Each one the guide states is held below, beside the
passages that state it. What the guide says of the web application itself is held there
(``apps/web/src/lib/user-guide/__tests__/facts.guard.test.ts``).

Repair: rewrite the passages the failure names in ``fr.json``, carry them into the five
translations, run ``node apps/web/scripts/user-guide-stamp.mjs <part>``, then state the new
value here (``docs/technical/USER_GUIDE.md``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy.orm import InstrumentedAttribute

from src.domains.auth.new_account_columns import new_account_columns
from src.domains.briefing.constants import NEW_ACCOUNT_VISIBLE_SECTIONS, SECTION_WEATHER
from src.domains.mail_analysis.models import MailAnalysisPreferences
from src.domains.meetings.models import MeetingPreference
from src.domains.proactive_discussions.models import DiscussionPreference
from src.domains.users.models import User
from src.domains.weather_alerts.models import WeatherAlertPreferences
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class Stated:
    """A starting value, and the passages of the guide that state it."""

    column: InstrumentedAttribute[Any]
    value: bool | int
    passages: tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.column.class_.__name__}.{self.column.key}"


#: The guide says « switch it on first », or « nothing until you allow it ».
_WAITS_FOR_A_SWITCH = (
    Stated(
        User.heartbeat_enabled,
        False,
        (
            "chapters.proactive.steps.1.text",
            "chapters.proactive.settings.heartbeat",
            "chapters.planning.tips.1",
            "chapters.people.cases.1.then",
        ),
    ),
    Stated(
        DiscussionPreference.enabled,
        False,
        ("chapters.proactive.settings.proactive-discussions",),
    ),
    Stated(
        MailAnalysisPreferences.enabled,
        False,
        ("chapters.mail.settings.mail-analysis",),
    ),
    Stated(
        WeatherAlertPreferences.enabled,
        False,
        ("chapters.outside.steps.2.text", "chapters.outside.settings.weather-alerts"),
    ),
    Stated(User.voice_enabled, False, ("chapters.voice.steps.0.text",)),
    Stated(
        User.tokens_display_enabled,
        False,
        ("chapters.workboard.tips.1", "chapters.trust.cases.2.then"),
    ),
    Stated(User.discovery_enabled, False, ("chapters.together.steps.0.text",)),
    Stated(User.health_metrics_agents_enabled, False, ("chapters.practice.tips.1",)),
)

#: The guide speaks of it as of something LIA does from the first day.
_RUNS_FROM_THE_FIRST_DAY = (
    Stated(User.memory_enabled, True, ("chapters.memory.steps.0.text",)),
    Stated(User.journals_enabled, True, ("chapters.memory.settings.journals",)),
    Stated(User.interests_enabled, True, ("chapters.proactive.cases.2.then",)),
    Stated(User.habits_enabled, True, ("chapters.proactive.settings.habits",)),
)

_OTHER_VALUES = (
    # Zero hour: the sound goes as soon as the minutes are written.
    Stated(MeetingPreference.keep_audio_hours, 0, ("chapters.meetings.tips.1",)),
)

STATED = (*_WAITS_FOR_A_SWITCH, *_RUNS_FROM_THE_FIRST_DAY, *_OTHER_VALUES)

#: Where the guide says that the home page opens on the weather alone.
_WEATHER_ALONE = ("first_steps.home.text", "chapters.day.tips.0")


def _starting_value(column: InstrumentedAttribute[Any]) -> Any:
    """What a new account holds there: what the sign-up doors write, else the default."""
    written = new_account_columns() if column.class_ is User else {}
    if column.key in written:
        return written[column.key]
    default = column.property.columns[0].default
    assert default is not None, f"{column} has no default: a new account holds nothing there"
    return default.arg


def _rewrite(passages: tuple[str, ...]) -> str:
    return (
        "The user guide states another starting value. Rewrite these passages of "
        f"apps/web/src/data/user-guide/text/fr.json: {', '.join(passages)}; then the five "
        "translations and their stamp (docs/technical/USER_GUIDE.md)."
    )


@pytest.mark.parametrize("stated", STATED, ids=str)
def test_a_new_account_starts_as_the_guide_says(stated: Stated) -> None:
    assert _starting_value(stated.column) == stated.value, _rewrite(stated.passages)


def test_a_new_account_opens_on_the_weather_alone() -> None:
    assert NEW_ACCOUNT_VISIBLE_SECTIONS == (SECTION_WEATHER,), _rewrite(_WEATHER_ALONE)


def test_every_passage_named_here_is_in_the_guide() -> None:
    text = repo_root_or_skip() / "apps/web/src/data/user-guide/text/fr.json"
    guide = json.loads(text.read_text(encoding="utf-8"))

    def passage(path: str) -> Any:
        node: Any = guide
        for part in path.split("."):
            node = node[int(part)] if isinstance(node, list) else node[part]
        return node

    named = [path for stated in STATED for path in stated.passages] + list(_WEATHER_ALONE)
    assert [path for path in named if not isinstance(passage(path), str)] == []
