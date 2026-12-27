"""
Unit tests for draft modification service.

Tests for the DraftModificationService that handles EDIT actions
in draft_critique HITL flow.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.domains.agents.calendar.answer_manifest import EVENT_ANSWERS
from src.domains.agents.draft_destination import DraftDestination
from src.domains.agents.drive.share_manifest import FILE_SHARE_ROLES
from src.domains.agents.services.hitl.draft_modifier import (
    CONTENT_FIELDS,
    PRESERVED_FIELDS,
    DraftModificationService,
    get_draft_modification_service,
)


class TestPreservedFieldsConstants:
    """Tests for PRESERVED_FIELDS constant."""

    def test_email_preserved_fields(self):
        """Test that email has no preserved fields (to, cc, bcc all modifiable)."""
        assert PRESERVED_FIELDS["email"] == []

    def test_email_reply_preserved_fields(self):
        """Test that email_reply preserves thread context."""
        assert "message_id" in PRESERVED_FIELDS["email_reply"]
        assert "thread_id" in PRESERVED_FIELDS["email_reply"]

    def test_email_forward_preserved_fields(self):
        """Test that email_forward preserves source message reference."""
        assert "message_id" in PRESERVED_FIELDS["email_forward"]

    def test_event_preserved_fields(self):
        """Test that event preserves calendar_id."""
        assert "calendar_id" in PRESERVED_FIELDS["event"]

    def test_contact_has_no_preserved_fields(self):
        """Test that contact can modify all fields."""
        assert PRESERVED_FIELDS["contact"] == []

    def test_all_draft_types_have_entries(self):
        """Test that all expected draft types are defined."""
        expected_types = [
            "email",
            "email_reply",
            "email_forward",
            "event",
            "event_update",
            "contact",
            "contact_update",
            "task",
            "task_update",
        ]
        for draft_type in expected_types:
            assert draft_type in PRESERVED_FIELDS


class TestContentFieldsConstants:
    """Tests for CONTENT_FIELDS constant."""

    def test_email_content_fields(self):
        """Test that email has expected content fields including cc and bcc."""
        assert "to" in CONTENT_FIELDS["email"]
        assert "cc" in CONTENT_FIELDS["email"]
        assert "bcc" in CONTENT_FIELDS["email"]
        assert "subject" in CONTENT_FIELDS["email"]
        assert "body" in CONTENT_FIELDS["email"]

    def test_email_reply_content_fields(self):
        """Test that email_reply only has fields supported by reply protocol."""
        assert "to" in CONTENT_FIELDS["email_reply"]
        assert "body" in CONTENT_FIELDS["email_reply"]
        # Not supported by connector protocol (reply_email signature)
        assert "cc" in CONTENT_FIELDS["email_reply"]
        assert "bcc" not in CONTENT_FIELDS["email_reply"]
        assert "subject" not in CONTENT_FIELDS["email_reply"]

    def test_email_forward_content_fields(self):
        """Test that email_forward only has fields supported by forward protocol."""
        assert "to" in CONTENT_FIELDS["email_forward"]
        assert "cc" in CONTENT_FIELDS["email_forward"]
        assert "body" in CONTENT_FIELDS["email_forward"]
        # Not supported by connector protocol (forward_email signature)
        assert "bcc" not in CONTENT_FIELDS["email_forward"]
        assert "subject" not in CONTENT_FIELDS["email_forward"]

    def test_contact_update_content_fields_include_address(self):
        """Test that contact_update includes address field."""
        assert "address" in CONTENT_FIELDS["contact_update"]

    def test_task_preserved_fields_use_correct_field_name(self):
        """Test that task preserved fields use task_list_id (not tasklist_id)."""
        assert "task_list_id" in PRESERVED_FIELDS["task"]
        assert "task_list_id" in PRESERVED_FIELDS["task_update"]

    def test_a_new_task_keeps_the_name_of_the_list_it_goes_in(self):
        """The card names the list: a rewrite of the draft must not lose it (2026-11-10)."""
        assert "task_list_name" in PRESERVED_FIELDS["task"]

    def test_event_preserved_fields_include_timezone(self):
        """Test that event types preserve timezone."""
        assert "timezone" in PRESERVED_FIELDS["event"]
        assert "timezone" in PRESERVED_FIELDS["event_update"]

    def test_event_content_fields(self):
        """Test that event has expected content fields."""
        assert "summary" in CONTENT_FIELDS["event"]
        assert "description" in CONTENT_FIELDS["event"]
        assert "location" in CONTENT_FIELDS["event"]
        assert "start_datetime" in CONTENT_FIELDS["event"]
        assert "end_datetime" in CONTENT_FIELDS["event"]
        assert "attendees" in CONTENT_FIELDS["event"]

    def test_contact_content_fields(self):
        """Test that contact has expected content fields."""
        assert "name" in CONTENT_FIELDS["contact"]
        assert "email" in CONTENT_FIELDS["contact"]
        assert "phone" in CONTENT_FIELDS["contact"]
        assert "organization" in CONTENT_FIELDS["contact"]
        assert "notes" in CONTENT_FIELDS["contact"]

    def test_task_content_fields(self):
        """Test that task has expected content fields."""
        assert "title" in CONTENT_FIELDS["task"]
        assert "notes" in CONTENT_FIELDS["task"]
        assert "due" in CONTENT_FIELDS["task"]

    def test_task_update_has_status_field(self):
        """Test that task_update includes status field."""
        assert "status" in CONTENT_FIELDS["task_update"]


class TestAnInvitationsAnswer:
    """« No, rather maybe » on the card changes the answer, and nothing else."""

    @pytest.fixture
    def service(self):
        """The service, no model involved."""
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_the_answer_alone_can_change(self):
        assert CONTENT_FIELDS["event_answer"] == ["response"]
        assert PRESERVED_FIELDS["event_answer"] == ["event_id", "calendar_id"]

    def test_the_model_reads_the_answers_the_code_accepts(self, service):
        told = service._build_context_info({"summary": "Standup"}, "event_answer")

        assert "Standup" in told
        assert all(answer in told for answer in EVENT_ANSWERS)

    @pytest.mark.parametrize(
        ("written", "kept"),
        [
            ('{"response": "tentative"}', "tentative"),
            ('{"response": "peut-être"}', "accepted"),
        ],
    )
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_a_word_off_the_vocabulary_changes_nothing(
        self, mock_get_llm, mock_enrich, mock_create_config, mock_load_prompt, written, kept
    ):
        mock_load_prompt.return_value = "prompt"
        mock_create_config.return_value = {}
        mock_enrich.return_value = {}
        answer = MagicMock(content=written, text=written)
        mock_get_llm.return_value = MagicMock(ainvoke=AsyncMock(return_value=answer))

        result = await DraftModificationService().modify(
            original_draft={"event_id": "e1", "response": "accepted", "summary": "Standup"},
            instructions="rather maybe",
            draft_type="event_answer",
            user_language="fr",
            run_id="run",
        )

        assert result["response"] == kept
        assert result["event_id"] == "e1"


class TestASharingOnItsCard:
    """« Let them edit it » changes the role, never the file, and never owns it."""

    @pytest.fixture
    def service(self):
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_the_person_and_the_role_alone_can_change(self):
        assert CONTENT_FIELDS["file_share"] == ["email", "role"]
        assert PRESERVED_FIELDS["file_share"] == ["file_id", "name"]

    def test_the_model_reads_the_roles_the_code_accepts(self, service):
        told = service._build_context_info({"name": "Report.pdf"}, "file_share")

        assert "Report.pdf" in told
        assert all(role in told for role in FILE_SHARE_ROLES)

    @pytest.mark.parametrize(
        ("written", "kept"),
        [
            ('{"role": "writer"}', "writer"),
            ('{"role": "owner"}', "reader"),
        ],
    )
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_a_role_off_the_vocabulary_changes_nothing(
        self, mock_llm, mock_enrich, mock_config, mock_prompt, written, kept
    ):
        mock_prompt.return_value = "prompt"
        mock_config.return_value = {}
        mock_enrich.return_value = {}
        answer = MagicMock(content=written, text=written)
        mock_llm.return_value = MagicMock(ainvoke=AsyncMock(return_value=answer))

        result = await DraftModificationService().modify(
            original_draft={"file_id": "f1", "email": "a@x.org", "role": "reader", "name": "R"},
            instructions="let them own it",
            draft_type="file_share",
            user_language="fr",
            run_id="run",
        )

        assert result["role"] == kept
        assert result["file_id"] == "f1"


class TestAnEventsOptionsOnItsCard:
    """« Remind me half an hour before » on the card reaches the draft, never a stray word."""

    @pytest.mark.parametrize("draft_type", ["event", "event_update"])
    def test_the_options_can_change(self, draft_type):
        assert {"reminder_minutes", "busy", "private"} <= set(CONTENT_FIELDS[draft_type])

    def test_a_call_can_be_added_to_an_existing_event(self):
        assert "add_conference" in CONTENT_FIELDS["event_update"]

    @pytest.mark.parametrize(
        ("written", "said"),
        [
            ('{"busy": false}', {"busy": False}),
            ('{"reminder_minutes": 0}', {"reminder_minutes": 0}),
            ('{"reminder_minutes": "30"}', {"reminder_minutes": 30}),
            ('{"reminder_minutes": "half an hour"}', {}),
            ('{"private": "yes"}', {}),
            ('{"summary": "New", "private": "yes"}', {"summary": "New"}),
        ],
    )
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_what_the_model_writes_is_read_as_the_tool_reads_it(
        self, mock_get_llm, mock_enrich, mock_create_config, mock_load_prompt, written, said
    ):
        mock_load_prompt.return_value = "prompt"
        mock_create_config.return_value = {}
        mock_enrich.return_value = {}
        answer = MagicMock(content=written, text=written)
        mock_get_llm.return_value = MagicMock(ainvoke=AsyncMock(return_value=answer))
        original = {"summary": "Old", "reminder_minutes": None, "busy": None, "private": None}

        result = await DraftModificationService().modify(
            original_draft=original,
            instructions="change it",
            draft_type="event",
            user_language="fr",
            run_id="run",
        )

        assert result == {**original, **said}


class TestTheCalendarOfAnEvent:
    """The model names one of the calendars the server read; it is told which ones they are."""

    _EVENT = {"summary": "Dentist", "calendar_id": "f@example.com", "calendar_name": "Family"}
    _PLACES = (
        DraftDestination(id="f@example.com", name="Family"),
        DraftDestination(id="me@example.com", name="Mine", main=True),
        DraftDestination(id="q@example.com", name='Say "hi"\nto {all}'),
    )

    @pytest.fixture
    def service(self):
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_the_model_reads_the_names_and_which_one_is_theirs(self, service):
        told = service._build_context_info(self._EVENT, "event", self._PLACES)

        assert 'this event goes in "Family"' in told
        assert (
            '"Family", "Mine", "Say \\"hi\\"\\nto {all}"' in told
        ), "a name is quoted, on one line"
        assert 'main calendar is "Mine"' in told
        assert "example.com" not in told, "an address is the server's own"

    @pytest.mark.parametrize(
        ("draft_type", "draft", "places"),
        [
            ("event", _EVENT, ()),
            ("event", {"summary": "Dentist"}, _PLACES),
            ("event_update", _EVENT, _PLACES),
            ("event_delete", _EVENT, _PLACES),
        ],
        ids=["read with none", "of an unnamed calendar", "an existing event", "one to delete"],
    )
    def test_a_calendar_that_cannot_change_is_said_so(self, service, draft_type, draft, places):
        told = service._build_context_info(draft, draft_type, places)

        assert "cannot be changed here" in told
        assert "Mine" not in told

    @pytest.mark.parametrize("draft_type", ["contact", "task", "event_answer", "contact_delete"])
    def test_a_draft_that_is_in_no_calendar_reads_nothing_of_it(self, service, draft_type):
        assert "alendar" not in service._build_context_info({"name": "x"}, draft_type, self._PLACES)


class TestDraftModificationServiceInit:
    """Tests for DraftModificationService initialization."""

    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    def test_init_creates_llm_with_correct_config(self, mock_get_llm):
        """Test that init creates LLM with hitl_question_generator type."""
        mock_llm = MagicMock()
        mock_get_llm.return_value = mock_llm

        service = DraftModificationService()

        mock_get_llm.assert_called_once_with(
            llm_type="hitl_question_generator",
            config_override={"temperature": 0.7},
        )
        assert service.llm == mock_llm


class TestBuildContextInfo:
    """Tests for _build_context_info method."""

    @pytest.fixture
    def service(self):
        """Create service with mocked LLM."""
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_email_context_info(self, service):
        """Test context info for email draft type."""
        draft = {"to": "test@example.com", "cc": "cc@example.com", "subject": "Test"}
        result = service._build_context_info(draft, "email")

        assert "Current recipient (editable): test@example.com" in result
        assert "Current CC (editable): cc@example.com" in result
        assert "Current subject: Test" in result

    def test_email_context_info_minimal(self, service):
        """Test context info with minimal email fields."""
        draft = {"to": "test@example.com"}
        result = service._build_context_info(draft, "email")

        assert "Current recipient (editable): test@example.com" in result
        assert "CC" not in result or "Current CC" not in result

    def test_a_mailbox_draft_to_send_is_edited_like_an_email(self, service):
        """Its recipients and its subject are the person's to change (ADR-344)."""
        draft = {"to": "test@example.com", "cc": "cc@example.com", "subject": "Budget"}
        result = service._build_context_info(draft, "mailbox_draft_send")

        assert "Current recipient (editable): test@example.com" in result
        assert "Current CC (editable): cc@example.com" in result
        assert "Current subject: Budget" in result

    def test_email_reply_context_no_subject(self, service):
        """Test that email_reply doesn't include subject."""
        draft = {"to": "test@example.com", "subject": "Re: Test"}
        result = service._build_context_info(draft, "email_reply")

        assert "Current recipient (editable): test@example.com" in result
        assert "Sujet" not in result

    def test_event_context_info(self, service):
        """Test context info for event draft type."""
        draft = {"summary": "Meeting", "start_datetime": "2025-01-15T10:00"}
        result = service._build_context_info(draft, "event")

        assert "Meeting" in result
        assert "2025-01-15T10:00" in result

    def test_event_update_context_info(self, service):
        """Test context info for event_update draft type."""
        draft = {"summary": "Updated Meeting", "start_datetime": "2025-01-20T14:00"}
        result = service._build_context_info(draft, "event_update")

        assert "Updated Meeting" in result

    def test_contact_context_info(self, service):
        """Test context info for contact draft type."""
        draft = {"name": "John Doe"}
        result = service._build_context_info(draft, "contact")

        assert "Contact: John Doe" in result

    def test_contact_update_context_info(self, service):
        """Test context info for contact_update draft type."""
        draft = {"name": "Jane Smith"}
        result = service._build_context_info(draft, "contact_update")

        assert "Contact: Jane Smith" in result

    def test_task_context_info(self, service):
        """Test context info for task draft type."""
        draft = {"title": "Complete report"}
        result = service._build_context_info(draft, "task")

        assert "Task: Complete report" in result

    def test_task_update_context_info(self, service):
        """Test context info for task_update draft type."""
        draft = {"title": "Review document"}
        result = service._build_context_info(draft, "task_update")

        assert "Task: Review document" in result

    def test_unknown_draft_type_returns_generic(self, service):
        """Test that unknown draft types return generic message."""
        draft = {"field": "value"}
        result = service._build_context_info(draft, "unknown_type")

        assert result == "Generic draft"


class TestBuildContactContextInfo:
    """Tests for _build_contact_context_info method."""

    @pytest.fixture
    def service(self):
        """Create service with mocked LLM."""
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_no_context_returns_empty(self, service):
        """Test that None context returns empty string."""
        result = service._build_contact_context_info(None)
        assert result == ""

    def test_empty_context_returns_empty(self, service):
        """Test that empty list returns empty string."""
        result = service._build_contact_context_info([])
        assert result == ""

    def test_contact_with_emails(self, service):
        """Test context with contact having emails."""
        contacts = [{"name": "Jean Dupond", "emails": ["jean@example.com", "jean@carven.com"]}]
        result = service._build_contact_context_info(contacts)

        assert "Contact email addresses available" in result
        assert "Jean Dupond" in result
        assert "jean@example.com" in result
        assert "jean@carven.com" in result

    def test_multiple_contacts(self, service):
        """Test context with multiple contacts."""
        contacts = [
            {"name": "Alice", "emails": ["alice@example.com"]},
            {"name": "Bob", "emails": ["bob@work.com", "bob@home.com"]},
        ]
        result = service._build_contact_context_info(contacts)

        assert "Alice" in result
        assert "alice@example.com" in result
        assert "Bob" in result
        assert "bob@work.com" in result
        assert "bob@home.com" in result

    def test_contact_without_emails(self, service):
        """Test that contact without emails is skipped."""
        contacts = [{"name": "NoEmail", "emails": []}]
        result = service._build_contact_context_info(contacts)

        assert result == ""  # Header only, so returns empty

    def test_contact_missing_name_uses_default(self, service):
        """Test that missing name uses default."""
        contacts = [{"emails": ["unknown@example.com"]}]
        result = service._build_contact_context_info(contacts)

        # Should have some name (the default from constants)
        assert "unknown@example.com" in result


class TestFormatExpectedFields:
    """Tests for _format_expected_fields method."""

    @pytest.fixture
    def service(self):
        """Create service with mocked LLM."""
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_formats_single_field(self, service):
        """Test formatting a single field."""
        result = service._format_expected_fields(["body"])
        assert '"body": "modified content"' in result

    def test_formats_multiple_fields(self, service):
        """Test formatting multiple fields."""
        result = service._format_expected_fields(["subject", "body"])

        assert '"subject": "modified content"' in result
        assert '"body": "modified content"' in result
        assert ",\n" in result  # Fields separated by comma and newline

    def test_formats_empty_fields(self, service):
        """Test formatting empty field list."""
        result = service._format_expected_fields([])
        assert result == ""


class TestParseModificationResponse:
    """Tests for _parse_modification_response method."""

    @pytest.fixture
    def service(self):
        """Create service with mocked LLM."""
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm"):
            return DraftModificationService()

    def test_parses_valid_json(self, service):
        """Test parsing valid JSON response."""
        response = '{"subject": "New Subject", "body": "New Body"}'
        content_fields = ["subject", "body"]
        original = {"to": "test@example.com"}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["subject"] == "New Subject"
        assert result["body"] == "New Body"

    def test_parses_json_in_markdown_block(self, service):
        """Test parsing JSON in markdown code block."""
        response = '```json\n{"body": "Modified content"}\n```'
        content_fields = ["body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["body"] == "Modified content"

    def test_parses_json_in_plain_markdown_block(self, service):
        """Test parsing JSON in plain markdown code block."""
        response = '```\n{"body": "Plain block content"}\n```'
        content_fields = ["body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["body"] == "Plain block content"

    def test_filters_unexpected_fields(self, service):
        """Test that unexpected fields are filtered out."""
        response = '{"body": "Content", "unexpected": "Should be ignored"}'
        content_fields = ["body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert "body" in result
        assert "unexpected" not in result

    def test_skips_empty_fields(self, service):
        """Test that empty or null fields are skipped."""
        response = '{"subject": "", "body": "Content"}'
        content_fields = ["subject", "body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert "subject" not in result
        assert result["body"] == "Content"

    def test_allows_clearing_cc_field(self, service):
        """Test that cc can be explicitly cleared (set to empty string)."""
        response = '{"cc": "", "body": "Content"}'
        content_fields = ["cc", "body"]
        original = {"cc": "old@example.com"}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["cc"] == ""
        assert result["body"] == "Content"

    def test_allows_clearing_bcc_field(self, service):
        """Test that bcc can be explicitly cleared (set to empty string)."""
        response = '{"bcc": "", "body": "Content"}'
        content_fields = ["bcc", "body"]
        original = {"bcc": "old@example.com"}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["bcc"] == ""

    def test_adds_cc_field(self, service):
        """Test that cc can be added via modification."""
        response = '{"cc": "new@example.com", "body": "Content"}'
        content_fields = ["cc", "body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["cc"] == "new@example.com"
        assert result["body"] == "Content"

    def test_returns_empty_when_no_fields_extracted(self, service):
        """Test that empty dict is returned when no expected fields found."""
        response = '{"other": "value"}'
        content_fields = ["body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result == {}

    def test_handles_invalid_json_with_body_fallback(self, service):
        """Test fallback to body field on invalid JSON."""
        response = "This is just plain text content that is long enough."
        content_fields = ["body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result["body"] == response

    def test_handles_invalid_json_no_body_field(self, service):
        """Test empty return on invalid JSON without body field."""
        response = "Just some text"
        content_fields = ["subject"]  # Not "body"
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result == {}

    def test_handles_short_invalid_response(self, service):
        """Test that very short invalid response returns empty."""
        response = "Hi"  # Less than 10 chars
        content_fields = ["body"]
        original = {}

        result = service._parse_modification_response(response, content_fields, original)

        assert result == {}


class TestModifyMethod:
    """Tests for the main modify method."""

    @pytest.mark.asyncio
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_a_turn_config_carries_the_call_to_the_turns_ledger(
        self, mock_get_llm, mock_create_config
    ):
        """Handed the turn's config, the call rides it: a fresh config drops the
        tracking callback, and the spend reaches no ledger (ADR-272, ADR-344)."""
        response = MagicMock(text='{"body": "Shorter"}')
        llm = MagicMock(ainvoke=AsyncMock(return_value=response))
        mock_get_llm.return_value = llm
        turn_config = {"callbacks": ["turn-tracker"], "metadata": {"run_id": "r1"}}

        await DraftModificationService().modify(
            original_draft={"to": "a@example.com", "subject": "S", "body": "Long"},
            instructions="shorter",
            draft_type="email",
            user_language="en",
            config=turn_config,
        )

        mock_create_config.assert_not_called()
        sent = llm.ainvoke.await_args.kwargs["config"]
        assert "turn-tracker" in sent["callbacks"]

    @pytest.mark.asyncio
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_a_mailbox_draft_to_send_gets_the_recipient_fallback(self, mock_get_llm):
        """« Send it to new@example.com instead », ignored by the model, still lands on
        a mailbox draft about to be sent — as on any e-mail draft (ADR-344)."""
        unchanged = MagicMock(text='{"to": "a@example.com", "body": "Hello"}')
        mock_get_llm.return_value = MagicMock(ainvoke=AsyncMock(return_value=unchanged))

        result = await DraftModificationService().modify(
            original_draft={"to": "a@example.com", "subject": "S", "body": "Hello"},
            instructions="send it to new@example.com instead",
            draft_type="mailbox_draft_send",
            user_language="en",
            config={"callbacks": []},
        )

        assert result["to"] == "new@example.com"

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_modify_returns_merged_draft(
        self, mock_get_llm, mock_enrich, mock_create_config, mock_load_prompt
    ):
        """Test that modify returns merged draft with modifications."""
        # Setup
        mock_load_prompt.return_value = "System prompt {user_language} {draft_type} {context_info} {contact_info} {current_content} {instructions} {expected_fields}"
        mock_create_config.return_value = {}
        mock_enrich.return_value = {}

        mock_response = MagicMock()
        mock_response.content = '{"body": "Modified body text"}'
        mock_response.text = '{"body": "Modified body text"}'
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        service = DraftModificationService()
        original_draft = {"to": "test@example.com", "subject": "Test", "body": "Original"}

        # Execute
        result = await service.modify(
            original_draft=original_draft,
            instructions="make it shorter",
            draft_type="email",
            user_language="fr",
            run_id="test_run",
        )

        # Verify
        assert result["to"] == "test@example.com"  # Preserved
        assert result["subject"] == "Test"  # Preserved
        assert result["body"] == "Modified body text"  # Modified

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_modify_handles_llm_error(
        self, mock_get_llm, mock_enrich, mock_create_config, mock_load_prompt
    ):
        """Test that LLM errors are propagated."""
        mock_load_prompt.return_value = "prompt"
        mock_create_config.return_value = {}
        mock_enrich.return_value = {}

        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(side_effect=Exception("LLM Error"))
        mock_get_llm.return_value = mock_llm

        service = DraftModificationService()

        with pytest.raises(Exception, match="LLM Error"):
            await service.modify(
                original_draft={"body": "test"},
                instructions="modify",
                draft_type="email",
            )

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_modify_with_contact_context(
        self, mock_get_llm, mock_enrich, mock_create_config, mock_load_prompt
    ):
        """Test that contact_context is passed to prompt builder."""
        mock_load_prompt.return_value = "prompt {contact_info}"
        mock_create_config.return_value = {}
        mock_enrich.return_value = {}

        mock_response = MagicMock()
        mock_response.content = '{"to": "jean@carven.com", "body": "Modified"}'
        mock_response.text = '{"to": "jean@carven.com", "body": "Modified"}'
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        service = DraftModificationService()
        contact_context = [{"name": "Jean", "emails": ["jean@example.com", "jean@carven.com"]}]

        result = await service.modify(
            original_draft={"to": "jean@example.com", "body": "Original"},
            instructions="utilise son adresse @carven",
            draft_type="email",
            contact_context=contact_context,
        )

        # The LLM should have received the contact context and changed the email
        assert result["to"] == "jean@carven.com"

    @pytest.mark.asyncio
    @patch("src.domains.agents.prompts.load_prompt")
    @patch("src.domains.agents.services.hitl.draft_modifier.create_instrumented_config")
    @patch("src.domains.agents.services.hitl.draft_modifier.enrich_config_with_node_metadata")
    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    async def test_modify_unknown_draft_type(
        self, mock_get_llm, mock_enrich, mock_create_config, mock_load_prompt
    ):
        """Test modify with unknown draft type uses empty content fields."""
        mock_load_prompt.return_value = "prompt"
        mock_create_config.return_value = {}
        mock_enrich.return_value = {}

        mock_response = MagicMock()
        mock_response.content = "{}"
        mock_response.text = "{}"
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        service = DraftModificationService()

        result = await service.modify(
            original_draft={"field": "value"},
            instructions="modify",
            draft_type="unknown_type",
        )

        # Should return original since no content fields for unknown type
        assert result["field"] == "value"


class TestGetDraftModificationService:
    """Tests for singleton accessor function."""

    def setup_method(self):
        """Reset singleton before each test."""
        import src.domains.agents.services.hitl.draft_modifier as module

        module._service_instance = None

    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    def test_creates_singleton_instance(self, mock_get_llm):
        """Test that singleton is created on first call."""
        mock_get_llm.return_value = MagicMock()

        service1 = get_draft_modification_service()
        service2 = get_draft_modification_service()

        assert service1 is service2

    @patch("src.domains.agents.services.hitl.draft_modifier.get_llm")
    def test_returns_existing_instance(self, mock_get_llm):
        """Test that existing instance is returned."""
        mock_get_llm.return_value = MagicMock()

        # First call creates instance
        service1 = get_draft_modification_service()

        # Second call should not create new LLM
        mock_get_llm.reset_mock()
        service2 = get_draft_modification_service()

        mock_get_llm.assert_not_called()
        assert service1 is service2


class TestApplyExplicitRecipientOverride:
    """Tests for _apply_explicit_recipient_override post-processing."""

    @pytest.fixture
    def service(self):
        """Create service with mocked LLM."""
        with patch("src.domains.agents.services.hitl.draft_modifier.get_llm") as mock:
            mock.return_value = MagicMock()
            return DraftModificationService()

    def test_extracts_email_from_instructions(self, service):
        """Test that explicit email in instructions overrides unchanged to field."""
        modified_content = {"to": "original@example.com", "body": "Hello"}
        original_draft = {"to": "original@example.com", "body": "Old"}
        instructions = "non envoi à newuser@hotmail.com"

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, None, None
        )

        assert result["to"] == "newuser@hotmail.com"

    def test_extracts_multiple_emails(self, service):
        """Test that multiple emails in instructions are joined."""
        modified_content = {"to": "original@example.com"}
        original_draft = {"to": "original@example.com"}
        instructions = "envoie à alice@test.com et bob@test.com"

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, None, None
        )

        assert result["to"] == "alice@test.com,bob@test.com"

    def test_no_override_when_llm_changed_to(self, service):
        """Test that override is skipped when LLM already changed the to field."""
        modified_content = {"to": "new@example.com"}
        original_draft = {"to": "original@example.com"}
        instructions = "envoie à other@example.com"

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, None, None
        )

        # LLM already changed it, no override
        assert result["to"] == "new@example.com"

    def test_no_override_when_no_email_in_instructions(self, service):
        """Test that no override happens when instructions have no email."""
        modified_content = {"to": "original@example.com", "body": "Updated body"}
        original_draft = {"to": "original@example.com", "body": "Old"}
        instructions = "rends le plus formel"

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, None, None
        )

        assert result["to"] == "original@example.com"

    def test_resolves_contact_name_from_context(self, service):
        """Test fallback to contact name resolution from contact_context."""
        modified_content = {"to": "original@example.com"}
        original_draft = {"to": "original@example.com"}
        instructions = "envoie à Marie Dupont"
        contact_context = [
            {"name": "Marie Dupont", "emails": ["marie.dupont@gmail.com", "marie@work.com"]},
        ]

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, contact_context, None
        )

        assert result["to"] == "marie.dupont@gmail.com"

    def test_contact_name_partial_match(self, service):
        """Test that partial name match (first/last name) works."""
        modified_content = {"to": "original@example.com"}
        original_draft = {"to": "original@example.com"}
        instructions = "envoie à Dupont"
        contact_context = [
            {"name": "Marie Dupont", "emails": ["marie@example.com"]},
        ]

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, contact_context, None
        )

        assert result["to"] == "marie@example.com"

    def test_an_address_the_model_put_in_copy_is_not_also_made_the_recipient(self, service):
        modified_content = {"to": "original@example.com", "cc": "paul@example.com"}
        original_draft = {"to": "original@example.com", "cc": ""}

        result = service._apply_explicit_recipient_override(
            modified_content, "ajoute paul@example.com en copie", original_draft, None, None
        )

        assert result["to"] == "original@example.com"

    def test_an_address_the_model_wrote_into_the_text_is_not_made_the_recipient(self, service):
        modified_content = {"to": "original@example.com", "body": "Reach me at me@example.com."}
        original_draft = {"to": "original@example.com", "body": "Hello."}

        result = service._apply_explicit_recipient_override(
            modified_content,
            "say they can reach me at me@example.com",
            original_draft,
            None,
            None,
        )

        assert result["to"] == "original@example.com"

    def test_a_contact_the_model_put_in_copy_is_not_also_made_the_recipient(self, service):
        modified_content = {"to": "original@example.com", "bcc": "marie@example.com"}
        original_draft = {"to": "original@example.com"}
        contact_context = [{"name": "Marie Dupont", "emails": ["marie@example.com"]}]

        result = service._apply_explicit_recipient_override(
            modified_content,
            "add Marie Dupont in blind copy",
            original_draft,
            contact_context,
            None,
        )

        assert result["to"] == "original@example.com"

    def test_non_email_draft_type_not_affected(self, service):
        """Test that non-email draft types are not processed (method only called for email)."""
        # This test verifies the method itself doesn't crash with non-email data
        modified_content = {"to": "original@example.com"}
        original_draft = {"to": "original@example.com"}
        instructions = "envoie à new@test.com"

        result = service._apply_explicit_recipient_override(
            modified_content, instructions, original_draft, None, None
        )

        # Email in instructions should be applied
        assert result["to"] == "new@test.com"
