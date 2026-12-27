"""Mousse: a ball of moss under two leaves."""

from __future__ import annotations

from . import sprites
from .rig import Companion


def build(variant: str) -> Companion:
    """Every part at rest."""
    return sprites.build("moss", sprites.MOSS[variant], variant == "female")
