"""
Unit tests for domains.agents.services.memory_extractor module.

Tests the LangMem memory extraction functionality for psychological profiling.

Key scenarios tested:
- LLMAgentConfig instantiation with all required fields
- JSON parsing of extraction results
- Message formatting for extraction
- Memory key generation

Author: Claude Code (Opus 4.5)
Date: 2025-12-21
"""

import json
from datetime import UTC
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.core.config import settings
from src.core.constants import (
    MEMORY_CONTENT_MIN_CHARS,
    MEMORY_TRIGGER_TOPIC_MAX_CHARS,
    MEMORY_USAGE_NUANCE_MAX_CHARS,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.domains.agents.services.memory_extraction_context import render_extraction_prompt
from src.domains.agents.services.memory_extraction_parsing import (
    parse_extraction_result,
)
from src.domains.agents.services.memory_extractor import (
    _format_existing_memories_with_ids,
    _format_messages_for_extraction,
)
from src.domains.memories.schemas import ExtractedMemory


class TestLLMAgentConfigForMemoryExtraction:
    """Tests for LLMAgentConfig instantiation in memory extraction context."""

    def test_llm_agent_config_requires_all_fields(self):
        """Test that LLMAgentConfig fails without required fields.

        This test documents the root cause of the memory extraction failure:
        LLMAgentConfig requires top_p, frequency_penalty, and presence_penalty.
        """
        # This should raise ValidationError without the required fields
        with pytest.raises(Exception):  # Pydantic ValidationError
            LLMAgentConfig(
                model="gpt-4.1-mini",
                temperature=0.3,
                max_tokens=1000,
                # Missing: top_p, frequency_penalty, presence_penalty
            )

    def test_llm_agent_config_with_all_required_fields(self):
        """Test that LLMAgentConfig succeeds with all required fields.

        This is the correct way to instantiate LLMAgentConfig for memory extraction.
        """
        config = LLMAgentConfig(
            model="gpt-4.1-mini",
            temperature=0.3,
            max_tokens=1000,
            top_p=1.0,
            frequency_penalty=0.0,
            presence_penalty=0.0,
        )

        assert config.model == "gpt-4.1-mini"
        assert config.temperature == 0.3
        assert config.max_tokens == 1000
        assert config.top_p == 1.0
        assert config.frequency_penalty == 0.0
        assert config.presence_penalty == 0.0

    def test_llm_agent_config_default_provider(self):
        """Test that LLMAgentConfig defaults to OpenAI provider."""
        config = LLMAgentConfig(
            model="gpt-4.1-mini",
            temperature=0.3,
            max_tokens=1000,
            top_p=1.0,
            frequency_penalty=0.0,
            presence_penalty=0.0,
        )

        assert config.provider == "openai"


class TestFormatMessagesForExtraction:
    """Tests for _format_messages_for_extraction function."""

    def test_format_human_messages(self):
        """Test formatting of human messages."""
        messages = [HumanMessage(content="Hello, how are you?")]
        result = _format_messages_for_extraction(messages, zone=UTC)

        assert "USER: Hello, how are you?" in result

    def test_format_ai_messages(self):
        """Test formatting of AI messages."""
        messages = [AIMessage(content="I'm doing well, thank you!")]
        result = _format_messages_for_extraction(messages, zone=UTC)

        assert "ASSISTANT: I'm doing well, thank you!" in result

    def test_format_mixed_conversation(self):
        """Test formatting of mixed human/AI conversation."""
        messages = [
            HumanMessage(content="Hello"),
            AIMessage(content="Hi there!"),
            HumanMessage(content="How are you?"),
            AIMessage(content="Great, thanks!"),
        ]
        result = _format_messages_for_extraction(messages, zone=UTC)

        assert "USER: Hello" in result
        assert "ASSISTANT: Hi there!" in result
        assert "USER: How are you?" in result
        assert "ASSISTANT: Great, thanks!" in result

    def test_truncate_long_messages(self):
        """Test that messages longer than memory_extraction_message_max_chars are truncated.

        Default limit is 3000 chars, so we use 3500 to trigger truncation.
        """
        long_content = "x" * 3500
        messages = [HumanMessage(content=long_content)]
        result = _format_messages_for_extraction(messages, zone=UTC)

        # Should be truncated to 3000 chars + "..." + "USER: " prefix
        # 3000 + 3 + 6 = 3009 chars max
        assert len(result) < 3500
        assert "..." in result


class TestParseExtractionResult:
    """Tests for parse_extraction_result function."""

    def test_parse_valid_json_array(self):
        """Test parsing of valid JSON array with memories."""
        json_result = json.dumps(
            [
                {
                    "content": "User prefers morning meetings",
                    "category": "preference",
                    "emotional_weight": 3,
                    "trigger_topic": "meetings",
                    "usage_nuance": "Schedule meetings in the morning when possible",
                    "importance": 0.7,
                }
            ]
        )

        memories = parse_extraction_result(json_result)

        assert len(memories) == 1
        assert memories[0].content == "User prefers morning meetings"
        assert memories[0].category == "preference"
        assert memories[0].emotional_weight == 3

    def test_parse_empty_array(self):
        """Test parsing of empty JSON array (no new memories)."""
        json_result = "[]"
        memories = parse_extraction_result(json_result)

        assert len(memories) == 0

    def test_parse_json_with_markdown_fences(self):
        """Test parsing of JSON wrapped in markdown code fences."""
        json_result = """```json
[
  {
    "content": "User likes coffee",
    "category": "preference",
    "emotional_weight": 5,
    "trigger_topic": "coffee",
    "usage_nuance": "Can mention coffee when appropriate",
    "importance": 0.5
  }
]
```"""

        memories = parse_extraction_result(json_result)

        assert len(memories) == 1
        assert memories[0].content == "User likes coffee"

    def test_parse_invalid_json_returns_empty(self):
        """Test that invalid JSON returns empty list (graceful degradation)."""
        invalid_json = "not valid json at all"
        memories = parse_extraction_result(invalid_json)

        assert len(memories) == 0

    def test_parse_non_array_returns_empty(self):
        """Test that non-array JSON returns empty list."""
        json_result = json.dumps({"content": "This is an object, not an array"})
        memories = parse_extraction_result(json_result)

        assert len(memories) == 0

    def test_parse_array_with_invalid_items_skips_them(self):
        """Test that invalid items in array are skipped, valid ones are kept."""
        json_result = json.dumps(
            [
                {
                    "content": "Valid memory",
                    "category": "preference",
                    "emotional_weight": 0,
                    "trigger_topic": "",
                    "usage_nuance": "",
                    "importance": 0.5,
                },
                {
                    # Missing required fields
                    "invalid": "item"
                },
            ]
        )

        memories = parse_extraction_result(json_result)

        # Only the valid memory should be parsed
        assert len(memories) == 1
        assert memories[0].content == "Valid memory"


class TestRejectedEntryLoggingCarriesNoContent:
    """A dropped extraction entry must be loud AND silent about its payload.

    Raising this branch from ``debug`` to ``warning`` (2026-08-28) is what makes
    a vocabulary drift visible — but WARNING is above the DEBUG line where the
    repo allows memory content to appear. A Pydantic message renders
    ``input_value=...``, and for this parser that value is the user's own
    sentence, so the message must never be logged verbatim.
    """

    @staticmethod
    def _capture(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
        from src.domains.agents.services import memory_extraction_parsing

        captured: list[dict] = []

        class _Recorder:
            def warning(self, event: str, **kwargs: object) -> None:
                captured.append({"event": event, **kwargs})

            def __getattr__(self, _name: str):  # debug/info/error are no-ops
                return lambda *args, **kwargs: None

        monkeypatch.setattr(memory_extraction_parsing, "logger", _Recorder())
        return captured

    def test_the_rejection_is_logged(self, monkeypatch: pytest.MonkeyPatch) -> None:
        captured = self._capture(monkeypatch)
        parse_extraction_result(
            json.dumps([{"action": "create", "content": 42, "category": "personal"}])
        )
        assert [entry["event"] for entry in captured] == ["memory_item_validation_failed"]

    def test_no_submitted_value_reaches_the_log(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The failing FIELD is the signal; the failing VALUE is user data."""
        captured = self._capture(monkeypatch)
        secret = "Ma soeur Claire est en soins palliatifs"
        parse_extraction_result(
            json.dumps([{"action": "create", "content": {"note": secret}, "category": "personal"}])
        )
        blob = json.dumps(captured, default=str, ensure_ascii=False)
        assert "Claire" not in blob and "palliatifs" not in blob, blob
        assert "content" in blob, "the failing field must still be named"

    def test_a_drifted_category_stays_greppable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The whole point of the level change: seeing WHICH category was refused."""
        captured = self._capture(monkeypatch)
        parse_extraction_result(
            json.dumps([{"action": "create", "content": "A rule.", "category": "imaginary"}])
        )
        assert captured[0]["category"] == "imaginary"

    def test_a_fact_past_the_ceiling_is_refused_and_says_so(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Nothing cuts a person's fact in half to fit: it is dropped, and the log says why."""
        captured = self._capture(monkeypatch)
        too_long = "Claire " * settings.memory_content_max_chars
        kept = parse_extraction_result(
            json.dumps([{"action": "create", "content": too_long, "category": "sensitivity"}])
        )
        assert kept == []
        assert captured[0]["errors"] == ["content:string_too_long"]
        assert "Claire" not in json.dumps(captured, default=str, ensure_ascii=False)

    @pytest.mark.parametrize(
        ("entry", "missing"),
        [
            ({"content": "Ma soeur Claire est en soins palliatifs"}, ["category"]),
            ({"category": "personal"}, ["content"]),
            ({}, ["content", "category"]),
        ],
    )
    def test_a_creation_that_lacks_a_field_names_it(
        self, monkeypatch: pytest.MonkeyPatch, entry: dict[str, str], missing: list[str]
    ) -> None:
        """Dropped at DEBUG, it read as « the user said nothing worth remembering »."""
        captured = self._capture(monkeypatch)
        kept = parse_extraction_result(json.dumps([{"action": "create", **entry}]))
        assert kept == []
        (line,) = captured
        assert (line["event"], line["missing"]) == ("memory_item_missing_required_fields", missing)
        assert "Claire" not in json.dumps(captured, default=str, ensure_ascii=False)

    def test_a_category_that_is_not_a_token_is_not_printed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The field is model-provided: anything can be in it, content included."""
        captured = self._capture(monkeypatch)
        parse_extraction_result(
            json.dumps(
                [
                    {
                        "action": "create",
                        "content": "A rule.",
                        "category": "Claire est en soins palliatifs",
                    }
                ]
            )
        )
        assert "Claire" not in json.dumps(captured, default=str, ensure_ascii=False)


class TestExtractedMemorySchema:
    """Tests for ExtractedMemory validation (create/update/delete actions)."""

    def test_extracted_memory_create_defaults(self):
        """Test ExtractedMemory with create action (default)."""
        memory = ExtractedMemory(
            content="Test memory content",
            category="personal",
        )

        assert memory.action == "create"
        assert memory.memory_id is None
        assert memory.content == "Test memory content"
        assert memory.category == "personal"

    def test_extracted_memory_update(self):
        """Test ExtractedMemory with update action."""
        memory = ExtractedMemory(
            action="update",
            memory_id="abc-123",
            content="Updated content",
        )

        assert memory.action == "update"
        assert memory.memory_id == "abc-123"

    def test_extracted_memory_delete(self):
        """Test ExtractedMemory with delete action."""
        memory = ExtractedMemory(
            action="delete",
            memory_id="abc-123",
        )

        assert memory.action == "delete"
        assert memory.memory_id == "abc-123"
        assert memory.content is None

    def test_extracted_memory_backward_compat(self):
        """Test backward compatibility: no action field defaults to create."""
        memory = ExtractedMemory(
            content="Test",
            category="personal",
            emotional_weight=5,
            importance=0.8,
        )

        assert memory.action == "create"

    def test_extracted_memory_emotional_weight_bounds(self):
        """Test that emotional_weight is bounded between -10 and 10."""
        memory = ExtractedMemory(content="Test", category="personal", emotional_weight=-10)
        assert memory.emotional_weight == -10

        memory = ExtractedMemory(content="Test", category="personal", emotional_weight=10)
        assert memory.emotional_weight == 10

        with pytest.raises(Exception):
            ExtractedMemory(content="Test", category="personal", emotional_weight=-11)

        with pytest.raises(Exception):
            ExtractedMemory(content="Test", category="personal", emotional_weight=11)

    def test_extracted_memory_importance_bounds(self):
        """Test that importance is bounded between 0.0 and 1.0."""
        memory = ExtractedMemory(content="Test", category="personal", importance=0.0)
        assert memory.importance == 0.0

        memory = ExtractedMemory(content="Test", category="personal", importance=1.0)
        assert memory.importance == 1.0

        with pytest.raises(Exception):
            ExtractedMemory(content="Test", category="personal", importance=-0.1)

        with pytest.raises(Exception):
            ExtractedMemory(content="Test", category="personal", importance=1.1)


@pytest.mark.unit
class TestFormatExistingMemoriesWithIds:
    """Tests for _format_existing_memories_with_ids — no pin tag (ADR-405)."""

    def _make_memory(self, **overrides):
        defaults = {
            "id": "uuid-xyz",
            "content": "I work as an accountant",
            "category": "personal",
            "importance": 0.8,
            "pinned": False,
        }
        defaults.update(overrides)
        return SimpleNamespace(**defaults)

    def test_a_memory_line_carries_its_id_and_content(self):
        memory = self._make_memory()
        result = _format_existing_memories_with_ids([(memory, 0.85)])

        assert "uuid-xyz" in result
        assert "I work as an accountant" in result

    def test_no_pin_tag_reaches_the_extraction_prompt(self):
        """The pin locks nothing the extractor may do, so the model is told nothing of it."""
        pinned = self._make_memory(id="pinned-uuid", pinned=True, content="pinned fact")
        unpinned = self._make_memory(id="normal-uuid", pinned=False, content="normal fact")
        result = _format_existing_memories_with_ids([(pinned, 0.9), (unpinned, 0.8)])

        lines = result.splitlines()
        assert len(lines) == 2
        assert "[PINNED]" not in result
        assert any("pinned-uuid" in line and "pinned fact" in line for line in lines)

    def test_empty_list_returns_none_string(self):
        assert _format_existing_memories_with_ids([]) == "None"


class TestMemoryExtractionPromptDoctrine:
    """Doctrine guards for the extraction prompt (2026-07-23, revised 2026-12-21).

    A bare slot must NOT be stored as a memory: the agenda and the lists hold it, storing
    it duplicates. Until 2026-12-21 every dated fact that would not outlive its date was
    refused with it; since memories have a lifetime (ADR-415), an occasion the person
    lives or prepares is kept, as a passing fact. These are regression guards so the
    doctrine cannot silently disappear from the prompt.
    """

    def _prompt(self) -> str:
        from src.domains.agents.prompts import load_prompt

        return str(load_prompt("memory_extraction_prompt"))

    def test_prompt_formats_without_broken_placeholders(self):
        """The template must format with the extractor's exact kwargs."""
        assert "bonjour" in self._rendered()

    @staticmethod
    def _rendered() -> str:
        return render_extraction_prompt(
            conversation="USER: bonjour",
            existing_memories="None",
            known_relationships=[],
            health_context="",
            zone=UTC,
        )

    def test_every_bound_the_parser_enforces_is_published_to_the_model(self):
        """The model reads the bound it is held to, from the placeholder, never from prose.

        ``content`` had no bound here at all: the model could not know it was writing
        495 characters of a 500-character field, and the only two numbers the prompt
        did state were copies nothing tied to what the parser refuses.
        """
        rendered = self._rendered()
        assert (
            f"between {MEMORY_CONTENT_MIN_CHARS} and "
            f"{settings.memory_content_max_chars} characters"
        ) in rendered
        assert f"(≤{MEMORY_USAGE_NUANCE_MAX_CHARS} chars)" in rendered
        assert f"(≤{MEMORY_TRIGGER_TOPIC_MAX_CHARS} chars)" in rendered
        template = self._prompt()
        assert "≤300" not in template and "≤100" not in template

    def test_a_bare_slot_is_excluded(self):
        """Scheduled slots (appointments/reservations) are excluded generically."""
        prompt = self._prompt().lower()
        assert "a bare slot or errand" in prompt
        # Named exemplars of the excluded class.
        assert "appointment" in prompt and "reservation" in prompt

    def test_the_prompt_states_no_pin_lock(self):
        """ADR-405 with ADR-284: the pin locks nothing, so the prompt says nothing of a lock."""
        prompt = self._prompt()
        assert "[PINNED]" not in prompt
        assert "user-locked" not in prompt

    def test_a_directive_is_retired_only_on_an_explicit_revocation(self):
        """A revoked rule is retired, a one-off exception changes nothing (ADR-405)."""
        prompt = self._prompt()
        assert "NEVER emit `delete` on a `procedural` memory" not in prompt
        assert "explicitly revokes" in prompt
        assert "one-off exception" in prompt

    def test_an_event_is_lived_and_never_a_bare_slot(self):
        """A celebration or an exam ahead is an `event` (ADR-415); an appointment is not."""
        prompt = self._prompt()
        assert "an occasion they live, prepare or go through" in prompt
        assert "NOT a bare slot" in prompt

    def test_a_directive_is_asked_for_its_category(self):
        """« Its `content` alone » was read to the letter: no category, and the rule was lost.

        The parser refuses a creation without a category, so the one sentence that says
        what a directive leaves out must say what it never leaves out.
        """
        prompt = self._prompt()
        assert "`category` and its `content`, both always stated" in prompt
        assert "is its `content` alone" not in prompt
