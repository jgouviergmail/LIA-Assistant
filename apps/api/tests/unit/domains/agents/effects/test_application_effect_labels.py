"""The action register names every confirmed application operation in the reader's words.

Each acting operation has its own wording in the six languages (ADR-263 amendment
2026-12-03): the register once read « Action dans l'application : create lia sms
ingestion token » in French, and a row the SMS settings wrote without a label read
« Action « draft:application_action » exécutée ». The label carries the operation,
never the person's data; a row written before this reads through what it recorded.
"""

import re
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.i18n_effects import EFFECT_LABELS, render_effect_label
from src.domains.agents.application.operation_spec import OperationKind
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.effects import labels as effect_labels
from src.domains.agents.effects.labels import (
    APPLICATION_EXECUTOR,
    application_label_key,
    build_effect_label,
    readable_label,
)
from src.domains.agents.effects.repository import EffectLedgerRepository

pytestmark = pytest.mark.unit

#: A technical name leaking into a sentence: snake_case, a draft executor, a placeholder.
_TECHNICAL = re.compile(r"[a-z]+_[a-z_]+|draft:|\{")


def _acting_operations() -> list[Any]:
    return [spec for spec in APPLICATION_OPERATIONS.all() if spec.kind != OperationKind.READ]


@pytest.mark.parametrize("wrapped", [False, True])
def test_the_label_names_the_operation_and_excludes_private_context(wrapped: bool) -> None:
    content = {
        "operation_id": "workboard_ticket.create",
        "title": "Create a workboard ticket",
        "intent": {"private_selection": "PRIVATE_CONTEXT", "request": {"title": "SECRET_BRIEF"}},
        "expected_digest": "PRIVATE_DIGEST",
    }
    label = build_effect_label(
        APPLICATION_EXECUTOR, {"draft": {"content": content} if wrapped else content}
    )
    assert label == {
        "i18n_key": "effects.labels.app.create_ticket",
        "values": {"operation": content["operation_id"]},
    }
    assert render_effect_label(label, "fr") == "Ticket créé"
    assert render_effect_label(label, "en") == "Created a ticket"
    assert "PRIVATE" not in str(label) and "SECRET" not in str(label)


@pytest.mark.parametrize(
    "content",
    [
        None,
        [],
        {},
        {"operation_id": "unknown", "title": "Forged"},
        {"operation_id": "workboard_ui.read", "title": "Read"},
        {"operation_id": "workboard_ticket.create", "title": {"secret": "hidden"}},
    ],
)
def test_legacy_or_invalid_content_keeps_the_generic_translated_label(content: object) -> None:
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": content})
    assert label == {"i18n_key": "effects.labels.draft.application_action", "values": {}}
    for language in EFFECT_LABELS:
        assert render_effect_label(label, language) == EFFECT_LABELS[language][label["i18n_key"]]


def test_every_acting_operation_reads_as_a_sentence_in_every_language() -> None:
    actions = _acting_operations()
    assert len(actions) > 100
    for spec in actions:
        label = build_effect_label(
            APPLICATION_EXECUTOR,
            {"draft": {"operation_id": spec.operation_id, "title": "Public action"}},
        )
        assert label == {
            "i18n_key": application_label_key(spec.tool_name),
            "values": {"operation": spec.operation_id},
        }
        for language in EFFECT_LABELS:
            sentence = render_effect_label(label, language)
            assert sentence == EFFECT_LABELS[language][label["i18n_key"]], (spec, language)
            assert not _TECHNICAL.search(sentence), (spec.operation_id, language, sentence)


def test_the_boot_assert_names_an_operation_whose_wording_a_language_lacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert effect_labels._application_operations_without_wording() == []
    trimmed = {language: dict(table) for language, table in EFFECT_LABELS.items()}
    del trimmed["de"]["effects.labels.app.create_ticket"]
    monkeypatch.setattr("src.core.i18n_effects.EFFECT_LABELS", trimmed)
    assert effect_labels._application_operations_without_wording() == [
        "effects.labels.app.create_ticket (de)"
    ]


def _row(
    monkeypatch: pytest.MonkeyPatch,
    label: dict[str, Any] | None,
    *,
    tool_name: str = APPLICATION_EXECUTOR,
    approval_ref: str | None = None,
) -> SimpleNamespace:
    monkeypatch.setattr(EffectLedgerRepository, "decrypted_label", staticmethod(lambda _row: label))
    return SimpleNamespace(tool_name=tool_name, approval_ref=approval_ref)


def test_a_row_named_before_its_operation_wording_reads_through_its_operation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy = {
        "i18n_key": "effects.labels.draft.application_action_named",
        "values": {"target": "create lia sms ingestion token", "operation": "sms_token.create"},
    }
    key, values = readable_label(_row(monkeypatch, legacy))
    assert key == "effects.labels.app.create_lia_sms_ingestion_token"
    assert render_effect_label({"i18n_key": key, "values": values}, "fr") == "Jeton SMS créé"


def test_a_legacy_row_of_an_operation_that_no_longer_exists_keeps_its_wording(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legacy = {
        "i18n_key": "effects.labels.draft.application_action_named",
        "values": {"target": "retired thing", "operation": "retired.operation"},
    }
    key, _values = readable_label(_row(monkeypatch, legacy))
    assert key == "effects.labels.draft.application_action_named"


def test_an_unlabelled_row_of_the_sms_settings_says_what_it_was(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The reported line: the SMS settings claimed without a label until v6.1.0."""
    key, values = readable_label(_row(monkeypatch, None, approval_ref="ui:sms:4b1d"))
    assert key == "effects.labels.app.sms_from_settings"
    assert render_effect_label({"i18n_key": key, "values": values}, "fr") == (
        "Action sur tes SMS depuis les réglages"
    )


def test_an_unlabelled_application_row_reads_as_a_confirmed_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    key, values = readable_label(_row(monkeypatch, None, approval_ref="chat-draft-1"))
    assert key == "effects.labels.draft.application_action"
    assert values == {}


@pytest.mark.parametrize("tool_name", ["draft:email", "update_some_thing_tool"])
def test_an_unlabelled_row_never_shows_a_registered_name(
    monkeypatch: pytest.MonkeyPatch, tool_name: str
) -> None:
    for label in (None, {"i18n_key": "effects.labels.generic", "values": None}):
        key, values = readable_label(_row(monkeypatch, label, tool_name=tool_name))
        sentence = render_effect_label({"i18n_key": key, "values": values}, "fr")
        assert key == "effects.labels.generic"
        assert "draft:" not in sentence and "_" not in sentence, sentence
