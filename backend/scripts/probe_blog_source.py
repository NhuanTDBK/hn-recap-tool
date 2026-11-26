#!/usr/bin/env python
"""Inspect a blog listing page before writing its crawler.

Loads the page in headless Chrome and reports the RSS or Atom feeds it names, whether
it has a JSON listing, which links look like posts, and whether those are already in the plain HTTP response.

Usage:
    python scripts/probe_blog_source.py https://example.com/blog/ --out /tmp/probe
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

sys.path.insert(0, str(Path(__file__).parent.parent))

import httpx
from bs4 import BeautifulSoup

from app.infrastructure.blog_sources.base import HTTP_HEADERS
from app.infrastructure.services.enhanced_content_extractor import (
    EnhancedContentExtractor,
)
from app.infrastructure.services.headless_browser import HeadlessBrowser

TITLE_KEYS = {"title", "headline", "name"}
MAX_LINKS = 25


def find_post_lists(data, path: str = "$"):
    """Yield ``(json_path, items)`` for every list of 3+ objects that have a title."""
    if isinstance(data, dict):
        for key, value in data.items():
            yield from find_post_lists(value, f"{path}.{key}")
    elif isinstance(data, list):
        objects = [item for item in data if isinstance(item, dict)]
        if len(objects) >= 3 and TITLE_KEYS & set(objects[0]):
            yield path, objects
        for index, item in enumerate(data[:3]):
            yield from find_post_lists(item, f"{path}[{index}]")


def feed_links(html: str, listing_url: str) -> list[str]:
    """RSS and Atom feeds named by the page, as links or ``<link rel="alternate">``."""
    found = []
    for tag in BeautifulSoup(html, "html.parser").find_all(["link", "a"], href=True):
        kind = (tag.get("type") or "").lower()
        url = urljoin(listing_url, tag["href"])
        path = urlparse(url).path.rstrip("/").lower()
        if (
            "rss" in kind
            or "atom+xml" in kind
            or path.endswith(("/rss", "/feed", ".rss"))
        ):
            found.append(url)
    return list(dict.fromkeys(found))


def post_links(html: str, listing_url: str) -> dict[str, str]:
    """Links on the same host below the listing's path, with their longest text."""
    base = urlparse(listing_url)
    prefix = base.path.rstrip("/") + "/"
    links: dict[str, str] = {}
    for anchor in BeautifulSoup(html, "html.parser").find_all("a", href=True):
        url = urljoin(listing_url, anchor["href"]).split("#")[0]
        parsed = urlparse(url)
        if (
            parsed.netloc == base.netloc
            and parsed.path.startswith(prefix)
            and parsed.path != prefix
        ):
            text = anchor.get_text(" ", strip=True)
            if len(text) >= len(links.get(url, "")):
                links[url] = text
    return links


async def probe(url: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    print(
        f"robots.txt allows this page: {await EnhancedContentExtractor().is_allowed(url)}"
    )

    raw = ""
    try:
        async with httpx.AsyncClient(
            timeout=30, follow_redirects=True, headers=HTTP_HEADERS
        ) as client:
            response = await client.get(url)
            raw = response.text
            print(
                f"Plain HTTP: {response.status_code}, {response.headers.get('content-type')}, {len(raw)} chars"
            )
    except httpx.HTTPError as error:
        print(f"Plain HTTP failed: {error}")
    (out / "raw.html").write_text(raw, encoding="utf-8")

    async with HeadlessBrowser() as browser:
        capture = await browser.capture(url)
    (out / "rendered.html").write_text(capture.html, encoding="utf-8")
    soup = BeautifulSoup(capture.html, "html.parser")
    json_ld = soup.select('script[type="application/ld+json"]')
    print(
        f"Headless Chrome: {len(capture.html)} chars, {len(soup.find_all('article'))} <article>, "
        f"{len(soup.select('time[datetime]'))} <time datetime>, {len(json_ld)} JSON-LD blocks"
    )

    print("\nFeeds named by the page:")
    for feed in feed_links(capture.html, url) or ["none"]:
        print(f"  {feed}")

    print("\nJSON responses that look like post lists:")
    found = 0
    for index, response in enumerate(capture.json_responses):
        try:
            data = json.loads(response.body)
        except ValueError:
            continue
        for path, items in find_post_lists(data):
            found += 1
            sample = out / f"json-{index}.json"
            sample.write_text(response.body, encoding="utf-8")
            print(
                f"  {response.url}\n    {path}: {len(items)} items, keys={sorted(items[0])}\n    saved {sample}"
            )
    if not found:
        print(f"  none (of {len(capture.json_responses)} JSON responses)")

    links = post_links(capture.html, url)
    print(
        f"\nLinks below the listing path: {len(links)}  (raw = also in the plain HTTP response)"
    )
    for link, text in list(links.items())[:MAX_LINKS]:
        in_raw = link in raw or urlparse(link).path in raw
        print(f"  [{'raw' if in_raw else 'js '}] {link}\n        {text[:100]}")
    print(f"\nSaved raw.html and rendered.html in {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect a blog listing page")
    parser.add_argument("url")
    parser.add_argument(
        "--out", type=Path, required=True, help="Folder for the saved HTML and JSON"
    )
    args = parser.parse_args()
    asyncio.run(probe(args.url, args.out))


if __name__ == "__main__":
    main()
