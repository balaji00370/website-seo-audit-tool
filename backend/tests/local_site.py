"""A tiny website with known SEO problems, served on localhost for crawler tests."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GOOD_HEAD = (
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<meta name="description" content="{desc}">'
    '<meta property="og:title" content="t"><meta property="og:image" content="/og.png">'
    '<link rel="canonical" href="{canonical}">'
)
WORDS = " ".join(["content"] * 250)
LONG_DESC = "A helpful description of this page that is long enough to pass the length check easily."

PAGES = {
    "/": (
        f"<html lang='en'><head><title>Home page of the test website for audits</title>"
        f"{GOOD_HEAD.format(desc=LONG_DESC, canonical='/')}</head><body><h1>Home</h1><p>{WORDS}</p>"
        "<a href='/about'>About</a> <a href='/dup1'>Dup 1</a> <a href='/dup2'>Dup 2</a>"
        "<a href='/missing'>Missing</a> <a href='/chain'>Chain</a> <a href='/loop-a'>Loop</a>"
        "<a href='/error'>Error</a> <a href='/file.pdf'>PDF</a> <a href='mailto:a@b.c'>Mail</a>"
        "</body></html>"
    ),
    "/about": (
        f"<html lang='en'><head><title>About the test website for SEO audits</title>"
        f"{GOOD_HEAD.format(desc=LONG_DESC + ' About.', canonical='/about')}</head>"
        f"<body><h1>About</h1><p>{WORDS}</p><img src='/a.png'></body></html>"
    ),
    "/dup1": "<html><head><title>Same</title></head><body><h1>A</h1><h1>B</h1><a href='/'>Home</a></body></html>",
    "/dup2": "<html><head><title>Same</title></head><body><p>short</p></body></html>",
}
REDIRECTS = {"/chain": "/chain2", "/chain2": "/about", "/loop-a": "/loop-b", "/loop-b": "/loop-a"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep test output quiet
        pass

    def _respond(self, send_body: bool):
        path = self.path.split("?")[0]
        if path in REDIRECTS:
            self.send_response(301)
            self.send_header("Location", REDIRECTS[path])
            self.end_headers()
            return
        if path == "/error":
            self.send_response(500)
            self.end_headers()
            return
        if path == "/file.pdf":
            body, ctype = b"%PDF-1.4", "application/pdf"
        elif path in PAGES:
            body, ctype = PAGES[path].encode(), "text/html; charset=utf-8"
        elif path in ("/a.png", "/og.png"):
            body, ctype = b"\x89PNG", "image/png"
        else:
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if send_body:
                self.wfile.write(b"<html><body>Not found</body></html>")
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def do_GET(self):
        self._respond(True)

    def do_HEAD(self):
        self._respond(False)


def start_test_site() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"
