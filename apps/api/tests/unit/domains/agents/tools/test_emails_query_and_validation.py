"""Unit tests for the pure address validation helpers of the mail tools.

These helpers decide *what leaves the mailbox*, and none of them raise on a
wrong outcome — a defect here is silent:

- ``extract_email_from_address`` / ``validate_email_addresses`` /
  ``validate_send_email_inputs`` gate outbound mail. A regression sends to the
  wrong address or lets a malformed recipient through.

All are pure (no connector, no network), so they are exercised directly.
"""

from __future__ import annotations

import pytest

from src.domains.agents.tools.email_address_validation import (
    extract_email_from_address,
    validate_email_addresses,
    validate_send_email_inputs,
)
from src.domains.agents.tools.exceptions import EmailValidationError

pytestmark = pytest.mark.unit


# ============================================================================
# extract_email_from_address
# ============================================================================


class TestExtractEmailFromAddress:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("a@x.com", "a@x.com"),
            ("Jean Dupont <jean@x.com>", "jean@x.com"),
            ("<b@x.com>", "b@x.com"),
            ("  c@x.com  ", "c@x.com"),
            ("Nomé Accentué <e@x.com>", "e@x.com"),
        ],
    )
    def test_extraction(self, raw: str, expected: str) -> None:
        assert extract_email_from_address(raw) == expected

    def test_unclosed_bracket_returns_input(self) -> None:
        """No closing '>' → nothing to extract; the caller's validation then
        rejects it rather than silently sending to a malformed address."""
        assert extract_email_from_address("broken <a@x.com") == "broken <a@x.com"


# ============================================================================
# validate_email_addresses / validate_send_email_inputs
# ============================================================================


class TestValidateEmailAddresses:
    def test_valid_plain_list_passes(self) -> None:
        validate_email_addresses("a@x.com, b@y.com", "to")

    def test_valid_rfc5322_list_passes(self) -> None:
        validate_email_addresses("Jean <a@x.com>, Marie <b@y.com>", "to")

    def test_blank_entries_are_skipped(self) -> None:
        """A trailing comma must not be reported as an invalid address."""
        validate_email_addresses("a@x.com, , b@y.com,", "to")

    @pytest.mark.parametrize("bad", ["not-an-email", "a@", "@x.com", "a@x.com, broken"])
    def test_invalid_address_raises(self, bad: str) -> None:
        with pytest.raises(EmailValidationError) as exc:
            validate_email_addresses(bad, "to")
        assert exc.value.field == "to"


class TestValidateSendEmailInputs:
    def test_valid_inputs_pass(self) -> None:
        validate_send_email_inputs(to="a@x.com", subject="Hi", body="Body")

    def test_missing_recipient_raises(self) -> None:
        with pytest.raises(EmailValidationError) as exc:
            validate_send_email_inputs(to=None, subject="Hi", body="Body")
        assert exc.value.field == "to"

    def test_empty_recipient_raises(self) -> None:
        with pytest.raises(EmailValidationError):
            validate_send_email_inputs(to="", subject="Hi", body="Body")

    @pytest.mark.parametrize(("subject", "body"), [(None, "Body"), ("Hi", None), ("", "Body")])
    def test_missing_subject_or_body_raises(self, subject: str | None, body: str | None) -> None:
        with pytest.raises(EmailValidationError):
            validate_send_email_inputs(to="a@x.com", subject=subject, body=body)

    def test_invalid_cc_raises(self) -> None:
        with pytest.raises(EmailValidationError) as exc:
            validate_send_email_inputs(to="a@x.com", subject="Hi", body="B", cc="bad")
        assert exc.value.field == "cc"

    def test_invalid_bcc_raises(self) -> None:
        with pytest.raises(EmailValidationError) as exc:
            validate_send_email_inputs(to="a@x.com", subject="Hi", body="B", bcc="bad")
        assert exc.value.field == "bcc"

    def test_valid_cc_and_bcc_pass(self) -> None:
        validate_send_email_inputs(
            to="a@x.com", subject="Hi", body="B", cc="c@x.com", bcc="Marie <d@x.com>"
        )
