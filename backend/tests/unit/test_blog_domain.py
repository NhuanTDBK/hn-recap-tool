"""Date parsing and the send window."""

from datetime import datetime, timezone

import pytest

from app.domain.blog import parse_blog_date, send_cutoff, within_send_window

NOW = datetime(2026, 11, 26, 8, 30, tzinfo=timezone.utc)


def _day(month: int, day: int) -> datetime:
    return datetime(2026, month, day, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-11-25", _day(11, 25)),
        ("July 9, 2026", _day(7, 9)),
        ("Jul 27, 2026", _day(7, 27)),
        ("Sept. 3 2026", _day(9, 3)),
        ("Research | A title | June 29, 2026 | 10 min", _day(6, 29)),
        ("2026-11-25T10:15:00Z", datetime(2026, 11, 25, 10, 15, tzinfo=timezone.utc)),
        ("February 30, 2026", None),
        ("Marching 3, 2026", None),
        ("no date here", None),
        (None, None),
    ],
)
def test_parse_blog_date(text, expected):
    assert parse_blog_date(text) == expected


def test_window_is_counted_in_whole_days():
    assert send_cutoff(NOW, 7) == _day(11, 19)
    assert within_send_window(_day(11, 19), NOW, 7, first_crawl=False)
    assert not within_send_window(_day(11, 18), NOW, 7, first_crawl=True)


def test_undated_posts_are_new_except_on_the_first_crawl():
    assert within_send_window(None, NOW, 7, first_crawl=False)
    assert not within_send_window(None, NOW, 7, first_crawl=True)
