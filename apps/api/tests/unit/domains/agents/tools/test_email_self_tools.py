"""``send_email_to_me_tool`` — an e-mail to the user themselves (ADR-314).

The recipient is never a parameter: the connected mailbox sends to its OWN
address; without one, LIA's relay sends to the account's VERIFIED address (owner
arbitration Q1). A broken mailbox is not a usable one — the relay delivers and
the « Reconnect » notice says why. Nothing reads as « sent » unless a provider
or the relay accepted it, and the policy is one the effect gate LEDGERS in a
routine, where a draft is refused.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import get_args
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.effects.gate import GateAction, decide_effect
from src.domains.agents.effects.scope import EffectScope
from src.domains.agents.emails.content_generation import NOTE_TO_SELF_RECIPIENT, EmailContent
from src.domains.agents.emails.self_send_manifest import send_email_to_me_catalogue_manifest
from src.domains.agents.tools import email_self_tools
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.lia_mailbox.models import SentKind
from src.domains.lia_mailbox.sending import SendRefusal, SentMail

_CONTENT = EmailContent(subject="Weather", body="Sunny, 21 °C.")
_FOOTER = "Consumption of the turn when this was sent: 12 input tokens."
#: An e-mail that left LIA's own mailbox.
_LEFT = SentMail(
    sent_id=uuid4(),
    gmail_message_id="gm-1",
    gmail_thread_id="gt-1",
    rfc_message_id="<x.lia@gmail.com>",
)


def _client(own_address: str | None = "me@gmail.com") -> MagicMock:
    client = MagicMock()
    client.get_own_address = AsyncMock(return_value=own_address)
    client.send_email = AsyncMock(return_value={"id": "m-1"})
    return client


def _user(*, verified: bool = True) -> SimpleNamespace:
    return SimpleNamespace(email="me@example.com", is_verified=verified)


async def _run(
    *,
    active: object = "google_gmail",
    client: MagicMock | None = None,
    broken: str | None = None,
    user: SimpleNamespace | None = None,
    relay_accepts: bool = True,
    content: object = _CONTENT,
    lia: object = SendRefusal.NOT_CONNECTED,
    offered: bool = True,
    run_id: str | None = None,
    **kwargs: object,
) -> SimpleNamespace:
    """Run the tool once.

    Args:
        lia: What LIA's own mailbox answers — an e-mail that left, why none did, or the
            failure it raises. By default the account has none connected.
        offered: Whether the deployment and its operator offer LIA's mailbox at all.
        run_id: The run the tool is called in, when the test reads it.
    """
    client = client or _client()
    relay = MagicMock()
    relay.send_email = AsyncMock(return_value=relay_accepts)
    notice = MagicMock()
    resolve_content = AsyncMock(return_value=content)
    db = MagicMock()
    db.get = AsyncMock(return_value=user if user is not None else _user())
    verified = (user if user is not None else _user()).is_verified
    lia_send = AsyncMock(side_effect=lia) if isinstance(lia, Exception) else AsyncMock()
    if not isinstance(lia, Exception):
        lia_send.return_value = lia
    footer = AsyncMock(return_value=_FOOTER)

    @asynccontextmanager
    async def session():  # noqa: ANN202
        yield db

    deps = MagicMock()
    deps.get_connector_service = AsyncMock(return_value=MagicMock())
    owner = uuid4()
    config = SimpleNamespace(user_id=str(owner))
    runtime = MagicMock()
    runtime.config = {"metadata": {"run_id": run_id}} if run_id else {}
    with (
        patch.object(email_self_tools, "validate_runtime_config", return_value=config),
        patch.object(email_self_tools, "resolve_email_content", resolve_content),
        patch(
            "src.domains.lia_mailbox.capability.mailbox_offered", AsyncMock(return_value=offered)
        ),
        patch("src.domains.lia_mailbox.sending.send_to_owner", lia_send),
        patch("src.domains.lia_mailbox.usage_footer.footer_at_send", footer),
        patch(
            "src.domains.users.verified_address.verified_address_of",
            AsyncMock(return_value="me@example.com" if verified else None),
        ),
        patch("src.domains.agents.dependencies.get_dependencies", return_value=deps),
        patch(
            "src.domains.connectors.provider_resolver.resolve_active_connector",
            AsyncMock(return_value=active),
        ),
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, active)),
        ),
        patch(
            "src.domains.connectors.provider_resolver.find_error_connector_type",
            AsyncMock(return_value=broken),
        ),
        patch("src.domains.agents.services.connector_error_notice.emit_connector_notice", notice),
        patch("src.infrastructure.database.session.get_db_context", session),
        patch("src.infrastructure.email.email_service.get_email_service", return_value=relay),
    ):
        output = await email_self_tools.send_email_to_me_tool.coroutine(runtime=runtime, **kwargs)
    return SimpleNamespace(
        output=output,
        client=client,
        relay=relay,
        notice=notice,
        resolve=resolve_content,
        lia=lia_send,
        footer=footer,
        owner=owner,
    )


@pytest.mark.unit
class TestTheConnectedMailbox:
    async def test_it_sends_to_its_own_address_and_nobody_else(self) -> None:
        run = await _run(content_instruction="today's weather")

        assert run.output.success is True
        assert run.output.structured_data == {"sent_to": "mailbox", "message_id": "m-1"}
        run.client.send_email.assert_awaited_once_with(
            to="me@gmail.com", subject="Weather", body="Sunny, 21 °C.", is_html=False
        )
        run.relay.send_email.assert_not_awaited()
        # The content is written as a note to self, never as a letter to a third party.
        assert run.resolve.await_args.kwargs["recipient"] == NOTE_TO_SELF_RECIPIENT

    async def test_a_mailbox_that_states_no_address_sends_nothing(self) -> None:
        run = await _run(client=_client(own_address=None))

        assert run.output.success is False
        assert run.output.error_code == "CONFIGURATION_ERROR"
        run.client.send_email.assert_not_awaited()
        run.relay.send_email.assert_not_awaited()

    async def test_a_provider_failure_is_returned_classified_never_raised(self) -> None:
        client = _client()
        client.send_email = AsyncMock(side_effect=RuntimeError("provider down"))

        run = await _run(client=client)

        assert isinstance(run.output, UnifiedToolOutput)
        assert run.output.success is False
        run.relay.send_email.assert_not_awaited()


@pytest.mark.unit
class TestLiaRelayWithoutAMailbox:
    async def test_the_verified_account_address_receives_it(self) -> None:
        run = await _run(active=None)

        assert run.output.success is True
        assert run.output.structured_data == {"sent_to": "account_email", "message_id": None}
        # What it says of the mail tools is true of LIA's own mailbox alone.
        assert run.output.message == (
            "The e-mail was sent by LIA's mail relay to the user's account address."
        )
        address, subject, html_body, text_body = run.relay.send_email.await_args.args
        assert (address, subject, text_body) == ("me@example.com", "Weather", "Sunny, 21 °C.")
        run.notice.assert_not_called()

    async def test_an_unverified_account_address_is_never_written_to(self) -> None:
        """Otherwise an account opened with someone else's address makes LIA a relay."""
        run = await _run(active=None, user=_user(verified=False))

        assert run.output.success is False
        assert run.output.error_code == "CONFIGURATION_ERROR"
        run.relay.send_email.assert_not_awaited()

    async def test_a_relay_that_refuses_is_a_failure(self) -> None:
        run = await _run(active=None, relay_accepts=False)

        assert run.output.success is False
        assert run.output.error_code == "EXTERNAL_API_ERROR"

    async def test_a_broken_mailbox_is_named_and_the_relay_delivers(self) -> None:
        run = await _run(active=None, broken="google_gmail")

        assert run.output.success is True
        assert "reconnected" in run.output.message
        run.notice.assert_called_once_with("google_gmail", "reconnect", "send_email_to_me_tool")


@pytest.mark.unit
class TestLiaOwnMailboxFirst:
    """While the account has a mailbox for LIA, the e-mail leaves from it — to the
    account's own verified address, which the send door reads itself."""

    async def test_the_email_leaves_from_lia_s_mailbox_and_from_nowhere_else(self) -> None:
        run = await _run(lia=_LEFT, run_id="run-1", content_instruction="today's weather")

        assert run.output.success is True
        # Where it went, never who carried it: a model that read « sent_to: lia_mailbox » took
        # the e-mail for one sent to LIA's own mailbox, and offered to send it again. No id
        # either: it names a message of a mailbox that no tool of the person's opens.
        assert run.output.structured_data == {"sent_to": "account_email", "message_id": None}
        assert "LIA's own mailbox" in run.output.message
        run.lia.assert_awaited_once_with(
            run.owner,
            kind=SentKind.TOOL,
            subject="Weather",
            markdown="Sunny, 21 °C.",
            # Sent inside its turn: what the turn had consumed by then, and that it goes on.
            footer=_FOOTER,
            run_id="run-1",
        )
        run.client.send_email.assert_not_awaited()
        run.relay.send_email.assert_not_awaited()

    async def test_the_send_is_its_own_proof_and_no_search_is_worth_making(self) -> None:
        """What LIA sends is set aside from what its mail tools list (``shared/lia_own_mail``).

        A model that read « message_id: null » looked for this e-mail to make sure of it,
        found nothing, and told the person it could not confirm a send that had succeeded
        (measured 2026-12-25).
        """
        run = await _run(lia=_LEFT)

        assert "accepted it" in run.output.message
        assert "no id there" in run.output.message
        assert "no search can show it" in run.output.message

    async def test_an_html_body_leaves_as_its_words(self) -> None:
        content = EmailContent(subject="Weather", body="<p>Sunny, <strong>21 °C</strong>.</p>")

        run = await _run(lia=_LEFT, content=content, is_html=True)

        # The mailbox renders Markdown on an allowlist: no markup of a model's is sent as is.
        assert run.lia.await_args.kwargs["markdown"] == "Sunny, **21 °C**."

    async def test_a_switched_off_capability_costs_the_tool_nothing(self) -> None:
        run = await _run(offered=False, lia=_LEFT)

        # Neither the turn's cost row is read nor the door asked: the tool is as it was.
        run.footer.assert_not_awaited()
        run.lia.assert_not_awaited()
        assert run.output.structured_data == {"sent_to": "mailbox", "message_id": "m-1"}
        assert run.output.message == "The e-mail was sent to the user's own mailbox."

    @pytest.mark.parametrize("absent", [SendRefusal.NOT_CONNECTED, SendRefusal.SWITCHED_OFF])
    async def test_without_a_mailbox_for_lia_nothing_changes(self, absent: SendRefusal) -> None:
        run = await _run(lia=absent)

        assert run.output.structured_data == {"sent_to": "mailbox", "message_id": "m-1"}
        assert run.output.message == "The e-mail was sent to the user's own mailbox."

    @pytest.mark.parametrize(
        "refusal",
        [
            SendRefusal.OWNER_ADDRESS_UNVERIFIED,
            SendRefusal.SAME_ADDRESS,
            SendRefusal.DAILY_CAP,
            SendRefusal.PROVIDER,
        ],
    )
    async def test_a_mailbox_of_lia_s_that_sends_nothing_hands_over_and_says_so(
        self, refusal: SendRefusal
    ) -> None:
        run = await _run(lia=refusal)

        assert run.output.success is True
        assert run.output.structured_data["sent_to"] == "mailbox"
        # Said with its code, never guessed: the model tells the person where it came from.
        assert f"LIA's own mailbox did not send it ({refusal.value})" in run.output.message

    async def test_the_relay_says_it_too_when_it_takes_over_from_lia_s_mailbox(self) -> None:
        run = await _run(lia=SendRefusal.DAILY_CAP, active=None, broken="google_gmail")

        assert run.output.structured_data["sent_to"] == "account_email"
        # Every route that sent nothing is said, in the order they were tried.
        assert run.output.message.endswith(
            "account address. LIA's own mailbox did not send it (daily_cap), so it did not "
            "come from it. The connected mailbox needs to be reconnected, so it did not come "
            "from it."
        )

    async def test_a_send_that_may_have_left_is_never_sent_again_another_way(self) -> None:
        run = await _run(lia=SendRefusal.UNKNOWN)

        assert run.output.success is False
        assert run.output.error_code == "EXTERNAL_API_ERROR"
        run.client.send_email.assert_not_awaited()
        run.relay.send_email.assert_not_awaited()

    async def test_a_failure_of_the_door_is_returned_classified_and_nothing_else_is_tried(
        self,
    ) -> None:
        run = await _run(lia=RuntimeError("the door broke"))

        assert isinstance(run.output, UnifiedToolOutput) and run.output.success is False
        run.client.send_email.assert_not_awaited()
        run.relay.send_email.assert_not_awaited()

    def test_the_tool_says_where_its_email_may_come_from(self) -> None:
        manifest = send_email_to_me_catalogue_manifest

        assert "LIA's own mailbox" in manifest.mutation_policy_reason

    def test_its_result_is_declared_as_the_addresses_it_can_name_and_no_route(self) -> None:
        manifest = send_email_to_me_catalogue_manifest
        described = next(o.description for o in manifest.outputs if o.path == "sent_to")

        named = {
            address for address in get_args(email_self_tools.OwnAddress) if address in described
        }
        assert named == {"mailbox", "account_email"}
        assert "lia_mailbox" not in described


@pytest.mark.unit
class TestContentAndMarkup:
    async def test_missing_content_sends_nothing(self) -> None:
        refusal = UnifiedToolOutput.failure(message="missing", error_code="MISSING_CONTENT")
        run = await _run(content=refusal)

        assert run.output is refusal
        run.client.send_email.assert_not_awaited()
        run.relay.send_email.assert_not_awaited()

    def test_a_plain_body_is_escaped_into_the_relay_html(self) -> None:
        html_body, text_body = email_self_tools.relay_bodies(
            EmailContent(subject="s", body="<script>x</script> & more"), is_html=False
        )

        assert "<script>" not in html_body
        assert "&lt;script&gt;x&lt;/script&gt; &amp; more" in html_body
        assert text_body == "<script>x</script> & more"

    def test_an_html_body_gets_a_readable_plain_part(self) -> None:
        html_body, text_body = email_self_tools.relay_bodies(
            EmailContent(subject="s", body="<p>Hello <b>you</b></p>"), is_html=True
        )

        assert html_body == "<p>Hello <b>you</b></p>"
        assert "<" not in text_body and "Hello" in text_body


@pytest.mark.unit
class TestTheEffectGate:
    def test_a_routine_ledgers_it_where_a_draft_would_be_refused(self) -> None:
        scheduled = EffectScope(run_id="r", idempotency_key="k", source="scheduled")

        assert (
            decide_effect(send_email_to_me_catalogue_manifest.mutation_policy, scheduled).action
            is GateAction.LEDGER
        )
        assert decide_effect("draft", scheduled).action is GateAction.REFUSE

    def test_the_recipient_is_not_a_parameter(self) -> None:
        names = {p.name for p in send_email_to_me_catalogue_manifest.parameters}

        assert names == {"subject", "body", "content_instruction", "is_html"}
