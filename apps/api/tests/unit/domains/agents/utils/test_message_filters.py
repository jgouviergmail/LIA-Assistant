"""
Unit tests for message filtering utilities.

Tests for filtering and processing message lists
in different contexts (response generation, agent input, tool context, etc.).
"""

from unittest.mock import patch

import pytest
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    SystemMessage,
    ToolMessage,
)

from src.core.constants import CONTEXT_RESULTS_DISPLAYED_PLACEHOLDER
from src.domains.agents.utils.message_filters import (
    _extract_text_before_html,
    current_turn_responses,
    drop_current_turn_responses,
    enforce_tool_message_pairing,
    extract_system_messages,
    filter_by_message_types,
    filter_conversational_messages,
    filter_for_llm_context,
    filter_tool_messages,
    remove_orphan_tool_messages,
    sanitize_stale_dangling_tool_calls,
    split_messages_by_turn,
)
from src.infrastructure.observability.metrics_langgraph import (
    langgraph_history_repairs_total,
)

# ============================================================================
# Test fixtures
# ============================================================================


@pytest.fixture
def simple_human_message():
    """Simple user message."""
    return HumanMessage(content="Bonjour")


@pytest.fixture
def simple_ai_message():
    """Simple AI message without tool calls."""
    return AIMessage(content="Bonjour! Comment puis-je vous aider?")


@pytest.fixture
def ai_message_with_tool_calls():
    """AI message with tool calls."""
    return AIMessage(
        content="",
        tool_calls=[{"id": "call_123", "name": "search_contacts", "args": {"query": "jean"}}],
    )


@pytest.fixture
def tool_message():
    """Tool result message."""
    return ToolMessage(
        content='{"results": [{"name": "Jean Dupont"}]}',
        tool_call_id="call_123",
    )


@pytest.fixture
def orphan_tool_message():
    """Tool message without corresponding AI message."""
    return ToolMessage(
        content='{"results": []}',
        tool_call_id="call_orphan_999",
    )


@pytest.fixture
def system_message():
    """System message."""
    return SystemMessage(content="You are a helpful assistant.")


@pytest.fixture
def internal_system_message():
    """Internal system marker message."""
    return SystemMessage(content="__PLAN_REJECTED__")


@pytest.fixture
def ai_message_with_html():
    """AI message containing HTML card with single quotes."""
    return AIMessage(
        content="Voici les contacts!\n\n<div class='lia-card'><p>Jean Dupont</p></div>"
    )


@pytest.fixture
def ai_message_html_double_quotes():
    """AI message with HTML using double quotes for class."""
    return AIMessage(content='<div class="lia-card"><p>Content</p></div>')


@pytest.fixture
def full_conversation():
    """Complete conversation with various message types."""
    return [
        SystemMessage(content="You are a helpful assistant."),
        HumanMessage(content="Recherche les contacts de jean"),
        AIMessage(
            content="",
            tool_calls=[{"id": "call_1", "name": "search_contacts", "args": {}}],
        ),
        ToolMessage(content='{"results": ["Jean Dupont"]}', tool_call_id="call_1"),
        AIMessage(content="J'ai trouvé Jean Dupont."),
        HumanMessage(content="Envoie-lui un email"),
        AIMessage(
            content="",
            tool_calls=[{"id": "call_2", "name": "send_email", "args": {}}],
        ),
        ToolMessage(content='{"status": "sent"}', tool_call_id="call_2"),
        AIMessage(content="Email envoyé!"),
    ]


# ============================================================================
# Tests for _extract_text_before_html
# ============================================================================


class TestExtractTextBeforeHtml:
    """Tests for _extract_text_before_html() helper."""

    def test_extracts_text_before_html_div(self):
        """Test extraction of text before div tag."""
        content = "Here is the result!\n\n<div class='lia-card'>Content</div>"
        result = _extract_text_before_html(content)
        assert result == "Here is the result!"

    def test_extracts_text_before_any_html_tag(self):
        """Test extraction before any HTML tag."""
        content = "Weather report:\n<span>Data</span>"
        result = _extract_text_before_html(content)
        assert result == "Weather report:"

    def test_returns_empty_if_starts_with_html(self):
        """Test returns empty string if content starts with HTML."""
        content = "<div class='lia-card'>Content</div>"
        result = _extract_text_before_html(content)
        assert result == ""

    def test_returns_full_content_if_no_html(self):
        """Test returns full content if no HTML present."""
        content = "Just plain text response"
        result = _extract_text_before_html(content)
        assert result == "Just plain text response"

    def test_strips_whitespace(self):
        """Test that result is stripped of whitespace."""
        content = "  Text with spaces  \n\n<div>HTML</div>"
        result = _extract_text_before_html(content)
        assert result == "Text with spaces"

    def test_handles_multiple_html_tags(self):
        """Test extraction stops at first HTML tag."""
        content = "Intro\n<div>First</div>\n<span>Second</span>"
        result = _extract_text_before_html(content)
        assert result == "Intro"

    def test_handles_empty_string(self):
        """Test handling empty string input."""
        result = _extract_text_before_html("")
        assert result == ""

    def test_handles_only_whitespace(self):
        """Test handling whitespace-only string."""
        result = _extract_text_before_html("   \n\t  ")
        assert result == ""

    def test_handles_uppercase_tags(self):
        """Test handling uppercase HTML tags."""
        content = "Text before <DIV>content</DIV>"
        result = _extract_text_before_html(content)
        assert result == "Text before"

    def test_handles_self_closing_tags(self):
        """Test handling content before self-closing tags."""
        content = "Image follows <img src='test.jpg'/>"
        result = _extract_text_before_html(content)
        assert result == "Image follows"

    def test_multiline_text_before_html(self):
        """Test extracting multiline text before HTML."""
        content = "Ligne 1\nLigne 2\n\n<div>html</div>"
        result = _extract_text_before_html(content)
        assert result == "Ligne 1\nLigne 2"

    def test_handles_p_tag(self):
        """Test extraction before p tag."""
        content = "Message important\n<p>paragraph</p>"
        result = _extract_text_before_html(content)
        assert result == "Message important"

    def test_handles_special_characters_in_text(self):
        """Test handling special characters in text before HTML."""
        content = "Résumé: éléments clés <div>html</div>"
        result = _extract_text_before_html(content)
        assert result == "Résumé: éléments clés"


# ============================================================================
# Tests for filter_conversational_messages
# ============================================================================


class TestFilterConversationalMessages:
    """Tests for filter_conversational_messages()."""

    def test_keeps_human_messages(self):
        """Test that HumanMessages are kept."""
        messages = [
            HumanMessage(content="Hello"),
            HumanMessage(content="How are you?"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 2
        assert all(isinstance(m, HumanMessage) for m in result)

    def test_keeps_ai_messages_without_tool_calls(self):
        """Test that AIMessages without tool_calls are kept."""
        messages = [
            AIMessage(content="Hi there!"),
            AIMessage(content="I'm doing well."),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 2

    def test_filters_out_ai_messages_with_tool_calls(self):
        """Test that AIMessages with tool_calls are filtered out."""
        messages = [
            AIMessage(content="", tool_calls=[{"id": "1", "name": "search", "args": {}}]),
            AIMessage(content="Result"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 1
        assert result[0].content == "Result"

    def test_filters_out_tool_messages(self):
        """Test that ToolMessages are filtered out."""
        messages = [
            HumanMessage(content="Search"),
            ToolMessage(content='{"data": "result"}', tool_call_id="1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 1
        assert isinstance(result[0], HumanMessage)

    def test_filters_out_internal_system_markers(self):
        """Test that SystemMessages starting with __ are filtered."""
        messages = [
            HumanMessage(content="Test"),
            SystemMessage(content="__PLAN_REJECTED__"),
            SystemMessage(content="__INTERNAL_MARKER__"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 1

    def test_empty_list_returns_empty(self):
        """Test that empty input returns empty output."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages([])

        assert result == []

    def test_ai_message_with_empty_tool_calls(self):
        """Test that AIMessage with empty tool_calls list is kept."""
        messages = [AIMessage(content="Response", tool_calls=[])]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 1

    def test_does_not_keep_regular_system_messages(self, system_message):
        """Test that regular SystemMessages are not kept."""
        messages = [system_message]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        # SystemMessage is not kept - only HumanMessage and AIMessage without tool_calls
        assert len(result) == 0

    def test_full_conversation_filtering(self, full_conversation):
        """Test filtering full conversation keeps only conversational messages."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(full_conversation)

        # Should keep: 2 HumanMessages + 2 AIMessages without tool_calls = 4
        assert len(result) == 4
        assert all(isinstance(m, HumanMessage | AIMessage) for m in result)

    def test_logs_filtering_stats(self, full_conversation):
        """Test that filtering statistics are logged."""
        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            filter_conversational_messages(full_conversation)

        mock_logger.debug.assert_called_once()
        call_kwargs = mock_logger.debug.call_args[1]
        assert "original_count" in call_kwargs
        assert "filtered_count" in call_kwargs
        assert "removed" in call_kwargs

    def test_preserves_message_order(self):
        """Test that message order is preserved."""
        messages = [
            HumanMessage(content="Message 1"),
            AIMessage(content="Response 1"),
            HumanMessage(content="Message 2"),
            AIMessage(content="Response 2"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert result[0].content == "Message 1"
        assert result[1].content == "Response 1"
        assert result[2].content == "Message 2"
        assert result[3].content == "Response 2"

    def test_ai_message_without_tool_calls_attribute(self):
        """Test AIMessage without tool_calls attribute is kept."""
        ai_msg = AIMessage(content="Simple response")
        messages = [ai_msg]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_conversational_messages(messages)

        assert len(result) == 1


# ============================================================================
# Tests for filter_tool_messages
# ============================================================================


class TestFilterToolMessages:
    """Tests for filter_tool_messages()."""

    def test_keeps_only_tool_messages(self):
        """Test that only ToolMessages are kept."""
        messages = [
            HumanMessage(content="Search"),
            AIMessage(content="", tool_calls=[{"id": "1", "name": "search", "args": {}}]),
            ToolMessage(content='{"data": "result1"}', tool_call_id="1"),
            ToolMessage(content='{"data": "result2"}', tool_call_id="2"),
            AIMessage(content="Done"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_tool_messages(messages)

        assert len(result) == 2
        assert all(isinstance(m, ToolMessage) for m in result)

    def test_returns_empty_if_no_tool_messages(self):
        """Test that empty list returned if no ToolMessages."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_tool_messages(messages)

        assert result == []

    def test_empty_list_returns_empty(self):
        """Test that empty input returns empty output."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_tool_messages([])

        assert result == []

    def test_logs_filtering_stats(self):
        """Test that filtering statistics are logged."""
        messages = [
            ToolMessage(content="{}", tool_call_id="call_1"),
            HumanMessage(content="Test"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            filter_tool_messages(messages)

        mock_logger.debug.assert_called_once()
        call_kwargs = mock_logger.debug.call_args[1]
        assert call_kwargs["total_messages"] == 2
        assert call_kwargs["tool_messages_count"] == 1

    def test_returns_multiple_tool_messages(self):
        """Test returning multiple ToolMessages preserves order."""
        messages = [
            ToolMessage(content='{"a": 1}', tool_call_id="call_1"),
            HumanMessage(content="Question"),
            ToolMessage(content='{"b": 2}', tool_call_id="call_2"),
            ToolMessage(content='{"c": 3}', tool_call_id="call_3"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_tool_messages(messages)

        assert len(result) == 3
        assert result[0].tool_call_id == "call_1"
        assert result[1].tool_call_id == "call_2"
        assert result[2].tool_call_id == "call_3"


# ============================================================================
# Tests for filter_by_message_types
# ============================================================================


class TestFilterByMessageTypes:
    """Tests for filter_by_message_types()."""

    def test_filters_by_single_type(self):
        """Test filtering by single message type."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
            SystemMessage(content="System"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(messages, [HumanMessage])

        assert len(result) == 1
        assert isinstance(result[0], HumanMessage)

    def test_filters_by_multiple_types(self):
        """Test filtering by multiple message types."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
            SystemMessage(content="System"),
            ToolMessage(content="Tool", tool_call_id="1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(messages, [HumanMessage, SystemMessage])

        assert len(result) == 2

    def test_returns_empty_if_no_matches(self):
        """Test returns empty if no matching types."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(messages, [ToolMessage])

        assert result == []

    def test_preserves_order(self):
        """Test that message order is preserved."""
        messages = [
            HumanMessage(content="First"),
            AIMessage(content="Second"),
            HumanMessage(content="Third"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(messages, [HumanMessage])

        assert result[0].content == "First"
        assert result[1].content == "Third"

    def test_empty_types_list(self, full_conversation):
        """Test filtering with empty types list returns empty."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(full_conversation, [])

        assert result == []

    def test_empty_messages_list(self):
        """Test filtering empty messages list returns empty."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types([], [HumanMessage, AIMessage])

        assert result == []

    def test_logs_type_names(self, full_conversation):
        """Test that type names are logged."""
        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            filter_by_message_types(full_conversation, [HumanMessage, AIMessage])

        mock_logger.debug.assert_called_once()
        call_kwargs = mock_logger.debug.call_args[1]
        assert "HumanMessage" in call_kwargs["types"]
        assert "AIMessage" in call_kwargs["types"]

    def test_uses_exact_type_matching(self):
        """Test that type matching is exact (uses type() not isinstance)."""

        # Create subclass
        class SpecialHumanMessage(HumanMessage):
            pass

        messages = [
            HumanMessage(content="Regular"),
            SpecialHumanMessage(content="Special"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(messages, [HumanMessage])

        # Only exact HumanMessage should match, not subclass
        assert len(result) == 1
        assert result[0].content == "Regular"

    def test_filter_all_types_returns_all(self, full_conversation):
        """Test filtering by all present types returns all messages."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_by_message_types(
                full_conversation, [HumanMessage, AIMessage, ToolMessage, SystemMessage]
            )

        assert len(result) == len(full_conversation)


# ============================================================================
# Tests for extract_system_messages
# ============================================================================


class TestExtractSystemMessages:
    """Tests for extract_system_messages()."""

    def test_extracts_all_system_messages(self):
        """Test extraction of all SystemMessages."""
        messages = [
            SystemMessage(content="System 1"),
            HumanMessage(content="Hello"),
            SystemMessage(content="System 2"),
            AIMessage(content="Hi"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = extract_system_messages(messages)

        assert len(result) == 2
        assert all(isinstance(m, SystemMessage) for m in result)

    def test_returns_empty_if_no_system_messages(self):
        """Test returns empty list if no SystemMessages."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = extract_system_messages(messages)

        assert result == []

    def test_preserves_order(self):
        """Test that order of SystemMessages is preserved."""
        messages = [
            SystemMessage(content="First"),
            HumanMessage(content="Middle"),
            SystemMessage(content="Second"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = extract_system_messages(messages)

        assert result[0].content == "First"
        assert result[1].content == "Second"

    def test_empty_list_returns_empty(self):
        """Test that empty input returns empty output."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = extract_system_messages([])

        assert result == []

    def test_includes_internal_system_markers(self, internal_system_message):
        """Test that internal system markers are also extracted."""
        messages = [internal_system_message]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = extract_system_messages(messages)

        # extract_system_messages extracts ALL SystemMessages including internal ones
        assert len(result) == 1
        assert result[0].content == "__PLAN_REJECTED__"

    def test_logs_extraction_stats(self):
        """Test that extraction statistics are logged."""
        messages = [
            SystemMessage(content="System"),
            HumanMessage(content="User"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            extract_system_messages(messages)

        mock_logger.debug.assert_called_once()
        call_kwargs = mock_logger.debug.call_args[1]
        assert call_kwargs["total_messages"] == 2
        assert call_kwargs["system_messages_count"] == 1

    def test_extracts_multiple_system_messages(self):
        """Test extracting multiple SystemMessages preserves content."""
        messages = [
            SystemMessage(content="System 1"),
            HumanMessage(content="User"),
            SystemMessage(content="System 2"),
            AIMessage(content="AI"),
            SystemMessage(content="System 3"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = extract_system_messages(messages)

        assert len(result) == 3
        assert [m.content for m in result] == ["System 1", "System 2", "System 3"]


# ============================================================================
# Tests for remove_orphan_tool_messages
# ============================================================================


class TestRemoveOrphanToolMessages:
    """Tests for remove_orphan_tool_messages()."""

    def test_keeps_tool_messages_with_matching_ai_message(self):
        """Test that ToolMessages with matching AIMessage are kept."""
        messages = [
            HumanMessage(content="Search"),
            AIMessage(content="", tool_calls=[{"id": "call_1", "name": "search", "args": {}}]),
            ToolMessage(content='{"data": "result"}', tool_call_id="call_1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 3

    def test_removes_orphan_tool_messages(self):
        """Test that ToolMessages without matching AIMessage are removed."""
        messages = [
            HumanMessage(content="Search"),
            ToolMessage(content='{"data": "result"}', tool_call_id="orphan_id"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 1
        assert isinstance(result[0], HumanMessage)

    def test_keeps_non_tool_messages(self):
        """Test that non-ToolMessages are always kept."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
            SystemMessage(content="System"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 3

    def test_handles_multiple_tool_calls(self):
        """Test handling of multiple tool calls in one AIMessage."""
        messages = [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "call_1", "name": "search", "args": {}},
                    {"id": "call_2", "name": "filter", "args": {}},
                ],
            ),
            ToolMessage(content='{"data": "1"}', tool_call_id="call_1"),
            ToolMessage(content='{"data": "2"}', tool_call_id="call_2"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 3

    def test_empty_list_returns_empty(self):
        """Test that empty input returns empty output."""
        result = remove_orphan_tool_messages([])
        assert result == []

    def test_removes_only_orphan_tool_messages(self):
        """Test that only orphan ToolMessages are removed."""
        messages = [
            AIMessage(content="", tool_calls=[{"id": "valid_id", "name": "tool", "args": {}}]),
            ToolMessage(content="valid", tool_call_id="valid_id"),
            ToolMessage(content="orphan", tool_call_id="invalid_id"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 2
        # Check the orphan was removed
        tool_msgs = [m for m in result if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 1
        assert tool_msgs[0].content == "valid"

    def test_logs_each_orphan_at_debug_never_as_a_warning(self, orphan_tool_message):
        """An orphan is the ordinary by-product of the head truncation this filter
        repairs: about a hundred a day in production (2026-10-03), each already
        counted by the INFO summary — a warning per message announced no defect."""
        messages = [orphan_tool_message]

        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            remove_orphan_tool_messages(messages)

        mock_logger.warning.assert_not_called()
        assert mock_logger.debug.call_args[0][0] == "orphan_tool_message_removed"

    def test_logs_summary_when_orphans_found(self, orphan_tool_message):
        """Test that summary is logged when orphans are found."""
        messages = [HumanMessage(content="Test"), orphan_tool_message]

        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            remove_orphan_tool_messages(messages)

        mock_logger.info.assert_called()
        call_kwargs = mock_logger.info.call_args[1]
        assert call_kwargs["orphans_removed"] == 1

    def test_no_summary_log_when_no_orphans(self):
        """Test that no summary is logged when no orphans found."""
        messages = [
            AIMessage(
                content="",
                tool_calls=[{"id": "call_1", "name": "test", "args": {}}],
            ),
            ToolMessage(content="{}", tool_call_id="call_1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            remove_orphan_tool_messages(messages)

        # info should not be called (only called when orphans removed)
        mock_logger.info.assert_not_called()

    def test_handles_tool_call_as_dict(self):
        """Test handling tool_calls as dict with 'id' key."""
        messages = [
            AIMessage(
                content="",
                tool_calls=[{"id": "call_dict", "name": "tool", "args": {}}],
            ),
            ToolMessage(content="{}", tool_call_id="call_dict"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 2

    def test_handles_tool_message_without_tool_call_id(self):
        """Test handling ToolMessage without tool_call_id attribute."""
        tool_msg = ToolMessage(content="{}", tool_call_id="some_id")

        # Create message with tool_call_id = None via getattr default
        messages = [tool_msg]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        # Should be removed as orphan (no matching AI message)
        assert len(result) == 0

    def test_preserves_message_order(self):
        """Test that message order is preserved after filtering."""
        messages = [
            HumanMessage(content="First"),
            AIMessage(
                content="",
                tool_calls=[{"id": "call_1", "name": "tool", "args": {}}],
            ),
            ToolMessage(content="{}", tool_call_id="call_1"),
            AIMessage(content="Last"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert result[0].content == "First"
        assert result[-1].content == "Last"

    def test_mixed_valid_and_orphan_tool_messages(self):
        """Test filtering mixed valid and orphan ToolMessages."""
        messages = [
            AIMessage(
                content="",
                tool_calls=[{"id": "call_valid", "name": "search", "args": {}}],
            ),
            ToolMessage(content='{"valid": true}', tool_call_id="call_valid"),
            ToolMessage(content='{"orphan": true}', tool_call_id="call_orphan"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = remove_orphan_tool_messages(messages)

        assert len(result) == 2
        # Valid tool message kept
        assert any(isinstance(m, ToolMessage) and m.tool_call_id == "call_valid" for m in result)
        # Orphan removed
        assert not any(
            isinstance(m, ToolMessage) and m.tool_call_id == "call_orphan" for m in result
        )


# ============================================================================
# Tests for filter_for_llm_context
# ============================================================================


class TestFilterForLlmContext:
    """Tests for filter_for_llm_context()."""

    def test_keeps_human_messages(self):
        """Test that HumanMessages are kept."""
        messages = [HumanMessage(content="Hello")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1
        assert isinstance(result[0], HumanMessage)

    def test_keeps_tool_messages(self):
        """Test that ToolMessages are kept (JSON data)."""
        messages = [ToolMessage(content='{"data": "value"}', tool_call_id="1")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1

    def test_keeps_simple_ai_messages(self):
        """Test that simple AIMessages without HTML are kept."""
        messages = [AIMessage(content="Simple response")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1

    def test_filters_ai_messages_with_tool_calls(self):
        """Test that AIMessages with tool_calls are filtered."""
        messages = [
            AIMessage(content="", tool_calls=[{"id": "1", "name": "tool", "args": {}}]),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 0

    def test_replaces_ai_html_with_text_before(self):
        """Test that AI messages with HTML keep text before HTML."""
        messages = [AIMessage(content='Here is the result!\n\n<div class="lia-card">Card</div>')]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1
        assert result[0].content == "Here is the result!"

    def test_replaces_ai_html_only_with_placeholder(self):
        """Test that AI messages with only HTML get placeholder."""
        messages = [AIMessage(content="<div class='lia-card'>Card</div>")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1
        assert result[0].content == CONTEXT_RESULTS_DISPLAYED_PLACEHOLDER

    def test_drops_all_system_messages_except_compaction_summary(self):
        """Only the compaction-summary SystemMessage survives; every other SystemMessage
        (internal markers, ReAct agent prompt, memory/skills scaffolding) is dropped so
        it never pollutes the response LLM's conversational context."""
        from src.core.constants import COMPACTION_SUMMARY_MARKER

        summary = SystemMessage(content=f"{COMPACTION_SUMMARY_MARKER} — compaction #1.]\n\nDigest")
        messages = [
            SystemMessage(content="__INTERNAL_MARKER__"),
            SystemMessage(content="Normal system message"),
            SystemMessage(content="<Personality>...</Personality>\n<Role>ReAct mode</Role>"),
            SystemMessage(content="<AvailableSkills>...</AvailableSkills>"),
            summary,
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1
        assert result[0] is summary

    def test_drops_react_agent_scaffolding_keeps_conversation(self):
        """ReAct setup SystemMessages (react_agent_prompt with PLAN/OBSERVE workflow) must
        not reach the response LLM, while Human/AI turns are preserved untouched."""
        messages = [
            SystemMessage(
                content="<Personality>...</Personality>\n<Workflow>1. PLAN ...</Workflow>"
            ),
            SystemMessage(content='<MemoryContext>\n- "mon frangin" = Marc\n</MemoryContext>'),
            HumanMessage(content="quelle est l'adresse de mon frangin ?"),
            AIMessage(content="Il habite au 12 Rue des Lilas, Montpellier."),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert [type(m) for m in result] == [HumanMessage, AIMessage]
        assert all(not isinstance(m, SystemMessage) for m in result)

    def test_system_message_with_list_content_is_dropped_without_crash(self):
        """A SystemMessage whose content is a provider block list (not a str) must be
        dropped gracefully, never crash on ``.startswith`` (it cannot be a summary)."""
        messages = [
            SystemMessage(content=[{"type": "text", "text": "scaffolding"}]),
            HumanMessage(content="hi"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert [type(m) for m in result] == [HumanMessage]

    def test_empty_list_returns_empty(self):
        """Test that empty input returns empty output."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context([])

        assert result == []

    def test_extracts_text_from_ai_with_html_single_quotes(self, ai_message_with_html):
        """Test extracting text before HTML with single quotes."""
        messages = [ai_message_with_html]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1
        assert result[0].content == "Voici les contacts!"

    def test_extracts_text_from_ai_with_html_double_quotes(self, ai_message_html_double_quotes):
        """Test extracting text before HTML with double quotes."""
        messages = [ai_message_html_double_quotes]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert len(result) == 1
        # No text before HTML, should use placeholder
        assert result[0].content == CONTEXT_RESULTS_DISPLAYED_PLACEHOLDER

    def test_full_conversation_filtering(self, full_conversation):
        """Test filtering full conversation for LLM context."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(full_conversation)

        # Should keep: HumanMessages, ToolMessages, AIMessages without tool_calls
        # Removes: AIMessages with tool_calls AND all non-compaction SystemMessages
        # (the fixture's plain "You are a helpful assistant." is internal scaffolding)
        human_count = sum(1 for m in result if isinstance(m, HumanMessage))
        tool_count = sum(1 for m in result if isinstance(m, ToolMessage))
        ai_count = sum(1 for m in result if isinstance(m, AIMessage))
        system_count = sum(1 for m in result if isinstance(m, SystemMessage))

        assert human_count == 2
        assert tool_count == 2
        assert ai_count == 2  # Only AIMessages without tool_calls
        assert system_count == 0  # Plain SystemMessage dropped (not a compaction summary)

    def test_logs_filtering_stats(self, full_conversation):
        """Test that filtering statistics are logged."""
        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            filter_for_llm_context(full_conversation)

        mock_logger.debug.assert_called_once()
        call_kwargs = mock_logger.debug.call_args[1]
        assert "original_count" in call_kwargs
        assert "filtered_count" in call_kwargs

    def test_handles_ai_message_with_empty_content(self):
        """Test handling AIMessage with empty content."""
        ai_msg = AIMessage(content="")
        messages = [ai_msg]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        # Should be kept (no HTML in empty string)
        assert len(result) == 1

    def test_handles_system_message_with_empty_content(self):
        """An empty-content SystemMessage is dropped: it is not a compaction summary,
        so it is treated as internal scaffolding and excluded from the response context."""
        sys_msg = SystemMessage(content="")
        messages = [sys_msg]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert result == []

    def test_preserves_message_order(self):
        """Test that message order is preserved."""
        messages = [
            HumanMessage(content="First"),
            AIMessage(content="Second"),
            HumanMessage(content="Third"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        assert result[0].content == "First"
        assert result[1].content == "Second"
        assert result[2].content == "Third"


# ============================================================================
# Tests for filter_for_llm_context(neutralize_formatting=True)  (html display mode)
# ============================================================================


class TestFilterForLlmContextNeutralizeFormatting:
    """Tests for the ``neutralize_formatting`` path used in the html display mode.

    The flag must strip every style signal (Markdown + HTML) from prior assistant
    answers and tag them with the marker, while leaving Human/Tool messages and the
    default (cards/markdown) behaviour untouched.
    """

    def test_default_is_byte_for_byte_unchanged(self):
        """Without the flag, behaviour is identical to the historical filter — this is
        what guarantees zero regression for the cards and markdown display modes."""
        messages = [
            HumanMessage(content="mes 5 derniers emails"),
            AIMessage(content="Voici tes **5 emails** :\n\n- A\n- B"),
            AIMessage(content="<div class='lia-card'>Card</div>"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        # Markdown kept verbatim, HTML-only reduced to the existing placeholder.
        assert result[1].content == "Voici tes **5 emails** :\n\n- A\n- B"
        assert result[2].content == CONTEXT_RESULTS_DISPLAYED_PLACEHOLDER

    def test_strips_markdown_and_prefixes_marker(self):
        """A Markdown assistant answer is neutralized to plain text + marker."""
        from src.core.constants import CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER

        messages = [
            AIMessage(content="Voici tes **5 derniers emails** :\n\n- Hadi\n- Anne"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages, neutralize_formatting=True)

        content = result[0].content
        assert content.startswith(CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER)
        # No Markdown markers remain, but the words survive.
        assert "**" not in content
        assert "- Hadi" not in content
        assert "5 derniers emails" in content
        assert "Hadi" in content and "Anne" in content

    def test_html_answer_keeps_only_leading_prose_with_marker(self):
        """HTML answers are reduced to their leading prose (never the full card markup),
        then tagged — so card payloads are not poured back into the context window."""
        from src.core.constants import CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER

        messages = [
            AIMessage(
                content='Voici le résultat\n\n<div class="lia-response"><style>...</style>'
                "<h2>Emails</h2></div>"
            ),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages, neutralize_formatting=True)

        content = result[0].content
        assert content.startswith(CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER)
        assert "Voici le résultat" in content
        assert "<div" not in content and "lia-response" not in content

    def test_html_only_answer_returns_bare_marker(self):
        """An HTML-only data card (no leading prose) collapses to just the marker."""
        from src.core.constants import CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER

        messages = [AIMessage(content="<div class='lia-card'>Card</div>")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages, neutralize_formatting=True)

        assert result[0].content == CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER

    def test_idempotent_on_already_neutralized_content(self):
        """Re-filtering already-neutralized content must not double-strip or double-prefix."""
        from src.core.constants import CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER

        messages = [AIMessage(content="Voici tes **emails**")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            once = filter_for_llm_context(messages, neutralize_formatting=True)
            twice = filter_for_llm_context(once, neutralize_formatting=True)

        assert once[0].content == twice[0].content
        # Exactly one marker, not two.
        assert twice[0].content.count(CONTEXT_PRIOR_ANSWER_UNFORMATTED_MARKER) == 1

    def test_human_and_tool_messages_untouched(self):
        """Neutralization targets assistant answers only — user input and tool JSON pass through."""
        messages = [
            HumanMessage(content="mes **emails**"),
            ToolMessage(content='{"items": ["a", "b"]}', tool_call_id="1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages, neutralize_formatting=True)

        assert result[0].content == "mes **emails**"
        assert result[1].content == '{"items": ["a", "b"]}'

    def test_inword_punctuation_preserved(self):
        """Conservative stripping must not damage content like ``2*3`` or snake_case."""
        messages = [AIMessage(content="Le calcul 2*3 et la variable user_id sont OK")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages, neutralize_formatting=True)

        assert "2*3" in result[0].content
        assert "user_id" in result[0].content


# ============================================================================
# Tests for split_messages_by_turn
# ============================================================================


class TestSplitMessagesByTurn:
    """Tests for split_messages_by_turn()."""

    def test_splits_simple_conversation(self):
        """Test splitting simple conversation into turns."""
        messages = [
            HumanMessage(content="Q1"),
            AIMessage(content="A1"),
            HumanMessage(content="Q2"),
            AIMessage(content="A2"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert len(turns) == 2
        assert turns[0][0].content == "Q1"
        assert len(turns[0][1]) == 1
        assert turns[0][1][0].content == "A1"

    def test_handles_multiple_responses_per_turn(self):
        """Test turn with multiple response messages."""
        messages = [
            HumanMessage(content="Search"),
            AIMessage(content="", tool_calls=[{"id": "1", "name": "search", "args": {}}]),
            ToolMessage(content="result", tool_call_id="1"),
            AIMessage(content="Here is the result"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert len(turns) == 1
        assert turns[0][0].content == "Search"
        assert len(turns[0][1]) == 3

    def test_handles_unanswered_question(self):
        """Test turn with HumanMessage but no responses yet."""
        messages = [
            HumanMessage(content="Q1"),
            AIMessage(content="A1"),
            HumanMessage(content="Q2"),  # No response yet
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert len(turns) == 2
        assert turns[1][0].content == "Q2"
        assert len(turns[1][1]) == 0

    def test_empty_list_returns_empty(self):
        """Test that empty input returns empty output."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn([])

        assert turns == []

    def test_ignores_messages_before_first_human(self):
        """Test that messages before first HumanMessage are ignored."""
        messages = [
            SystemMessage(content="System"),
            AIMessage(content="Greeting"),
            HumanMessage(content="Hello"),
            AIMessage(content="Hi"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        # Should have 1 turn, messages before first HumanMessage ignored
        assert len(turns) == 1
        assert turns[0][0].content == "Hello"

    def test_preserves_order_within_turn(self):
        """Test that response order within turn is preserved."""
        messages = [
            HumanMessage(content="Q"),
            AIMessage(content="Response 1"),
            AIMessage(content="Response 2"),
            AIMessage(content="Response 3"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert turns[0][1][0].content == "Response 1"
        assert turns[0][1][1].content == "Response 2"
        assert turns[0][1][2].content == "Response 3"

    def test_handles_turn_with_no_responses(self):
        """Test handling turn with no responses."""
        messages = [
            HumanMessage(content="Hello"),
            HumanMessage(content="Anyone there?"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert len(turns) == 2
        assert turns[0][0].content == "Hello"
        assert turns[0][1] == []  # No responses
        assert turns[1][0].content == "Anyone there?"
        assert turns[1][1] == []  # No responses

    def test_handles_only_non_human_messages(self):
        """Test handling list with no HumanMessages."""
        messages = [
            SystemMessage(content="System"),
            AIMessage(content="AI response"),
            ToolMessage(content="{}", tool_call_id="c1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        # No turns since no HumanMessage
        assert turns == []

    def test_logs_split_stats(self):
        """Test that split statistics are logged."""
        messages = [
            HumanMessage(content="Q1"),
            AIMessage(content="A1"),
            HumanMessage(content="Q2"),
            AIMessage(content="A2"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger") as mock_logger:
            split_messages_by_turn(messages)

        mock_logger.debug.assert_called_once()
        call_kwargs = mock_logger.debug.call_args[1]
        assert call_kwargs["total_messages"] == 4
        assert call_kwargs["turns_count"] == 2

    def test_single_human_message_only(self):
        """Test handling single HumanMessage with no responses."""
        messages = [HumanMessage(content="Hello")]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert len(turns) == 1
        assert turns[0][0].content == "Hello"
        assert turns[0][1] == []

    def test_responses_include_all_message_types(self):
        """Test that responses include all non-Human message types."""
        messages = [
            HumanMessage(content="Query"),
            SystemMessage(content="System reminder"),
            AIMessage(content="Response"),
            ToolMessage(content="{}", tool_call_id="c1"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(messages)

        assert len(turns) == 1
        # All non-Human messages in responses
        assert len(turns[0][1]) == 3
        assert isinstance(turns[0][1][0], SystemMessage)
        assert isinstance(turns[0][1][1], AIMessage)
        assert isinstance(turns[0][1][2], ToolMessage)


# ============================================================================
# Integration tests
# ============================================================================


class TestIntegrationScenarios:
    """Integration tests for realistic scenarios."""

    def test_full_tool_conversation_filtering(self):
        """Test filtering a complete tool-based conversation."""
        messages = [
            SystemMessage(content="You are helpful"),
            HumanMessage(content="Find John"),
            AIMessage(content="", tool_calls=[{"id": "1", "name": "search", "args": {}}]),
            ToolMessage(content='{"name": "John", "email": "john@example.com"}', tool_call_id="1"),
            AIMessage(content='<div class="lia-card">John\'s card</div>'),
            HumanMessage(content="Email him"),
            AIMessage(content="", tool_calls=[{"id": "2", "name": "send_email", "args": {}}]),
            ToolMessage(content='{"status": "sent"}', tool_call_id="2"),
            AIMessage(content='Done! <div class="lia-card">Confirmation</div>'),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            # Test conversational filtering
            conversational = filter_conversational_messages(messages)
            # Should have: 2 HumanMessages + 2 AIMessages (without tool_calls)
            assert len(conversational) == 4
            human_count = sum(1 for m in conversational if isinstance(m, HumanMessage))
            ai_count = sum(1 for m in conversational if isinstance(m, AIMessage))
            assert human_count == 2
            assert ai_count == 2

            # Test LLM context filtering
            llm_context = filter_for_llm_context(messages)
            # Should have: SystemMessage, 2 HumanMessages, 2 ToolMessages,
            # 2 modified AIMessages (one with placeholder, one with "Done!")
            human_count = sum(1 for m in llm_context if isinstance(m, HumanMessage))
            tool_count = sum(1 for m in llm_context if isinstance(m, ToolMessage))
            assert human_count == 2
            assert tool_count == 2

    def test_filter_then_remove_orphans(self, full_conversation):
        """Test filtering then removing orphans."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            # First filter for LLM context
            filtered = filter_for_llm_context(full_conversation)
            # Then remove orphan tool messages
            cleaned = remove_orphan_tool_messages(filtered)

        # All ToolMessages should be orphans now (AIMessages with tool_calls were removed)
        tool_messages = [m for m in cleaned if isinstance(m, ToolMessage)]
        assert len(tool_messages) == 0

    def test_extract_system_then_filter_conversational(self, full_conversation):
        """Test extracting system messages then filtering conversational."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            system_msgs = extract_system_messages(full_conversation)
            conversational = filter_conversational_messages(full_conversation)

        # Combine for agent input
        system_msgs + conversational

        # Should have system + conversational messages
        assert len(system_msgs) == 1
        assert len(conversational) == 4  # 2 Human + 2 AI without tool_calls

    def test_split_then_analyze_turns(self, full_conversation):
        """Test splitting then analyzing individual turns."""
        with patch("src.domains.agents.utils.message_filters.logger"):
            turns = split_messages_by_turn(full_conversation)

        for _user_msg, responses in turns:
            # Each turn should have responses
            assert len(responses) > 0

            # Extract tool messages from this turn
            turn_tool_msgs = filter_tool_messages(responses)
            assert len(turn_tool_msgs) == 1  # Each turn has one tool execution

    def test_immutability_of_input(self, full_conversation):
        """Test that input lists are never modified."""
        original_count = len(full_conversation)
        original_content = [m.content for m in full_conversation]

        with patch("src.domains.agents.utils.message_filters.logger"):
            filter_conversational_messages(full_conversation)
            filter_tool_messages(full_conversation)
            filter_by_message_types(full_conversation, [HumanMessage])
            extract_system_messages(full_conversation)
            remove_orphan_tool_messages(full_conversation)
            filter_for_llm_context(full_conversation)
            split_messages_by_turn(full_conversation)

        # Original list should be unchanged
        assert len(full_conversation) == original_count
        assert [m.content for m in full_conversation] == original_content

    def test_chained_filtering(self):
        """Test chaining multiple filters."""
        messages = [
            SystemMessage(content="System"),
            HumanMessage(content="User 1"),
            AIMessage(content="", tool_calls=[{"id": "c1", "name": "t", "args": {}}]),
            ToolMessage(content="{}", tool_call_id="c1"),
            AIMessage(content="Response 1"),
            HumanMessage(content="User 2"),
            AIMessage(content="<div class='lia-card'>HTML</div>"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            # Chain: filter for LLM context -> remove orphans
            step1 = filter_for_llm_context(messages)
            step2 = remove_orphan_tool_messages(step1)

        # Verify expected result
        human_msgs = [m for m in step2 if isinstance(m, HumanMessage)]
        assert len(human_msgs) == 2

    def test_complex_html_filtering_scenario(self):
        """Test complex scenario with various HTML patterns."""
        messages = [
            HumanMessage(content="Météo"),
            AIMessage(content="Il fait beau!\n\n<div class='lia-card'>☀️ 25°C</div>"),
            HumanMessage(content="Contacts"),
            AIMessage(content='<div class="lia-card">Jean Dupont</div>'),  # HTML only
            HumanMessage(content="Email"),
            AIMessage(content="Email envoyé!"),  # Simple response
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            result = filter_for_llm_context(messages)

        # Human messages kept
        humans = [m for m in result if isinstance(m, HumanMessage)]
        assert len(humans) == 3

        # AI messages transformed
        ais = [m for m in result if isinstance(m, AIMessage)]
        assert len(ais) == 3
        assert ais[0].content == "Il fait beau!"  # Text before HTML
        assert ais[1].content == CONTEXT_RESULTS_DISPLAYED_PLACEHOLDER  # Placeholder
        assert ais[2].content == "Email envoyé!"  # Unchanged

    def test_realistic_multi_turn_tool_conversation(self):
        """Test realistic multi-turn tool conversation."""
        messages = [
            SystemMessage(content="You are a helpful assistant."),
            HumanMessage(content="Find contacts named Jean"),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "search_1", "name": "search_contacts", "args": {"query": "Jean"}}
                ],
            ),
            ToolMessage(
                content='{"results": [{"name": "Jean Dupont", "email": "jean@example.com"}]}',
                tool_call_id="search_1",
            ),
            AIMessage(content="J'ai trouvé Jean Dupont. <div class='lia-card'>Jean Dupont</div>"),
            HumanMessage(content="Send him an email"),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "email_1", "name": "send_email", "args": {"to": "jean@example.com"}}
                ],
            ),
            ToolMessage(
                content='{"status": "sent", "message_id": "msg_123"}', tool_call_id="email_1"
            ),
            AIMessage(content="Email envoyé avec succès!"),
        ]

        with patch("src.domains.agents.utils.message_filters.logger"):
            # Split by turns
            turns = split_messages_by_turn(messages)
            assert len(turns) == 2

            # Filter for conversational context
            conversational = filter_conversational_messages(messages)
            # Only HumanMessages and AIMessages without tool_calls
            assert len(conversational) == 4

            # Filter for LLM context
            llm_context = filter_for_llm_context(messages)
            # Check HTML handling
            ai_messages = [m for m in llm_context if isinstance(m, AIMessage)]
            # First AI response should have text extracted
            assert ai_messages[0].content == "J'ai trouvé Jean Dupont."
            # Second AI response is simple text
            assert ai_messages[1].content == "Email envoyé avec succès!"


class TestDropCurrentTurnResponses:
    """Tests for drop_current_turn_responses (ReAct passthrough history pruning)."""

    def test_drops_react_answer_after_last_human(self):
        """The ReAct final answer trailing the current user turn is removed."""
        messages = [
            HumanMessage(content="prev"),
            AIMessage(content="prev answer"),
            HumanMessage(content="recherche mes 3 prochains rdv"),
            AIMessage(content="", tool_calls=[{"id": "1", "name": "get_events", "args": {}}]),
            ToolMessage(content='{"events": [...]}', tool_call_id="1"),
            AIMessage(content="Voici tes 3 prochains rendez-vous : ..."),
        ]

        result = drop_current_turn_responses(messages)

        # Keeps everything up to and including the last HumanMessage; drops the
        # current turn's tool-call AI, tool result, and final ReAct answer.
        assert [type(m).__name__ for m in result] == [
            "HumanMessage",
            "AIMessage",
            "HumanMessage",
        ]
        assert result[-1].content == "recherche mes 3 prochains rdv"

    def test_planner_path_is_noop(self):
        """When the current turn has no assistant message yet, nothing is dropped."""
        messages = [
            HumanMessage(content="prev"),
            AIMessage(content="prev answer"),
            HumanMessage(content="recherche mes 3 prochains rdv"),
        ]

        result = drop_current_turn_responses(messages)

        assert result == messages
        assert len(result) == 3

    def test_no_human_message_returns_unchanged(self):
        """Defensive: with no HumanMessage there is no 'current turn' to prune."""
        messages = [
            SystemMessage(content="scaffolding"),
            AIMessage(content="proactive nudge"),
        ]

        result = drop_current_turn_responses(messages)

        assert result == messages

    def test_does_not_mutate_input(self):
        """Input list is never modified in place (immutability contract)."""
        messages = [
            HumanMessage(content="recherche mes 3 prochains rdv"),
            AIMessage(content="Voici tes 3 prochains rendez-vous : ..."),
        ]
        original_len = len(messages)

        drop_current_turn_responses(messages)

        assert len(messages) == original_len

    def test_empty_list(self):
        """Empty input yields empty output."""
        assert drop_current_turn_responses([]) == []


class TestCurrentTurnResponses:
    """The complement: what THIS turn did, counted from the end."""

    def test_keeps_only_what_follows_the_last_human_message(self):
        earlier = ToolMessage(content="403", tool_call_id="a", status="error")
        now = ToolMessage(content="ok", tool_call_id="b")
        messages = [
            HumanMessage(content="read this page"),
            earlier,
            AIMessage(content="I could not."),
            HumanMessage(content="and the weather?"),
            now,
        ]

        assert current_turn_responses(messages) == [now]
        # Together, the two halves are the whole list.
        assert drop_current_turn_responses(messages) + current_turn_responses(messages) == messages

    def test_a_turn_that_answered_nothing_yet_has_no_response(self):
        assert current_turn_responses([HumanMessage(content="hi")]) == []

    def test_a_trimmed_person_message_leaves_every_message_to_the_turn(self):
        """The reducer trims the head: with the person's message gone,
        everything older went with it."""
        messages = [ToolMessage(content="ok", tool_call_id="b"), AIMessage(content="x")]

        assert current_turn_responses(messages) == messages
        assert current_turn_responses([]) == []


class TestEnforceToolMessagePairing:
    """Both directions of the provider tool-pairing contract (audit N-179b)."""

    def test_orphan_tool_message_removed(self):
        """Direction 1: a ToolMessage without its carrier AIMessage is dropped."""
        messages = [
            HumanMessage(content="hi"),
            ToolMessage(content="result", tool_call_id="lost_1"),
            AIMessage(content="done"),
        ]

        result = enforce_tool_message_pairing(messages)

        assert [type(m) for m in result] == [HumanMessage, AIMessage]

    def test_unanswered_carrier_removed(self):
        """Direction 2: an AIMessage with unanswered tool_calls is dropped."""
        messages = [
            HumanMessage(content="hi"),
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "c1", "name": "t", "args": {}, "type": "tool_call"},
                    {"id": "c2", "name": "t", "args": {}, "type": "tool_call"},
                ],
            ),
            ToolMessage(content="only c1", tool_call_id="c1"),
        ]

        result = enforce_tool_message_pairing(messages)

        # Dropping the carrier orphans its answered ToolMessage, which the
        # second pass removes too.
        assert [type(m) for m in result] == [HumanMessage]

    def test_complete_pairs_are_untouched(self):
        """A fully paired history passes through identically."""
        messages = [
            HumanMessage(content="hi"),
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "t", "args": {}, "type": "tool_call"}],
            ),
            ToolMessage(content="result", tool_call_id="c1"),
            AIMessage(content="done"),
        ]

        result = enforce_tool_message_pairing(messages)

        assert result == messages

    def test_empty_list(self):
        assert enforce_tool_message_pairing([]) == []

    def test_plain_conversation_untouched(self):
        messages = [
            SystemMessage(content="sys"),
            HumanMessage(content="hi"),
            AIMessage(content="hello"),
        ]
        assert enforce_tool_message_pairing(messages) == messages


# =============================================================================
# ADR-117 Lot 3 — stale dangling tool_calls sanitation (cancellation aftermath)
# =============================================================================
# Proof derived from POC-3 (2026-07): cancelling a ReAct run between
# call_model and execute_tools leaves an AIMessage with UNANSWERED tool_calls
# in the checkpoint. The next turn restarts from START but the dangling
# message stays in history and poisons strict providers ("tool_calls must be
# followed by tool messages"). Sanitized at TURN START (router_node) — never
# in the reducer, where a dangling AIMessage is a LEGITIMATE mid-run state.


class TestSanitizeStaleDanglingToolCalls:
    def test_poc3_poisoned_sequence_is_repaired(self):
        """The exact POC-3 scenario-C sequence: dangling AI(tool_calls) with
        empty content from a cancelled turn -> removed entirely."""
        messages = [
            HumanMessage(content="turn1", id="h1"),
            AIMessage(
                content="",
                id="a1",
                tool_calls=[{"name": "search", "args": {"q": "x"}, "id": "call_dead"}],
            ),
            HumanMessage(content="turn2", id="h2"),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        assert isinstance(ops[0], RemoveMessage)
        assert ops[0].id == "a1"

    def test_dangling_with_content_keeps_text_strips_tool_calls(self):
        """An AIMessage that carries text plus unanswered tool_calls keeps its
        text (same id -> reducer replacement) but loses the dangling calls."""
        messages = [
            HumanMessage(content="turn1", id="h1"),
            AIMessage(
                content="Je vais chercher…",
                id="a1",
                tool_calls=[{"name": "search", "args": {}, "id": "call_dead"}],
            ),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        replacement = ops[0]
        assert isinstance(replacement, AIMessage)
        assert replacement.id == "a1"
        assert replacement.content == "Je vais chercher…"
        assert replacement.tool_calls == []

    def test_answered_tool_calls_are_untouched(self):
        """A healthy completed turn (every call answered) produces no ops."""
        messages = [
            HumanMessage(content="turn1", id="h1"),
            AIMessage(
                content="",
                id="a1",
                tool_calls=[{"name": "search", "args": {}, "id": "call_ok"}],
            ),
            ToolMessage(content="result", tool_call_id="call_ok", id="t1"),
            AIMessage(content="final answer", id="a2"),
        ]

        assert sanitize_stale_dangling_tool_calls(messages) == []

    def test_partially_answered_calls_are_dangling(self):
        """Parallel tool_calls where only SOME got answers (cancel mid-batch):
        the message must be repaired to keep only the answered calls."""
        messages = [
            AIMessage(
                content="",
                id="a1",
                tool_calls=[
                    {"name": "a", "args": {}, "id": "call_answered"},
                    {"name": "b", "args": {}, "id": "call_dead"},
                ],
            ),
            ToolMessage(content="ok", tool_call_id="call_answered", id="t1"),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        replacement = ops[0]
        assert isinstance(replacement, AIMessage)
        assert replacement.id == "a1"
        assert [tc["id"] for tc in replacement.tool_calls] == ["call_answered"]

    def test_plain_history_is_untouched(self):
        messages = [
            SystemMessage(content="sys", id="s1"),
            HumanMessage(content="hello", id="h1"),
            AIMessage(content="hi", id="a1"),
        ]
        assert sanitize_stale_dangling_tool_calls(messages) == []

    def test_empty_input(self):
        assert sanitize_stale_dangling_tool_calls([]) == []

    def test_message_without_id_is_left_alone(self):
        # Defensive: reducer replacement/removal is id-based; without an id we
        # cannot repair safely — leave it and let the provider error surface
        # (never silently corrupt).
        messages = [
            AIMessage(content="", tool_calls=[{"name": "x", "args": {}, "id": "call_dead"}])
        ]
        assert sanitize_stale_dangling_tool_calls(messages) == []


# =============================================================================
# Dangling CALL BLOCKS inside list-shaped content
# =============================================================================
# Measured in production 2026-09-02 (requests e8b3c9d8 / e226d2e7): a ReAct
# budget exit left one unanswered tool call, and eight provider calls died on
#     400 - No tool output found for function call call_mrs6tSUvvllk1CVKJk1MtM7a
# The ADR-117 repair above had ALREADY run on that message. Under
# ``output_version="responses/v1"`` (and Anthropic's ``tool_use``), the call
# does not live in ``tool_calls`` alone - it is a typed block INSIDE
# ``content``, and langchain serializes those blocks to the provider
# independently of ``tool_calls``. Stripping ``tool_calls`` while copying
# ``content`` verbatim therefore kept the poison AND made the message
# invisible to every later pass (``if not msg.tool_calls: continue``), so the
# conversation stayed broken forever. Six filtering/pairing helpers were
# measured blind to it; OpenAI-Responses and Anthropic reject such a history
# and Gemini raises outright, while OpenAI Chat Completions is unaffected.


def _call_block(call_id: str, *, kind: str = "function_call", name: str = "t") -> dict:
    """Build a provider call block the way responses/v1 and Anthropic emit them."""
    if kind == "tool_use":
        return {"type": "tool_use", "name": name, "input": {}, "id": call_id}
    return {"type": kind, "name": name, "arguments": "{}", "call_id": call_id}


class TestSanitizeDanglingCallBlocks:
    def test_orphan_block_is_purged_even_when_tool_calls_already_empty(self):
        """The durable production state: a message repaired ONCE keeps its
        orphan block, and must still be repairable."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[{"type": "text", "text": "Je regarde."}, _call_block("call_dead")],
                id="a1",
                tool_calls=[],
            ),
            HumanMessage(content="q2", id="h2"),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        assert isinstance(ops[0], AIMessage)
        assert ops[0].content == [{"type": "text", "text": "Je regarde."}]

    def test_answered_call_block_is_never_touched(self):
        """No false positive: a block whose ToolMessage exists stays."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[{"type": "text", "text": "ok"}, _call_block("call_ok")],
                id="a1",
                tool_calls=[{"name": "t", "args": {}, "id": "call_ok"}],
            ),
            ToolMessage(content="result", tool_call_id="call_ok", id="t1"),
        ]

        assert sanitize_stale_dangling_tool_calls(messages) == []

    def test_mixed_blocks_purge_only_the_orphan(self):
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[
                    {"type": "text", "text": "ok"},
                    _call_block("call_ok"),
                    _call_block("call_dead"),
                ],
                id="a1",
                tool_calls=[
                    {"name": "t", "args": {}, "id": "call_ok"},
                    {"name": "t", "args": {}, "id": "call_dead"},
                ],
            ),
            ToolMessage(content="result", tool_call_id="call_ok", id="t1"),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        kept = [b.get("call_id") or b.get("id") for b in ops[0].content if isinstance(b, dict)]
        assert "call_dead" not in kept
        assert "call_ok" in kept
        assert [tc["id"] for tc in ops[0].tool_calls] == ["call_ok"]

    def test_anthropic_tool_use_block_is_purged_too(self):
        """The defect is not provider-specific: Anthropic emits ``tool_use``."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[
                    {"type": "text", "text": "ok"},
                    _call_block("call_dead", kind="tool_use"),
                ],
                id="a1",
                tool_calls=[],
            ),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        assert ops[0].content == [{"type": "text", "text": "ok"}]

    def test_reasoning_block_survives_the_purge(self):
        """Collateral-damage check: only call blocks go."""
        reasoning = {"type": "reasoning", "id": "rs_1", "summary": []}
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[reasoning, {"type": "text", "text": "ok"}, _call_block("call_dead")],
                id="a1",
                tool_calls=[],
            ),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert reasoning in ops[0].content

    def test_content_reduced_to_nothing_is_removed_not_emptied(self):
        """An AIMessage left with no text and no calls is noise, not history."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(content=[_call_block("call_dead")], id="a1", tool_calls=[]),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert len(ops) == 1
        assert isinstance(ops[0], RemoveMessage)
        assert ops[0].id == "a1"

    def test_call_block_without_identifier_is_left_untouched(self):
        """Never corrupt silently: no id means no verdict."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[{"type": "function_call", "name": "t", "arguments": "{}"}],
                id="a1",
                tool_calls=[],
            ),
        ]

        assert sanitize_stale_dangling_tool_calls(messages) == []

    def test_repair_is_idempotent(self):
        """A second pass must find nothing - the 2026-09-02 defect was that the
        first pass silenced the detector while leaving the poison in place."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[{"type": "text", "text": "ok"}, _call_block("call_dead")],
                id="a1",
                tool_calls=[{"name": "t", "args": {}, "id": "call_dead"}],
            ),
        ]

        first = sanitize_stale_dangling_tool_calls(messages)
        repaired = [first[0] if getattr(m, "id", None) == "a1" else m for m in messages]

        assert sanitize_stale_dangling_tool_calls(repaired) == []

    def test_replacement_never_carries_additional_kwargs(self):
        """Second poison vector, measured: raw calls left in
        ``additional_kwargs`` are re-serialized by the Responses API path."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[{"type": "text", "text": "ok"}, _call_block("call_dead")],
                id="a1",
                tool_calls=[],
                additional_kwargs={"tool_calls": [{"id": "call_dead"}]},
            ),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert ops[0].additional_kwargs == {}

    def test_a_broken_call_id_never_falls_back_to_the_item_id(self):
        """Responses blocks carry BOTH ``call_id`` (the call) and ``id`` (the
        ITEM). Falling through on a falsy ``call_id`` would hand back ``fc_…``,
        which matches no answer — and would purge a block we simply failed to
        identify. When the key is there it is the authority; unusable means
        untouched, never guessed.
        """
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content=[
                    {
                        "type": "function_call",
                        "name": "t",
                        "arguments": "{}",
                        "call_id": None,
                        "id": "fc_1",
                    }
                ],
                id="a1",
                tool_calls=[],
            ),
        ]

        assert sanitize_stale_dangling_tool_calls(messages) == []

    def test_string_content_behaviour_is_unchanged(self):
        """The historical path must not move: text stays, dangling calls go."""
        messages = [
            HumanMessage(content="q", id="h1"),
            AIMessage(
                content="plain text",
                id="a1",
                tool_calls=[{"name": "t", "args": {}, "id": "call_dead"}],
            ),
        ]

        ops = sanitize_stale_dangling_tool_calls(messages)

        assert isinstance(ops[0], AIMessage)
        assert ops[0].content == "plain text"
        assert ops[0].tool_calls == []


class TestEnforcePairingSeesCallBlocks:
    """The pairing helper feeds sub-agent LLM calls (message_history middleware).

    Its docstring promises the contract in BOTH directions; measured on
    2026-09-02 it was blind to call blocks carried inside list-shaped content,
    so a poisoned history walked straight through it to the provider.
    """

    def test_orphan_block_is_purged_from_a_message_it_keeps(self):
        messages = [
            HumanMessage(content="q"),
            AIMessage(
                content=[{"type": "text", "text": "ok"}, _call_block("call_dead")],
                tool_calls=[],
            ),
        ]

        out = enforce_tool_message_pairing(messages)

        assert len(out) == 2
        assert out[1].content == [{"type": "text", "text": "ok"}]

    def test_answered_block_survives(self):
        messages = [
            HumanMessage(content="q"),
            AIMessage(
                content=[{"type": "text", "text": "ok"}, _call_block("call_ok")],
                tool_calls=[{"name": "t", "args": {}, "id": "call_ok"}],
            ),
            ToolMessage(content="result", tool_call_id="call_ok"),
        ]

        assert enforce_tool_message_pairing(messages) == messages

    def test_message_left_with_nothing_is_dropped(self):
        messages = [
            HumanMessage(content="q"),
            AIMessage(content=[_call_block("call_dead")], tool_calls=[]),
        ]

        out = enforce_tool_message_pairing(messages)

        assert len(out) == 1
        assert isinstance(out[0], HumanMessage)

    def test_string_content_path_is_unchanged(self):
        """The historical carrier-drop behaviour must not move."""
        messages = [
            HumanMessage(content="q"),
            AIMessage(content="text", tool_calls=[{"name": "t", "args": {}, "id": "call_dead"}]),
        ]

        out = enforce_tool_message_pairing(messages)

        assert len(out) == 1
        assert isinstance(out[0], HumanMessage)


class TestHistoryRepairMetric:
    """A repair nobody counts is a repair nobody notices.

    The 2026-09-02 incident ran for hours behind a ``logger.warning`` that no
    panel reads. The counter answers the operational question the logs could
    not: how often does a checkpointed history reach a provider broken, and in
    which of the two shapes.
    """

    @staticmethod
    def _count(shape: str, action: str) -> float:
        return langgraph_history_repairs_total.labels(shape=shape, action=action)._value.get()

    def test_dangling_tool_calls_replacement_is_counted(self):
        before = self._count("tool_calls", "replacement")

        sanitize_stale_dangling_tool_calls(
            [
                HumanMessage(content="q", id="h1"),
                AIMessage(
                    content="text",
                    id="a1",
                    tool_calls=[{"name": "t", "args": {}, "id": "call_dead"}],
                ),
            ]
        )

        assert self._count("tool_calls", "replacement") == before + 1

    def test_dangling_call_block_is_counted_under_its_own_shape(self):
        before_block = self._count("call_block", "replacement")
        before_calls = self._count("tool_calls", "replacement")

        sanitize_stale_dangling_tool_calls(
            [
                HumanMessage(content="q", id="h1"),
                AIMessage(
                    content=[{"type": "text", "text": "ok"}, _call_block("call_dead")],
                    id="a1",
                    tool_calls=[],
                ),
            ]
        )

        assert self._count("call_block", "replacement") == before_block + 1
        assert self._count("tool_calls", "replacement") == before_calls

    def test_removal_is_counted_as_removal(self):
        before = self._count("call_block", "removal")

        sanitize_stale_dangling_tool_calls(
            [
                HumanMessage(content="q", id="h1"),
                AIMessage(content=[_call_block("call_dead")], id="a1", tool_calls=[]),
            ]
        )

        assert self._count("call_block", "removal") == before + 1

    def test_healthy_history_counts_nothing(self):
        before = sum(
            self._count(shape, action)
            for shape in ("tool_calls", "call_block")
            for action in ("replacement", "removal")
        )

        sanitize_stale_dangling_tool_calls(
            [
                HumanMessage(content="q", id="h1"),
                AIMessage(
                    content=[{"type": "text", "text": "ok"}, _call_block("call_ok")],
                    id="a1",
                    tool_calls=[{"name": "t", "args": {}, "id": "call_ok"}],
                ),
                ToolMessage(content="result", tool_call_id="call_ok", id="t1"),
            ]
        )

        after = sum(
            self._count(shape, action)
            for shape in ("tool_calls", "call_block")
            for action in ("replacement", "removal")
        )
        assert after == before

    def test_pairing_helper_counts_its_own_repairs(self):
        before_purge = self._count("call_block", "replacement")
        before_drop = self._count("tool_calls", "removal")

        enforce_tool_message_pairing(
            [
                HumanMessage(content="q"),
                AIMessage(
                    content=[{"type": "text", "text": "ok"}, _call_block("call_dead")],
                    tool_calls=[],
                ),
                AIMessage(content="x", tool_calls=[{"name": "t", "args": {}, "id": "call_gone"}]),
            ]
        )

        assert self._count("call_block", "replacement") == before_purge + 1
        assert self._count("tool_calls", "removal") == before_drop + 1


class TestADraftCardKeepsItsWordsForTheModel:
    """ADR-289: the confirmation card and the execution result are ``lia-card``
    HTML in the chat. The context filter reduces an HTML answer to its leading
    prose so the model never re-emits markup — which, applied to these two,
    would erase from the conversation's memory WHAT was sent and TO WHOM. A
    draft card is therefore flattened to its text; a data card keeps the
    historical reduction."""

    RESULT = (
        '<div class="lia-card lia-draft-result"><div class="lia-card-top">'
        '<div class="lia-card-top__title">✅ 2 emails envoyés</div></div>'
        '<div class="lia-sec"><span class="lia-sec__label">✅ Tout va bien</span></div>'
        '<div class="lia-d-row"><span class="material-symbols-outlined">person</span>'
        "<span><strong>Destinataire</strong> : paul@example.org</span></div>"
        '<div class="lia-desc-block">« Bonjour, je voulais te dire que tout va bien »</div></div>'
    )
    QUESTION = (
        "**Brouillon 1 sur 2**\n\n"
        '<div class="lia-card lia-draft"><div class="lia-card-top__title">Tout va bien</div>'
        '<div class="lia-d-row"><span><strong>Destinataire</strong> : paul@example.org</span></div></div>'
        "\n\n---\n\nSouhaitez-vous envoyer cet e-mail ?"
    )

    def test_the_result_card_reaches_the_model_as_text(self):
        (kept,) = filter_for_llm_context([AIMessage(content=self.RESULT)])
        text = str(kept.content)
        assert "<" not in text
        assert "2 emails envoyés" in text
        assert "paul@example.org" in text
        assert "tout va bien" in text

    def test_the_question_keeps_the_question_after_the_card(self):
        (kept,) = filter_for_llm_context([AIMessage(content=self.QUESTION)])
        text = str(kept.content)
        assert "<" not in text
        assert "Brouillon 1 sur 2" in text
        assert "paul@example.org" in text
        assert "Souhaitez-vous envoyer cet e-mail ?" in text

    def test_a_data_card_is_still_reduced_to_its_prose(self):
        content = 'Voici la météo !\n\n<div class="lia-card lia-weather">22 °C</div>'
        (kept,) = filter_for_llm_context([AIMessage(content=content)])
        assert kept.content == "Voici la météo !"

    def test_the_neutralized_mode_keeps_the_words_too(self):
        (kept,) = filter_for_llm_context(
            [AIMessage(content=self.RESULT)], neutralize_formatting=True
        )
        text = str(kept.content)
        assert "paul@example.org" in text and "<" not in text

    #: A card whose values a Markdown rule would take for style.
    VALUES = (
        '<div class="lia-card lia-draft"><div class="lia-card-top__title">A | B **x**</div>'
        '<div class="lia-d-row"><span><strong>Objet</strong> : '
        "2*3*4 [y](https://z.example) &lt;lundi&gt;</span></div></div>"
        "\n\n---\n\n**Souhaitez-vous envoyer cet e-mail ?**"
    )

    @pytest.mark.parametrize("neutralize", [False, True], ids=["plain", "neutralized"])
    def test_a_card_s_values_reach_the_model_whole(self, neutralize: bool) -> None:
        """Stripped as Markdown, « A | B » lost its bar and a link spelled in a
        subject its address (review 14)."""
        (kept,) = filter_for_llm_context(
            [AIMessage(content=self.VALUES)], neutralize_formatting=neutralize
        )
        text = str(kept.content)

        assert "A | B **x**" in text
        assert "Objet : 2*3*4 [y](https://z.example) <lundi>" in text

    def test_the_neutralized_mode_strips_the_question_s_style(self) -> None:
        (kept,) = filter_for_llm_context(
            [AIMessage(content=self.VALUES)], neutralize_formatting=True
        )
        text = str(kept.content)

        assert text.endswith(" Souhaitez-vous envoyer cet e-mail ?")
        assert "**Souhaitez" not in text and "---" not in text


class TestTheModelReadsWhatThePersonSaw:
    """A character reference is read as the chat reads it (ADR-323 review 14):
    a PLAIN card draws « jean_dupont@example.com » as
    ``jean_dupont&#64;example.com``, which a model could reuse as an address."""

    def test_a_plain_card_s_references_are_read(self) -> None:
        (kept,) = filter_for_llm_context(
            [AIMessage(content="- **À** : jean_dupont&#64;example.com")]
        )

        assert kept.content == "- **À** : jean_dupont@example.com"

    def test_an_answer_with_nothing_to_read_is_kept_whole(self) -> None:
        message = AIMessage(content="Bonjour !", id="m-1")

        (kept,) = filter_for_llm_context([message])

        assert kept is message

    def test_a_data_card_s_prose_is_read_too(self) -> None:
        content = 'Voici &#60;3 la météo !\n\n<div class="lia-card lia-weather">22 °C</div>'

        (kept,) = filter_for_llm_context([AIMessage(content=content)])

        assert kept.content == "Voici <3 la météo !"

    def test_the_neutralized_history_reads_them_too(self) -> None:
        (kept,) = filter_for_llm_context(
            [AIMessage(content="**Objet** : &#91;v2&#93; et `&#91;`")], neutralize_formatting=True
        )

        assert str(kept.content).endswith("Objet : [v2] et &#91;")


class TestRichAnswersKeepTheirSynthesis:
    """A rich answer is prose too; only appended data cards are disposable."""

    @pytest.mark.parametrize("with_cards", [False, True], ids=["html", "html_cards"])
    @pytest.mark.parametrize("neutralize", [False, True], ids=["mode_changed", "rich_mode"])
    @pytest.mark.parametrize("quote", ['"', "'"])
    def test_real_rich_history_keeps_the_answer_without_card_payloads(
        self, with_cards: bool, neutralize: bool, quote: str
    ) -> None:
        from src.domains.agents.display.components.base import RenderContext
        from src.domains.agents.display.components.contact_card import ContactCard
        from src.domains.agents.display.components.skill_app_sentinel import SkillAppSentinel

        content = (
            f"<div class={quote}lia-response{quote}>"
            "<p>La réunion est confirmée <strong>lundi à 10 h</strong>.</p>"
            '<div class="lia-callout lia-callout-info">'
            '<p class="lia-callout__title">À prévoir</p><p>Apporter le dossier.</p></div>'
            "</div>"
        )
        if with_cards:
            context = RenderContext(language="fr")
            content += "\n\n" + ContactCard().render({"name": "PRIVATE CARD FIELD"}, context)
            content += "\n\n" + SkillAppSentinel().render(
                {"registry_id": "skill_123", "title": "PRIVATE WIDGET FIELD"}, context
            )
            assert "PRIVATE CARD FIELD" in content and "PRIVATE WIDGET FIELD" in content
        answer = AIMessage(content=content)
        follow_up = HumanMessage(content="Que dois-je apporter ?")

        kept = filter_for_llm_context([answer, follow_up], neutralize_formatting=neutralize)

        text = str(kept[0].content)
        assert "La réunion est confirmée lundi à 10 h." in text
        assert "À prévoir" in text and "Apporter le dossier." in text
        assert "PRIVATE" not in text
        assert "<" not in text and "lia-" not in text and "skill_123" not in text
        assert answer.content == content  # The persisted answer stays rich and immutable.
        assert kept[1] is follow_up

    def test_nested_cards_widgets_and_invisible_content_do_not_become_prose(self) -> None:
        content = (
            '<div class="lia-response"><p>Conserver cette conclusion.</p>'
            '<div class="lia-card"><div><p>PRIVATE CARD</p></div></div>'
            '<div class="lia-mcp-app"><div>PRIVATE WIDGET</div></div>'
            '<div class="lia-page-app"><div>PRIVATE PAGE</div></div>'
            "<script>PRIVATE SCRIPT</script><style>PRIVATE STYLE</style>"
            "<template>PRIVATE TEMPLATE</template><iframe>PRIVATE FRAME</iframe>"
            '<span class="material-symbols-outlined">PRIVATE ICON</span>'
            "<p>Et cette réserve.</p></div>"
        )

        (kept,) = filter_for_llm_context([AIMessage(content=content)])

        assert kept.content == "Conserver cette conclusion. Et cette réserve."

    def test_escaped_markup_and_code_are_read_once_as_literal_text(self) -> None:
        content = (
            '<div class="lia-response"><p>Tom &amp; Jerry : &lt;lundi&gt;.</p>'
            "<pre><code>2*3*4 | [x](https://y.example) &amp;lt;b&amp;gt;</code></pre>"
            "<p>&lt;script&gt;exemple&lt;/script&gt;</p></div>"
        )

        (kept,) = filter_for_llm_context([AIMessage(content=content)], neutralize_formatting=True)

        text = str(kept.content)
        assert "Tom & Jerry : <lundi>." in text
        assert "2*3*4 | [x](https://y.example) &lt;b&gt;" in text
        assert "<script>exemple</script>" in text

    def test_a_truncated_card_does_not_leak_its_payload(self) -> None:
        content = '<div class="lia-response"><p>Conclusion.</p><div class="lia-card">PRIVATE'

        (kept,) = filter_for_llm_context([AIMessage(content=content)])

        assert kept.content == "Conclusion."

    def test_a_misnested_closing_tag_cannot_release_a_card_payload(self) -> None:
        content = (
            '<div class="lia-response"><p>Conclusion.'
            '<div class="lia-card"><span>PRIVATE</p> STILL PRIVATE</div>'
            "<p>Suite.</p></div>"
        )

        (kept,) = filter_for_llm_context([AIMessage(content=content)])

        assert kept.content == "Conclusion. Suite."


# ============================================================================
# A prior answer reaches the model as what was SAID (ADR-404 amendment)
# ============================================================================


def _search_use(ident: str) -> dict[str, object]:
    return {
        "type": "server_tool_use",
        "id": ident,
        "name": "tool_search_tool_bm25",
        "input": {"query": "places"},
    }


def _search_result(ident: str) -> dict[str, object]:
    return {
        "type": "tool_search_tool_result",
        "tool_use_id": ident,
        "content": {
            "type": "tool_search_tool_search_result",
            "tool_references": [{"type": "tool_reference", "tool_name": "get_places_tool"}],
        },
    }


class TestAPriorAnswerKeepsWhatWasSaid:
    """The door keeps a conversation, never the execution behind it.

    Measured 2026-12-07 (dev, deferred tools): a model searched for tools in the
    same reply that called a LIA tool; the search's result came at the head of the
    NEXT reply, the turn's answer. The door dropped the first (it carries
    tool_calls) and kept the second whole: its orphan result reached the provider
    on every later turn, refused each time (HTTP 400), the conversation wedged.
    """

    def test_the_observed_split_keeps_only_the_answer_s_words(self) -> None:
        searching = AIMessage(
            content=[
                {"type": "thinking", "thinking": "look", "signature": "sig"},
                {"type": "tool_use", "id": "toolu_1", "name": "get_events_tool", "input": {}},
                _search_use("srvtoolu_1"),
            ],
            tool_calls=[{"id": "toolu_1", "name": "get_events_tool", "args": {}}],
        )
        answer = AIMessage(
            content=[_search_result("srvtoolu_1"), {"type": "text", "text": "Done."}]
        )
        messages = [
            HumanMessage(content="Plan my evening"),
            searching,
            ToolMessage(content="{}", tool_call_id="toolu_1"),
            answer,
        ]

        result = filter_conversational_messages(messages)

        assert [type(m) for m in result] == [HumanMessage, AIMessage]
        assert result[1].content == [{"type": "text", "text": "Done."}]

    def test_a_complete_provider_pair_does_not_outlive_its_turn(self) -> None:
        answer = AIMessage(
            content=[
                _search_use("srvtoolu_2"),
                _search_result("srvtoolu_2"),
                {"type": "text", "text": "Here."},
            ]
        )

        (kept,) = filter_conversational_messages([answer])

        assert kept.content == [{"type": "text", "text": "Here."}]

    def test_a_reasoning_item_stays_only_with_the_words_it_led_to(self) -> None:
        """A reasoning item must be followed by what it produced; a removed call takes it along."""
        answer = AIMessage(
            content=[
                {"type": "reasoning", "id": "rs_1", "summary": []},
                {"type": "tool_search_call", "id": "ts_1", "status": "completed"},
                {"type": "tool_search_output", "id": "tso_1", "status": "completed"},
                {"type": "reasoning", "id": "rs_2", "summary": []},
                {"type": "text", "text": "Answer.", "annotations": [], "id": "msg_1"},
            ]
        )

        (kept,) = filter_conversational_messages([answer])

        assert kept.content == [
            {"type": "reasoning", "id": "rs_2", "summary": []},
            {"type": "text", "text": "Answer.", "annotations": [], "id": "msg_1"},
        ]

    @pytest.mark.parametrize(
        "content",
        [
            "A plain answer.",
            [
                {"type": "thinking", "thinking": "t", "signature": "s"},
                {"type": "text", "text": "Words."},
            ],
            [
                {"type": "reasoning", "id": "rs_1", "summary": []},
                {"type": "text", "text": "Words.", "annotations": [], "id": "msg_1"},
            ],
            [{"type": "refusal", "refusal": "I cannot help with that.", "id": "msg_2"}],
        ],
    )
    def test_an_answer_without_execution_traffic_passes_by_identity(self, content: object) -> None:
        answer = AIMessage(content=content)

        (kept,) = filter_conversational_messages([answer])

        assert kept is answer

    def test_a_message_left_with_no_words_leaves_the_history(self) -> None:
        silent = AIMessage(content=[_search_use("srvtoolu_3"), _search_result("srvtoolu_3")])

        assert filter_conversational_messages([HumanMessage(content="Hi"), silent]) == [
            HumanMessage(content="Hi")
        ]

    def test_a_block_type_nobody_declared_is_traffic_until_said_otherwise(self) -> None:
        answer = AIMessage(
            content=[{"type": "future_server_call", "id": "x"}, {"type": "text", "text": "Ok."}]
        )

        (kept,) = filter_conversational_messages([answer])

        assert kept.content == [{"type": "text", "text": "Ok."}]

    def test_the_answer_is_copied_never_rebuilt(self) -> None:
        answer = AIMessage(
            content=[_search_use("srvtoolu_4"), _search_result("srvtoolu_4"), "Words."],
            id="ai-4",
            response_metadata={"model_name": "some-model"},
            additional_kwargs={"kept": True},
        )

        (kept,) = filter_conversational_messages([answer])

        assert kept is not answer
        assert kept.content == ["Words."]
        assert (kept.id, kept.response_metadata, kept.additional_kwargs) == (
            "ai-4",
            {"model_name": "some-model"},
            {"kept": True},
        )
