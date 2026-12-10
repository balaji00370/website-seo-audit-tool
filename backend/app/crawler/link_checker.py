"""Checks a URL's status code, following redirects one hop at a time."""

from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from app.crawler.throttle import HostThrottle
from app.crawler.url_safety import HostGuard, UnsafeURLError

MAX_REDIRECTS = 10


@dataclass
class LinkResult:
    url: str
    status_code: int | None = None
    final_url: str | None = None
    redirect_hops: int = 0
    redirect_loop: bool = False
    content_type: str | None = None
    error: str | None = None

    @property
    def is_broken(self) -> bool:
        return self.redirect_loop or self.error is not None or (self.status_code or 0) >= 400

    @property
    def is_html(self) -> bool:
        return self.content_type is None or "html" in self.content_type.lower()


async def _request(client: httpx.AsyncClient, url: str) -> httpx.Response:
    response = await client.head(url, follow_redirects=False)
    # Many servers refuse or mishandle HEAD; confirm any failure with a GET.
    if response.status_code >= 400:
        async with client.stream("GET", url, follow_redirects=False) as streamed:
            return streamed  # headers and status only; the body is never read
    return response


async def check_link(
    client: httpx.AsyncClient, guard: HostGuard, throttle: HostThrottle, url: str
) -> LinkResult:
    result = LinkResult(url=url)
    visited: list[str] = []
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        try:
            await guard.check(current)
        except UnsafeURLError as exc:
            result.error = f"Blocked: {exc}"
            return result
        await throttle.wait(current)
        try:
            response = await _request(client, current)
        except httpx.TimeoutException:
            result.error = "Timed out"
            return result
        except httpx.HTTPError as exc:
            result.error = f"Request failed ({type(exc).__name__})"
            return result

        if response.is_redirect and response.headers.get("location"):
            next_url = urljoin(current, response.headers["location"])
            visited.append(current)
            if next_url in visited:
                result.redirect_loop = True
                result.redirect_hops = len(visited)
                result.status_code = response.status_code
                result.final_url = next_url
                result.error = "Redirect loop"
                return result
            current = next_url
            continue

        result.status_code = response.status_code
        result.final_url = current
        result.redirect_hops = len(visited)
        result.content_type = response.headers.get("content-type")
        return result

    result.redirect_loop = True
    result.redirect_hops = len(visited)
    result.final_url = current
    result.error = f"More than {MAX_REDIRECTS} redirects"
    return result
