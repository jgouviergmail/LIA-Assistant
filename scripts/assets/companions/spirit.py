"""LIA's own spirit: a pearl with a wisp of hair."""

from __future__ import annotations

from . import sprites
from .rig import Companion


def build(variant: str) -> Companion:
    """Every part at rest."""
    return sprites.build("spirit", sprites.SPIRIT[variant], variant == "female")
