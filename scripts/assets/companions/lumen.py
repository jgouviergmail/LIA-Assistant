"""Lumo: a warm fruit with a curled stalk and a bead."""

from __future__ import annotations

from . import sprites
from .rig import Companion


def build(variant: str) -> Companion:
    """Every part at rest."""
    return sprites.build("lumen", sprites.LUMEN[variant], variant == "female")
