"""External access settings: the defaults the spec states and the bounds a device meets."""

import pytest
from pydantic import ValidationError

from src.core.config import settings
from src.core.config.external_access import ExternalAccessSettings
from src.core.constants import (
    EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS_DEFAULT,
    EXTERNAL_ACCESS_MAX_WAIT_SECONDS_CEILING,
    EXTERNAL_ACCESS_MAX_WAIT_SECONDS_DEFAULT,
)

pytestmark = pytest.mark.unit


def test_defaults_match_the_spec() -> None:
    s = ExternalAccessSettings()
    assert s.external_access_enabled is False
    assert s.external_access_audio_direct_enabled is False
    assert s.external_access_default_wait_seconds == EXTERNAL_ACCESS_DEFAULT_WAIT_SECONDS_DEFAULT
    assert s.external_access_max_wait_seconds == EXTERNAL_ACCESS_MAX_WAIT_SECONDS_DEFAULT
    assert s.external_access_default_wait_seconds <= s.external_access_max_wait_seconds


def test_a_wait_never_outlasts_the_edge() -> None:
    with pytest.raises(ValidationError):
        ExternalAccessSettings(
            external_access_max_wait_seconds=EXTERNAL_ACCESS_MAX_WAIT_SECONDS_CEILING + 1
        )


def test_a_default_wait_above_the_maximum_is_refused() -> None:
    with pytest.raises(ValidationError):
        ExternalAccessSettings(
            external_access_default_wait_seconds=60, external_access_max_wait_seconds=30
        )


def test_the_settings_are_composed() -> None:
    assert hasattr(settings, "external_access_enabled")
    assert hasattr(settings, "external_access_max_body_bytes")
    assert hasattr(settings, "external_access_audio_direct_enabled")
