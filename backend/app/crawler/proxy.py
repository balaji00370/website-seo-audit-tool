"""A small local forward proxy that closes the DNS rebinding gap.

Both httpx and Chromium send their traffic through it. For every connection it
resolves the host name once, refuses blocked addresses, and then connects to
exactly the address it checked, so a second DNS answer cannot slip through.
"""

import asyncio
import socket
from urllib.parse import urlsplit

from app.crawler.url_safety import is_blocked_ip

MAX_HEAD_BYTES = 64 * 1024


class SafeProxy:
    def __init__(self, allow_private: bool = False):
        self.allow_private = allow_private
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task] = set()
        self.url = ""

    async def __aenter__(self) -> "SafeProxy":
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0, limit=MAX_HEAD_BYTES)
        self.url = f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *exc) -> None:
        self._server.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def resolve(self, host: str, port: int) -> str | None:
        """Return one allowed IP address for host, or None if it must be refused."""
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            return None
        addresses = [info[4][0] for info in infos]
        if not addresses:
            return None
        if not self.allow_private and any(is_blocked_ip(a) for a in addresses):
            return None
        # Prefer IPv4: many networks advertise IPv6 without being able to route it.
        return next((a for a in addresses if ":" not in a), addresses[0])

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        upstream: asyncio.StreamWriter | None = None
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            request_line, *header_lines = head.decode("latin-1").split("\r\n")
            method, target, version = request_line.split(" ", 2)

            if method == "CONNECT":
                parts = urlsplit("//" + target)
                host, port = parts.hostname, parts.port or 443
            else:
                parts = urlsplit(target)
                if parts.scheme != "http":
                    return await self._refuse(writer, 400)
                host, port = parts.hostname, parts.port or 80

            address = await self.resolve(host, port) if host else None
            if address is None:
                return await self._refuse(writer, 403)
            try:
                up_reader, upstream = await asyncio.wait_for(asyncio.open_connection(address, port), 15)
            except (OSError, TimeoutError):
                return await self._refuse(writer, 502)

            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                await asyncio.gather(self._pipe(reader, upstream), self._pipe(up_reader, writer))
            else:
                # One request per connection, so a later request cannot reuse this
                # upstream for a different (unchecked) host.
                headers = [h for h in header_lines
                           if h and h.split(":", 1)[0].lower() not in ("connection", "proxy-connection", "keep-alive")]
                length = 0
                for h in headers:
                    name, _, value = h.partition(":")
                    if name.lower() == "content-length":
                        length = int(value.strip())
                    if name.lower() == "transfer-encoding":
                        return await self._refuse(writer, 411)
                path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                lines = [f"{method} {path} {version}", *headers, "Connection: close", "", ""]
                upstream.write("\r\n".join(lines).encode("latin-1"))
                while length > 0:
                    chunk = await reader.read(min(length, 65536))
                    if not chunk:
                        break
                    upstream.write(chunk)
                    length -= len(chunk)
                await upstream.drain()
                await self._pipe(up_reader, writer)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError, OSError):
            pass
        except asyncio.CancelledError:
            pass
        finally:
            for w in (upstream, writer):
                if w is not None:
                    w.close()
            self._tasks.discard(task)

    @staticmethod
    async def _refuse(writer: asyncio.StreamWriter, status: int) -> None:
        writer.write(f"HTTP/1.1 {status} Refused\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while chunk := await reader.read(65536):
                writer.write(chunk)
                await writer.drain()
        except OSError:
            pass
        finally:
            writer.close()
