import asyncio
import contextlib
import logging
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app import worker
from app.api import audits, auth, projects, reports
from app.config import settings


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    task = None
    if settings.run_worker_in_api:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        await worker.fail_interrupted_audits()
        task = asyncio.create_task(worker.run_forever())
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title="Website SEO Audit Tool",
    description="Crawls websites and reports SEO problems: meta tags, broken links, speed and more.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)


@app.middleware("http")
async def check_origin(request: Request, call_next):
    """Refuse state-changing requests sent by other websites (CSRF protection)."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        if origin not in settings.cors_origins and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Requests from this origin are not allowed"}, status_code=403)
    return await call_next(request)

app.include_router(auth.router, prefix="/api")
app.include_router(projects.router, prefix="/api")
app.include_router(audits.router, prefix="/api")
app.include_router(reports.router, prefix="/api")


@app.get("/api/health", tags=["health"])
async def health():
    return {"status": "ok"}


def serve_dashboard(app: FastAPI, directory: Path) -> None:
    """Serve the built dashboard; unknown paths get index.html so page links work."""
    root = directory.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def dashboard(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        file = (root / path).resolve()
        if path and file.is_relative_to(root) and file.is_file():
            # Files under assets/ have a content hash in their name, so they never change.
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})


if settings.static_dir:  # registered last, so the API routes above take priority
    serve_dashboard(app, Path(settings.static_dir))
