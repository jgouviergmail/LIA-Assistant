"""Every vendor failure has its refusal, and a refusal carries a closed code alone."""

from __future__ import annotations

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.composio_models import ComposioError, ComposioErrorCode
from src.domains.user_mcp.composio.errors import VENDOR_REFUSALS, refuse_vendor

pytestmark = pytest.mark.unit


def test_every_vendor_failure_has_its_refusal() -> None:
    assert set(VENDOR_REFUSALS) == set(ComposioErrorCode)


@pytest.mark.parametrize("code", list(ComposioErrorCode))
def test_a_vendor_failure_is_refused_by_its_code_alone(code: ComposioErrorCode) -> None:
    with pytest.raises(BaseAPIException) as refused:
        refuse_vendor(ComposioError(code, status=500, request_id="r-1"))

    expected, status = VENDOR_REFUSALS[code]
    assert refused.value.detail == {"error_code": expected.value}
    assert refused.value.status_code == status
