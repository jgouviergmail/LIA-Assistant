"""Where a run lives on the host: its progress, its hook's lines, its one verdict.

A run outlives the connection that started it — the action may restart LIA
itself. What it leaves on disk is what a later connection reads: events in
order from an offset, and a verdict that is either whole or absent.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from lia_ops.runs import RETENTION_SECONDS, RunExists, RunStore

pytestmark = pytest.mark.unit

_RUN = "0d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01"
_OTHER = "1d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a02"


@pytest.fixture
def store(tmp_path: Path) -> RunStore:
    return RunStore(tmp_path)


class TestARunsDirectory:
    def test_a_run_is_created_once(self, store: RunStore) -> None:
        store.create(_RUN)

        assert store.exists(_RUN) and not store.exists(_OTHER)
        with pytest.raises(RunExists):
            store.create(_RUN)

    @pytest.mark.parametrize(
        "run_id", ["../etc", "", "a/b", "0D6F3C1E-2A54-4B1B-9D57-0C5A1E7A9A01"]
    )
    def test_an_id_that_is_no_uuid_names_no_directory(self, store: RunStore, run_id: str) -> None:
        """The id arrives from the network and becomes a path."""
        with pytest.raises(ValueError):
            store.run_dir(run_id)
        assert not store.exists(run_id)

    def test_the_workspace_exists_when_asked_for(self, store: RunStore) -> None:
        assert store.workspace().is_dir()


class TestProgress:
    def test_events_are_read_in_order_from_an_offset(self, store: RunStore) -> None:
        store.create(_RUN)
        for index in range(3):
            store.append_event(_RUN, {"t": "note", "text": f"step {index}"})

        assert [event["text"] for event in store.events(_RUN, 0)] == ["step 0", "step 1", "step 2"]
        assert [event["text"] for event in store.events(_RUN, 2)] == ["step 2"]
        assert store.events(_RUN, 3) == [] and store.events(_RUN, 99) == []

    def test_a_line_still_being_written_is_not_read(self, store: RunStore) -> None:
        store.create(_RUN)
        store.append_event(_RUN, {"t": "note", "text": "whole"})
        with open(store.run_dir(_RUN) / "events.jsonl", "a", encoding="utf-8") as events:
            events.write('{"t": "note", "text": "hal')

        assert store.events(_RUN, 0) == [{"t": "note", "text": "whole"}]

    def test_a_run_with_no_event_yet_has_none(self, store: RunStore) -> None:
        store.create(_RUN)

        assert store.events(_RUN, 0) == []


class TestTheVerdict:
    def test_it_is_absent_then_whole(self, store: RunStore) -> None:
        store.create(_RUN)

        assert store.verdict(_RUN) is None
        store.write_verdict(_RUN, {"t": "verdict", "status": "succeeded"})

        assert store.verdict(_RUN) == {"t": "verdict", "status": "succeeded"}
        assert sorted(path.name for path in store.run_dir(_RUN).iterdir()) == ["verdict.json"]

    def test_a_verdict_that_cannot_be_read_is_absent(self, store: RunStore) -> None:
        store.create(_RUN)
        (store.run_dir(_RUN) / "verdict.json").write_text("{", encoding="utf-8")

        assert store.verdict(_RUN) is None

    def test_unsettled_runs_are_the_ones_without_a_verdict(self, store: RunStore) -> None:
        store.create(_RUN)
        store.create(_OTHER)
        store.write_verdict(_OTHER, {"t": "verdict"})

        assert store.unsettled() == [_RUN]


class TestTheHooksLines:
    def test_they_are_read_back_and_a_broken_line_is_skipped(self, store: RunStore) -> None:
        store.create(_RUN)
        store.hook_log(_RUN).write_text(
            '{"tool_use_id": "c1", "decision": "pass", "rule": null}\nnot json\n[1]\n',
            encoding="utf-8",
        )

        assert store.hook_records(_RUN) == [{"tool_use_id": "c1", "decision": "pass", "rule": None}]

    def test_no_log_is_no_line(self, store: RunStore) -> None:
        store.create(_RUN)

        assert store.hook_records(_RUN) == []


class TestRetention:
    def test_a_settled_run_past_its_retention_is_removed(self, store: RunStore) -> None:
        store.create(_RUN)
        store.write_verdict(_RUN, {"t": "verdict"})
        store.create(_OTHER)
        store.write_verdict(_OTHER, {"t": "verdict"})
        old = store.run_dir(_RUN).stat().st_mtime - RETENTION_SECONDS - 60
        os.utime(store.run_dir(_RUN), (old, old))

        assert store.purge() == 1
        assert not store.exists(_RUN) and store.exists(_OTHER)

    def test_a_run_with_no_verdict_is_kept_whatever_its_age(self, store: RunStore) -> None:
        """Its verdict is still owed to whoever asks: « interrupted » is said, not erased."""
        store.create(_RUN)
        old = store.run_dir(_RUN).stat().st_mtime - RETENTION_SECONDS - 60
        os.utime(store.run_dir(_RUN), (old, old))

        assert store.purge() == 0 and store.exists(_RUN)


class TestTheSelfTestRecord:
    def test_it_is_absent_then_read_back(self, store: RunStore) -> None:
        assert store.selftest() is None

        store.write_selftest({"passed": True, "cli_version": "2.1.287"})

        assert store.selftest() == {"passed": True, "cli_version": "2.1.287"}
        assert json.loads(store.selftest_path.read_text(encoding="utf-8"))["passed"] is True
