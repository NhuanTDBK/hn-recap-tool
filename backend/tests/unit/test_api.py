"""The app API: access, paging, response shapes, article text and image tags."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.infrastructure.config.settings import settings
from app.infrastructure.repositories.postgres.app_read_repo import AppReadRepository
from app.infrastructure.services.og_image import find_og_image
from app.infrastructure.storage import article_reader
from app.presentation.api import deps
from app.presentation.api.app import create_app
from app.presentation.api.routes import decode_cursor, domain_of, encode_cursor

NOW = datetime(2026, 12, 4, 9, 30, 15, 123456, tzinfo=timezone.utc)
TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _post(number: int):
    return SimpleNamespace(
        id=UUID(int=number),
        hn_id=1000 + number,
        title=f"Post {number}",
        url=f"https://example.com/{number}",
        domain="example.com",
        score=10,
        comment_count=2,
        created_at=NOW,
        image_url=None,
    )


class FakeRepo:
    def __init__(self):
        self.posts = {p.id: p for p in (_post(1), _post(2), _post(3))}
        self.asked: list[tuple] = []
        self.blog = SimpleNamespace(
            id=uuid4(),
            source="google-research",
            title="Blog",
            url="https://example.com/blog",
            category=None,
            published_at=None,
            discovered_at=NOW,
            summary="Blog summary",
            image_url="https://example.com/i.png",
            content_markdown="# Text",
        )

    def _rows(self, limit: int, **extra):
        return [
            SimpleNamespace(post_id=post_id, at=NOW - timedelta(hours=i), **extra)
            for i, post_id in enumerate(self.posts)
        ][:limit]

    async def feed_page(self, user_id, before, limit):
        self.asked.append(("feed", user_id, before, limit))
        return self._rows(limit)

    async def picks_page(self, user_id, before, limit):
        return self._rows(limit, fit_score=4, reason="r", topic="t", kind="explore")

    async def saved_page(self, user_id, before, limit):
        return self._rows(limit, save_source="auto")

    async def posts_with_summaries(self, user_id, post_ids):
        return {
            pid: (self.posts[pid], "A summary", ["one", "two"])
            for pid in post_ids
            if pid in self.posts
        }

    async def blogs_page(self, source, before, limit):
        return [(self.blog, NOW)]

    async def blog_post(self, post_id):
        return self.blog if post_id == self.blog.id else None

    async def blog_source_counts(self):
        return [("google-research", 3), ("gone-source", 1)]


class FakeArticles:
    async def markdown(self, hn_id):
        return f"article {hn_id}"


@pytest.fixture
def repo():
    return FakeRepo()


@pytest.fixture
def client(repo, monkeypatch):
    monkeypatch.setattr(settings, "api_token", TOKEN)
    app = create_app()
    app.dependency_overrides[deps.get_repository] = lambda: repo
    app.dependency_overrides[deps.get_feed_user_id] = lambda: 7
    app.dependency_overrides[deps.get_article_reader] = FakeArticles
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.parametrize(
    "path",
    ["/api/feed", "/api/picks", "/api/saved", "/api/blogs", "/api/blogs/sources"],
)
def test_lists_need_the_token(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer no"}).status_code == 401
    assert client.get(path, headers=AUTH).status_code == 200


def test_without_a_token_only_this_machine_may_read(client, monkeypatch):
    monkeypatch.setattr(settings, "api_token", None)
    # TestClient reports its address as "testclient", which is not local.
    assert client.get("/api/feed").status_code == 401
    local = TestClient(
        client.app, base_url="http://127.0.0.1", client=("127.0.0.1", 5000)
    )
    assert local.get("/api/feed").status_code == 200


def test_other_host_names_are_refused(client):
    response = client.get("/api/feed", headers={**AUTH, "Host": "evil.example"})
    assert response.status_code == 400


def test_feed_pages_with_a_cursor(client, repo):
    first = client.get("/api/feed?limit=2", headers=AUTH).json()
    assert [item["title"] for item in first["items"]] == ["Post 1", "Post 2"]
    assert repo.asked[-1] == ("feed", 7, None, 3)

    client.get(
        "/api/feed", params={"before": first["next_cursor"], "limit": 2}, headers=AUTH
    )
    assert repo.asked[-1][2] == (NOW - timedelta(hours=1), UUID(int=2))
    assert client.get("/api/feed?limit=3", headers=AUTH).json()["next_cursor"] is None


def test_cards_have_the_shape_the_app_decodes(client):
    card = client.get("/api/feed", headers=AUTH).json()["items"][0]
    assert card["created_at"] == "2026-12-04T09:30:15Z"  # no fraction: Swift rejects it
    assert card["summary"] == "A summary"
    assert card["key_points"] == ["one", "two"]
    assert card["kind"] is None

    pick = client.get("/api/picks", headers=AUTH).json()["items"][0]
    assert (pick["fit_score"], pick["kind"], pick["topic"]) == (4, "explore", "t")
    saved = client.get("/api/saved", headers=AUTH).json()["items"][0]
    assert saved["save_source"] == "auto"


def test_post_detail_adds_the_article(client):
    detail = client.get(f"/api/posts/{UUID(int=1)}", headers=AUTH).json()
    assert detail["markdown"] == "article 1001"
    assert client.get(f"/api/posts/{uuid4()}", headers=AUTH).status_code == 404


def test_blogs(client, repo):
    card = client.get("/api/blogs", headers=AUTH).json()["items"][0]
    assert card["source_name"] == "Google Research"
    assert card["published_at"] == "2026-12-04T09:30:15Z"  # falls back to discovery
    assert card["image_url"] == "https://example.com/i.png"

    detail = client.get(f"/api/blogs/{repo.blog.id}", headers=AUTH).json()
    assert detail["markdown"] == "# Text"
    assert client.get(f"/api/blogs/{uuid4()}", headers=AUTH).status_code == 404

    sources = client.get("/api/blogs/sources", headers=AUTH).json()
    assert sources == [
        {"key": "google-research", "name": "Google Research", "count": 3},
        {"key": "gone-source", "name": "gone-source", "count": 1},
    ]


def test_no_group_feed_is_503(client, monkeypatch):
    async def nobody(session):
        return None

    monkeypatch.setattr(deps, "get_group_subscriber", nobody)
    del client.app.dependency_overrides[deps.get_feed_user_id]
    client.app.dependency_overrides[deps.get_session] = lambda: None
    assert client.get("/api/feed", headers=AUTH).status_code == 503


def test_cursor_round_trip_and_rejects_junk():
    row_id = uuid4()
    assert decode_cursor(encode_cursor(NOW, row_id)) == (NOW, row_id)
    for junk in ("nonsense", "bm9uc2Vuc2U=", "////"):
        with pytest.raises(HTTPException):
            decode_cursor(junk)


@pytest.mark.parametrize(
    "statement",
    [
        AppReadRepository.feed_stmt(1, (NOW, UUID(int=1)), 10),
        AppReadRepository.picks_stmt(1, (NOW, UUID(int=1)), 10),
        AppReadRepository.saved_stmt(1, (NOW, UUID(int=1)), 10),
        AppReadRepository.blogs_stmt("google-research", (NOW, UUID(int=1)), 10),
        AppReadRepository.blog_sources_stmt(),
    ],
)
def test_queries_compile_for_postgres(statement):
    assert "SELECT" in str(statement.compile(dialect=postgresql.dialect()))


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        (
            '<meta property="og:image" content="https://x.test/a.png?w=1&amp;h=2">',
            "https://x.test/a.png?w=1&h=2",
        ),
        ('<meta property="og:image" content="/a.png">', "https://site.test/a.png"),
        (
            '<meta name="twitter:image" content="https://x.test/t.png">',
            "https://x.test/t.png",
        ),
        ('<meta property="og:image" content="data:image/png;base64,AA">', None),
        ('<meta property="og:image" content="">', None),
        ("<p>no tags</p>", None),
        (None, None),
    ],
)
def test_find_og_image(html, expected):
    assert find_og_image(html, "https://site.test/post") == expected


async def test_article_reader_reopens_after_a_miss(monkeypatch, tmp_path):
    stored: dict[int, str] = {}
    opened = []

    class Snapshot:
        def __init__(self, db_path, read_only):
            opened.append(read_only)
            self.data = dict(stored)

        async def get_markdown_content(self, hn_id):
            return self.data.get(hn_id)

        def close(self):
            pass

    monkeypatch.setattr(article_reader, "RocksDBContentStore", Snapshot)
    now = [0.0]
    reader = article_reader.ArticleReader(tmp_path, clock=lambda: now[0])

    assert await reader.markdown(1) is None
    stored[1] = "text"
    assert await reader.markdown(1) is None  # too soon to reopen
    now[0] = article_reader.REOPEN_AFTER_SECONDS
    assert await reader.markdown(1) == "text"
    assert opened == [True, True]


@pytest.mark.parametrize(
    ("url", "domain"),
    [
        ("https://www.github.com/NebuSec/ArtexPot", "github.com"),
        (None, "news.ycombinator.com"),
        ("", "news.ycombinator.com"),
    ],
)
def test_domain_comes_from_the_link_when_none_is_stored(url, domain):
    assert domain_of(url) == domain
