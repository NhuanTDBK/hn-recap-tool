"""Tests for the crawl-time HTML to Markdown cleanup."""

from markitdown import MarkItDown

from app.infrastructure.services.markdown_cleaner import (
    clean_html,
    html_to_clean_markdown,
    reference_kept,
    strip_links,
    tidy_markdown,
)

ARTICLE = (
    "The new compiler pass cuts build times in half for large projects with many modules. "
    "We measured the change on three open source code bases over a period of two weeks."
)


def page(body: str) -> str:
    return f"<html><head><title>t</title><style>p{{}}</style></head><body>{body}</body></html>"


class TestCleanHtml:
    def test_removes_chrome_and_noise(self):
        html = page(
            "<header>Site logo and Login</header>"
            "<nav><a href='/'>Home</a></nav>"
            f"<p>{ARTICLE}</p>"
            "<script>track()</script>"
            "<aside>Popular posts</aside>"
            "<footer>Copyright 2026</footer>"
        )
        out = clean_html(html)
        assert ARTICLE in out
        for gone in ("Site logo", "Home", "track()", "Popular posts", "Copyright"):
            assert gone not in out

    def test_removes_boilerplate_by_class_and_id(self):
        html = page(
            f"<p>{ARTICLE}</p>"
            "<div class='share-buttons'>Share on X</div>"
            "<div id='cookie-consent'>We use cookies</div>"
            "<div class='newsletter'>Subscribe now</div>"
        )
        out = clean_html(html)
        assert ARTICLE in out
        for gone in ("Share on X", "We use cookies", "Subscribe now"):
            assert gone not in out

    def test_keeps_widget_and_comment_classes(self):
        # Some sites put the article in "widget-*" divs; GitHub puts issue bodies in "comment" divs.
        html = page(
            f"<div class='widget-contentparsed'><p>{ARTICLE}</p></div>"
            "<div class='comment-body'><p>The issue body explains how to reproduce the crash.</p></div>"
        )
        out = clean_html(html)
        assert ARTICLE in out
        assert "reproduce the crash" in out

    def test_never_removes_element_containing_article(self):
        html = page(
            f"<div class='sidebar-layout'><article><p>{ARTICLE}</p></article></div>"
        )
        assert ARTICLE in clean_html(html)

    def test_never_removes_a_block_with_most_of_the_text(self):
        html = page(
            f"<header><h1>Title</h1><p>{ARTICLE}</p></header><p>Short note.</p>"
        )
        assert ARTICLE in clean_html(html)

    def test_total_removal_is_capped_at_half_the_text(self):
        blocks = "".join(
            f"<div class='related'>{'x' * 100} {i}</div>" for i in range(8)
        )
        html = page(f"<p>{'y' * 100}</p>{blocks}")
        out = clean_html(html)
        kept_blocks = sum(1 for i in range(8) if f"{'x' * 100} {i}" in out)
        assert kept_blocks >= 3


class TestTidyMarkdown:
    def test_flattens_links_and_removes_images(self):
        assert (
            strip_links("See [the docs](https://x.io) ![logo](a.png) now")
            == "See the docs  now"
        )

    def test_flattens_nested_links(self):
        md = (
            "Journal, 1948. [[website]](https://9p.io/a.html) [[pdf]](https://x.edu/b.pdf)\n"
            "[![robot hands](https://cdn.io/a.png)Two robot hands open a bag.](https://1x.tech/wm)\n"
            'See [Foo (bar)](https://en.wikipedia.org/wiki/Foo_(bar)) and [t](https://a.io "title").'
        )
        out = strip_links(md)
        assert "](" not in out
        assert "[website] [pdf]" in out
        assert "Two robot hands open a bag." in out
        assert "See Foo (bar) and t." in out

    def test_stray_image_bracket_does_not_swallow_text(self):
        md = "A stray ![ bracket. " + "Real article text. " * 80 + "end](https://r.io)"
        out = strip_links(md)
        assert out.count("Real article text.") == 80

    def test_drops_link_lists_but_keeps_prose_with_links(self):
        md = (
            "[Home](/) [About](/a) [Blog](/b) [Contact](/c)\n\n"
            "Read [the paper](https://p.io) for the full proof and the benchmark numbers."
        )
        out = tidy_markdown(md)
        assert "Home" not in out
        assert "Read the paper for the full proof" in out

    def test_drops_calendar_number_rows(self):
        md = "Intro text.\n\n| 1 | 2 | 3 |\n| 4 | 5 | 6 |\n\nMore text."
        out = tidy_markdown(md)
        assert "| 1 |" not in out
        assert "Intro text." in out and "More text." in out


class TestReferenceKept:
    def test_none_without_long_sentences(self):
        assert reference_kept("Too short.", "anything") is None

    def test_ignores_markup_and_case(self):
        assert reference_kept(ARTICLE, f"**{ARTICLE.upper()}**") == 1.0


class TestHtmlToCleanMarkdown:
    def test_cleans_page(self):
        html = page(
            f"<nav><a href='/'>Home</a> <a href='/x'>Next</a></nav><p>{ARTICLE} <a href='/r'>ref</a></p>"
        )
        out = html_to_clean_markdown(MarkItDown(), html, reference_text=ARTICLE)
        assert "cuts build times in half" in out
        assert "Home" not in out
        assert "](" not in out

    def test_falls_back_to_plain_when_reference_text_is_lost(self):
        # The article sits in a "related" block, so cleanup would remove it; the reference catches it.
        html = page(
            f"<div class='related'><p>{ARTICLE}</p></div>"
            + "".join(
                f"<p>Filler paragraph number {i} with some words.</p>"
                for i in range(30)
            )
        )
        out = html_to_clean_markdown(MarkItDown(), html, reference_text=ARTICLE)
        assert "cuts build times in half" in out

    def test_without_reference_uses_cleaned(self):
        html = page(f"<footer>Copyright 2026</footer><p>{ARTICLE}</p>")
        out = html_to_clean_markdown(MarkItDown(), html)
        assert "Copyright" not in out
        assert "cuts build times in half" in out
