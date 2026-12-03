"""The mailbox's own handles reach only the doors that act on the same kind of object.

Plan lot 5c, email family: a filter rule is named by the provider's filter id, read from the
settings or returned by its creation, and deleted by it; a label id or a mail id never stands
in for it. A saved draft's own provider message id is never a mail to reply to; the draft is
acted on through its draft handle (``test_mailbox_drafts_manifests`` keeps every draft tool,
the sending one included, from producing a mail to answer).
"""

import pytest

from src.domains.agents.emails.catalogue_manifests import reply_email_catalogue_manifest
from src.domains.agents.emails.get_emails_manifest import get_emails_catalogue_manifest
from src.domains.agents.emails.label_manifests import list_labels_catalogue_manifest
from src.domains.agents.emails.mailbox_drafts_manifests import (
    list_mailbox_drafts_catalogue_manifest,
    send_mailbox_draft_catalogue_manifest,
)
from src.domains.agents.emails.settings_catalogue_manifests import (
    create_email_filter_catalogue_manifest,
    delete_email_filter_catalogue_manifest,
    get_mailbox_settings_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest
from tests.helpers.semantic_links import suggested

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("source", "reference"),
    [
        (get_mailbox_settings_catalogue_manifest, "$steps.source.filters[0].id"),
        (create_email_filter_catalogue_manifest, "$steps.source.filter_id"),
    ],
    ids=["read-settings", "just-created"],
)
def test_a_filter_rule_is_deleted_by_the_id_its_mailbox_gave(
    source: ToolManifest, reference: str
) -> None:
    assert suggested(source, delete_email_filter_catalogue_manifest, "filter_id") == [reference]


@pytest.mark.parametrize(
    "source",
    [list_labels_catalogue_manifest, get_emails_catalogue_manifest],
    ids=["label-id", "mail-id"],
)
def test_another_mailbox_handle_never_names_a_filter(source: ToolManifest) -> None:
    assert suggested(source, delete_email_filter_catalogue_manifest, "filter_id") == []


def test_a_saved_draft_s_message_id_is_never_a_mail_to_answer() -> None:
    assert (
        suggested(
            list_mailbox_drafts_catalogue_manifest, reply_email_catalogue_manifest, "message_id"
        )
        == []
    )


def test_a_draft_is_sent_by_its_draft_handle() -> None:
    assert suggested(
        list_mailbox_drafts_catalogue_manifest,
        send_mailbox_draft_catalogue_manifest,
        "mailbox_draft_id",
    ) == ["$steps.source.emails[0].mailbox_draft_id"]
