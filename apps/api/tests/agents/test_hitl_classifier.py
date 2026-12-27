"""
Comprehensive tests for HITL Response Classifier.

Tests the HitlResponseClassifier service covering:
- Classification decisions (APPROVE/REJECT/EDIT/AMBIGUOUS)
- Action type extraction (search/send/delete/create/list/get/generic)
- Context formatting and prompt building
- Contextual examples generation
- EDIT demotion logic (missing params and low confidence)
- Answers nobody can use, and LLM failures
- Metrics tracking
- Edge cases (empty context, ambiguous responses)

Coverage target: 85%+ for hitl_classifier.py
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.core.config import settings
from src.core.constants import HITL_CLASSIFIER_PROMPT_VERSION_DEFAULT, HITL_REPLY_READINGS_MAX
from src.core.prompt_layout import single_call_messages
from src.domains.agents.constants import (
    ACTION_TYPE_CREATE,
    ACTION_TYPE_DELETE,
    ACTION_TYPE_GENERIC,
    ACTION_TYPE_GET,
    ACTION_TYPE_LIST,
    ACTION_TYPE_SEARCH,
    ACTION_TYPE_SEND,
)
from src.domains.agents.services.hitl_classifier import (
    ClassificationResult,
    HitlResponseClassifier,
    UnreadReplyError,
    _load_classifier_example_sections,
)

# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture(autouse=True)
def _real_classifier_examples() -> None:
    """Load the real few-shot examples BEFORE a test patches ``load_prompt``.

    The examples are cached per process. A test that patches ``load_prompt`` and
    runs first in its worker (xdist sends a class alone) would otherwise cache
    the fake template — which has no ``default`` section — for every later test.
    """
    _load_classifier_example_sections()


@pytest.fixture
def mock_llm():
    """The slot's model, asked in words: its verdict comes back as the JSON it wrote.

    Only the model is a double. Its answer goes through the structured door of every
    slot, which reads it, or says why nobody can.
    """
    slot = SimpleNamespace(provider="perplexity", model="m", temperature=0.0)
    with (
        patch("src.domains.agents.services.hitl_classifier.get_llm") as mock,
        patch(
            "src.domains.agents.services.hitl_classifier.get_llm_config_for_agent",
            return_value=slot,
        ),
        patch("src.infrastructure.llm.structured_output.enforce_usage_limit", AsyncMock()),
    ):
        llm_instance = MagicMock()
        llm_instance.ainvoke = AsyncMock()
        mock.return_value = llm_instance
        yield llm_instance


@pytest.fixture
def classifier(mock_llm):
    """HitlResponseClassifier instance with mocked LLM."""
    return HitlResponseClassifier()


# ============================================================================
# Test ClassificationResult Model
# ============================================================================


class TestClassificationResult:
    """Test ClassificationResult Pydantic model."""

    def test_valid_approve_result(self):
        """Test creating valid APPROVE result."""
        result = ClassificationResult(
            decision="APPROVE", confidence=0.95, reasoning="User confirmed with 'oui'"
        )
        assert result.decision == "APPROVE"
        assert result.confidence == 0.95
        assert result.reasoning == "User confirmed with 'oui'"
        assert result.edited_params is None
        assert result.clarification_question is None

    def test_valid_reject_result(self):
        """Test creating valid REJECT result."""
        result = ClassificationResult(
            decision="REJECT", confidence=0.90, reasoning="User said 'non annule'"
        )
        assert result.decision == "REJECT"
        assert result.confidence == 0.90

    def test_valid_edit_result_with_params(self):
        """Test creating valid EDIT result with edited_params."""
        result = ClassificationResult(
            decision="EDIT",
            confidence=0.85,
            reasoning="User corrected query to 'paul'",
            edited_params={"query": "paul"},
        )
        assert result.decision == "EDIT"
        assert result.edited_params == {"query": "paul"}

    def test_valid_ambiguous_result_with_clarification(self):
        """Test creating valid AMBIGUOUS result with clarification question."""
        result = ClassificationResult(
            decision="AMBIGUOUS",
            confidence=0.50,
            reasoning="User response is unclear",
            clarification_question="Peux-tu préciser ?",
        )
        assert result.decision == "AMBIGUOUS"
        assert result.clarification_question == "Peux-tu préciser ?"

    def test_invalid_decision_type(self):
        """Test that invalid decision type raises validation error."""
        with pytest.raises(ValueError):
            ClassificationResult(
                decision="INVALID",
                confidence=0.5,
                reasoning="Test",  # type: ignore
            )

    def test_confidence_validation_range(self):
        """Test confidence score validation (0.0-1.0)."""
        # Valid confidence scores
        ClassificationResult(decision="APPROVE", confidence=0.0, reasoning="Test")
        ClassificationResult(decision="APPROVE", confidence=1.0, reasoning="Test")

        # Invalid confidence scores
        with pytest.raises(ValueError):
            ClassificationResult(decision="APPROVE", confidence=-0.1, reasoning="Test")
        with pytest.raises(ValueError):
            ClassificationResult(decision="APPROVE", confidence=1.5, reasoning="Test")


# ============================================================================
# Test Classifier Initialization
# ============================================================================


class TestClassifierInit:
    """Test HitlResponseClassifier initialization with get_llm factory."""

    def test_init_default_params(self):
        """Test classifier initialization with default parameters."""
        with patch("src.domains.agents.services.hitl_classifier.get_llm") as mock_get_llm:
            mock_get_llm.return_value = MagicMock()
            HitlResponseClassifier()

            # Verify get_llm factory was called with correct llm_type
            mock_get_llm.assert_called_once()
            call_kwargs = mock_get_llm.call_args.kwargs
            assert call_kwargs.get("llm_type") == "hitl_classifier"
            # No config_override when using defaults
            assert call_kwargs.get("config_override") is None

    def test_init_custom_params(self):
        """Test classifier initialization with custom parameters."""
        with patch("src.domains.agents.services.hitl_classifier.get_llm") as mock_get_llm:
            mock_get_llm.return_value = MagicMock()
            HitlResponseClassifier(
                model="gpt-4.1-mini",
                temperature=0.2,
                top_p=0.95,
                frequency_penalty=0.5,
                presence_penalty=0.3,
            )

            # Verify get_llm factory was called with custom config_override
            mock_get_llm.assert_called_once()
            call_kwargs = mock_get_llm.call_args.kwargs
            assert call_kwargs.get("llm_type") == "hitl_classifier"
            config_override = call_kwargs.get("config_override")
            assert config_override is not None
            assert config_override.get("model") == "gpt-4.1-mini"
            assert config_override.get("temperature") == 0.2
            assert config_override.get("top_p") == 0.95
            assert config_override.get("frequency_penalty") == 0.5
            assert config_override.get("presence_penalty") == 0.3

    def test_init_stores_llm_from_factory(self):
        """Test that classifier stores the LLM instance from factory."""
        with patch("src.domains.agents.services.hitl_classifier.get_llm") as mock_get_llm:
            mock_llm_instance = MagicMock()
            mock_get_llm.return_value = mock_llm_instance

            classifier = HitlResponseClassifier()

            # Verify the LLM instance is stored
            assert classifier.llm is mock_llm_instance


# ============================================================================
# Test Action Type Extraction
# ============================================================================


class TestActionTypeExtraction:
    """Test _extract_action_type method."""

    def test_extract_search_action_type(self, classifier):
        """Test extracting SEARCH action type."""
        context = [{"name": "search_contacts", "args": {"query": "John"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_SEARCH

    def test_extract_send_action_type(self, classifier):
        """Test extracting SEND action type."""
        context = [{"name": "send_email", "args": {"to": "john@example.com"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_SEND

    def test_extract_delete_action_type(self, classifier):
        """Test extracting DELETE action type."""
        context = [{"name": "delete_contact", "args": {"id": "123"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_DELETE

    def test_extract_create_action_type(self, classifier):
        """Test extracting CREATE action type."""
        context = [{"name": "create_contact", "args": {"name": "Jane"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_CREATE

    def test_extract_list_action_type(self, classifier):
        """Test extracting LIST action type."""
        context = [{"name": "list_contacts", "args": {}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_LIST

    def test_extract_get_action_type(self, classifier):
        """Test extracting GET action type."""
        context = [{"name": "get_contact_details", "args": {"id": "123"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_GET

    def test_extract_generic_action_type(self, classifier):
        """Test extracting GENERIC action type for unknown tools."""
        context = [{"name": "unknown_tool", "args": {}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_GENERIC

    def test_extract_action_type_legacy_keys(self, classifier):
        """Test action type extraction with legacy tool_name/tool_args keys."""
        context = [{"tool_name": "search_contacts", "tool_args": {"query": "John"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_SEARCH

    def test_extract_action_type_empty_context(self, classifier):
        """Test action type extraction with empty context."""
        action_type = classifier._extract_action_type([])
        assert action_type == ACTION_TYPE_GENERIC

    def test_extract_action_type_multiple_actions(self, classifier):
        """Test action type extraction with multiple actions (future multi-HITL)."""
        context = [
            {"name": "search_contacts", "args": {"query": "John"}},
            {"name": "send_email", "args": {"to": "john@example.com"}},
        ]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_GENERIC

    def test_extract_action_type_french_keywords(self, classifier):
        """Test action type extraction with French keywords."""
        context = [{"name": "recherche_contacts", "args": {"query": "Jean"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_SEARCH

    def test_extract_action_type_case_insensitive(self, classifier):
        """Test action type extraction is case-insensitive."""
        context = [{"name": "SEARCH_CONTACTS", "args": {"query": "John"}}]
        action_type = classifier._extract_action_type(context)
        assert action_type == ACTION_TYPE_SEARCH


# ============================================================================
# Test Context Formatting
# ============================================================================


class TestContextFormatting:
    """Test _format_action_context method.

    The description is ENGLISH on purpose: it is prompt scaffolding around a
    versioned English prompt, and the user's reply may be in any of the six
    languages. These assertions were written when it was French and pinned the
    old wording; the language migration is guarded by
    ``tests/unit/domains/agents/services/test_hitl_classifier_i18n.py``.
    """

    def test_format_search_context(self, classifier):
        """Test formatting search action context."""
        context = [{"name": "search_contacts", "args": {"query": "John"}}]
        formatted = classifier._format_action_context(context)
        assert "search for 'John'" in formatted
        assert "parameter: query" in formatted

    def test_format_delete_context(self, classifier):
        """Test formatting delete action context."""
        context = [{"name": "delete_contact", "args": {"id": "123"}}]
        formatted = classifier._format_action_context(context)
        assert "deletion" in formatted
        assert "delete_contact" in formatted

    def test_format_send_context(self, classifier):
        """Test formatting send action context."""
        context = [{"name": "send_email", "args": {"to": "john@example.com"}}]
        formatted = classifier._format_action_context(context)
        assert "send" in formatted
        assert "send_email" in formatted

    def test_format_create_context(self, classifier):
        """Test formatting create action context."""
        context = [{"name": "create_contact", "args": {"name": "Jane"}}]
        formatted = classifier._format_action_context(context)
        assert "creation" in formatted
        assert "create_contact" in formatted

    def test_format_generic_context(self, classifier):
        """Test formatting generic action context."""
        context = [{"name": "unknown_tool", "args": {"param": "value"}}]
        formatted = classifier._format_action_context(context)
        assert "unknown_tool" in formatted
        assert "param" in formatted

    def test_format_empty_context(self, classifier):
        """Test formatting empty context."""
        formatted = classifier._format_action_context([])
        assert formatted == "an action"

    def test_format_multiple_actions(self, classifier):
        """Test formatting multiple actions."""
        context = [
            {"name": "search_contacts", "args": {"query": "John"}},
            {"name": "send_email", "args": {"to": "john@example.com"}},
        ]
        formatted = classifier._format_action_context(context)
        assert "2 actions" in formatted

    def test_format_context_legacy_keys(self, classifier):
        """Test formatting context with legacy tool_name/tool_args keys."""
        context = [{"tool_name": "search_contacts", "tool_args": {"query": "Marie"}}]
        formatted = classifier._format_action_context(context)
        assert "search for 'Marie'" in formatted

    def test_format_context_with_alternate_query_key(self, classifier):
        """Test formatting context with alternate query key 'q'."""
        context = [{"name": "search_contacts", "args": {"q": "Paul"}}]
        formatted = classifier._format_action_context(context)
        assert "search for 'Paul'" in formatted

    def test_format_context_none_tool_name(self, classifier):
        """Test formatting context when name is None."""
        context = [{"name": None, "args": {"param": "value"}}]
        formatted = classifier._format_action_context(context)
        assert "action" in formatted


# ============================================================================
# Test Contextual Examples Generation
# ============================================================================


class TestContextualExamples:
    """Test _get_contextual_examples method."""

    def test_get_search_examples(self, classifier):
        """Test getting contextual examples for SEARCH actions."""
        examples = classifier._get_contextual_examples(ACTION_TYPE_SEARCH, "recherche de 'John'")
        assert "APPROVE" in examples
        assert "REJECT" in examples
        assert "EDIT" in examples
        assert "no search paul" in examples
        assert "yes" in examples

    def test_get_send_examples(self, classifier):
        """Test getting contextual examples for SEND actions."""
        examples = classifier._get_contextual_examples(ACTION_TYPE_SEND, "envoi d'email")
        assert "APPROVE" in examples
        assert "REJECT" in examples
        assert "EDIT" in examples
        assert "no send to jean" in examples

    def test_get_delete_examples(self, classifier):
        """Test getting contextual examples for DELETE actions."""
        examples = classifier._get_contextual_examples(ACTION_TYPE_DELETE, "suppression")
        assert "APPROVE" in examples
        assert "REJECT" in examples
        assert "EDIT" in examples
        assert "yes delete it" in examples

    def test_get_generic_examples(self, classifier):
        """Test getting contextual examples for GENERIC actions."""
        examples = classifier._get_contextual_examples(ACTION_TYPE_GENERIC, "action")
        assert "APPROVE" in examples
        assert "REJECT" in examples
        assert "EDIT" in examples


# ============================================================================
# Test Prompt Building
# ============================================================================


class TestPromptBuilding:
    """Test _render_prompt and the messages the call sends (ADR-309 single call)."""

    @patch("src.domains.agents.services.hitl_classifier.load_prompt")
    @patch("src.core.config.get_settings")
    def test_render_prompt_with_versioned_template(
        self, mock_settings, mock_load_prompt, classifier
    ):
        """The versioned template is rendered with the action context and the reply."""
        settings_mock = MagicMock()
        settings_mock.hitl_classifier_prompt_version = HITL_CLASSIFIER_PROMPT_VERSION_DEFAULT
        mock_settings.return_value = settings_mock
        mock_load_prompt.return_value = "Classification for {action_type}: {action_desc}\nResponse: {response}\n[[EXAMPLES_PLACEHOLDER]]"

        context = [{"name": "search_contacts", "args": {"query": "John"}}]
        rendered = classifier._render_prompt("oui", context, "Europe/Paris")

        assert "recherche" in rendered.lower()
        assert "oui" in rendered
        mock_load_prompt.assert_called_once_with(
            "hitl_classifier_prompt", version=HITL_CLASSIFIER_PROMPT_VERSION_DEFAULT
        )
        # A template with no marker is sent as one user message: never a system message alone,
        # which a provider requiring a user message refuses.
        (message,) = single_call_messages(rendered)
        assert isinstance(message, HumanMessage)

    def test_render_prompt_uses_versioned_settings(self, classifier):
        """The real template: rules and examples as the system message, the reply as the user's."""
        context = [{"name": "search_contacts", "args": {"query": "John"}}]

        system, user = single_call_messages(
            classifier._render_prompt("oui", context, "Europe/Paris")
        )

        assert isinstance(system, SystemMessage) and isinstance(user, HumanMessage)
        assert "oui" in user.content and "oui" not in system.content
        assert "APPROVE" in system.content or "approve" in system.content.lower()

    def test_render_prompt_with_different_action_types(self, classifier):
        """Every action type renders a call holding a user message."""
        test_cases = [
            (ACTION_TYPE_SEARCH, [{"name": "search_contacts", "args": {"query": "John"}}]),
            (ACTION_TYPE_SEND, [{"name": "send_email", "args": {"to": "john@example.com"}}]),
            (ACTION_TYPE_DELETE, [{"name": "delete_contact", "args": {"id": "123"}}]),
        ]

        for _expected_type, context in test_cases:
            messages = single_call_messages(
                classifier._render_prompt("oui", context, "Europe/Paris")
            )
            assert [type(message) for message in messages] == [SystemMessage, HumanMessage]


# ============================================================================
# Test Classification with APPROVE Decision
# ============================================================================


@pytest.mark.asyncio
class TestClassifyApprove:
    """Test classify method with APPROVE decisions."""

    async def test_classify_approve_simple_yes(self, classifier, mock_llm):
        """Test classification of simple 'oui' as APPROVE."""
        # Mock LLM response
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "APPROVE",
                "confidence": 0.95,
                "reasoning": "User confirmed with 'oui'",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "John"}}]
        result = await classifier.classify("oui", context, "Europe/Paris")

        assert result.decision == "APPROVE"
        assert result.confidence == 0.95
        assert mock_llm.ainvoke.called

    async def test_classify_approve_ok_vas_y(self, classifier, mock_llm):
        """Test classification of 'ok vas-y' as APPROVE."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "APPROVE",
                "confidence": 0.90,
                "reasoning": "User confirmed with 'ok vas-y'",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "send_email", "args": {"to": "john@example.com"}}]
        result = await classifier.classify("ok vas-y", context, "Europe/Paris")

        assert result.decision == "APPROVE"
        assert result.confidence >= 0.90


# ============================================================================
# Test Classification with REJECT Decision
# ============================================================================


@pytest.mark.asyncio
class TestClassifyReject:
    """Test classify method with REJECT decisions."""

    async def test_classify_reject_simple_no(self, classifier, mock_llm):
        """Test classification of simple 'non' as REJECT."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "REJECT",
                "confidence": 0.92,
                "reasoning": "User rejected with 'non'",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "John"}}]
        result = await classifier.classify("non", context, "Europe/Paris")

        assert result.decision == "REJECT"
        assert result.confidence >= 0.90

    async def test_classify_reject_non_annule(self, classifier, mock_llm):
        """Test classification of 'non annule' as REJECT."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "REJECT",
                "confidence": 0.95,
                "reasoning": "User rejected with 'non annule'",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "delete_contact", "args": {"id": "123"}}]
        result = await classifier.classify("non annule", context, "Europe/Paris")

        assert result.decision == "REJECT"


# ============================================================================
# Test Classification with EDIT Decision
# ============================================================================


@pytest.mark.asyncio
class TestClassifyEdit:
    """Test classify method with EDIT decisions."""

    async def test_classify_edit_with_new_query(self, classifier, mock_llm):
        """Test classification of 'non recherche paul' as EDIT with new query."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.88,
                "reasoning": "User wants to search for 'paul' instead",
                "edited_params": {"query": "paul"},
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("non recherche paul", context, "Europe/Paris")

        assert result.decision == "EDIT"
        assert result.edited_params == {"query": "paul"}
        assert result.confidence >= 0.75  # Above demotion threshold

    async def test_classify_edit_plutot_jean(self, classifier, mock_llm):
        """Test classification of 'plutôt jean' as EDIT."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.85,
                "reasoning": "User wants to search for 'jean' instead",
                "edited_params": {"query": "jean"},
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "marie"}}]
        result = await classifier.classify("plutôt jean", context, "Europe/Paris")

        assert result.decision == "EDIT"
        assert result.edited_params == {"query": "jean"}


# ============================================================================
# Test EDIT Demotion Logic
# ============================================================================


@pytest.mark.asyncio
class TestEditDemotion:
    """Test EDIT decision demotion logic."""

    @pytest.fixture(autouse=True)
    def mock_metrics(self):
        """Mock Prometheus metrics to avoid multiprocess registry issues in tests."""
        with (
            patch(
                "src.infrastructure.observability.metrics_agents.hitl_classification_demoted_total"
            ) as mock_demoted,
            patch(
                "src.infrastructure.observability.metrics_agents.hitl_clarification_fallback_total"
            ) as mock_fallback,
        ):
            # Mock the labels().inc() chain
            mock_demoted.labels.return_value.inc = MagicMock()
            mock_fallback.inc = MagicMock()
            yield {"demoted": mock_demoted, "fallback": mock_fallback}

    async def test_edit_demoted_missing_params(self, classifier, mock_llm):
        """Test EDIT demoted to AMBIGUOUS when edited_params is missing."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.85,
                "reasoning": "User wants to edit but params unclear",
                # No edited_params field
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("change it", context, "Europe/Paris")

        # Should be demoted to AMBIGUOUS
        assert result.decision == "AMBIGUOUS"
        # Read from settings, never hardcoded: the threshold is configurable.
        assert result.confidence == settings.hitl_demotion_confidence
        # No invented question: this service does not know the user's language,
        # and the question is streamed verbatim. The resume mapper localizes it.
        assert result.clarification_question is None
        assert result.edited_params == {}

    async def test_edit_demoted_empty_params(self, classifier, mock_llm):
        """Test EDIT demoted to AMBIGUOUS when edited_params is empty dict."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.80,
                "reasoning": "User wants to edit",
                "edited_params": {},  # Empty dict
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("change it", context, "Europe/Paris")

        # Should be demoted to AMBIGUOUS (empty dict is falsy)
        assert result.decision == "AMBIGUOUS"
        assert result.clarification_question is None

    async def test_edit_not_demoted_low_confidence_with_valid_params(self, classifier, mock_llm):
        """Test EDIT NOT demoted under the confidence threshold when params are present.

        Issue #60 Fix: Don't demote if edited_params contains valid values!
        If the LLM extracted actual parameters, trust the extraction even with lower confidence.
        """
        unsure = settings.hitl_classifier_confidence_threshold - 0.1
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": unsure,
                "reasoning": "Edit intent with params",
                "edited_params": {"query": "paul"},  # Valid params = no demotion
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("maybe paul", context, "Europe/Paris")

        # Should NOT be demoted because edited_params has values (Issue #60)
        assert result.decision == "EDIT"
        assert result.confidence == unsure  # Original confidence kept
        assert result.edited_params == {"query": "paul"}  # Params preserved

    async def test_edit_not_demoted_high_confidence_with_params(self, classifier, mock_llm):
        """Test EDIT not demoted when confidence >= 0.75 and params present."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.85,  # Above threshold
                "reasoning": "Clear edit intent",
                "edited_params": {"query": "paul"},
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("non recherche paul", context, "Europe/Paris")

        # Should NOT be demoted
        assert result.decision == "EDIT"
        assert result.confidence == 0.85
        assert result.edited_params == {"query": "paul"}

    async def test_edit_demoted_with_existing_clarification(self, classifier, mock_llm):
        """Test EDIT demotion preserves existing clarification question."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.85,
                "reasoning": "Edit unclear",
                "clarification_question": "Did you mean to edit the query?",
                # No edited_params
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("edit it", context, "Europe/Paris")

        # Should preserve existing clarification
        assert result.decision == "AMBIGUOUS"
        assert result.clarification_question == "Did you mean to edit the query?"


# ============================================================================
# Test Classification with AMBIGUOUS Decision
# ============================================================================


@pytest.mark.asyncio
class TestClassifyAmbiguous:
    """Test classify method with AMBIGUOUS decisions."""

    @pytest.fixture(autouse=True)
    def mock_metrics(self):
        """Mock Prometheus metrics for AMBIGUOUS decision tests."""
        with patch(
            "src.infrastructure.observability.metrics_agents.hitl_clarification_fallback_total"
        ) as mock_fallback:
            mock_fallback.inc = MagicMock()
            yield mock_fallback

    async def test_classify_ambiguous_unclear_response(self, classifier, mock_llm):
        """Test classification of unclear response as AMBIGUOUS."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "AMBIGUOUS",
                "confidence": 0.60,
                "reasoning": "Response is unclear",
                "clarification_question": "Peux-tu confirmer (oui/non) ?",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("peut-être", context, "Europe/Paris")

        assert result.decision == "AMBIGUOUS"
        assert result.clarification_question is not None


# ============================================================================
# Test Error Handling
# ============================================================================


@pytest.mark.asyncio
class TestErrorHandling:
    """Test error handling in classification."""

    async def test_a_failed_call_is_an_unread_reply(self, classifier, mock_llm):
        """The type every caller answers with its safe decision, the cause kept behind it."""
        failure = Exception("LLM API error")
        mock_llm.ainvoke.side_effect = failure

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        with pytest.raises(UnreadReplyError) as unread:
            await classifier.classify("oui", context, "Europe/Paris")

        assert unread.value.__cause__.original_error is failure

    @pytest.mark.parametrize(
        "written",
        [
            "not valid json",
            ["not", "a", "string"],
            json.dumps({"decision": "APPROVE", "reasoning": "no confidence"}),
            json.dumps({"confidence": 0.9, "reasoning": "no decision"}),
            json.dumps({"decision": "APPROVE", "confidence": 0.9}),
            json.dumps({"decision": "PERHAPS", "confidence": 0.9, "reasoning": "unknown"}),
        ],
        ids=["prose", "blocks", "no-confidence", "no-decision", "no-reasoning", "unknown-decision"],
    )
    async def test_an_answer_that_names_no_verdict_is_an_unread_reply(
        self, classifier, mock_llm, written
    ):
        """What it wrote never travels with the error: it may quote the person."""
        mock_llm.ainvoke.return_value = AIMessage(written)

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        with pytest.raises(UnreadReplyError) as unread:
            await classifier.classify("oui", context, "Europe/Paris")

        assert str(unread.value) == "StructuredOutputError"
        assert mock_llm.ainvoke.await_count == HITL_REPLY_READINGS_MAX


# ============================================================================
# Test Metrics Tracking
# ============================================================================


@pytest.mark.asyncio
class TestMetricsTracking:
    """Test Prometheus metrics tracking."""

    @patch("src.infrastructure.observability.metrics_agents.hitl_classification_method_total")
    @patch("src.infrastructure.observability.metrics_agents.hitl_classification_duration_seconds")
    @patch("src.infrastructure.observability.metrics_agents.hitl_classification_confidence")
    async def test_metrics_recorded_on_approve(
        self, mock_confidence, mock_duration, mock_method, classifier, mock_llm
    ):
        """Test metrics are recorded for APPROVE classification."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "APPROVE",
                "confidence": 0.95,
                "reasoning": "Approved",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        await classifier.classify("oui", context, "Europe/Paris")

        # Verify metrics were incremented
        mock_method.labels.assert_called_with(method="llm", decision="APPROVE")
        mock_method.labels.return_value.inc.assert_called_once()

        mock_duration.labels.assert_called_with(method="llm")
        mock_duration.labels.return_value.observe.assert_called_once()

        mock_confidence.labels.assert_called_with(decision="APPROVE")
        mock_confidence.labels.return_value.observe.assert_called_with(0.95)

    @patch("src.infrastructure.observability.metrics_agents.hitl_clarification_fallback_total")
    @patch("src.infrastructure.observability.metrics_agents.hitl_classification_demoted_total")
    async def test_metrics_recorded_on_edit_demotion_missing_params(
        self, mock_demoted, mock_fallback, classifier, mock_llm
    ):
        """Test demotion metric recorded when EDIT demoted for missing params."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.85,
                "reasoning": "Edit unclear",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        await classifier.classify("change it", context, "Europe/Paris")

        # Verify demotion metric was incremented
        mock_demoted.labels.assert_called_with(
            from_decision="EDIT", to_decision="AMBIGUOUS", reason="missing_params"
        )
        mock_demoted.labels.return_value.inc.assert_called_once()

    @patch("src.infrastructure.observability.metrics_agents.hitl_clarification_fallback_total")
    @patch("src.infrastructure.observability.metrics_agents.hitl_classification_demoted_total")
    async def test_metrics_recorded_on_edit_demotion_low_confidence(
        self, mock_demoted, mock_fallback, classifier, mock_llm
    ):
        """Test demotion metric recorded when EDIT demoted for low confidence.

        Issue #60 Fix: Demotion only happens if confidence is low AND no params extracted.
        This test uses empty params to trigger the demotion path.
        """
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.70,  # Below threshold
                "reasoning": "Low confidence",
                "edited_params": {},  # Empty params = demotion eligible (Issue #60)
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        await classifier.classify("maybe paul", context, "Europe/Paris")

        # Verify demotion metric was incremented (empty params triggers missing_params path)
        mock_demoted.labels.assert_called_with(
            from_decision="EDIT", to_decision="AMBIGUOUS", reason="missing_params"
        )
        mock_demoted.labels.return_value.inc.assert_called_once()

    @patch("src.infrastructure.observability.metrics_agents.hitl_clarification_fallback_total")
    async def test_metrics_recorded_on_ambiguous(self, mock_fallback, classifier, mock_llm):
        """Test clarification fallback metric recorded for AMBIGUOUS."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "AMBIGUOUS",
                "confidence": 0.60,
                "reasoning": "Unclear",
                "clarification_question": "Peux-tu préciser ?",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        await classifier.classify("peut-être", context, "Europe/Paris")

        # Verify clarification fallback metric was incremented, WITH its label:
        # incrementing it bare raised inside the classification and turned every
        # AMBIGUOUS answer into an EDIT (measured 2026-09-19).
        mock_fallback.labels.assert_called_once_with(reason="classified")
        mock_fallback.labels.return_value.inc.assert_called_once()


# ============================================================================
# Test Edge Cases
# ============================================================================


@pytest.mark.asyncio
class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    @pytest.fixture(autouse=True)
    def mock_metrics(self):
        """Mock Prometheus metrics for edge case tests."""
        with patch(
            "src.infrastructure.observability.metrics_agents.hitl_clarification_fallback_total"
        ) as mock_fallback:
            mock_fallback.inc = MagicMock()
            yield mock_fallback

    async def test_classify_empty_response(self, classifier, mock_llm):
        """Test classification with empty user response."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "AMBIGUOUS",
                "confidence": 0.50,
                "reasoning": "Empty response",
                "clarification_question": "Pouvez-vous clarifier votre demande ?",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("", context, "Europe/Paris")

        assert result.decision == "AMBIGUOUS"
        # Verify fallback clarification is used
        assert "clarifier" in result.clarification_question.lower()

    async def test_classify_very_long_response(self, classifier, mock_llm):
        """Test classification with very long user response."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.85,
                "reasoning": "User provided detailed correction",
                "edited_params": {"query": "new_value"},
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        long_response = "non, " * 100 + "recherche paul"
        result = await classifier.classify(long_response, context, "Europe/Paris")

        assert result.decision == "EDIT"

    async def test_classify_empty_action_context(self, classifier, mock_llm):
        """Test classification with empty action context."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "APPROVE",
                "confidence": 0.90,
                "reasoning": "User confirmed",
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        result = await classifier.classify("oui", [], "Europe/Paris")

        assert result.decision == "APPROVE"

    async def test_classify_with_unicode_characters(self, classifier, mock_llm):
        """Test classification with Unicode characters in response."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": 0.88,
                "reasoning": "User corrected with accents",
                "edited_params": {"query": "Huà"},
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "jean"}}]
        result = await classifier.classify("non recherche Huà", context, "Europe/Paris")

        assert result.decision == "EDIT"
        assert result.edited_params["query"] == "Huà"

    async def test_classify_confidence_exactly_at_threshold(self, classifier, mock_llm):
        """Test EDIT with confidence exactly at the threshold (should NOT demote)."""
        mock_response = AIMessage("")
        mock_response.content = json.dumps(
            {
                "decision": "EDIT",
                "confidence": settings.hitl_classifier_confidence_threshold,
                "reasoning": "Edit at threshold",
                "edited_params": {"query": "paul"},
            }
        )
        mock_llm.ainvoke.return_value = mock_response

        context = [{"name": "search_contacts", "args": {"query": "john"}}]
        result = await classifier.classify("recherche paul", context, "Europe/Paris")

        assert result.decision == "EDIT"
        assert result.confidence == settings.hitl_classifier_confidence_threshold
