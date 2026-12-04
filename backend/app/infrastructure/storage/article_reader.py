"""Read article markdown from the crawler's RocksDB while the crawler keeps writing it."""

import logging
import time
from collections.abc import Callable
from pathlib import Path

from app.infrastructure.storage.rocksdb_store import RocksDBContentStore

logger = logging.getLogger(__name__)

REOPEN_AFTER_SECONDS = 60


class ArticleReader:
    """A read-only handle that is reopened when a lookup misses.

    A read-only RocksDB handle sees the data as it was when opened, so an article
    crawled since then only appears after reopening.
    """

    def __init__(self, path: Path, clock: Callable[[], float] = time.monotonic):
        self.path = path
        self.clock = clock
        self._store: RocksDBContentStore | None = None
        self._opened_at: float | None = None

    def _open(self) -> None:
        self.close()
        self._opened_at = self.clock()
        try:
            self._store = RocksDBContentStore(db_path=str(self.path), read_only=True)
        except Exception as error:  # not created yet, or compacting under us
            logger.warning("Article store not readable: %s", error)

    async def markdown(self, hn_id: int) -> str | None:
        """Return the article text, or None when there is none to show."""
        if self._opened_at is None:
            self._open()
        text = await self._lookup(hn_id)
        if text is None and self.clock() - self._opened_at >= REOPEN_AFTER_SECONDS:
            self._open()
            text = await self._lookup(hn_id)
        return text

    async def _lookup(self, hn_id: int) -> str | None:
        if self._store is None:
            return None
        try:
            return await self._store.get_markdown_content(hn_id)
        except Exception as error:
            logger.warning("Could not read article %s: %s", hn_id, error)
            return None

    def close(self) -> None:
        if self._store is not None:
            self._store.close()
            self._store = None
