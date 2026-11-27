"""Handler for sending digest messages to the group feed."""

import asyncio
import logging
from typing import List

from aiogram.types import InlineKeyboardMarkup

from app.infrastructure.database.models import Post, User
from app.infrastructure.repositories.postgres.delivery_repo import (
    PostgresDeliveryRepository,
)
from app.infrastructure.services.group_subscriber import topic_id_for
from app.presentation.bot.bot import get_bot_manager
from app.presentation.bot.formatters.digest_formatter import (
    DigestMessageFormatter,
    InlineKeyboardBuilder,
)

logger = logging.getLogger(__name__)


class DigestDeliveryHandler:
    """Handler for sending digest messages to users."""

    # Rate limiting: delay between messages (seconds)
    MESSAGE_DELAY_SECONDS = 1.0

    def __init__(self, delivery_repo: PostgresDeliveryRepository):
        """Initialize handler.

        Args:
            delivery_repo: DeliveryRepository instance
        """
        self.delivery_repo = delivery_repo
        self.formatter = DigestMessageFormatter()
        self.keyboard_builder = InlineKeyboardBuilder()
        self.bot_manager = get_bot_manager()

    async def send_digest_to_user(
        self,
        user: User,
        posts: List[Post],
        batch_id: str,
    ) -> dict:
        """Send digest messages to a user.

        Sends one message per post with inline buttons and handles:
        - Rate limiting (1 msg/sec)
        - Telegram API responses
        - Delivery tracking
        - Error handling per message

        Args:
            user: User to deliver to
            posts: Posts to send
            batch_id: Batch ID (groups posts)

        Returns:
            Dictionary with delivery statistics:
            {
                "user_id": int,
                "messages_sent": int,
                "failures": List[dict],
                "message_ids": List[int],
            }
        """
        logger.info(
            f"Sending digest to user {user.id} "
            f"(telegram_id={user.telegram_id}, posts={len(posts)})"
        )

        stats = {
            "user_id": user.id,
            "messages_sent": 0,
            "failures": [],
            "message_ids": [],
            "batch_id": batch_id,
        }

        # Skip if user has no telegram_id
        if not user.telegram_id or user.telegram_id == 0:
            logger.warning(
                f"User {user.id} has no valid telegram_id, skipping delivery"
            )
            stats["failures"].append(
                {
                    "post_index": 0,
                    "reason": "User has no valid telegram_id",
                }
            )
            return stats

        total_posts = len(posts)

        # Send each post as a message
        for position, post in enumerate(posts, 1):
            try:
                # Format message
                message_text = self.formatter.format_post_message(
                    post, position, total_posts
                )

                # Build keyboard
                keyboard_dict = self.keyboard_builder.build_post_keyboard(
                    str(post.id)
                )
                keyboard_markup = InlineKeyboardMarkup(
                    inline_keyboard=keyboard_dict["inline_keyboard"]
                )

                # Send message
                message_result = await self.bot_manager.send_message(
                    chat_id=user.telegram_id,
                    text=message_text,
                    reply_markup=keyboard_markup,
                    message_thread_id=topic_id_for(user.telegram_id),
                )

                message_id = message_result["message_id"]

                # Save delivery record
                await self.delivery_repo.save_delivery(
                    user_id=user.id,
                    post_id=str(post.id),
                    batch_id=batch_id,
                    message_id=message_id,
                )

                stats["messages_sent"] += 1
                stats["message_ids"].append(message_id)

                logger.info(
                    f"Sent post {position}/{total_posts} to user {user.id} "
                    f"(msg_id={message_id})"
                )

                # Rate limiting: delay before next message
                if position < total_posts:
                    await asyncio.sleep(self.MESSAGE_DELAY_SECONDS)

            except Exception as e:
                logger.error(
                    f"Error sending post {position}/{total_posts} to user {user.id}: {e}"
                )
                stats["failures"].append(
                    {
                        "post_index": position,
                        "post_id": str(post.id),
                        "post_title": post.title[:50] if post.title else "Unknown",
                        "reason": str(e)[:100],
                    }
                )
                # Continue with next post instead of failing entire delivery
                continue

        logger.info(
            f"Delivery to user {user.id} complete: "
            f"sent={stats['messages_sent']}, failed={len(stats['failures'])}"
        )

        return stats
