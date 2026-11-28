"""The sweep says what it opened, or nobody can know it happened.

The largest instance of a defect the briefing and the debrief already paid for:
``record_treatment`` fires from the tool gate alone, and this aggregator reads
its sources through direct calls. Measured on production 2026-09-07: **824
sweeps over thirty days, not one row**.

It is also the case where the gap matters most. A conversation can be re-read;
a sweep that opened someone's mail at four in the morning leaves them nothing
to consult.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.core.constants import PRIVATE_SESSIONS_WINDOW_DAYS
from src.domains.agents.effects.treatments import treatment_collector
from src.domains.heartbeat import context_aggregator, context_sources
from src.domains.heartbeat.consultations import (
    SECOND_PASS_SOURCES,
    SECTION_DOMAINS,
    consultation_capability,
    record_source_consultations,
)
from src.domains.shared.private_sessions import SessionKind, SessionsSummary, SummaryStatus

pytestmark = pytest.mark.unit


class TestTheVocabularyIsReadable:
    """A consultation nobody can name is worse than none."""

    def test_every_source_resolves_to_a_real_domain(self) -> None:
        from src.domains.agents.effects.treatment_labels import (
            UNKNOWN_DOMAIN,
            treatment_domain,
        )

        for source, domain in SECTION_DOMAINS.items():
            resolved = treatment_domain(consultation_capability(source))
            assert resolved != UNKNOWN_DOMAIN, f"{source} headlines as Unknown"
            assert resolved == domain

    def test_the_aggregator_declares_every_source_it_fetches(self) -> None:
        """The two halves cannot drift: the specs are the source of truth.

        Read from the aggregator's own module rather than re-listed here — a
        hand-kept copy is how a fourteenth source would start recording
        nothing while every test stayed green.
        """
        import ast
        import inspect

        from src.domains.heartbeat.context_aggregator import ContextAggregator

        source = inspect.getsource(ContextAggregator.aggregate)
        tree = ast.parse(source.lstrip())
        names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Tuple) and node.elts:
                first = node.elts[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    names.add(first.value)
        missing = names - set(SECTION_DOMAINS) - {"", "unknown"}
        assert names, "no source found in the aggregator's specs"
        assert not missing, f"the aggregator fetches sources nothing declares: {sorted(missing)}"

    def test_the_second_pass_declares_every_source_IT_gates(self) -> None:
        """The blind spot that hid three defects at once (2026-09-07).

        This guard read ``aggregate`` and nothing else, so ``_second_pass``
        — a second, gated set of reads in the same class — was invisible:
        ``departure`` reached the person's home location and the Routes API
        while being declared nowhere, journals and memories were recorded even
        when the person had switched them off, and a failed journal search was
        filed as a successful read.

        Reading the GATE, not the fetch: ``is_source_enabled(user, "x")`` is
        what decides whether a source is opened at all.
        """
        import ast
        import inspect

        from src.domains.heartbeat.context_aggregator import ContextAggregator

        tree = ast.parse(inspect.getsource(ContextAggregator._second_pass).lstrip())
        gated: set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name != "is_source_enabled":
                continue
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    gated.add(arg.value)

        assert gated, "no gated source found in _second_pass"
        undeclared = gated - set(SECTION_DOMAINS)
        assert not undeclared, (
            f"the second pass opens sources nothing declares: {sorted(undeclared)} "
            "— add each to CONSULTATION_SURFACES['heartbeat'].domains"
        )
        assert gated == set(SECOND_PASS_SOURCES), (
            f"SECOND_PASS_SOURCES says {sorted(SECOND_PASS_SOURCES)} while the "
            f"pass gates {sorted(gated)} — the declaration and the code disagree"
        )

    def test_every_gated_source_reports_its_own_failure(self) -> None:
        """« Unreadable is not empty », checked on the code that decides it.

        Two of the three except-blocks recorded nothing, so a failed journal
        search reached the register as a successful read.
        """
        import inspect

        from src.domains.heartbeat.context_aggregator import ContextAggregator

        source = inspect.getsource(ContextAggregator._second_pass).lstrip()
        for name in SECOND_PASS_SOURCES:
            assert f'context.failed_sources.append("{name}")' in source, (
                f"a failed {name} read is filed as a success — append it to "
                "context.failed_sources in its except block"
            )


class TestWhatASweepRecords:
    """Observed on the collector the run published."""

    def test_every_opened_source_is_recorded(self) -> None:
        with treatment_collector(run_id="sweep-1") as rows:
            record_source_consultations(
                user_id=uuid.uuid4(),
                opened=["emails", "calendar"],
                failed=[],
                duration_ms=210,
            )

        assert {row.tool_name for row in rows} == {"heartbeat:emails", "heartbeat:calendar"}
        assert {row.outcome for row in rows} == {"ok"}

    def test_a_source_that_raised_reads_as_failed(self) -> None:
        with treatment_collector(run_id="sweep-2") as rows:
            record_source_consultations(
                user_id=uuid.uuid4(),
                opened=["emails", "tasks"],
                failed=["tasks"],
                duration_ms=90,
            )

        assert {row.tool_name: row.outcome for row in rows} == {
            "heartbeat:emails": "ok",
            "heartbeat:tasks": "failed",
        }

    def test_a_silenced_source_records_nothing(self) -> None:
        """``is_source_enabled`` already skipped it: nothing was opened."""
        with treatment_collector(run_id="sweep-3") as rows:
            record_source_consultations(
                user_id=uuid.uuid4(),
                opened=["emails"],
                failed=[],
                duration_ms=5,
            )

        assert [row.tool_name for row in rows] == ["heartbeat:emails"]

    def test_the_sweep_is_lias_own_initiative(self) -> None:
        """Nobody asked, which is what puts it in the initiative reading."""
        with treatment_collector(run_id="sweep-4") as rows:
            record_source_consultations(
                user_id=uuid.uuid4(), opened=["weather"], failed=[], duration_ms=1
            )

        assert rows[0].source == "proactive"

    def test_the_run_id_comes_from_the_collector(self) -> None:
        """A fetcher deep in the aggregation is handed no identifier."""
        with treatment_collector(run_id="sweep-5") as rows:
            record_source_consultations(
                user_id=uuid.uuid4(), opened=["emails"], failed=[], duration_ms=1
            )

        assert rows[0].run_id == "sweep-5"

    def test_outside_a_run_nothing_is_recorded_and_nothing_raises(self) -> None:
        record_source_consultations(
            user_id=uuid.uuid4(), opened=["emails"], failed=[], duration_ms=1
        )


class TestAWorkspaceItsReaderFindsSwitchedOff:
    """Through the real sweep: a planned read whose own gate was closed opened nothing.

    The deployment flag is read before a fetch is planned; the OPERATOR's switch is asked by
    the workspace's reader itself, at call time. Until 2026-11-26 a reader answering
    « switched off » returned nothing to tell, and the sweep filed the read it had planned:
    a consultation of the Focus week, on LIA's own initiative, that never happened.
    """

    @pytest.mark.parametrize(
        ("answers", "filed"),
        [
            ({"focus": "disabled", "theatre": "empty"}, {"heartbeat:theatre": "ok"}),
            ({"focus": "disabled", "theatre": "disabled"}, {}),
            (
                {"focus": "empty", "theatre": "unavailable"},
                {"heartbeat:focus": "ok", "heartbeat:theatre": "failed"},
            ),
        ],
        ids=["one switched off", "both switched off", "one read, one unreadable"],
    )
    async def test_the_sweep_files_only_the_workspaces_it_opened(
        self,
        monkeypatch: pytest.MonkeyPatch,
        answers: dict[SessionKind, SummaryStatus],
        filed: dict[str, str],
    ) -> None:
        async def week(kind: SessionKind, user_id: uuid.UUID, *, now: datetime) -> SessionsSummary:
            return SessionsSummary(
                kind=kind, status=answers[kind], window_days=PRIVATE_SESSIONS_WINDOW_DAYS
            )

        monkeypatch.setattr(context_sources, "read_sessions", week)
        # Only the two workspaces are planned: the person refused neither, the deployment
        # runs both. Nothing else of the sweep is opened.
        monkeypatch.setattr(
            context_aggregator, "is_source_enabled", lambda _user, name: name in answers
        )
        monkeypatch.setattr(
            context_aggregator, "is_source_available", lambda _settings, _name: True
        )
        user = SimpleNamespace(
            id=uuid.uuid4(), timezone="Europe/Paris", home_location=None, memory_enabled=False
        )

        with treatment_collector(run_id="sweep-workspaces") as rows:
            context = await context_aggregator.ContextAggregator(MagicMock()).aggregate(
                user.id, user
            )

        assert {row.tool_name: row.outcome for row in rows} == filed
        # « Unreadable is not empty » still holds; « switched off » is neither.
        assert context.failed_sources == [
            kind for kind, status in answers.items() if status == "unavailable"
        ]
