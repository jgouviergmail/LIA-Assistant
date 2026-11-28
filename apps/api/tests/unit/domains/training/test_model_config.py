"""The HTTP promise must fit the native slot without cutting its model deadline."""

import pytest

from src.core.config import settings
from src.core.constants import TRAINING_HTTP_ALLOWANCE_SECONDS, TRAINING_HTTP_CEILING_SECONDS
from src.core.exceptions import BaseAPIException
from src.core.llm_config_helper import get_llm_config_for_agent
from src.domains.training.model_config import http_wait_seconds, require_http_contract

pytestmark = pytest.mark.unit


def test_changed_or_oversized_wait_is_refused_without_trimming_the_slot() -> None:
    snapshot = get_llm_config_for_agent(settings, "theatre_actor").model_copy(deep=True)
    snapshot.timeout_seconds = TRAINING_HTTP_CEILING_SECONDS - TRAINING_HTTP_ALLOWANCE_SECONDS
    wait = http_wait_seconds("theatre_actor", snapshot)
    require_http_contract("theatre_actor", snapshot, wait)
    for requested in (None, wait - 1):
        with pytest.raises(BaseAPIException):
            require_http_contract("theatre_actor", snapshot, requested)
    snapshot.timeout_seconds += 1
    with pytest.raises(BaseAPIException):
        require_http_contract(
            "theatre_actor", snapshot, http_wait_seconds("theatre_actor", snapshot)
        )
    assert (
        snapshot.timeout_seconds + TRAINING_HTTP_ALLOWANCE_SECONDS > TRAINING_HTTP_CEILING_SECONDS
    )
