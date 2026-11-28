"""Installed training consumers and native model roles, independent of feature policy."""

from typing import Literal

from src.core.training import TrainingFeature as TrainingFeature

TrainingSlot = Literal[
    "theatre_actor", "theatre_feedback", "theatre_research", "language_partner", "language_coach"
]
