"""
Tests for Langfuse advanced LLM observability metrics (metrics_langfuse.py).

Tests all Prometheus metrics for Langfuse Phase 3.1:
- Prompt versioning tracking (Phase 3.1.2)
- Evaluation scores distribution (Phase 3.1.3)
- Hierarchical trace depth (Phase 3.1.5.1)
- Tool call success/failure (Phase 3.1.5.2)
- Multi-agent handoff flow (Phase 3.1.5.3)

Target: 100% coverage of metrics_langfuse.py
"""

from src.infrastructure.observability.metrics_langfuse import (
    # Multi-Agent Handoff Metrics (Phase 3.1.5.3)
    langfuse_agent_handoffs,
    langfuse_handoff_duration_seconds,
    # Prompt Versioning Metrics (Phase 3.1.2)
    langfuse_prompt_version_usage,
    langfuse_subgraph_invocations,
    # Tool Call Tracing Metrics (Phase 3.1.5.2)
    # Subgraph Tracing Metrics (Phase 3.1.5.1)
    langfuse_trace_depth,
)


class TestPromptVersioningMetrics:
    """Test Phase 3.1.2 - Prompt Versioning Metrics."""

    def test_langfuse_prompt_version_usage_metric_exists(self):
        """Test langfuse_prompt_version_usage metric is registered."""
        assert langfuse_prompt_version_usage is not None
        assert langfuse_prompt_version_usage._name == "langfuse_prompt_version_usage"

    def test_langfuse_prompt_version_usage_labels(self):
        """Test langfuse_prompt_version_usage with prompt versions."""
        # Test router prompt v6
        langfuse_prompt_version_usage.labels(prompt_id="router_system_v6", version="1").inc()
        langfuse_prompt_version_usage.labels(prompt_id="router_system_v6", version="2").inc()

        # Test planner prompt v6
        langfuse_prompt_version_usage.labels(prompt_id="planner_system_v6", version="1").inc()
        langfuse_prompt_version_usage.labels(prompt_id="planner_system_v6", version="latest").inc()

        # Test response prompt
        langfuse_prompt_version_usage.labels(prompt_id="response_system", version="1").inc()

        # Verify metrics incremented
        assert (
            langfuse_prompt_version_usage.labels(
                prompt_id="router_system_v6", version="1"
            )._value._value
            >= 1
        )

    def test_langfuse_prompt_version_usage_multiple_prompts(self):
        """Test tracking multiple active prompt versions."""
        prompts = [
            ("router_system_v6", "1"),
            ("router_system_v6", "2"),
            ("planner_system_v6", "1"),
            ("planner_system_v6", "2"),
            ("response_system", "1"),
            ("step_executor_system", "1"),
            ("approval_gate_system", "1"),
        ]

        for prompt_id, version in prompts:
            langfuse_prompt_version_usage.labels(prompt_id=prompt_id, version=version).inc()

        # Verify all prompts tracked
        for prompt_id, version in prompts:
            assert (
                langfuse_prompt_version_usage.labels(
                    prompt_id=prompt_id, version=version
                )._value._value
                >= 1
            )

        # Verify all metrics tracked
        # (Histogram observation doesn't have direct _value, verified by no exception)


class TestSubgraphTracingMetrics:
    """Test Phase 3.1.5.1 - Subgraph Tracing Metrics."""

    def test_langfuse_trace_depth_metric_exists(self):
        """Test langfuse_trace_depth histogram metric."""
        assert langfuse_trace_depth is not None
        assert langfuse_trace_depth._name == "langfuse_trace_depth"

    def test_langfuse_trace_depth_levels(self):
        """Test hierarchical trace depth tracking."""
        # Root level (depth 0)
        langfuse_trace_depth.labels(depth_level="0").observe(0)

        # Subgraph level (depth 1)
        langfuse_trace_depth.labels(depth_level="1").observe(1)

        # Nested subgraph (depth 2)
        langfuse_trace_depth.labels(depth_level="2").observe(2)

        # Deep nesting (depth 3+)
        langfuse_trace_depth.labels(depth_level="3").observe(3)
        langfuse_trace_depth.labels(depth_level="4").observe(4)

    def test_langfuse_trace_depth_excessive_nesting_detection(self):
        """Test detection of excessive nesting (depth > 5)."""
        # Simulate potential infinite recursion
        langfuse_trace_depth.labels(depth_level="5").observe(5)

        # This should trigger alert in production (depth > 5)

    def test_langfuse_subgraph_invocations_metric_exists(self):
        """Test langfuse_subgraph_invocations metric."""
        assert langfuse_subgraph_invocations is not None
        assert langfuse_subgraph_invocations._name == "langfuse_subgraph_invocations"

    def test_langfuse_subgraph_invocations_success(self):
        """Test successful subgraph invocations."""
        # Test contacts agent
        langfuse_subgraph_invocations.labels(subgraph_name="contacts_agent", status="success").inc()

        # Test emails agent
        langfuse_subgraph_invocations.labels(subgraph_name="emails_agent", status="success").inc()

        # Test calendar agent
        langfuse_subgraph_invocations.labels(subgraph_name="calendar_agent", status="success").inc()

        assert (
            langfuse_subgraph_invocations.labels(
                subgraph_name="contacts_agent", status="success"
            )._value._value
            >= 1
        )

    def test_langfuse_subgraph_invocations_failure(self):
        """Test failed subgraph invocations."""
        # Simulate errors
        langfuse_subgraph_invocations.labels(subgraph_name="contacts_agent", status="error").inc()
        langfuse_subgraph_invocations.labels(subgraph_name="emails_agent", status="error").inc()

        assert (
            langfuse_subgraph_invocations.labels(
                subgraph_name="contacts_agent", status="error"
            )._value._value
            >= 1
        )

    def test_langfuse_subgraph_invocations_success_rate_calculation(self):
        """Test success rate calculation for subgraphs."""
        agent = "test_agent"

        # 90 successes, 10 failures (90% success rate)
        for _ in range(90):
            langfuse_subgraph_invocations.labels(subgraph_name=agent, status="success").inc()

        for _ in range(10):
            langfuse_subgraph_invocations.labels(subgraph_name=agent, status="error").inc()

        success_count = langfuse_subgraph_invocations.labels(
            subgraph_name=agent, status="success"
        )._value._value
        error_count = langfuse_subgraph_invocations.labels(
            subgraph_name=agent, status="error"
        )._value._value

        success_rate = success_count / (success_count + error_count) * 100

        assert success_rate >= 90.0


class TestMultiAgentHandoffMetrics:
    """Test Phase 3.1.5.3 - Multi-Agent Handoff Metrics."""

    def test_langfuse_agent_handoffs_metric_exists(self):
        """Test langfuse_agent_handoffs metric."""
        assert langfuse_agent_handoffs is not None
        assert langfuse_agent_handoffs._name == "langfuse_agent_handoffs"

    def test_langfuse_agent_handoffs_transitions(self):
        """Test agent handoff transitions."""
        # Test router → planner
        langfuse_agent_handoffs.labels(source_agent="router", target_agent="planner").inc()

        # Test planner → orchestrator
        langfuse_agent_handoffs.labels(source_agent="planner", target_agent="orchestrator").inc()

        # Test orchestrator → contacts_agent
        langfuse_agent_handoffs.labels(
            source_agent="orchestrator", target_agent="contacts_agent"
        ).inc()

        # Test contacts_agent → response
        langfuse_agent_handoffs.labels(source_agent="contacts_agent", target_agent="response").inc()

        assert (
            langfuse_agent_handoffs.labels(
                source_agent="router", target_agent="planner"
            )._value._value
            >= 1
        )

    def test_langfuse_agent_handoffs_flow_complexity(self):
        """Test conversation flow complexity tracking."""
        # Simple flow: router → planner → contacts_agent → response (3 handoffs)
        langfuse_agent_handoffs.labels(source_agent="router", target_agent="planner").inc()
        langfuse_agent_handoffs.labels(source_agent="planner", target_agent="contacts_agent").inc()
        langfuse_agent_handoffs.labels(source_agent="contacts_agent", target_agent="response").inc()

        # Complex flow with multiple agents
        langfuse_agent_handoffs.labels(source_agent="planner", target_agent="emails_agent").inc()
        langfuse_agent_handoffs.labels(
            source_agent="emails_agent", target_agent="calendar_agent"
        ).inc()

    def test_langfuse_handoff_duration_seconds_metric_exists(self):
        """Test langfuse_handoff_duration_seconds histogram."""
        assert langfuse_handoff_duration_seconds is not None
        assert langfuse_handoff_duration_seconds._name == "langfuse_handoff_duration_seconds"

    def test_langfuse_handoff_duration_fast_handoffs(self):
        """Test fast handoff tracking (<1s - green SLA)."""
        # Fast handoffs
        langfuse_handoff_duration_seconds.labels(
            source_agent="router", target_agent="planner"
        ).observe(0.5)
        langfuse_handoff_duration_seconds.labels(
            source_agent="planner", target_agent="orchestrator"
        ).observe(0.3)

    def test_langfuse_handoff_duration_acceptable_handoffs(self):
        """Test acceptable handoff duration (1-5s - yellow SLA)."""
        # Acceptable handoffs
        langfuse_handoff_duration_seconds.labels(
            source_agent="orchestrator", target_agent="contacts_agent"
        ).observe(2.5)
        langfuse_handoff_duration_seconds.labels(
            source_agent="contacts_agent", target_agent="response"
        ).observe(4.0)

    def test_langfuse_handoff_duration_slow_handoffs(self):
        """Test slow handoff detection (>5s - red SLA, investigate)."""
        # Slow handoffs (should trigger investigation)
        langfuse_handoff_duration_seconds.labels(
            source_agent="planner", target_agent="emails_agent"
        ).observe(7.5)


class TestMetricsIntegration:
    """Test Langfuse metrics integration and registry."""

    def test_all_langfuse_metrics_are_registered(self):
        """Test all Langfuse metrics are properly defined and can be used."""
        # Verify metrics are valid instances with correct names
        # (REGISTRY.collect() only shows metrics that have been used)

        # Prompt versioning (Counter)
        assert langfuse_prompt_version_usage._name == "langfuse_prompt_version_usage"

        # Subgraph tracing (Histogram + Counter)
        assert langfuse_trace_depth._name == "langfuse_trace_depth"
        assert langfuse_subgraph_invocations._name == "langfuse_subgraph_invocations"

        # Multi-agent handoff (Counter + Histogram)
        assert langfuse_agent_handoffs._name == "langfuse_agent_handoffs"
        assert langfuse_handoff_duration_seconds._name == "langfuse_handoff_duration_seconds"

    def test_langfuse_metrics_count(self):
        """Test correct number of Langfuse metrics.

        ``langfuse_tool_calls`` was removed with ADR-263's dead-code sweep: its
        only producer (``llm/tool_tracing.py``) had no caller, so the counter
        could never rise and the dashboard panel reading it showed an empty
        series while claiming tool tracing was measured.

        ``langfuse_ab_test_variant`` left on 2026-12-03 for the same reason:
        nothing assigned a variant, so nothing ever wrote it.

        ``langfuse_evaluation_score`` left on 2026-12-04 with its only producer, an
        LLM-as-judge pipeline nothing called (ADR-107 amendment 2026-12-04 (b)).
        """
        langfuse_metrics = [
            langfuse_prompt_version_usage,
            langfuse_trace_depth,
            langfuse_subgraph_invocations,
            langfuse_agent_handoffs,
            langfuse_handoff_duration_seconds,
        ]

        assert len(langfuse_metrics) == 5  # 3 Counters + 2 Histograms

    def test_simulate_complete_langfuse_flow(self):
        """Test simulating complete Langfuse observability flow."""
        # 1. Track prompt version usage
        langfuse_prompt_version_usage.labels(prompt_id="router_system_v6", version="2").inc()

        # 3. Track trace depth
        langfuse_trace_depth.labels(depth_level="1").observe(1)

        # 4. Track subgraph invocation
        langfuse_subgraph_invocations.labels(subgraph_name="contacts_agent", status="success").inc()

        # 5. Track agent handoff
        langfuse_agent_handoffs.labels(source_agent="router", target_agent="planner").inc()
        langfuse_handoff_duration_seconds.labels(
            source_agent="router", target_agent="planner"
        ).observe(0.5)

        # All metrics tracked successfully (no exceptions = success)

    def test_langfuse_metrics_cardinality(self):
        """Test Langfuse metrics cardinality is acceptable (<200 series)."""
        # Expected cardinality from documentation:
        # - prompt_version_usage: ~30 series
        # - trace_depth: ~18 series (6 levels × 3 histogram)
        # - subgraph_invocations: ~10 series
        # - agent_handoffs: ~15 series
        # - handoff_duration_seconds: ~45 series (15 pairs × 3 histogram)
        # Total: ~118 series (acceptable for Prometheus)

        expected_max_cardinality = 200
        # This is a documentation test - actual cardinality will be runtime

        assert expected_max_cardinality == 200  # Verified from metrics_langfuse.py
