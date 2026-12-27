"""What a mail search asks the mailbox, and which side of it (``emails/mail_query``).

``normalize_gmail_query`` rewrites every search of the chat's mail tool. It decides the
SCOPE (received vs sent vs inbox), whether the reading asks for the person's RECEIVED mail
alone, and whether **trashed** mail is included. None of it raises on a wrong outcome: a
regression silently changes the result set. Pure (no connector, no network).
"""

from __future__ import annotations

import pytest

from src.domains.agents.emails.mail_query import normalize_gmail_query

pytestmark = pytest.mark.unit


# ============================================================================
# normalize_gmail_query — scope (received / sent / inbox)
# ============================================================================


class TestNormalizeGmailQueryScope:
    def test_plain_query_asks_for_received_mail_without_dropping_notes_to_oneself(
        self,
    ) -> None:
        """No scope operator → the person's RECEIVED mail. Gmail keeps a message the
        person sent themselves ONCE, labelled SENT and INBOX: ``-in:sent`` dropped it,
        so « received » is the reading's side (the door sets aside mail sent to others
        alone), never an operator (owner's rule, 2026-12-26)."""
        result = normalize_gmail_query("from:john")
        assert result.received_only
        assert "-in:sent" not in result.text
        assert "-in:draft" in result.text

    def test_existing_in_operator_preserves_scope(self) -> None:
        """An explicit in:/label: scope must never be overridden."""
        result = normalize_gmail_query("from:john in:inbox")
        assert "-in:sent" not in result.text
        assert "in:inbox" in result.text
        assert not result.received_only

    def test_existing_label_operator_preserves_scope(self) -> None:
        result = normalize_gmail_query("label:starred")
        assert "-in:sent" not in result.text
        assert not result.received_only

    @pytest.mark.parametrize(
        ("raw", "expected_fragment"),
        [
            ("inbox", "label:inbox"),  # the inbox IS the inbox
            ("received", "label:inbox"),  # what a person calls their received mail (ADR-287)
            ("sent", "in:sent"),
        ],
    )
    def test_llm_error_normalizations(self, raw: str, expected_fragment: str) -> None:
        """Whole-query search terms the LLM emits instead of operators."""
        result = normalize_gmail_query(raw)
        assert expected_fragment in result.text
        assert "-in:sent" not in result.text
        assert not result.received_only

    def test_sent_normalization_does_not_exclude_sent(self) -> None:
        """'sent' → in:sent, and the received-scope default must NOT also fire."""
        result = normalize_gmail_query("sent")
        assert "in:sent" in result.text
        assert "-in:sent" not in result.text
        assert not result.received_only

    def test_empty_query_is_a_listing_of_the_inbox(self) -> None:
        """No query is « my latest emails »: the inbox, never « everything but
        sent » — measured 2026-09-15, the pipeline listed archived mail while
        ReAct listed the inbox for the same words (ADR-287). The inbox holds the
        person's notes to themselves: nothing of it is set aside."""
        result = normalize_gmail_query("")
        assert "label:inbox" in result.text
        assert "-in:sent" not in result.text
        assert not result.received_only

    def test_a_search_without_scope_still_reaches_archived_mail(self) -> None:
        """A needle (« from:john ») may sit in an archived thread: drafts are
        excluded, the rest is searched, the person's received side kept."""
        result = normalize_gmail_query("from:john")
        assert "label:inbox" not in result.text
        assert "-in:draft" in result.text
        assert result.received_only

    @pytest.mark.parametrize("negation", ["-in:sent", "-label:sent", "-in:SENT", "-label:SENT"])
    def test_an_exclusion_of_sent_mail_reads_as_the_received_side(self, negation: str) -> None:
        """A model that writes ``-in:sent`` means « what I received »: on Gmail the
        operator would drop the notes the person sent themselves, so it becomes the
        reading's side, wherever no folder is named."""
        result = normalize_gmail_query(f"is:unread {negation}")
        assert result.received_only
        assert "sent" not in result.text.lower().replace("is:unread", "")
        assert "is:unread" in result.text

    def test_a_folder_named_keeps_its_exclusions_as_written(self) -> None:
        """Outlook and iCloud read every folder for ``in:anywhere`` and set a negated one
        aside by folder: an exclusion beside a named folder is left as written."""
        result = normalize_gmail_query("devis in:anywhere -in:sent")
        assert "in:anywhere" in result.text
        assert "-in:sent" in result.text
        assert not result.received_only

    @pytest.mark.parametrize("grouped", ["(in:inbox) devis", "devis {label:work}"])
    def test_a_folder_named_inside_a_group_is_a_folder_named(self, grouped: str) -> None:
        """Gmail groups terms in braces and parentheses: a folder named there is named."""
        result = normalize_gmail_query(grouped)
        assert not result.received_only
        assert "-in:draft" not in result.text

    def test_the_persons_own_mail_is_never_read_as_received(self) -> None:
        """``from:me`` asks for what the person sent: the received default would answer
        nothing of it (it used to add ``-in:sent``, so the search found none)."""
        result = normalize_gmail_query("from:me to:paul")
        assert not result.received_only
        assert "-in:sent" not in result.text
        assert "-in:draft" in result.text


# ============================================================================
# normalize_gmail_query — TRASH exclusion (silent data-exposure surface)
# ============================================================================


class TestNormalizeGmailQueryTrash:
    def test_trash_is_excluded_by_default(self) -> None:
        assert "-in:trash" in normalize_gmail_query("from:john").text

    @pytest.mark.parametrize("operator_query", ["in:trash", "label:trash", "label:TRASH"])
    def test_explicit_trash_operator_is_honoured(self, operator_query: str) -> None:
        """The operator form is what the tool teaches the LLM to emit for
        "corbeille"/"trash"/"deleted" — it must keep trash in scope."""
        result = normalize_gmail_query(operator_query)
        assert "-in:trash" not in result.text

    @pytest.mark.parametrize(
        "content_query",
        [
            "deleted invoices",
            "subject:trash collection",
            "from:john deleted files",
            "subject:deleted",
        ],
    )
    def test_content_words_do_not_disable_trash_exclusion(self, content_query: str) -> None:
        """Regression: a CONTENT word ('deleted', 'trash') inside a legitimate
        search must not silently pull trashed mail into the results.

        Before the fix, GMAIL_TRASH_KEYWORDS matched these bare words as
        substrings, so ``-in:trash`` was dropped and deleted messages surfaced
        as if they were live mail — with no error anywhere.
        """
        assert "-in:trash" in normalize_gmail_query(content_query).text

    @pytest.mark.parametrize("bare", ["trash", "deleted"])
    def test_bare_trash_word_as_whole_query_maps_to_operator(self, bare: str) -> None:
        """A whole-query 'trash'/'deleted' is the natural-language ask for the
        trash folder — normalized to the operator (same pattern as 'sent')."""
        result = normalize_gmail_query(bare)
        assert "in:trash" in result.text
        assert "-in:trash" not in result.text


# ============================================================================
# normalize_gmail_query — quotes & dates
# ============================================================================


class TestNormalizeGmailQueryQuotesAndDate:
    def test_enclosing_quotes_are_stripped(self) -> None:
        assert normalize_gmail_query('"from:john"').text.startswith("from:john")

    def test_inner_phrase_quotes_are_preserved(self) -> None:
        """Gmail phrase syntax (subject:"exact phrase") must survive."""
        result = normalize_gmail_query('subject:"exact phrase"')
        assert 'subject:"exact phrase"' in result.text

    @pytest.mark.parametrize("raw", ["", "in:inbox", "from:john", "invoice in:anywhere"])
    def test_no_date_window_the_person_never_stated_is_added(self, raw: str) -> None:
        """« My 5 latest e-mails » is the five latest, however old: an unstated window
        (90 days until 2026-12-26) answered fewer on a quiet mailbox and said it as all,
        and a search never found an older message. ``max_results`` bounds the size."""
        result = normalize_gmail_query(raw)
        for operator in ("after:", "before:", "newer_than:", "older_than:"):
            assert operator not in result.text

    @pytest.mark.parametrize(
        "dated_query",
        [
            "after:2026/01/01 from:x",
            "before:2026/01/01",
            "newer_than:7d",
            "older_than:7d",
        ],
    )
    def test_a_stated_date_is_kept_as_written(self, dated_query: str) -> None:
        result = normalize_gmail_query(dated_query)
        assert dated_query in result.text
        assert result.text.count("after:") == dated_query.count("after:")
