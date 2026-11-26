"""Sends blog posts into their Telegram forum topic."""

from app.domain.blog import BlogPostRecord
from app.presentation.bot.bot import BotManager
from app.presentation.bot.formatters.blog_formatter import format_blog_post_message

# A forum's General topic links as /1, but Telegram rejects a send that names it.
GENERAL_TOPIC_ID = 1


class BlogPostDeliveryHandler:
    """Formats and sends blog post messages through a ``BotManager``.

    Takes its bot manager explicitly instead of reading the global one: the hourly
    delivery job swaps and shuts down the global in the same process.
    """

    def __init__(self, bot_manager: BotManager):
        self.bot_manager = bot_manager

    async def send(
        self, chat_id: int, topic_id: int, post: BlogPostRecord, source_name: str
    ) -> int:
        """Send one post.

        Returns:
            Telegram message ID

        Raises:
            Exception: If the send fails
        """
        result = await self.bot_manager.send_message(
            chat_id=chat_id,
            text=format_blog_post_message(post, source_name),
            message_thread_id=None if topic_id == GENERAL_TOPIC_ID else topic_id,
        )
        return result["message_id"]
