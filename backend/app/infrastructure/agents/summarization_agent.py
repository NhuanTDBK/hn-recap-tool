"""Summarization agent for generating article summaries using OpenAI Agents SDK."""

from typing import TYPE_CHECKING, Dict, List, Optional

from pydantic import BaseModel

from .base_agent import BaseAgent, TrackedAgent
from .config import settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


class SummaryOutput(BaseModel):
    """Structured summary output."""

    summary: str
    key_points: List[str] = []
    technical_level: str = "intermediate"  # beginner, intermediate, advanced
    confidence: float = 0.8


def load_prompt_content(prompt_name: str) -> str:
    """Load prompt content from markdown file.

    Args:
        prompt_name: Name of the prompt file (without extension)

    Returns:
        Content of the prompt file
    """
    # Create a temporary agent to use the _load_prompt method
    temp_agent = BaseAgent(
        name="temp",
        instructions="temp",
        model=settings.openai_model,
    )
    return temp_agent._load_prompt(prompt_name)


def load_style_instructions(prompt_type: str = "basic", user_context: dict[str, str] | None = None) -> str:
    """Load the short, style-specific part of the summarizer prompt.

    Falls back to the basic style when ``prompt_type`` has no prompt file. For the
    personalized style, ``{user_topics}`` and ``{user_style}`` are filled from ``user_context``.
    """
    try:
        instructions = load_prompt_content(f"summarizer_{prompt_type}")
    except FileNotFoundError:
        if prompt_type == "basic":
            raise
        instructions = load_prompt_content("summarizer_basic")

    if prompt_type == "personalized" and user_context:
        instructions = instructions.replace("{user_topics}", user_context.get("user_topics", "Not specified")).replace(
            "{user_style}", user_context.get("user_style", "Standard")
        )
    return instructions


def build_summarization_input(content: str, style_instructions: str) -> str:
    """Build the user message for one summary: the article first, the style last.

    Providers only reuse a cached prompt prefix that matches byte for byte. The system prompt
    is the same for every style and the article comes next, so the copies of one article
    (one per style group) share everything up to the end of the article. Only the short style
    block after it differs.

    DeepSeek (the production summarizer) caches in "prefix units": the end of each request's
    input, a common prefix it has seen across requests, and fixed intervals inside long inputs.
    So the shared system prompt becomes a unit after the first few posts, and a long article
    is cut into units that the next style group can hit. The first request over a new prefix
    always misses. Gemini and OpenAI cache the longest matching prefix, with a minimum length.
    """
    return f"{content}\n\n---\n\n{style_instructions}\n\nWrite the summary of the article above now."


def create_summarization_agent(
    prompt_type: str = "basic",
    model: str = settings.openai_model,
    use_structured_output: bool = False,
    user_context: Optional[Dict[str, str]] = None,
) -> BaseAgent:
    """Create the summarization agent.

    The system prompt is only ``summarizer_system_base``, byte-identical for every style, so
    it stays a cacheable prefix. The style-specific instructions are NOT in the system prompt:
    they are kept on ``agent.style_instructions`` and go at the end of each user message via
    ``build_summarization_input``. Putting them in the system prompt (as before) made every
    style a different prefix and stopped the article from ever being reused.

    Args:
        prompt_type: Type of prompt (basic, technical, business, concise, personalized)
        model: LLM model to use
        use_structured_output: Return structured output (Pydantic SummaryOutput)
        user_context: Optional dict with 'user_topics' and 'user_style' for personalized prompts

    Returns:
        BaseAgent whose ``style_instructions`` attribute holds the style text for this prompt type
    """
    agent = BaseAgent(
        name="SummarizationAgent",
        instructions=load_prompt_content("summarizer_system_base"),
        model=model,
        temperature=0.3,  # Lower temperature for consistency
        max_tokens=500,  # Reasonable max for 2-3 sentences
        tools=[],  # No tools for basic summarization
        output_type=SummaryOutput if use_structured_output else None,
    )
    agent.style_instructions = load_style_instructions(prompt_type, user_context)
    return agent


def summarize_post(
    markdown_content: str,
    user_id: Optional[int] = None,
    prompt_type: str = "basic",
    db_session: Optional["AsyncSession"] = None,
    model: str = settings.openai_model,
    use_structured_output: bool = False,
) -> str:
    """Summarize a post using the summarization agent.

    Uses OpenAI Agents SDK for agent-based summarization with Langfuse observability.

    Args:
        markdown_content: Post content in markdown format
        user_id: User ID for token tracking
        prompt_type: Prompt variant to use (basic, technical, business, concise, personalized)
        db_session: Database session for token tracking
        model: LLM model to use (default: gpt-4o-mini)
        use_structured_output: Return structured output with SummaryOutput model

    Returns:
        Summary text or SummaryOutput if use_structured_output=True
    """
    # Create agent using OpenAI Agents SDK
    agent = create_summarization_agent(
        prompt_type=prompt_type,
        model=model,
        use_structured_output=use_structured_output,
    )

    # Wrap with tracking (token counting + Langfuse)
    tracked_agent = TrackedAgent(
        base_agent=agent,
        user_id=user_id,
        db_session=db_session,
        operation="summarize_post",
    )

    # Run agent with markdown content
    result = tracked_agent.run(
        input_text=build_summarization_input(markdown_content, agent.style_instructions),
        metadata={
            "prompt_type": prompt_type,
            "content_length": len(markdown_content),
            "structured_output": use_structured_output,
        },
    )

    # Extract summary from result
    if use_structured_output and isinstance(result.output, SummaryOutput):
        return result.output.summary
    else:
        return str(result.output)
