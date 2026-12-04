"""Build the FastAPI application."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.infrastructure.config.settings import settings
from app.infrastructure.storage.article_reader import ArticleReader
from app.presentation.api.routes import public, router

# The app reaches the API through an SSH tunnel, so only these names are ever right.
# Refusing others stops a web page from reading the API through DNS rebinding.
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]


@asynccontextmanager
async def _lifespan(app: FastAPI):
    app.state.articles = ArticleReader(Path(settings.data_dir) / "content.rocksdb")
    try:
        yield
    finally:
        app.state.articles.close()


def create_app() -> FastAPI:
    app = FastAPI(title="HN Pal", version=settings.app_version, lifespan=_lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    app.include_router(public)
    app.include_router(router)
    return app
