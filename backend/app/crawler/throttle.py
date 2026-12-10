import asyncio
import time
from urllib.parse import urlsplit


class HostThrottle:
    """Keeps at least `delay_ms` between the start of two requests to the same host."""

    def __init__(self, delay_ms: int):
        self.delay = delay_ms / 1000
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def wait(self, url: str) -> None:
        if self.delay <= 0:
            return
        host = (urlsplit(url).hostname or "").lower()
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            pause = self._last.get(host, 0) + self.delay - time.monotonic()
            if pause > 0:
                await asyncio.sleep(pause)
            self._last[host] = time.monotonic()
