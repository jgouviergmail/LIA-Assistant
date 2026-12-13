"""Separate archive ingestion and assistant consent.

How a received SMS is announced (push, toast, banner) is no SMS preference: it is the
``sms`` row of the per-event notification channels (ADR-406), like every other event.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError


class SmsPreferenceUpdate(BaseModel):
    """One explicit browser toggle; never replace another tab's preferences."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    field: Literal["ingestion_enabled", "assistant_enabled"]
    value: StrictBool


_RETIRED_PUSH_KEY = "push_enabled"


class SmsPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    ingestion_enabled: StrictBool = True
    assistant_enabled: StrictBool = False

    @classmethod
    def from_stored(cls, value: object) -> SmsPreferences:
        if value is None:
            return cls()
        if isinstance(value, dict):
            # The push switch moved into the notification channels (ADR-406, migration
            # d720f0ec4fd3 strips it): a row an older binary wrote still reads, never as
            # « malformed », which would close the whole archive.
            value = {key: item for key, item in value.items() if key != _RETIRED_PUSH_KEY}
        try:
            return cls.model_validate(value)
        except ValidationError:
            return cls(ingestion_enabled=False, assistant_enabled=False)
