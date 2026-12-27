"""A notification LIA decided to send is an ACTION, and it is recorded.

Reported from production, 2026-09-07: a proactive notification arrived and
« Actions menées de sa propre initiative » showed nothing. It was not a filter defect —
``agent_effects`` had never held a single ``proactive`` row, on any deployment,
because the effect register is fed by the tool gate alone and the proactive
pipeline calls no tool.

So the tab was empty BY CONSTRUCTION, and would have stayed empty however many
notifications LIA sent. That is the sharpest possible version of the gap this
whole programme exists to close: a notification is the one act of LIA's own
initiative a person actually experiences.

The oracles below are ADR-263's two stages, on the path that now claims them.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

import pytest

from src.domains.agents.effects.out_of_turn_effects import (
    DISCUSSION_CAPABILITY,
    NOTIFICATION_CAPABILITY,
    NOTIFICATION_POLICY,
    proactive_discussion_effect,
    proactive_notification_effect,
)

pytestmark = pytest.mark.unit


class _Ticket:
    effect_id = uuid.uuid4()
    claim_token = uuid.uuid4()


def _ledger(claim_returns: object = _Ticket()) -> tuple[AsyncMock, AsyncMock]:
    """Patch the ledger's two doors and hand them back."""
    return AsyncMock(return_value=claim_returns), AsyncMock()


class TestTheNotificationIsClaimedBeforeItLeaves:
    """A claim written afterwards is lost by the crash it exists to survive."""

    async def test_the_claim_is_taken_before_the_body_runs(self) -> None:
        claim, close = _ledger()
        order: list[str] = []
        claim.side_effect = lambda _r: order.append("claim") or _Ticket()

        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-1", task_type="heartbeat", source="proactive"
            ):
                order.append("dispatch")

        assert order == ["claim", "dispatch"]

    async def test_the_row_says_LIA_decided_it(self) -> None:
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-2", task_type="heartbeat", source="proactive"
            ) as effect:
                effect.delivered = True

        request = claim.await_args.args[0]
        assert request.source == "proactive", "the tab filters on this exact value"
        assert request.tool_name == NOTIFICATION_CAPABILITY
        assert request.mutation_policy == NOTIFICATION_POLICY
        assert request.execution_mode == "direct"

    async def test_the_row_carries_the_authorship_its_caller_declared(self) -> None:
        """An alert the person turned on is their instruction, deferred: its notification
        is filed beside its run's reading and decision, never as LIA's own initiative."""
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(),
                run_id="media_airing_alerts_1",
                task_type="media_airing",
                source="scheduled",
            ):
                pass

        assert claim.await_args.args[0].source == "scheduled"

    async def test_a_notification_names_its_authorship_or_is_refused(self) -> None:
        """No default: a default would file every alert under one authorship again."""
        with pytest.raises(TypeError):
            async with proactive_notification_effect(  # type: ignore[call-arg]
                user_id=uuid.uuid4(), run_id="sweep-0", task_type="heartbeat"
            ):
                pass

    async def test_the_run_id_joins_the_three_registers(self) -> None:
        """The same key the sweep's consultations and its decision carry."""
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(),
                run_id="proactive_heartbeat_abc",
                task_type="heartbeat",
                source="proactive",
            ):
                pass

        request = claim.await_args.args[0]
        assert request.run_id == "proactive_heartbeat_abc"
        assert request.thread_id == "proactive_heartbeat_abc"

    async def test_one_sweep_claims_one_notification(self) -> None:
        """A retry must not add a second « LIA notified you » to the register."""
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            for _ in range(2):
                async with proactive_notification_effect(
                    user_id=uuid.uuid4(),
                    run_id="sweep-3",
                    task_type="heartbeat",
                    source="proactive",
                ):
                    pass

        keys = {call.args[0].idempotency_key for call in claim.await_args_list}
        assert keys == {"sweep-3:notification"}

    async def test_a_run_that_speaks_twice_claims_twice(self) -> None:
        """ADR-276: a workboard run says it started, then that it finished.
        Measured 2026-09-09: the second was dispatched and its row lost to
        the claim of the first — a retry and a second act must not share a key."""
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            for occurrence in ("run_started", "run_finished", "run_finished"):
                async with proactive_notification_effect(
                    user_id=uuid.uuid4(),
                    run_id="run-7",
                    task_type="workboard",
                    source="scheduled",
                    occurrence=occurrence,
                ):
                    pass

        keys = [call.args[0].idempotency_key for call in claim.await_args_list]
        assert keys == [
            "run-7:notification:run_started",
            "run-7:notification:run_finished",
            "run-7:notification:run_finished",  # a retry of ONE thing said
        ]

    async def test_the_label_carries_the_sweep_and_no_user_text(self) -> None:
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-4", task_type="interest", source="proactive"
            ):
                pass

        label = claim.await_args.args[0].label
        assert label["i18n_key"] == f"effects.labels.{NOTIFICATION_CAPABILITY}"
        assert label["values"] == {"kind": "interest"}


class TestTheRowIsClosedFromAnExplicitResult:
    """Absence of an exception is not proof of delivery (ADR-263)."""

    async def test_a_delivered_notification_closes_as_a_success(self) -> None:
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-5", task_type="heartbeat", source="proactive"
            ) as effect:
                effect.delivered = True

        assert close.await_args.kwargs["outcome"].succeeded is True

    async def test_a_dispatch_that_reached_nobody_closes_as_a_failure(self) -> None:
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-6", task_type="heartbeat", source="proactive"
            ) as effect:
                effect.delivered = False

        assert close.await_args.kwargs["outcome"].succeeded is False

    async def test_a_caller_that_says_nothing_closes_as_a_failure(self) -> None:
        """The safe direction: an act that may not have landed is not « done »."""
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-7", task_type="heartbeat", source="proactive"
            ):
                pass

        assert close.await_args.kwargs["outcome"].succeeded is False

    async def test_a_raising_dispatch_still_closes_the_row(self) -> None:
        """A crash mid-send must not leave a claim open for ever."""
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
            pytest.raises(RuntimeError),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-8", task_type="heartbeat", source="proactive"
            ):
                raise RuntimeError("fcm exploded")

        assert close.await_count == 1
        assert close.await_args.kwargs["outcome"].succeeded is False


class TestADiscussionLIAOpenedIsAnAction:
    """Measured 2026-10-21: every opening was published while « Actions menées de sa
    propre initiative » held none — the run's consultations were filed, its act was not."""

    async def test_the_opening_is_claimed_as_LIA_s_own_act_under_its_run(self) -> None:
        claim, close = _ledger()
        order: list[str] = []
        claim.side_effect = lambda _r: order.append("claim") or _Ticket()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_discussion_effect(
                user_id=uuid.uuid4(), run_id="discussion-run-1"
            ) as effect:
                order.append("commit")
                effect.delivered = True

        assert order == ["claim", "commit"]
        request = claim.await_args.args[0]
        assert request.source == "proactive", "the initiative tab filters on this value"
        assert request.tool_name == DISCUSSION_CAPABILITY
        assert (request.run_id, request.thread_id) == ("discussion-run-1", "discussion-run-1")
        assert request.idempotency_key == "discussion-run-1:discussion"
        assert request.label == {
            "i18n_key": f"effects.labels.{DISCUSSION_CAPABILITY}",
            "values": {},
        }
        assert close.await_args.kwargs["outcome"].succeeded is True

    async def test_a_publication_that_raised_closes_as_a_failure(self) -> None:
        claim, close = _ledger()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
            pytest.raises(RuntimeError),
        ):
            async with proactive_discussion_effect(user_id=uuid.uuid4(), run_id="discussion-run-2"):
                raise RuntimeError("stale claim")

        assert close.await_args.kwargs["outcome"].succeeded is False

    async def test_a_ledger_that_cannot_claim_lets_the_opening_through(self) -> None:
        claim = AsyncMock(side_effect=RuntimeError("ledger down"))
        with patch("src.domains.agents.effects.runtime._LEDGER.claim", claim):
            async with proactive_discussion_effect(
                user_id=uuid.uuid4(), run_id="discussion-run-3"
            ) as effect:
                effect.delivered = True


class TestTheRegisterNeverCostsTheNotification:
    """Observing must never break the observed."""

    async def test_a_ledger_that_cannot_claim_lets_the_notification_through(self) -> None:
        claim = AsyncMock(side_effect=RuntimeError("ledger down"))
        with patch("src.domains.agents.effects.runtime._LEDGER.claim", claim):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-9", task_type="heartbeat", source="proactive"
            ) as effect:
                effect.delivered = True

    async def test_nothing_is_closed_when_nothing_was_claimed(self) -> None:
        claim = AsyncMock(return_value=None)
        close = AsyncMock()
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-10", task_type="heartbeat", source="proactive"
            ) as effect:
                effect.delivered = True

        assert close.await_count == 0

    async def test_a_ledger_that_cannot_close_never_raises(self) -> None:
        claim, _ = _ledger()
        close = AsyncMock(side_effect=RuntimeError("ledger down"))
        with (
            patch("src.domains.agents.effects.runtime._LEDGER.claim", claim),
            patch("src.domains.agents.effects.runtime._LEDGER.close", close),
        ):
            async with proactive_notification_effect(
                user_id=uuid.uuid4(), run_id="sweep-11", task_type="heartbeat", source="proactive"
            ) as effect:
                effect.delivered = True


class TestTheWordingExistsWhereverItIsRead:
    """A register that shows a raw key has failed at its one job."""

    def test_the_label_is_worded_in_all_six_languages(self) -> None:
        import json
        from pathlib import Path

        locales = Path(__file__).resolve().parents[6] / "web" / "locales"
        for language in ("en", "fr", "de", "es", "it", "zh"):
            bundle = json.loads((locales / language / "translation.json").read_text("utf-8"))
            wording = bundle["effects"]["labels"].get(NOTIFICATION_CAPABILITY)
            assert wording, f"no wording in {language}"
            assert "{{kind}}" in wording, f"{language} drops the sweep that decided"
            assert bundle["effects"]["labels"].get(DISCUSSION_CAPABILITY), f"web: {language}"

    def test_the_discussion_label_is_worded_for_the_exports_too(self) -> None:
        from src.core.i18n_effects import EFFECT_LABELS

        for language, table in EFFECT_LABELS.items():
            assert table.get(f"effects.labels.{DISCUSSION_CAPABILITY}"), f"export: {language}"

    def test_every_clicked_act_is_worded_in_all_six_languages_on_both_sides(self) -> None:
        """The page reads the web bundle, the exports read ``core.i18n_effects``."""
        import json
        from pathlib import Path

        from src.core.i18n_effects import EFFECT_LABELS
        from src.domains.shared.action_sink import (
            EMAIL_SHARE_CAPABILITY,
            USER_ACTION_CAPABILITIES,
        )

        locales = Path(__file__).resolve().parents[6] / "web" / "locales"
        for language in ("en", "fr", "de", "es", "it", "zh"):
            bundle = json.loads((locales / language / "translation.json").read_text("utf-8"))
            for capability in USER_ACTION_CAPABILITIES:
                key = f"effects.labels.{capability}"
                assert bundle["effects"]["labels"].get(capability), f"web: {key} in {language}"
            email = bundle["effects"]["labels"][EMAIL_SHARE_CAPABILITY]
            assert "{{count}}" in email, f"{language} drops how many were written to"
        for language, table in EFFECT_LABELS.items():
            for capability in USER_ACTION_CAPABILITIES:
                assert table.get(f"effects.labels.{capability}"), f"export: {capability} {language}"
            assert "{count}" in table[f"effects.labels.{EMAIL_SHARE_CAPABILITY}"]


def _notifying_kinds() -> set[str]:
    """Every ``task_type`` a notification can be claimed under, read from source.

    The calls of the seam and of the claim name it as a literal, as a module constant
    (two modules spell ``NOTIFICATION_TASK_TYPE`` differently, so every value of a name
    counts), or, in the proactive runner, as ``self.task.task_type``: the ``task_type``
    each ``ProactiveTask`` subclass declares.
    """
    import ast
    from collections import defaultdict
    from pathlib import Path

    src = Path(__file__).resolve().parents[5] / "src"
    constants: defaultdict[str, set[str]] = defaultdict(set)
    named: set[str] = set()
    kinds: set[str] = set()
    runner_driven = False
    for path in src.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            value = getattr(node, "value", None)
            targets = (
                node.targets
                if isinstance(node, ast.Assign)
                else [node.target] if isinstance(node, ast.AnnAssign) else []
            )
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                for target in targets:
                    if isinstance(target, ast.Name):
                        constants[target.id].add(value.value)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and path.name == "proactive_task.py":
                for statement in node.body:
                    if (
                        isinstance(statement, ast.AnnAssign)
                        and isinstance(statement.target, ast.Name)
                        and statement.target.id == "task_type"
                        and isinstance(statement.value, ast.Constant)
                    ):
                        kinds.add(str(statement.value.value))
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if name not in {"send_proactive_notification", "proactive_notification_effect"}:
                continue
            for keyword in node.keywords:
                if keyword.arg != "task_type":
                    continue
                if isinstance(keyword.value, ast.Constant):
                    kinds.add(str(keyword.value.value))
                elif isinstance(keyword.value, ast.Name):
                    named.add(keyword.value.id)
                elif isinstance(keyword.value, ast.Attribute):
                    runner_driven = True
    for name in named:
        kinds |= constants.get(name, set())
    assert runner_driven, "the proactive runner no longer claims its notifications"
    return kinds


class TestANotificationNamesItsKindInWords:
    """« Notification envoyée (media_airing) » showed the person a task type: a register
    never shows a technical name (ADR-263). The line names the notification by the title
    the person received it under, on screen and in every export."""

    def test_every_kind_that_notifies_is_worded_on_both_sides(self) -> None:
        import json
        from pathlib import Path

        from src.core.i18n_effects import EFFECT_LABELS

        kinds = _notifying_kinds()
        # The walker finds every surface that speaks today: a guard that sees none guards none.
        assert {"heartbeat", "interest", "workboard", "weather_alert", "media_airing"} <= kinds
        locales = Path(__file__).resolve().parents[6] / "web" / "locales"
        for language in ("en", "fr", "de", "es", "it", "zh"):
            bundle = json.loads((locales / language / "translation.json").read_text("utf-8"))
            for kind in kinds:
                wording = bundle["effects"]["labels"].get(f"{NOTIFICATION_CAPABILITY}_{kind}")
                assert wording, f"web: no wording for a {kind} notification in {language}"
                assert "{{kind}}" not in wording, f"web: {language} still shows the task type"
        for language, table in EFFECT_LABELS.items():
            for kind in kinds:
                wording = table.get(f"effects.labels.{NOTIFICATION_CAPABILITY}_{kind}")
                assert wording, f"export: no wording for a {kind} notification in {language}"
                assert "{kind}" not in wording, f"export: {language} still shows the task type"

    def test_an_exported_notification_is_named_by_its_title(self) -> None:
        from src.core.i18n_effects import render_effect_label

        stored = {
            "i18n_key": f"effects.labels.{NOTIFICATION_CAPABILITY}",
            "values": {"kind": "media_airing"},
        }

        rendered = render_effect_label(stored, "fr")

        assert "À la télé" in rendered
        assert "media_airing" not in rendered

    def test_the_journal_reads_a_notification_by_its_kind_s_own_wording(self) -> None:
        """Rows written before keep their stored key: the reading names the kind."""
        from types import SimpleNamespace

        from src.domains.agents.effects.labels import readable_label

        stored = {
            "i18n_key": f"effects.labels.{NOTIFICATION_CAPABILITY}",
            "values": {"kind": "weather_alert"},
        }
        with patch(
            "src.domains.agents.effects.repository.EffectLedgerRepository.decrypted_label",
            return_value=stored,
        ):
            key, values = readable_label(SimpleNamespace(tool_name=NOTIFICATION_CAPABILITY))

        assert key == f"effects.labels.{NOTIFICATION_CAPABILITY}_weather_alert"
        assert values == {"kind": "weather_alert"}

    def test_a_kind_nobody_worded_keeps_the_neutral_line(self) -> None:
        """Degrades to the wording that names the kind as it was stored, never to a key."""
        from src.core.i18n_effects import render_effect_label

        stored = {
            "i18n_key": f"effects.labels.{NOTIFICATION_CAPABILITY}",
            "values": {"kind": "a_future_surface"},
        }

        assert render_effect_label(stored, "en") == "Notification sent (a_future_surface)"
