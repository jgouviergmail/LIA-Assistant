"""The cards of the flat settings patches that can ask for a confirmation (ADR-410).

A flat patch names a few settings and what they are set to: the card is one row
per setting, under the setting's own label (``core/i18n_application``), with no
fact to declare. Only the families a person can be ASKED about are here — the
ones whose every setting is reversible run without a card
(``application/confirmation_policy``), which ``cards/completeness`` verifies.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.engine import SETTING_LABEL_PREFIX
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    View,
    said_when_false,
)
from src.domains.agents.display.icons import Icons

__all__ = ["SETTINGS_VIEWS", "personality_words", "time_of_day_words"]

_FAMILY: Final = "settings"
#: A day's minutes: a time of day kept as minutes is below this.
_MINUTES_A_DAY: Final = 24 * 60
#: What a personality nobody chose stands for (``Fact.nothing``): the default one.
_DEFAULT: Final = "default"


def time_of_day_words(value: object, context: CardContext) -> str:
    """A time of day kept as minutes after midnight (« 07:30 »)."""
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < _MINUTES_A_DAY:
        raise ValueError("A time of day that is not a minute of the day")
    return f"{value // 60:02d}:{value % 60:02d}"


def personality_words(value: object, context: CardContext) -> str:
    """The personality chosen: the default one, or another the draft names by id alone."""
    if value == _DEFAULT:
        return context.labels["card.word.by_default"]
    if not isinstance(value, str):
        raise ValueError("A personality that is not an id")
    return context.labels["card.word.another_personality"]


def _label(name: str) -> str:
    """A setting's own label, as every row of a flat patch is labelled."""
    return f"{SETTING_LABEL_PREFIX}{name}"


SETTINGS_VIEWS: Final[Mapping[str, View]] = {
    # The one family whose choices the settings interface names (``setting_choices``).
    "assistant_preferences.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        flat=True,
        interface_choices=True,
        consequences=(
            # Refusing the saved position also erases the one already kept.
            Consequence(
                "application_location_clear",
                "use_last_known_location",
                said_when_false,
                Icons.WARNING,
            ),
        ),
    ),
    "peer_preferences.update": View(nature=Nature.UPDATE, family=_FAMILY, flat=True),
    "psyche_settings.update": View(nature=Nature.UPDATE, family=_FAMILY, flat=True),
    # Asked about when it loosens the MCP strategy; whatever else the same patch
    # names reads beside it, the few settings below a way of their own.
    "preferences.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        flat=True,
        interface_choices=True,
        facts=(
            Fact(
                "theme_light_start_minute",
                _label("theme_light_start_minute"),
                Kind.OWN,
                words=time_of_day_words,
            ),
            Fact(
                "theme_dark_start_minute",
                _label("theme_dark_start_minute"),
                Kind.OWN,
                words=time_of_day_words,
            ),
            Fact(
                "mcp_hitl_required",
                _label("mcp_hitl_required"),
                Kind.CHOICE,
                choices="mcp_hitl_required",
                nothing="inherit",
            ),
            Fact(
                "image_generation_output_format",
                _label("image_generation_output_format"),
                Kind.CHOICE,
                choices="image_format",
            ),
            Fact(
                "personality_id",
                _label("personality_id"),
                Kind.OWN,
                words=personality_words,
                nothing=_DEFAULT,
            ),
        ),
    ),
}
