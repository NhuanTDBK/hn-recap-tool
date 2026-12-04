"""Find a page's preview image from its ``og:image`` tag."""

from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, SoupStrainer

MAX_URL_CHARS = 2000
# In order of preference
_TAGS = (
    ("property", "og:image:secure_url"),
    ("property", "og:image"),
    ("name", "og:image"),
    ("name", "twitter:image"),
    ("property", "twitter:image"),
)


def find_og_image(html: str | None, page_url: str) -> str | None:
    """Return the preview image's absolute address, or None if the page names none.

    Args:
        html: Page HTML
        page_url: Where the page came from, to resolve a relative address
    """
    if not html:
        return None
    try:
        soup = BeautifulSoup(html, "html.parser", parse_only=SoupStrainer("meta"))
    except Exception:  # an image is optional: broken markup must not fail the crawl
        return None
    for attribute, value in _TAGS:
        tag = soup.find("meta", attrs={attribute: value})
        content = (tag.get("content") or "").strip() if tag else ""
        if not content:
            continue
        try:
            url = urljoin(page_url, content)
            scheme = urlsplit(url).scheme
        except ValueError:
            continue
        if scheme in ("http", "https") and len(url) <= MAX_URL_CHARS:
            return url
    return None
