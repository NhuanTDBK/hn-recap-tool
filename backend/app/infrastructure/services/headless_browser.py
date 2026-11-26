"""Headless Chrome (Playwright Chromium) for pages that need a real browser."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

LAUNCH_ARGS = ["--no-sandbox", "--disable-dev-shm-usage"]  # both needed inside Docker
BLOCKED_RESOURCES = {"image", "media", "font"}
MAX_CAPTURED_BODY = 2_000_000


class BrowserFetchError(Exception):
    """A page could not be loaded."""


@dataclass
class JsonResponse:
    """A JSON response the page requested while loading."""

    url: str
    status: int
    body: str


@dataclass
class PageCapture:
    """Rendered HTML plus the JSON requests made to build it."""

    html: str
    json_responses: list[JsonResponse] = field(default_factory=list)


class HeadlessBrowser:
    """Async context manager around one headless Chromium.

    Chromium starts on the first page load, so a run with no browser-based source
    never launches it. Requires ``playwright install --only-shell chromium``.

    Example:
        async with HeadlessBrowser() as browser:
            html = await browser.get_html("https://example.com/blog", wait_for="article")
    """

    def __init__(self, timeout_ms: int = 45_000, idle_timeout_ms: int = 10_000):
        """Initialize.

        Args:
            timeout_ms: Limit for page navigation and for ``wait_for``
            idle_timeout_ms: How long to wait for the network to go quiet after loading
        """
        self.timeout_ms = timeout_ms
        self.idle_timeout_ms = idle_timeout_ms
        self._playwright = None
        self._browser = None
        self._lock = asyncio.Lock()

    async def __aenter__(self) -> "HeadlessBrowser":
        return self

    async def __aexit__(self, *exc_info) -> None:
        await self.close()

    async def close(self) -> None:
        """Close Chromium if it was started."""
        browser, playwright = self._browser, self._playwright
        self._browser = self._playwright = None
        try:
            if browser is not None:
                await browser.close()
        finally:
            if playwright is not None:
                await playwright.stop()

    async def _ensure_started(self):
        async with self._lock:
            if self._browser is None:
                # Imported here so only browser-based runs need playwright loaded.
                from playwright.async_api import async_playwright

                playwright = await async_playwright().start()
                try:
                    self._browser = await playwright.chromium.launch(
                        headless=True, args=LAUNCH_ARGS
                    )
                except Exception:
                    await playwright.stop()
                    raise
                self._playwright = playwright
        return self._browser

    @asynccontextmanager
    async def _page(self) -> AsyncIterator:
        browser = await self._ensure_started()
        context = await browser.new_context(
            locale="en-US", viewport={"width": 1366, "height": 900}
        )
        try:

            async def block_heavy(route) -> None:
                if route.request.resource_type in BLOCKED_RESOURCES:
                    await route.abort()
                else:
                    await route.continue_()

            await context.route("**/*", block_heavy)
            yield await context.new_page()
        finally:
            await context.close()

    async def _load(self, page, url: str, wait_for: str | None, scroll: bool) -> str:
        from playwright.async_api import Error as PlaywrightError

        try:
            response = await page.goto(
                url, wait_until="domcontentloaded", timeout=self.timeout_ms
            )
            if response is not None and response.status >= 400:
                raise BrowserFetchError(f"HTTP {response.status} for {url}")
            if wait_for:
                await page.wait_for_selector(
                    wait_for, state="attached", timeout=self.timeout_ms
                )
            # The first match can appear while the rest of the page is still rendering.
            await self._wait_for_idle(page)
            if scroll:
                # Lazy lists load as the page is scrolled.
                for _ in range(5):
                    await page.mouse.wheel(0, 4000)
                    await page.wait_for_timeout(500)
                await self._wait_for_idle(page)
            return await page.content()
        except PlaywrightError as error:
            raise BrowserFetchError(f"Could not load {url}: {error}") from error

    async def _wait_for_idle(self, page) -> None:
        from playwright.async_api import TimeoutError as PlaywrightTimeout

        try:
            await page.wait_for_load_state("networkidle", timeout=self.idle_timeout_ms)
        except PlaywrightTimeout:
            logger.debug("Network never went idle; using the page as it is")

    async def get_html(
        self, url: str, wait_for: str | None = None, scroll: bool = False
    ) -> str:
        """Return the rendered HTML of ``url``.

        Args:
            url: Page to load
            wait_for: CSS selector that must exist before reading
            scroll: Scroll down first, for lists that load lazily

        Raises:
            BrowserFetchError: If the page fails to load or ``wait_for`` never appears
        """
        async with self._page() as page:
            return await self._load(page, url, wait_for, scroll)

    async def capture(
        self, url: str, wait_for: str | None = None, scroll: bool = True
    ) -> PageCapture:
        """Like :meth:`get_html`, and also keep the JSON responses. Used to probe a new site."""
        async with self._page() as page:
            responses = []

            def remember(response) -> None:
                if "json" in response.headers.get("content-type", ""):
                    responses.append(response)

            page.on("response", remember)
            capture = PageCapture(html=await self._load(page, url, wait_for, scroll))
            for response in responses:
                try:
                    body = await response.text()
                except Exception:  # redirects and aborted requests have no body
                    continue
                if len(body) <= MAX_CAPTURED_BODY:
                    capture.json_responses.append(
                        JsonResponse(response.url, response.status, body)
                    )
            return capture
