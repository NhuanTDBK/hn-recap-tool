"""Blog watcher use case with fake sites, storage, model and Telegram."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

import pytest

from app.application.use_cases.blog_watcher import (
    MAX_FETCH_ATTEMPTS,
    BlogWatcherUseCase,
)
from app.domain.blog import ArticleContent, BlogListing, BlogPostRecord, ListingPage
from app.infrastructure.config.settings import settings

NOW = datetime(2026, 11, 26, 8, 30, tzinfo=timezone.utc)


def listing(name: str, days_old: int | None = 1) -> BlogListing:
    published = None if days_old is None else NOW - timedelta(days=days_old)
    return BlogListing(
        external_id=name,
        url=f"https://blog.test/{name}",
        title=name,
        published_at=published,
    )


class FakeSource:
    def __init__(self, *pages: list[BlogListing], key: str = "test-blog"):
        self.key = key
        self.name = "Test Blog"
        self.pages = list(pages)
        self.listing_error: Exception | None = None
        self.broken_urls: set[str] = set()
        self.listing_calls: list[int] = []
        self.article_calls: list[str] = []

    async def fetch_listing(self, page: int = 1) -> ListingPage:
        self.listing_calls.append(page)
        if self.listing_error:
            raise self.listing_error
        items = self.pages[page - 1] if page <= len(self.pages) else []
        return ListingPage(items=items, has_next=page < len(self.pages))

    async def fetch_article(self, url: str) -> ArticleContent:
        self.article_calls.append(url)
        if url in self.broken_urls:
            raise RuntimeError("503")
        return ArticleContent(markdown=f"text of {url}")


@dataclass
class Row:
    record: BlogPostRecord
    external_id: str
    content_status: str
    delivery_status: str
    attempts: int = 0
    send_attempts: int = 0


class FakeRepo:
    def __init__(self):
        self.rows: list[Row] = []

    def row(self, post_id) -> Row:
        return next(r for r in self.rows if r.record.id == post_id)

    def by_title(self, title: str) -> Row:
        return next(r for r in self.rows if r.record.title == title)

    async def has_posts(self, source):
        return any(r.record.source == source for r in self.rows)

    async def existing_ids(self, source, external_ids):
        return {r.external_id for r in self.rows if r.record.source == source} & set(
            external_ids
        )

    async def insert_new(self, source, posts):
        added = 0
        for item, send in posts:
            if await self.existing_ids(source, [item.external_id]):
                continue
            record = BlogPostRecord(
                id=len(self.rows) + 1,
                source=source,
                url=item.url,
                title=item.title,
                discovered_at=NOW,
                published_at=item.published_at,
                excerpt=item.excerpt,
            )
            status = "pending" if send else "skipped"
            self.rows.append(Row(record, item.external_id, status, status))
            added += 1
        return added

    def _pending(self, sources):
        rows = [
            r
            for r in self.rows
            if r.record.source in sources and r.delivery_status == "pending"
        ]
        return sorted(
            rows, key=lambda r: r.record.published_at or r.record.discovered_at
        )

    async def pending_content(self, source):
        return [
            r.record for r in self._pending([source]) if r.content_status == "pending"
        ]

    async def save_content(
        self, post_id, markdown, published_at, *, title=None, image_url=None
    ):
        row = self.row(post_id)
        row.content_status = "ok"
        row.record = replace(
            row.record,
            title=title or row.record.title,
            content_markdown=markdown,
            published_at=row.record.published_at or published_at,
        )

    async def record_fetch_error(self, post_id, error, max_attempts):
        row = self.row(post_id)
        row.attempts += 1
        row.content_status = "failed" if row.attempts >= max_attempts else "pending"

    async def skip_older_than(self, sources, cutoff):
        old = [
            r
            for r in self._pending(sources)
            if (r.record.published_at or r.record.discovered_at) < cutoff
        ]
        for r in old:
            r.delivery_status = "skipped"
        return len(old)

    async def pending_summaries(self, sources):
        return [
            r.record
            for r in self._pending(sources)
            if not r.record.summary
            and (
                r.content_status == "ok"
                or (r.content_status == "failed" and r.record.excerpt)
            )
        ]

    async def save_summary(self, post_id, summary, model):
        row = self.row(post_id)
        row.record = replace(row.record, summary=summary)

    async def pending_deliveries(self, sources):
        return [r.record for r in self._pending(sources) if r.record.summary]

    async def mark_sent(self, post_id, message_id):
        self.row(post_id).delivery_status = "sent"

    async def record_send_error(self, post_id):
        self.row(post_id).send_attempts += 1

    async def commit(self):
        pass

    async def rollback(self):
        pass


class FakeSummarizer:
    model = "fake-model"

    def __init__(self):
        self.calls: list[str] = []
        self.broken: set[str] = set()

    async def summarize(self, post, source_name):
        self.calls.append(post.title)
        if post.title in self.broken:
            raise RuntimeError("model down")
        return f"summary of {post.title}"


class FakeSender:
    def __init__(self):
        self.sent: list[str] = []
        self.broken: set[str] = set()

    async def send(self, chat_id, topic_id, post, source_name):
        if post.title in self.broken:
            raise RuntimeError("telegram down")
        self.sent.append(post.title)
        return len(self.sent)


@pytest.fixture(autouse=True)
def blog_settings(monkeypatch):
    for name, value in {
        "telegram_group_chat_id": -100,
        "telegram_blog_topic_id": 7,
        "blog_watcher_max_age_days": 7,
        "blog_watcher_max_pages": 1,
        "blog_watcher_max_new_per_source": 30,
    }.items():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def parts():
    return FakeRepo(), FakeSummarizer(), FakeSender()


def watcher(sources, parts) -> BlogWatcherUseCase:
    repo, summarizer, sender = parts
    return BlogWatcherUseCase(
        sources, repo, summarizer, sender, send_delay=0, clock=lambda: NOW
    )


async def test_first_crawl_saves_everything_and_sends_only_recent_posts(parts):
    repo, summarizer, sender = parts
    source = FakeSource(
        [listing("new", 1), listing("old", 30), listing("undated", None)]
    )

    stats = await watcher([source], parts).run()

    assert stats["status"] == "ok"
    assert (stats["new_posts"], stats["skipped_old"], stats["sent"]) == (3, 2, 1)
    assert source.article_calls == ["https://blog.test/new"]
    assert summarizer.calls == sender.sent == ["new"]
    assert repo.by_title("old").delivery_status == "skipped"


async def test_a_known_post_is_never_fetched_summarized_or_sent_again(parts):
    _, summarizer, sender = parts
    source = FakeSource([listing("first")])
    await watcher([source], parts).run()
    source.pages = [[listing("second"), listing("first")]]

    stats = await watcher([source], parts).run()

    assert stats["new_posts"] == 1
    assert source.article_calls == [
        "https://blog.test/first",
        "https://blog.test/second",
    ]
    assert summarizer.calls == sender.sent == ["first", "second"]


async def test_the_next_page_is_read_only_while_every_post_is_new(parts):
    source = FakeSource([listing("a")], [listing("b")], [listing("c")])
    settings.blog_watcher_max_pages = 3
    await watcher([source], parts).run()
    assert source.listing_calls == [1, 2, 3]

    source.listing_calls.clear()
    await watcher([source], parts).run()

    assert source.listing_calls == [1]


async def test_pages_backfills_past_known_posts(parts):
    repo = parts[0]
    source = FakeSource([listing("a")], [listing("b", 100)])
    await watcher([source], parts).run()

    await watcher([source], parts).run(pages=2)

    assert repo.by_title("b").delivery_status == "skipped"


async def test_new_posts_per_run_are_capped(parts):
    settings.blog_watcher_max_new_per_source = 2

    stats = await watcher(
        [FakeSource([listing("a"), listing("b"), listing("c")])], parts
    ).run()

    assert stats["new_posts"] == 2


async def test_a_failing_post_page_is_retried_then_summarized_from_the_excerpt(parts):
    repo, summarizer, _ = parts
    item = replace(listing("flaky"), excerpt="short text")
    source = FakeSource([item])
    source.broken_urls = {item.url}

    for _ in range(MAX_FETCH_ATTEMPTS + 2):
        await watcher([source], parts).run()

    assert len(source.article_calls) == MAX_FETCH_ATTEMPTS
    assert repo.by_title("flaky").content_status == "failed"
    assert summarizer.calls == ["flaky"]


async def test_an_undated_post_that_turns_out_old_is_not_sent(parts):
    _, summarizer, _ = parts
    source = FakeSource([listing("seed")])
    await watcher([source], parts).run()
    source.pages = [[listing("late", None)]]

    async def old_article(url):
        return ArticleContent(markdown="text", published_at=NOW - timedelta(days=60))

    source.fetch_article = old_article
    await watcher([source], parts).run()

    assert summarizer.calls == ["seed"]


async def test_full_article_title_replaces_abbreviated_listing_title(parts):
    repo, summarizer, sender = parts
    source = FakeSource([listing("A title…")])

    async def fetch_article(url):
        return ArticleContent(markdown="Full text", title="A title in full")

    source.fetch_article = fetch_article
    use_case = watcher([source], parts)

    preview = await use_case.preview()
    assert preview["sources"][source.key]["preview"][0]["title"] == "A title in full"

    await use_case.run()
    assert repo.by_title("A title in full").record.content_markdown == "Full text"
    assert summarizer.calls == sender.sent == ["A title in full"]


async def test_one_summary_failure_does_not_stop_the_others(parts):
    _, summarizer, sender = parts
    summarizer.broken = {"a"}

    stats = await watcher([FakeSource([listing("a", 2), listing("b", 1)])], parts).run()

    assert stats["status"] == "summarize_failed"
    assert sender.sent == ["b"]


async def test_posts_are_sent_oldest_first(parts):
    sender = parts[2]

    await watcher(
        [
            FakeSource(
                [listing("newest", 1), listing("oldest", 5), listing("middle", 3)]
            )
        ],
        parts,
    ).run()

    assert sender.sent == ["oldest", "middle", "newest"]


async def test_a_failed_send_stays_pending_for_the_next_run(parts):
    repo, summarizer, sender = parts
    source = FakeSource([listing("a", 2), listing("b", 1)])
    sender.broken = {"a"}
    stats = await watcher([source], parts).run()
    assert (stats["status"], stats["sent"], stats["send_failed"]) == (
        "send_failed",
        1,
        1,
    )

    sender.broken = set()
    await watcher([source], parts).run()

    assert sender.sent == ["b", "a"]
    assert summarizer.calls == ["a", "b"]  # not summarized twice
    assert repo.by_title("a").delivery_status == "sent"


@pytest.mark.parametrize(
    ("setting", "status"),
    [("telegram_blog_topic_id", "no_topic"), ("telegram_group_chat_id", "no_group")],
)
async def test_nothing_is_sent_without_a_destination(
    parts, monkeypatch, setting, status
):
    repo, _, sender = parts
    monkeypatch.setattr(settings, setting, None)

    stats = await watcher([FakeSource([listing("a")])], parts).run()

    assert stats["status"] == status
    assert sender.sent == []
    assert repo.by_title("a").delivery_status == "pending"


async def test_no_send_summarizes_only(parts):
    _, summarizer, sender = parts

    stats = await watcher([FakeSource([listing("a")])], parts).run(send=False)

    assert stats["status"] == "ok"
    assert summarizer.calls == ["a"]
    assert sender.sent == []


@pytest.mark.parametrize("failure", [RuntimeError("blocked"), None])
async def test_a_broken_site_does_not_stop_the_others(parts, failure):
    sender = parts[2]
    broken = FakeSource([], key="broken")  # an empty listing counts as broken too
    broken.listing_error = failure

    stats = await watcher([broken, FakeSource([listing("a")])], parts).run()

    assert stats["status"] == "source_failed"
    assert stats["sources"]["broken"]["error"]
    assert sender.sent == ["a"]


async def test_preview_reads_the_sites_without_storage_model_or_telegram():
    source = FakeSource([listing("a"), listing("b", 400)])

    stats = await BlogWatcherUseCase([source]).preview(limit=1)

    result = stats["sources"]["test-blog"]
    assert stats["status"] == "ok"
    assert result["listed"] == 2
    assert [entry.get("text") for entry in result["preview"]] == [
        "text of https://blog.test/a",
        None,
    ]
    assert source.article_calls == ["https://blog.test/a"]


async def test_preview_reports_an_unreadable_post():
    source = FakeSource([listing("a")])
    source.broken_urls = {"https://blog.test/a"}

    stats = await BlogWatcherUseCase([source]).preview()

    assert stats["status"] == "source_failed"
