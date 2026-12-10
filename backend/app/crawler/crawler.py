"""Crawls a site breadth first.

For each internal URL the crawler first checks it with httpx (status code,
redirects, content type). Only HTML pages that return 2xx are then opened in
Chromium through Playwright, which renders JavaScript and measures speed.
After the crawl, every link found on every page is checked once.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from playwright.async_api import Browser, BrowserContext, Route, async_playwright

from app.config import settings
from app.crawler.link_checker import LinkResult, check_link
from app.crawler.page_data import PageData, extract_page_data
from app.crawler.performance import (
    COLLECT_SCRIPT,
    VITALS_INIT_SCRIPT,
    PerformanceData,
    parse_performance,
)
from app.crawler.proxy import SafeProxy
from app.crawler.robots import RobotsInfo, load_robots
from app.crawler.throttle import HostThrottle
from app.crawler.url_safety import HostGuard, UnsafeURLError
from app.crawler.urls import is_internal, normalize_url

MOBILE_DEVICE = "Pixel 7"
MAX_LINKS_CHECKED = 3000
MAX_SITEMAP_URLS_CHECKED = 200


@dataclass
class CrawlOptions:
    max_pages: int = settings.max_pages
    max_depth: int = settings.max_depth
    device: str = "desktop"  # or "mobile"
    concurrency: int = settings.crawl_concurrency
    delay_ms: int = settings.crawl_delay_ms
    allow_private: bool | None = None  # None = use the setting


@dataclass
class PageResult:
    url: str
    final_url: str
    depth: int
    status_code: int | None
    data: PageData | None = None
    performance: PerformanceData | None = None
    error: str | None = None

    @property
    def is_ok(self) -> bool:
        return self.data is not None


@dataclass
class CrawlResult:
    start_url: str
    pages: list[PageResult] = field(default_factory=list)
    links: dict[str, LinkResult] = field(default_factory=dict)
    robots: RobotsInfo = field(default_factory=RobotsInfo)


ProgressCallback = Callable[[int], Awaitable[None]]


class Crawler:
    def __init__(self, start_url: str, options: CrawlOptions | None = None):
        self.options = options or CrawlOptions()
        self.start_url = normalize_url(start_url)
        self.root_host = urlsplit(self.start_url).hostname or ""
        self.guard = HostGuard(self.options.allow_private)
        self.throttle = HostThrottle(self.options.delay_ms)
        self.result = CrawlResult(start_url=self.start_url)
        self._seen: set[str] = set()  # URLs queued for crawling
        self._final_urls: set[str] = set()  # pages already stored (after redirects)
        self._link_tasks: dict[str, asyncio.Task[LinkResult]] = {}
        self._queue: asyncio.Queue[tuple[str, int]] = asyncio.Queue()

    async def run(self, on_progress: ProgressCallback | None = None) -> CrawlResult:
        await self.guard.check(self.start_url)  # raises UnsafeURLError for blocked URLs

        timeout = httpx.Timeout(settings.request_timeout_seconds)
        headers = {"User-Agent": settings.user_agent}
        limits = httpx.Limits(max_connections=self.options.concurrency + settings.link_concurrency)
        async with SafeProxy(self.guard.allow_private) as proxy, httpx.AsyncClient(
            timeout=timeout, headers=headers, limits=limits, proxy=proxy.url, trust_env=False
        ) as client:
            self._client = client
            self.result.robots = await load_robots(client, self.guard, self.start_url)

            async with async_playwright() as pw:
                # All browser traffic goes through the checking proxy, including loopback
                # addresses, and WebRTC may not send packets around it.
                browser = await pw.chromium.launch(
                    proxy={"server": proxy.url, "bypass": "<-loopback>"},
                    args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
                )
                try:
                    context = await self._new_context(pw, browser)
                    self._enqueue(self.start_url, 0)
                    workers = [
                        asyncio.create_task(self._worker(context, on_progress))
                        for _ in range(self.options.concurrency)
                    ]
                    await self._queue.join()
                    for w in workers:
                        w.cancel()
                    await asyncio.gather(*workers, return_exceptions=True)
                finally:
                    await browser.close()

            await self._check_all_links()
        return self.result

    # ---- browser -------------------------------------------------------

    async def _new_context(self, pw, browser: Browser) -> BrowserContext:
        if self.options.device == "mobile":
            device = dict(pw.devices[MOBILE_DEVICE])
            device["user_agent"] = f"{device['user_agent']} {settings.user_agent}"
            context = await browser.new_context(**device, service_workers="block")
        else:
            context = await browser.new_context(
                viewport={"width": 1366, "height": 768},
                user_agent=f"Mozilla/5.0 (compatible; {settings.user_agent})",
                service_workers="block",
            )
        await context.add_init_script(VITALS_INIT_SCRIPT)
        await context.route("**/*", self._route_request)
        return context

    async def _route_request(self, route: Route) -> None:
        """Abort any request the page makes to a blocked (private or local) address."""
        url = route.request.url
        if urlsplit(url).scheme in ("http", "https"):
            try:
                await self.guard.check(url)
            except UnsafeURLError:
                await route.abort("blockedbyclient")
                return
        await route.continue_()

    async def _open_page(self, context: BrowserContext, url: str) -> tuple[PageData, PerformanceData, int | None]:
        page = await context.new_page()
        header_bytes = 0

        def count_bytes(response) -> None:
            nonlocal header_bytes
            try:
                header_bytes += int(response.headers.get("content-length", 0))
            except ValueError:
                pass

        page.on("response", count_bytes)
        try:
            if self.options.device == "mobile":
                cdp = await context.new_cdp_session(page)
                await cdp.send("Emulation.setCPUThrottlingRate", {"rate": 4})
                await cdp.send(
                    "Network.emulateNetworkConditions",
                    {  # roughly "Slow 4G", as used by Lighthouse
                        "offline": False,
                        "latency": 150,
                        "downloadThroughput": 1.6 * 1024 * 1024 / 8,
                        "uploadThroughput": 750 * 1024 / 8,
                    },
                )
            await self.throttle.wait(url)
            response = await page.goto(
                url, wait_until="load", timeout=settings.request_timeout_seconds * 1000
            )
            try:
                await page.wait_for_load_state("networkidle", timeout=1500)
            except Exception:
                pass  # pages with constant background requests never go idle
            html = await page.content()
            raw = await page.evaluate(COLLECT_SCRIPT)
            data = extract_page_data(html, page.url)
            return data, parse_performance(raw, header_bytes), response.status if response else None
        finally:
            await page.close()

    # ---- crawl loop -----------------------------------------------------

    def _enqueue(self, url: str, depth: int) -> None:
        if url in self._seen or len(self._seen) >= self.options.max_pages:
            return
        if depth > self.options.max_depth:
            return
        if not self.result.robots.allowed(url, settings.user_agent):
            return
        self._seen.add(url)
        self._queue.put_nowait((url, depth))

    async def _worker(self, context: BrowserContext, on_progress: ProgressCallback | None) -> None:
        while True:
            url, depth = await self._queue.get()
            try:
                await self._crawl_one(context, url, depth)
                if on_progress:
                    await on_progress(len(self.result.pages))
            except Exception as exc:  # one bad page must not stop the audit
                self.result.pages.append(
                    PageResult(url=url, final_url=url, depth=depth, status_code=None, error=str(exc)[:500])
                )
            finally:
                self._queue.task_done()

    async def _crawl_one(self, context: BrowserContext, url: str, depth: int) -> None:
        check = await self._check(url)
        final = normalize_url(check.final_url or url)

        if check.is_broken:
            self.result.pages.append(
                PageResult(url=url, final_url=final, depth=depth, status_code=check.status_code, error=check.error)
            )
            return
        if not is_internal(final, self.root_host) or not check.is_html:
            return  # redirects off-site, or is a file such as a PDF or image
        if final in self._final_urls:
            return  # another URL already led to this page
        self._final_urls.add(final)

        try:
            data, perf, status = await self._open_page(context, final)
        except Exception as exc:
            self.result.pages.append(
                PageResult(url=url, final_url=final, depth=depth, status_code=check.status_code,
                           error=f"Browser could not load page: {str(exc).splitlines()[0][:300]}")
            )
            return

        self.result.pages.append(
            PageResult(url=url, final_url=final, depth=depth, status_code=status or check.status_code,
                       data=data, performance=perf)
        )
        # Links on noindex pages are still followed, as search engines do.
        for link in data.links:
            if is_internal(link, self.root_host):
                self._enqueue(link, depth + 1)

    # ---- links ----------------------------------------------------------

    def _check(self, url: str) -> asyncio.Task[LinkResult]:
        """Check each URL once; later callers share the same result."""
        task = self._link_tasks.get(url)
        if task is None:
            task = asyncio.ensure_future(check_link(self._client, self.guard, self.throttle, url))
            self._link_tasks[url] = task
        return task

    async def _check_all_links(self) -> None:
        targets: list[str] = []
        for page in self.result.pages:
            if page.data:
                targets.extend(page.data.links)
                if page.data.canonical:
                    targets.append(normalize_url(page.data.canonical))
        unique = list(dict.fromkeys(targets))[:MAX_LINKS_CHECKED]
        listed = [normalize_url(u) for u in self.result.robots.sitemap.urls if is_internal(u, self.root_host)]
        unique = list(dict.fromkeys(unique + listed[:MAX_SITEMAP_URLS_CHECKED]))

        semaphore = asyncio.Semaphore(settings.link_concurrency)

        async def run(url: str) -> None:
            async with semaphore:
                self.result.links[url] = await self._check(url)

        await asyncio.gather(*(run(u) for u in unique))
        for url, task in self._link_tasks.items():
            if task.done() and url not in self.result.links:
                self.result.links[url] = task.result()


async def crawl(start_url: str, options: CrawlOptions | None = None,
                on_progress: ProgressCallback | None = None) -> CrawlResult:
    return await Crawler(start_url, options).run(on_progress)
