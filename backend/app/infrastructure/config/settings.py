"""Application configuration using Pydantic Settings.

Loads configuration from environment variables and .env file.
"""

import logging
from pathlib import Path
from typing import Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Application settings loaded from environment."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="allow",
    )
    # Application
    app_name: str = "HackerNews Digest"
    app_version: str = "1.0.0"
    debug: bool = False

    # Security
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Database
    database_url: str = "postgresql+asyncpg://hn_pal:hn_pal_dev@localhost:5433/hn_pal"

    # Redis
    redis_url: str = "redis://localhost:6379"
    redis_ttl: int = 3600  # 1 hour default TTL

    # Data Storage
    data_dir: str = "data"
    user_data_file: str = "users/user-profiles.jsonl"

    # HackerNews API
    hn_api_base_url: str = "http://hn.algolia.com/api/v1"
    hn_api_timeout: int = 10
    hn_max_posts: int = 30
    hn_max_comments: int = 50

    # Content Extraction
    content_extraction_timeout: int = 15

    # AI Summarization
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-5-nano"
    openai_max_tokens: int = 2000
    openai_temperature: float = 0.3
    summarization_enabled: bool = True
    summarization_chunk_size: int = 8000
    summarization_max_chunk_tokens: int = 4000

    # Delivery Optimization
    enable_grouped_delivery: bool = False  # Feature flag: use optimized delivery pipeline
    grouped_delivery_batch_size: int = 10  # Posts per LLM batch call
    grouped_delivery_max_styles: int = 50  # Safety limit on number of styles

    # Telegram Bot
    telegram_bot_token: Optional[str] = None

    # Telegram group feed: the only chat that gets scheduled summaries (DM users get none)
    telegram_group_chat_id: Optional[int] = None  # e.g. -1001234567890
    telegram_group_topic_id: Optional[int] = None  # forum topic (message_thread_id); unset = General
    telegram_group_summary_style: str = "basic"

    # Bot access control. Empty allowlist = open to every Telegram user (a warning is logged at startup).
    telegram_allowed_user_ids: str = ""  # comma-separated Telegram user ids allowed to DM the bot
    telegram_user_rate_limit_per_minute: int = 30  # updates per user per minute; 0 disables

    # Recommendations: picks learned from the group's saves, sent to their own forum topic
    recommendation_enabled: bool = False  # adds the recommend step to the hourly pipeline in run_scheduler.py
    telegram_recommendation_topic_id: Optional[int] = None  # forum topic for the picks
    recommendation_model: Optional[str] = None  # model for ranking; None = the app-wide OPENAI_MODEL
    recommendation_daily_max: int = 0  # optional ceiling per day across all runs; 0 = no limit
    recommendation_min_fit: int = 3  # the model rates each pick 3-5; lower scores are dropped (3 = send everything it returns)
    recommendation_min_gap_minutes: int = 120  # skip a run this soon after the last (stops double-fires)
    recommendation_timezone: str = "Asia/Ho_Chi_Minh"
    recommendation_min_saves: int = 5  # fewer saves than this: skip, there is no taste to learn
    recommendation_lookback_hours: int = 36  # candidate window, wider than a day to survive a missed run
    recommendation_ignored_days: int = 14  # how far back unreacted picks count as a weak negative
    recommendation_step_timeout_seconds: int = 600  # the pipeline gives up on recommend after this and delivers Streaming
    # Exploration: mix picks outside the reader's profile into the hourly run (docs/recommendation-exploration.md)
    recommendation_explore_enabled: bool = False
    recommendation_explore_ratio: float = 0.2  # share of all picks that explore; raised automatically while the record is thin
    recommendation_explore_max_per_day: int = 3  # hard ceiling on explore picks per local day
    recommendation_explore_min_quality: int = 4  # lowest 1-5 quality rating that may be explored
    recommendation_explore_cooldown_days: int = 30  # days a rejected explore topic is left alone
    recommendation_topic_half_life_days: int = 30  # days for a topic outcome's weight to halve

    # Blog watcher: a daily crawl of company blogs, sent to its own forum topic (docs/blog-watcher.md)
    blog_watcher_enabled: bool = False  # registers the daily job in run_scheduler.py
    telegram_blog_topic_id: Optional[int] = None  # forum topic for blog posts; unset = nothing is sent
    blog_watcher_sources: str = ""  # comma-separated source keys; empty = every registered source
    blog_watcher_hour: int = 8  # local hour of the daily run (it starts at half past)
    blog_watcher_timezone: str = "Asia/Ho_Chi_Minh"
    blog_watcher_max_age_days: int = 7  # older posts are saved but never summarized or sent
    blog_watcher_max_pages: int = 1  # listing pages read per source; a next page only if all of this one is new
    blog_watcher_max_new_per_source: int = 30  # ceiling on new posts saved per source per run
    blog_watcher_timeout_seconds: int = 1200  # the scheduler gives up on a run after this
    blog_summary_model: Optional[str] = None  # None = the app-wide OPENAI_MODEL

    # Telegram message formatting
    telegram_full_summary_max_length: int = 4000  # Show More cap; under Telegram's 4096 to leave room for title/links

    # App API (read-only, reached through an SSH tunnel; docs/macos-app.md)
    api_token: Optional[str] = None  # unset = only this machine may read
    api_host: str = "127.0.0.1"  # used by scripts/run_api.py
    api_port: int = 8000

    # CORS
    cors_origins: list[str] = ["http://localhost:3000"]

    # Logging
    log_level: str = "INFO"

    @field_validator("data_dir", mode="before")
    @classmethod
    def resolve_data_dir(cls, value: str) -> str:
        """Resolve data directory to an absolute path.

        Preference order:
        1) If absolute, keep as-is.
        2) If relative, resolve against the project root (directory containing
           .git or data). If not found, fall back to cwd.
        """

        path = Path(value)
        if path.is_absolute():
            resolved = path
        else:
            current = Path(__file__).resolve()
            project_root: Optional[Path] = None
            while current.parent != current:
                if (current / ".git").exists() or (current / "data").exists():
                    project_root = current
                    break
                current = current.parent

            base = project_root or Path.cwd()
            resolved = (base / path).resolve()

        logger.info("Resolved data_dir to %s", resolved)
        return str(resolved)


# Global settings instance
settings = Settings()
