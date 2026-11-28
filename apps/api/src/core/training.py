"""Installed private training destinations, independent of transport and policy."""

from enum import StrEnum
from typing import Literal

from src.core.i18n_types import Language

TrainingModality = Literal["written", "live"]
#: Every LIA language can be practised, French included for those who learn it.
PracticeLanguage = Language
#: The gender a played character is heard in, in the words every voice vendor
#: declares of its voices; a character whose gender nobody declared has none.
VoiceGender = Literal["female", "male"]


class TrainingFeature(StrEnum):
    """Only installed consumers may create attempts."""

    THEATRE = "theatre"
    LANGUAGE = "language"
