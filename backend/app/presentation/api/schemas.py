"""Response shapes. ``macos/Sources/HNPalKit/Models.swift`` mirrors them."""

from datetime import datetime, timezone
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, PlainSerializer


def _iso_seconds(value: datetime) -> str:
    """UTC without fractions of a second: Swift's ``.iso8601`` decoder rejects them."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


Timestamp = Annotated[datetime, PlainSerializer(_iso_seconds, return_type=str)]
Item = TypeVar("Item")


class Page(BaseModel, Generic[Item]):
    items: list[Item]
    next_cursor: str | None = None


class PostCard(BaseModel):
    id: str
    hn_id: int
    title: str
    url: str | None = None
    domain: str
    score: int
    comments: int
    created_at: Timestamp
    summary: str
    key_points: list[str]
    image_url: str | None = None
    # Picks only
    fit_score: int | None = None
    topic: str | None = None
    kind: str | None = None
    reason: str | None = None
    # Saved posts only: manual, more or auto
    save_source: str | None = None


class PostDetail(PostCard):
    markdown: str | None = None


class BlogPostCard(BaseModel):
    id: str
    source: str
    source_name: str
    title: str
    url: str
    category: str | None = None
    published_at: Timestamp  # when the site gives no date, when we found the post
    summary: str
    image_url: str | None = None


class BlogPostDetail(BlogPostCard):
    markdown: str | None = None


class BlogSourceInfo(BaseModel):
    key: str
    name: str
    count: int


class Health(BaseModel):
    version: str
    database: bool
