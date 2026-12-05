"""
Unit tests for token counter service.

Phase: Session 8 - Tests Services
Created: 2025-11-20

Focus: token counting of a text and of messages (the progressive catalogue
fallback this module also carried had no caller in production and left on
2026-12-04, with its tests)
"""

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from src.domains.agents.services.token_counter_service import (
    TokenCounterService,
    get_token_counter,
)


@pytest.fixture
def token_counter():
    """Provide TokenCounterService instance."""
    return TokenCounterService(model_name="gpt-4")


class TestCountTokens:
    def test_count_tokens_empty_string(self, token_counter):
        """Test counting tokens for empty string."""
        count = token_counter.count_tokens("")
        assert count == 0

    def test_count_tokens_simple_text(self, token_counter):
        """Test counting tokens for simple text."""
        count = token_counter.count_tokens("Hello, world!")
        assert count > 0
        assert count < 10  # Should be a few tokens

    def test_count_tokens_longer_text(self, token_counter):
        """Test counting tokens for longer text."""
        text = "This is a longer text " * 100  # ~500 words
        count = token_counter.count_tokens(text)
        assert count > 100  # Should be many tokens


class TestCountMessageTokens:
    def test_count_message_tokens_human_message(self, token_counter):
        """Test counting tokens for human message."""
        message = HumanMessage(content="Hello, how are you?")
        count = token_counter.count_message_tokens(message)
        assert count > 0

    def test_count_message_tokens_system_message(self, token_counter):
        """Test counting tokens for system message."""
        message = SystemMessage(content="You are a helpful assistant.")
        count = token_counter.count_message_tokens(message)
        assert count > 0

    def test_count_message_tokens_empty_content(self, token_counter):
        """Test counting tokens for message with empty content."""
        message = HumanMessage(content="")
        count = token_counter.count_message_tokens(message)
        assert count >= 0  # May have overhead tokens


class TestCountMessagesTokens:
    def test_count_messages_tokens_empty_list(self, token_counter):
        """Test counting tokens for empty message list."""
        count = token_counter.count_messages_tokens([])
        assert count == 0

    def test_count_messages_tokens_single_message(self, token_counter):
        """Test counting tokens for single message."""
        messages = [HumanMessage(content="Hello")]
        count = token_counter.count_messages_tokens(messages)
        assert count > 0

    def test_count_messages_tokens_multiple_messages(self, token_counter):
        """Test counting tokens for multiple messages."""
        messages = [
            SystemMessage(content="You are helpful."),
            HumanMessage(content="What is Python?"),
            HumanMessage(content="Tell me more."),
        ]
        count = token_counter.count_messages_tokens(messages)
        assert count > 0


class TestGetTokenCounter:
    def test_get_token_counter_returns_instance(self):
        """Test that get_token_counter returns TokenCounterService instance."""
        counter = get_token_counter()
        assert isinstance(counter, TokenCounterService)

    def test_get_token_counter_returns_singleton(self):
        """Test that get_token_counter returns same instance."""
        counter1 = get_token_counter()
        counter2 = get_token_counter()
        assert counter1 is counter2


class TestModelName:
    def test_default_model_name(self):
        """Test that default model name is gpt-4."""
        counter = TokenCounterService()
        assert counter.model_name == "gpt-4"

    def test_custom_model_name(self):
        """Test that custom model name is used."""
        counter = TokenCounterService(model_name="gpt-3.5-turbo")
        assert counter.model_name == "gpt-3.5-turbo"
