"""Summarizes one blog post for the blog watcher."""

from agents import Runner
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.blog import BlogPostRecord

from .base_agent import BaseAgent
from .summarization_agent import load_prompt_content
from .token_tracker import TokenTracker

MAX_CONTENT_CHARS = (
    12_000  # the opening of a post carries the announcement; this bounds the cost
)


def build_input(post: BlogPostRecord, source_name: str) -> str:
    """The user message for one post: its facts, then its text or excerpt."""
    lines = [f"Site: {source_name}", f"Title: {post.title}"]
    if post.published_at:
        lines.append(f"Published: {post.published_at.date().isoformat()}")
    if post.content_markdown:
        lines += ["", "Post:", post.content_markdown[:MAX_CONTENT_CHARS]]
    else:
        lines += ["", "Only a short excerpt is available:", post.excerpt or ""]
    return "\n".join(lines)


class BlogSummarizationAgent:
    """One LLM call per post, shared by every reader."""

    def __init__(self, session: AsyncSession, model: str):
        """Initialize.

        Args:
            session: Session the token usage row is added to; saving the summary commits both
            model: LLM model name
        """
        self.session = session
        self.model = model
        self.base_agent = BaseAgent(
            name="BlogSummarizationAgent",
            instructions=load_prompt_content("blog_summarizer"),
            model=model,
            temperature=0.3,
            max_tokens=600,
        )

    async def summarize(self, post: BlogPostRecord, source_name: str) -> str:
        result = await Runner.run(
            self.base_agent.agent, input=build_input(post, source_name)
        )
        await TokenTracker(self.session).track_shared_call(
            agent_name=self.base_agent.name,
            model=self.model,
            input_tokens=sum(r.usage.input_tokens for r in result.raw_responses),
            output_tokens=sum(r.usage.output_tokens for r in result.raw_responses),
            operation="summarize_blog_post",
        )
        return str(result.final_output).strip()
