"""Request dependencies: database session, feed owner and access check."""

import secrets
from collections.abc import AsyncIterator

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.config.settings import settings
from app.infrastructure.database.base import async_session_maker
from app.infrastructure.repositories.postgres.app_read_repo import AppReadRepository
from app.infrastructure.services.group_subscriber import get_group_subscriber
from app.infrastructure.storage.article_reader import ArticleReader

LOCAL_HOSTS = {"127.0.0.1", "::1"}
_bearer = HTTPBearer(auto_error=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with async_session_maker() as session:
        yield session


def get_repository(session: AsyncSession = Depends(get_session)) -> AppReadRepository:
    return AppReadRepository(session)


async def get_feed_user_id(session: AsyncSession = Depends(get_session)) -> int:
    """Id of the group's subscriber row, which owns every feed."""
    user = await get_group_subscriber(session)
    if user is None:
        raise HTTPException(
            503, "No group feed yet: set TELEGRAM_GROUP_CHAT_ID and run the pipeline"
        )
    return user.id


def get_article_reader(request: Request) -> ArticleReader:
    return request.app.state.articles


def require_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """Check the bearer token. With no ``API_TOKEN``, only this machine may read."""
    token = settings.api_token
    if not token:
        if request.client and request.client.host in LOCAL_HOSTS:
            return
        raise HTTPException(401, "Set API_TOKEN to allow access from other hosts")
    given = credentials.credentials if credentials else ""
    if not secrets.compare_digest(given.encode(), token.encode()):
        raise HTTPException(401, "Missing or wrong token")
