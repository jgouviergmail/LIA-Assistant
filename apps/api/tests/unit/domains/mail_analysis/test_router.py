"""The inbox analysis' routes: what each one is charged to, and which the operator's switch guards.

What is proven: every act of the panel is charged to the Tools' write window (a person clicks;
a script replaying a session would otherwise write, or start reads and analyses, at will), and
the reads that open the mailbox to the read window; the operator's switch guards the acts that
start a read or an analysis, never the person's way to stop it or to manage the record
(ADR-280).
"""

from __future__ import annotations

import pytest
from fastapi.routing import RouteContext

from src.domains.mail_analysis.router import charged_selection, router
from src.domains.workbench.rate_limits import rate_limit_read, rate_limit_write
from tests._routes import capabilities_closing, served_routes

pytestmark = pytest.mark.unit

_WRITES = {"POST", "PATCH", "PUT", "DELETE"}


def _routes() -> dict[tuple[str, str], RouteContext]:
    # Through the walker: a router's ``routes`` keeps an included router as one node.
    return {
        (method, route.path): route
        for route in served_routes(router)
        for method in route.methods or ()
    }


def _calls(route: RouteContext) -> set[object]:
    return {dependency.call for dependency in route.dependant.dependencies}


def _guarded(route: RouteContext) -> bool:
    return "mail_analysis" in capabilities_closing(route)


def test_every_act_of_the_panel_is_charged_to_the_tools_write_window() -> None:
    acts = {key: route for key, route in _routes().items() if key[0] in _WRITES}

    assert acts, "the panel has acts"
    # An act on a selection is charged once its size is read: the bulk window above one row.
    uncharged = sorted(
        key
        for key, route in acts.items()
        if not {rate_limit_write, charged_selection} & _calls(route)
    )
    assert uncharged == []


def test_removing_and_leaving_are_acts_on_a_selection() -> None:
    routes = _routes()

    for path in ("/mail-analysis/items/dismiss", "/mail-analysis/items/left"):
        assert charged_selection in _calls(routes[("POST", path)]), path
    assert ("POST", "/mail-analysis/items/{row_id}/dismiss") not in routes
    assert ("POST", "/mail-analysis/items/{row_id}/left") not in routes


def test_the_reads_that_open_the_mailbox_are_charged_to_the_read_window() -> None:
    routes = _routes()

    for key in (
        ("GET", "/mail-analysis"),
        ("GET", "/mail-analysis/whole-inbox"),
        # The list's sort chip reads the analysis (L10a): a read of what is stored, no model.
        ("GET", "/mail-analysis/marks"),
        # The settings' door reads the person's switches (L10c): no mailbox opened.
        ("GET", "/mail-analysis/settings"),
    ):
        assert rate_limit_read in _calls(routes[key]), key


def test_the_switch_guards_what_starts_work_never_what_stops_it_or_the_record() -> None:
    guarded = {key for key, route in _routes().items() if _guarded(route)}

    assert guarded == {
        ("POST", "/mail-analysis/read"),
        ("GET", "/mail-analysis/whole-inbox"),
        ("POST", "/mail-analysis/whole-inbox"),
        ("POST", "/mail-analysis/items/{row_id}/retry"),
        # Resuming starts work again; stopping it never needs the switch.
        ("POST", "/mail-analysis/resume"),
    }
    assert ("POST", "/mail-analysis/stop") in _routes()
