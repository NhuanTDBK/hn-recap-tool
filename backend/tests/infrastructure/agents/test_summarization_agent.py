"""Tests for summarization agent."""

import pytest

from app.infrastructure.agents.summarization_agent import (
    SummaryOutput,
    build_summarization_input,
    create_summarization_agent,
)


class TestSummarizationAgent:
    """Test summarization agent creation and configuration."""

    def test_create_basic_agent(self):
        """Test creating basic summarization agent."""
        agent = create_summarization_agent(prompt_type="basic")

        assert agent.name == "SummarizationAgent"
        assert agent.model == "gpt-4o-mini"
        assert agent.temperature == 0.3
        assert agent.max_tokens == 500

    def test_create_technical_agent(self):
        """Test creating technical variant agent."""
        agent = create_summarization_agent(prompt_type="technical")

        assert agent.name == "SummarizationAgent"
        assert "technical" in agent.style_instructions.lower()

    def test_create_business_agent(self):
        """Test creating business variant agent."""
        agent = create_summarization_agent(prompt_type="business")

        assert agent.name == "SummarizationAgent"
        assert "business" in agent.style_instructions.lower() or "market" in agent.style_instructions.lower()

    def test_create_concise_agent(self):
        """Test creating concise variant agent."""
        agent = create_summarization_agent(prompt_type="concise")

        assert agent.name == "SummarizationAgent"
        assert hasattr(agent, "instructions")
        assert len(agent.instructions) > 0

    def test_create_personalized_agent(self):
        """Test creating personalized variant agent."""
        agent = create_summarization_agent(prompt_type="personalized")

        assert agent.name == "SummarizationAgent"
        assert hasattr(agent, "instructions")
        assert len(agent.instructions) > 0

    def test_create_agent_with_custom_model(self):
        """Test creating agent with custom model."""
        agent = create_summarization_agent(
            prompt_type="basic", model="gpt-4o"
        )

        assert agent.model == "gpt-4o"

    def test_create_agent_fallback_to_basic(self):
        """Test creation falls back to basic if variant not found."""
        # This will try to load 'nonexistent' and fallback to 'basic'
        agent = create_summarization_agent(prompt_type="nonexistent")

        # Should fallback to basic
        assert agent.name == "SummarizationAgent"
        assert hasattr(agent, "instructions")
        # Instructions should be from basic prompt
        assert len(agent.instructions) > 0

    def test_summary_output_model(self):
        """Test SummaryOutput Pydantic model."""
        summary = SummaryOutput(
            summary="This is a test summary.",
            key_points=["Point 1", "Point 2"],
            technical_level="intermediate",
            confidence=0.85,
        )

        assert summary.summary == "This is a test summary."
        assert len(summary.key_points) == 2
        assert summary.technical_level == "intermediate"
        assert summary.confidence == 0.85

    def test_summary_output_defaults(self):
        """Test SummaryOutput defaults."""
        summary = SummaryOutput(summary="Test")

        assert summary.summary == "Test"
        assert summary.key_points == []
        assert summary.technical_level == "intermediate"
        assert summary.confidence == 0.8

    def test_summary_output_validation(self):
        """Test SummaryOutput type validation."""
        # Valid case
        summary = SummaryOutput(
            summary="Test",
            key_points=["point"],
            technical_level="advanced",
            confidence=0.9,
        )
        assert summary.technical_level == "advanced"

    def test_agent_temperature_for_consistency(self):
        """Test agent uses low temperature for consistent output."""
        agent = create_summarization_agent()
        # Low temperature (0.3) ensures consistent summaries
        assert agent.temperature < 0.5

    def test_agent_max_tokens_reasonable(self):
        """Test agent has reasonable max tokens for summaries."""
        agent = create_summarization_agent()
        # 500 tokens should be enough for 2-3 sentences
        assert agent.max_tokens >= 200
        assert agent.max_tokens <= 1000


class TestPromptCacheLayout:
    """The system prompt must be one cacheable prefix shared by every style."""

    def test_system_prompt_is_identical_for_every_style(self):
        styles = ["basic", "technical", "business", "concise", "personalized"]
        prompts = {create_summarization_agent(prompt_type=s).instructions for s in styles}
        assert len(prompts) == 1

    def test_style_differs_per_type(self):
        basic = create_summarization_agent(prompt_type="basic").style_instructions
        concise = create_summarization_agent(prompt_type="concise").style_instructions
        assert basic != concise

    def test_input_starts_with_article_and_ends_with_style(self):
        text = build_summarization_input("ARTICLE", "STYLE")
        assert text.startswith("ARTICLE")
        assert text.index("STYLE") > text.index("ARTICLE")

    def test_same_article_gives_same_prefix_across_styles(self):
        a = build_summarization_input("ARTICLE " * 50, "basic style")
        b = build_summarization_input("ARTICLE " * 50, "concise style")
        assert a[: len("ARTICLE " * 50)] == b[: len("ARTICLE " * 50)]

    def test_personalized_fills_user_context(self):
        agent = create_summarization_agent(
            prompt_type="personalized", user_context={"user_topics": "rust, databases", "user_style": "terse"}
        )
        assert "rust, databases" in agent.style_instructions
        assert "{user_topics}" not in agent.style_instructions


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
