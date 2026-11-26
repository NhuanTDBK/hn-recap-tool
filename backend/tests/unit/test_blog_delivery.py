"""Tests for sending blog posts into a forum topic."""

from unittest.mock import AsyncMock

import pytest

from app.domain.blog import BlogPostRecord
from app.presentation.bot.handlers.blog_delivery import BlogPostDeliveryHandler


@pytest.mark.asyncio
@pytest.mark.parametrize(("topic_id", "thread_id"), [(44, 44), (1, None)])
async def test_send_names_the_topic_except_general(topic_id, thread_id):
    bot_manager = AsyncMock()
    bot_manager.send_message.return_value = {"message_id": 7}
    post = BlogPostRecord(
        id="1",
        source="anthropic-research",
        url="https://example.com/a",
        title="A",
        discovered_at=None,
        summary="S",
    )

    message_id = await BlogPostDeliveryHandler(bot_manager).send(
        -100, topic_id, post, "Anthropic"
    )

    assert message_id == 7
    assert bot_manager.send_message.await_args.kwargs["message_thread_id"] == thread_id
