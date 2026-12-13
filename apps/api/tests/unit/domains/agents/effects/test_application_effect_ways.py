"""A confirmed two-way operation says which way it went (ADR-410, ADR-263 amendment 2026-11-27).

A channel switched off, a memory unpinned, a file no longer kept: the operation's
intent carries the way, so its register line — and the headline of its result card,
which reads the register's own sentence — says it, never « activé ou désactivé ». An
intent that does not say the way keeps the neutral wording, never a guess.
"""

from __future__ import annotations

import copy
import re

import pytest

from src.core.i18n_effects import EFFECT_LABELS, render_effect_label
from src.domains.agents.application.cards.door import done_headline
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.effects.labels import (
    _APPLICATION_WAYS,
    APPLICATION_EXECUTOR,
    application_label_key,
    build_effect_label,
)
from tests.unit.domains.agents.application.cards.corpus_work import context_item_use
from tests.unit.domains.agents.application.cards.drafts import recorded

pytestmark = [pytest.mark.unit]


def _draft(operation: str) -> dict[str, object]:
    """A real draft of the operation: no test records a context item's use."""
    if operation == "discussion_context.use":
        return context_item_use(False)
    return recorded(operation)


def _neutral(operation: str) -> str:
    return application_label_key(APPLICATION_OPERATIONS.get(operation).tool_name)


@pytest.mark.parametrize(
    ("operation", "way", "headline"),
    [
        ("channel_binding.update", "disabled", "Canal de messagerie désactivé"),
        ("memories.pin", "unpinned", "Souvenir désépinglé"),
        ("relation_favorite.update", "starred", "Relation marquée en favorite"),
        ("routine_state.update", "enabled", "Routine activée"),
        ("sms_sender_block.update", "blocked", "Expéditeur SMS bloqué"),
        (
            "generated_assets.retention.update",
            "released",
            "Conservation de fichiers générés arrêtée",
        ),
        ("peer_block.update", "unblocked", "Connexion débloquée"),
        ("shared_mcp_preferences.update", "enabled", "Serveur MCP partagé activé"),
        ("personal_mcp.state.update", "enabled", "Serveur MCP personnel activé"),
        ("discussion_context.use", "excluded", "Élément du contexte des discussions exclu"),
    ],
)
def test_the_way_the_intent_carries_names_the_act(operation: str, way: str, headline: str) -> None:
    content = _draft(operation)
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": content})
    assert label["i18n_key"] == f"{_neutral(operation)}_{way}"
    assert done_headline(content, "fr") == headline


def test_an_intent_that_does_not_say_the_way_keeps_the_neutral_wording() -> None:
    content = copy.deepcopy(recorded("channel_binding.update"))
    intent = content["intent"]
    assert isinstance(intent, dict)
    intent["channel_binding"] = {
        key: value for key, value in intent["channel_binding"].items() if key != "is_active"
    }
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": content})
    assert label["i18n_key"] == _neutral("channel_binding.update")


def test_only_a_real_boolean_says_the_way() -> None:
    content = copy.deepcopy(recorded("channel_binding.update"))
    intent = content["intent"]
    assert isinstance(intent, dict)
    intent["channel_binding"] = {**intent["channel_binding"], "is_active": "false"}
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": content})
    assert label["i18n_key"] == _neutral("channel_binding.update")


@pytest.mark.parametrize("operation", sorted(_APPLICATION_WAYS))
def test_every_declared_way_is_read_on_a_real_draft(operation: str) -> None:
    """A declared path the intent does not hold would keep the neutral wording in silence."""
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": _draft(operation)})
    assert label["i18n_key"] != _neutral(operation)


def test_a_declared_path_the_intent_does_not_hold_reads_neutral(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The failure the guard above catches: a wrong path is no error, only a lost way."""
    _path, two_way = _APPLICATION_WAYS["memories.pin"]
    monkeypatch.setitem(_APPLICATION_WAYS, "memories.pin", ("memory_pins", two_way))
    label = build_effect_label(APPLICATION_EXECUTOR, {"draft": _draft("memories.pin")})
    assert label["i18n_key"] == _neutral("memories.pin")


@pytest.mark.parametrize("operation", sorted(_APPLICATION_WAYS))
def test_both_ways_are_worded_in_every_language(operation: str) -> None:
    _path, two_way = _APPLICATION_WAYS[operation]
    neutral = _neutral(operation)
    for language, table in EFFECT_LABELS.items():
        placeholders = set(re.findall(r"\{(\w+)\}", table[neutral]))
        words = [table.get(f"{neutral}_{way}", "") for way in two_way.ways]
        assert all(words), (language, operation)
        assert words[0] != words[1], (language, operation, "the two ways read the same")
        for wording in words:
            assert set(re.findall(r"\{(\w+)\}", wording)) == placeholders, (language, wording)


@pytest.mark.parametrize("language", ["fr", "en", "de", "es", "it", "zh-CN"])
def test_a_way_reads_in_every_language(language: str) -> None:
    key = f"{_neutral('channel_binding.update')}_disabled"
    rendered = render_effect_label({"i18n_key": key, "values": {}}, language)
    assert rendered and "{" not in rendered
