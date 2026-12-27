"""The cards of the settings patches a person can be asked to confirm.

A patch names a few settings: the card is one row per setting, under the
setting's own label, its values in words — the choices as the settings
interface names them, a switch as « Oui » / « Non » — never the raw value.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_spec import CardSpec, Note, Row
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import build_card_spec
from tests.unit.domains.agents.application.cards.drafts import READER_ZONE, settings_patch

pytestmark = pytest.mark.unit

GEAR = "\N{GEAR}\N{VARIATION SELECTOR-16}"


def _card(content: dict[str, object], language: str = "fr") -> CardSpec:
    draft = Draft(type=DraftType.APPLICATION_ACTION, content=content)
    return build_card_spec(draft, language, READER_ZONE)


def _rows(spec: CardSpec) -> list[tuple[str, str]]:
    return [(line.label, str(line.value)) for line in spec.lines if isinstance(line, Row)]


def test_an_assistant_patch_reads_each_setting_in_the_interfaces_own_words() -> None:
    spec = _card(
        settings_patch(
            "assistant_preferences.update",
            {"voice_stt_mode": "local", "login_notifications_enabled": True},
            {"voice_stt_mode": "remote", "login_notifications_enabled": False},
        )
    )
    assert (spec.title, spec.icon, spec.emoji) == (
        # « LIA est un assistant (terme neutre) » (owner, 2026-12-20).
        "Modifier les préférences de l’assistant",
        Icons.SETTINGS,
        GEAR,
    )
    assert _rows(spec) == [
        ("Mode de reconnaissance vocale", "Local (Sherpa) → Distant"),
        ("Notifications de connexion", "Oui → Non"),
    ]


def test_refusing_the_saved_position_says_the_kept_one_is_erased() -> None:
    patch = settings_patch(
        "assistant_preferences.update",
        {"use_last_known_location": True},
        {"use_last_known_location": False},
    )
    spec = _card(patch)
    assert _rows(spec) == [("Utilisation de la position enregistrée", "Oui → Non")]
    assert spec.lines[1] == Note(
        DRAFT_PREVIEW_LABELS["fr"]["application_location_clear"], icon=Icons.WARNING
    )


def test_allowing_the_saved_position_erases_nothing() -> None:
    patch = settings_patch(
        "assistant_preferences.update",
        {"use_last_known_location": False},
        {"use_last_known_location": True},
    )
    assert [line for line in _card(patch).lines[:-1] if isinstance(line, Note)] == []


@pytest.mark.parametrize(
    ("operation", "before", "after", "rows"),
    [
        (
            "psyche_settings.update",
            {"psyche_enabled": True, "psyche_sensitivity": 40},
            {"psyche_enabled": False, "psyche_sensitivity": 65},
            [("Activer la psyché", "Oui → Non"), ("Sensibilité émotionnelle (0–100)", "40 → 65")],
        ),
        (
            "peer_preferences.update",
            {"discovery_enabled": False, "email_visible": False},
            {"discovery_enabled": True, "email_visible": False},
            [
                ("Être trouvable par les autres utilisateurs", "Non → Oui"),
                ("Montrer mon adresse aux connexions acceptées", "Non"),
            ],
        ),
    ],
)
def test_a_patch_of_switches_and_numbers_reads_old_then_new(
    operation: str,
    before: dict[str, object],
    after: dict[str, object],
    rows: list[tuple[str, str]],
) -> None:
    assert _rows(_card(settings_patch(operation, before, after))) == rows


@pytest.mark.parametrize("language", list(DRAFT_PREVIEW_LABELS))
def test_every_language_reads_a_switch_and_a_choice_in_its_own_words(
    language: Language,
) -> None:
    spec = _card(
        settings_patch(
            "assistant_preferences.update",
            {"voice_stt_mode": "local", "login_notifications_enabled": True},
            {"voice_stt_mode": "remote", "login_notifications_enabled": False},
        ),
        language,
    )
    said = " ".join(value for _label, value in _rows(spec))
    for raw in ("local", "remote", "True", "False", "true", "false"):
        assert raw not in said.split(" ")
    assert len(_rows(spec)) == 2
