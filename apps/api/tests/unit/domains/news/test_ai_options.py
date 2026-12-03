"""Every option has its own switch and fairness cursor; broken registries stop boot."""

import pytest

from src.domains.news.ai.options import NEWS_ASSIST_OPTIONS, assert_assist_options_complete
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def test_complete_options_and_counterexamples() -> None:
    assert_assist_options_complete(NEWS_ASSIST_OPTIONS)
    for broken in (
        NEWS_ASSIST_OPTIONS[:-1],
        (*NEWS_ASSIST_OPTIONS, NEWS_ASSIST_OPTIONS[0]),
        (
            NEWS_ASSIST_OPTIONS[0],
            NEWS_ASSIST_OPTIONS[1]._replace(attempted=NEWS_ASSIST_OPTIONS[0].attempted),
            NEWS_ASSIST_OPTIONS[2],
        ),
    ):
        with pytest.raises(StartupCompletenessError):
            assert_assist_options_complete(broken)
