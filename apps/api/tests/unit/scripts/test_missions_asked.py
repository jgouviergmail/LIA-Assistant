"""What the two benches of the prepared initiatives refuse before their first call (lot 0).

A name nobody knows would make a run silently smaller than the one asked; a model without a
tariff would make a budget that bounds nothing.
"""

from __future__ import annotations

import pytest

from scripts.missions import asked

pytestmark = pytest.mark.unit

KNOWN = ("fr", "en", "zh-CN")


def test_every_known_name_is_asked_when_none_is_told() -> None:
    assert asked.chosen(None, KNOWN, what="language") == list(KNOWN)


def test_the_names_told_are_kept_in_their_order_each_once() -> None:
    # « fr,fr » would ask, and pay, everything twice.
    assert asked.chosen("en, fr,en", KNOWN, what="language") == ["en", "fr"]


@pytest.mark.parametrize("told", ["fr,zh", "FR", "fr,,en", ""])
def test_a_name_nobody_knows_stops_the_run(told: str) -> None:
    with pytest.raises(SystemExit, match="language"):
        asked.chosen(told, KNOWN, what="language")


def priced(model: str, *_tokens: int) -> tuple[float, float]:
    """The tariffs of a base that knows one model."""
    return (3.0, 2.5) if model == "known" else (0.0, 0.0)


def test_a_model_without_a_tariff_stops_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asked, "get_cached_cost_usd_eur", priced)

    asked.refuse_unpriced([("p", "known", "low")])
    with pytest.raises(SystemExit, match="p:unheard"):
        asked.refuse_unpriced([("p", "known", "low"), ("p", "unheard", "low")])


def test_a_model_that_runs_on_the_host_needs_no_tariff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(asked, "get_cached_cost_usd_eur", priced)

    asked.refuse_unpriced([("ollama", "unheard", "low")])
