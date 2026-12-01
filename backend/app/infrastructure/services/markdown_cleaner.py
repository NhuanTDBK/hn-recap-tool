"""Turn a crawled HTML page into compact Markdown for the LLM.

The whole page still goes through MarkItDown, as before. Before conversion, page chrome
(header, footer, nav, aside, sidebars, share bars, cookie banners and similar) is removed.
After conversion, link lists and calendar rows are dropped, and links and images become
plain text. On the production sample this cut article tokens by about 35% while keeping
the same share of the article text.

Guards keep the article safe:

- ``body``, ``html``, ``article`` and ``main`` are never removed, and neither is any
  element that contains ``article`` or ``main``.
- No single removed block may hold more than 40% of the page text.
- All removals together may take at most 50% of the page text.
- When a reference text is given (the trafilatura extract), the cleaned result is
  compared against a plain conversion. If it lost more than 10 points of the reference
  sentences, the plain conversion is used instead. The reference only decides the
  fallback; it never decides what is removed.
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
from typing import Protocol

from bs4 import BeautifulSoup, Tag

logger = logging.getLogger(__name__)

NOISE_TAGS = [
    "script",
    "style",
    "noscript",
    "svg",
    "form",
    "iframe",
    "button",
    "select",
    "input",
    "template",
]
CHROME_TAGS = ["header", "footer", "nav", "aside"]
CHROME_ROLES = ["banner", "contentinfo", "navigation", "complementary", "search"]
PROTECTED_TAGS = ("body", "html", "article", "main")

# Class or id words that mark boilerplate. "widget", "comment", "banner", "footer" and "toc"
# are left out on purpose: some sites put the whole article in "widget-*" divs, and GitHub
# puts issue bodies in "comment" divs.
BOILERPLATE_NAME = re.compile(
    r"(^|[-_ ])(sidebar|related|share|sharing|social|cookie|consent|newsletter|subscribe|signup|promo|advert|ads|"
    r"breadcrumbs?|navbar|menu|pagination|pager|popup|modal|calendar|skip-link)($|[-_ ])",
    re.IGNORECASE,
)

MAX_BLOCK_SHARE = 0.4
MAX_TOTAL_REMOVED_SHARE = 0.5
MAX_REFERENCE_LOSS = 0.10

# Link text may hold one level of brackets ("[[pdf]](url)") and the URL one level of
# parentheses ("wiki/Foo_(bar)"). An image inside a link is removed on a later pass.
# The 1000-char cap stops a stray "![" from turning a whole paragraph into alt text.
_LINK = re.compile(
    r"(!?)\[((?:[^\[\]]|\[[^\[\]]*\]){0,1000}?)\]\(((?:[^()]|\([^()]*\))*)\)"
)
_NUMBER_ROW = re.compile(r"^\s*\|?[\s|\d«»]*\|\s*$")
_BLANK_LINES = re.compile(r"\n{3,}")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_MARKUP = re.compile(r"[*_`#>|\\]")
_SPACES = re.compile(r"\s+")


class MarkdownConverter(Protocol):
    """The part of ``markitdown.MarkItDown`` used here."""

    def convert(self, source: str):  # noqa: ANN201 - MarkItDown returns its own result type
        ...


def _text_len(el: Tag) -> int:
    return len(el.get_text(" ", strip=True))


def _remove_guarded(candidates: list[Tag], total: int, budget: list[float]) -> None:
    """Remove candidates that pass the guards, spending from the shared text budget."""
    for el in candidates:
        if budget[0] <= 0:
            break
        if getattr(el, "decomposed", False) or el.parent is None:
            continue
        if el.name in PROTECTED_TAGS or el.find(["article", "main"]):
            continue
        size = _text_len(el)
        if total and size > MAX_BLOCK_SHARE * total:
            continue
        if size > budget[0]:
            continue
        budget[0] -= size
        el.decompose()


def clean_html(html: str) -> str:
    """Remove noise tags, page chrome and boilerplate blocks from an HTML page.

    Args:
        html: Raw HTML of the whole page.

    Returns:
        The HTML with those blocks removed.
    """
    soup = BeautifulSoup(html, "html.parser")
    for el in soup.find_all(NOISE_TAGS):
        el.decompose()

    body = soup.body or soup
    total = _text_len(body)
    budget = [MAX_TOTAL_REMOVED_SHARE * total]

    chrome = list(soup.find_all(CHROME_TAGS)) + list(
        soup.find_all(attrs={"role": CHROME_ROLES})
    )
    _remove_guarded(chrome, total, budget)

    boilerplate = [
        el
        for el in soup.find_all(True)
        if el.attrs is not None
        and BOILERPLATE_NAME.search(
            " ".join([*(el.get("class") or []), el.get("id") or ""])
        )
    ]
    _remove_guarded(boilerplate, total, budget)
    return str(soup)


def strip_links(markdown: str) -> str:
    """Replace ``[text](url)`` with ``text`` and remove images, including nested ones."""
    text = markdown or ""
    for _ in range(
        5
    ):  # each pass unwraps one nesting level; real pages need two at most
        stripped = _LINK.sub(lambda m: "" if m.group(1) else m.group(2), text)
        if stripped == text:
            break
        text = stripped
    return text


def _is_link_list(block: str) -> bool:
    links = _LINK.findall(block)
    if len(links) < 3:
        return False
    link_text = sum(len(text) for is_image, text, _ in links if not is_image)
    plain = len(strip_links(block).strip())
    return bool(plain) and link_text / plain > 0.7


def tidy_markdown(markdown: str) -> str:
    """Drop link lists and calendar number rows, flatten links, and collapse blank lines."""
    blocks = [b for b in re.split(r"\n\s*\n", markdown or "") if not _is_link_list(b)]
    lines = [
        line for line in "\n\n".join(blocks).split("\n") if not _NUMBER_ROW.match(line)
    ]
    return _BLANK_LINES.sub("\n\n", strip_links("\n".join(lines))).strip()


def _normalize(text: str) -> str:
    return _SPACES.sub(" ", _MARKUP.sub("", (text or "").lower())).strip()


def reference_kept(reference_text: str | None, markdown: str) -> float | None:
    """Share of the reference's long sentences (over 60 chars) found in ``markdown``.

    Returns:
        A value from 0 to 1, or None when the reference has no long sentences.
    """
    sentences = [
        _normalize(s)
        for s in _SENTENCE_SPLIT.split(reference_text or "")
        if len(s.strip()) > 60
    ]
    if not sentences:
        return None
    haystack = _normalize(markdown)
    return sum(1 for s in sentences if s in haystack) / len(sentences)


def convert_html(converter: MarkdownConverter, html: str) -> str:
    """Convert HTML to Markdown with MarkItDown through a temporary file."""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".html", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(html)
        tmp_path = tmp.name
    try:
        return converter.convert(tmp_path).text_content or ""
    finally:
        os.unlink(tmp_path)


def html_to_clean_markdown(
    converter: MarkdownConverter,
    html: str,
    reference_text: str | None = None,
) -> str:
    """Convert a page to compact Markdown, falling back to a plain conversion if it lost content.

    Args:
        converter: A MarkItDown instance.
        html: Raw HTML of the whole page.
        reference_text: Optional main-text extract (trafilatura) used only to detect lost content.

    Returns:
        Markdown with page chrome, links and images removed.
    """
    plain = tidy_markdown_links_only(convert_html(converter, html))
    try:
        cleaned = tidy_markdown(convert_html(converter, clean_html(html)))
    except Exception as e:  # noqa: BLE001 - any cleanup failure must fall back, never lose the page
        logger.warning("HTML cleanup failed, using plain conversion: %s", e)
        return plain

    plain_kept = reference_kept(reference_text, plain)
    if plain_kept is not None:
        cleaned_kept = reference_kept(reference_text, cleaned) or 0.0
        if cleaned_kept < plain_kept - MAX_REFERENCE_LOSS:
            logger.info(
                "Cleanup lost article text (%.0f%% vs %.0f%% kept), using plain conversion",
                cleaned_kept * 100,
                plain_kept * 100,
            )
            return plain
    return cleaned


def tidy_markdown_links_only(markdown: str) -> str:
    """Flatten links, remove images and collapse blank lines, without dropping any block."""
    return _BLANK_LINES.sub("\n\n", strip_links(markdown)).strip()
